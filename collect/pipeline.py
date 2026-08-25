"""编排：章节级并行搜索 → URL 去重深抓（降级链）→ 结构化抽取 → 组装。

- 降级链：搜索 anysearch→firecrawl；抓取 crawl4ai→firecrawl→anysearch extract；PDF markitdown→firecrawl。
- 重试/退避在各 provider 内（http.py / anysearch.py）。
- 来源统计写入 stats，随 facts.json 输出，供撰写 LLM 判断数据可信度。
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from .assemble import build_json, build_md
from .extract import EXTRACT_SCHEMAS, extract_section, prefer_urls
from .fetch import AnysearchExtractFetcher, Crawl4aiFetcher, FirecrawlFetcher, _is_pdf_url
from .http import Budget
from .pdf import parse_pdf
from .search import AnysearchSearcher, FirecrawlSearcher, SearchResult
from .spec import BATCH_MAX, COLLECTION_SPEC, resolve_query


def _new_stats() -> dict:
    return {
        'anysearch_batch_calls': 0,
        'anysearch_batch_ok': 0,
        'anysearch_batch_fail': 0,
        'firecrawl_search_calls': 0,
        'firecrawl_fetch_calls': 0,
        'firecrawl_extract_calls': 0,
        'crawl4ai_crawl_calls': 0,
        'anysearch_extract_calls': 0,
        'pdf_parsed': 0,
        'extract_sections': 0,
        'extract_ok': 0,
        'cache_hits': 0,
        'firecrawl_used': 0,
        'per_section_sources': {},
    }


def collect_facts(cfg, company: str, report_type: str, cache=None,
                  enable_extraction: bool | None = None, max_urls: int | None = None) -> dict | None:
    spec = COLLECTION_SPEC.get(report_type)
    if not spec:
        return None
    max_urls = max_urls or cfg.max_crawl_urls
    if enable_extraction is None:
        enable_extraction = cfg.enable_extraction

    budget = Budget(cfg.max_firecrawl_calls)
    searcher = AnysearchSearcher(cfg)
    fc_searcher = FirecrawlSearcher(cfg, budget)
    c4 = Crawl4aiFetcher(cfg)
    fc_fetch = FirecrawlFetcher(cfg, budget)
    as_extract = AnysearchExtractFetcher(cfg)

    stats = _new_stats()
    timing = {'search': 0.0, 'fetch': 0.0, 'extract': 0.0}
    _slock = threading.Lock()

    def inc(key: str, n: int = 1) -> None:
        with _slock:
            stats[key] += n

    year = date.today().year
    prev_year = year - 1

    # ---------- 1) 搜索（章节级并行） ----------
    t0 = time.time()

    def do_section(item):
        name, queries = item
        resolved = []
        for q in queries:
            rq = {'query': resolve_query(q, company, year, prev_year),
                  'max_results': q.max_results}
            if q.vertical:
                sub = searcher.resolve_vertical(q.vertical)
                if sub:
                    rq['domain'] = q.vertical
                    rq['sub_domain'] = sub['sub_domain']
            resolved.append(rq)

        results: list[SearchResult] = []
        uncached = []
        if cache is not None:
            for rq in resolved:
                hit = cache.get_search(report_type, name, rq['query'])
                if hit is not None:
                    results.extend(SearchResult(**d) for d in hit)
                else:
                    uncached.append(rq)
        else:
            uncached = resolved

        if uncached:
            groups = [uncached[i:i + BATCH_MAX] for i in range(0, len(uncached), BATCH_MAX)]
            inc('anysearch_batch_calls', len(groups))
            try:
                batch_out = searcher.batch_search_parallel(groups)
                for g, out in zip(groups, batch_out):
                    for rq, qres in zip(g, out):
                        results.extend(qres)
                        if cache is not None:
                            cache.set_search(report_type, name, rq['query'], qres)
                inc('anysearch_batch_ok')
            except Exception:
                inc('anysearch_batch_fail')

        # 去重（保序）
        seen: set[str] = set()
        dedup: list[SearchResult] = []
        for r in results:
            if r.url not in seen:
                seen.add(r.url)
                dedup.append(r)
        results = dedup

        # firecrawl 兜底
        if not results:
            for rq in resolved:
                fc_res = fc_searcher.search(rq['query'])
                if fc_res:
                    inc('firecrawl_search_calls')
                results.extend(fc_res)
            seen2: set[str] = set()
            results = [r for r in results if not (r.url in seen2 or seen2.add(r.url))]

        stats['per_section_sources'][name] = len(results)
        return {'name': name, 'queries': [rq['query'] for rq in resolved],
                'sources': results, 'urls': [r.url for r in results]}

    with ThreadPoolExecutor(max_workers=min(8, max(1, len(spec)))) as ex:
        sections = list(ex.map(do_section, spec))
    timing['search'] = time.time() - t0

    # ---------- 2) 深抓（去重 + 降级链） ----------
    t1 = time.time()
    seen: set[str] = set()
    urls: list[str] = []
    for s in sections:
        for u in s['urls']:
            if u not in seen:
                seen.add(u)
                urls.append(u)
    targets = urls[:max_urls]
    html_urls = [u for u in targets if not _is_pdf_url(u)]
    pdf_urls = [u for u in targets if _is_pdf_url(u)]
    crawled: dict[str, str] = {}

    if cache is not None:
        for u in targets:
            hit = cache.get_fetch(u)
            if hit is not None:
                crawled[u] = hit

    # crawl4ai 批量 HTML（主力）
    need = [u for u in html_urls if u not in crawled]
    if need:
        inc('crawl4ai_crawl_calls')
        batch = c4.fetch_many(need)
        crawled.update(batch)
        if cache is not None:
            for u, md in batch.items():
                cache.set_fetch(u, md)
    timing['fetch_crawl'] = time.time() - t1

    # 兜底（firecrawl → anysearch extract），并发执行
    need_fb = [u for u in html_urls if u not in crawled]
    if need_fb:
        def _fallback(u):
            fc_md = fc_fetch.fetch(u)
            if fc_md:
                return u, fc_md, 'fc'
            md = as_extract.fetch(u)
            return (u, md, 'as') if md else (u, None, None)
        with ThreadPoolExecutor(max_workers=min(4, len(need_fb))) as ex:
            for u, md, src in ex.map(_fallback, need_fb):
                if md:
                    crawled[u] = md
                    inc('firecrawl_fetch_calls' if src == 'fc' else 'anysearch_extract_calls')
                    if cache is not None:
                        cache.set_fetch(u, md)
    timing['fetch_fallback'] = time.time() - t1

    # PDF（markitdown → firecrawl）
    for u in pdf_urls:
        if u in crawled:
            continue
        md = parse_pdf(cfg, u, budget)
        if md:
            crawled[u] = md
            inc('pdf_parsed')
            if cache is not None:
                cache.set_fetch(u, md)
    timing['fetch_pdf'] = time.time() - t1
    timing['fetch'] = time.time() - t1

    # ---------- 3) 结构化抽取 ----------
    t2 = time.time()
    structured: dict = {}
    if enable_extraction and cfg.extraction_provider != 'off':
        by_name = {s['name']: s for s in sections}
        for name, schema in EXTRACT_SCHEMAS.items():
            s = by_name.get(name)
            if not s or not s['urls']:
                continue
            inc('extract_sections')
            # 优先财务/机构来源（排除视频/社交），缓存按 公司+当天+来源URL 区分
            src_urls = prefer_urls(s['urls'], 3)
            if cache is not None:
                hit = cache.get_extract(report_type, name, company, src_urls)
                if hit is not None:
                    structured[name] = hit
                    inc('extract_ok')
                    continue
            if cfg.extraction_provider != 'crawl4ai':
                inc('firecrawl_extract_calls')
            res = extract_section(cfg.extraction_provider, cfg, budget,
                                  src_urls, name, company, schema)
            if res:
                structured[name] = res
                inc('extract_ok')
                if cache is not None:
                    cache.set_extract(report_type, name, company, src_urls, res)
    timing['extract'] = time.time() - t2

    # ---------- 4) 组装 ----------
    md_text = build_md(company, report_type, sections, crawled, structured)
    if not re.search(r'\]\(https?://', md_text):
        return None  # 全查询失败：与旧版契约一致，skill 走 WebSearch 兜底

    stats['cache_hits'] = cache.hits if cache is not None else 0
    stats['firecrawl_used'] = budget.used_now
    json_obj = build_json(company, report_type, sections, crawled, structured, stats, timing)
    return {'md': md_text, 'json': json_obj, 'sections': sections,
            'deep': crawled, 'stats': stats, 'timing': timing}
