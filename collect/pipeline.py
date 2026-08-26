"""编排：章节级并行搜索 → URL 去重深抓（降级链）→ 结构化抽取 → 组装。

- 降级链：搜索 anysearch→firecrawl；抓取 crawl4ai→firecrawl→anysearch extract；PDF markitdown→firecrawl。
- 重试/退避在各 provider 内（http.py / anysearch.py）。
- 来源统计写入 stats，随 facts.json 输出，供撰写 LLM 判断数据可信度。
"""
from __future__ import annotations

import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from .assemble import build_json, build_md
from .extract import EXTRACT_SCHEMAS, extract_section, relevant_sources, score_source
from .fetch import AnysearchExtractFetcher, Crawl4aiFetcher, FirecrawlFetcher, _is_pdf_url
from .http import Budget
from .log import get_logger
from .pdf import parse_pdf
from .search import AnysearchSearcher, FirecrawlSearcher, SearchResult
from .spec import BATCH_MAX, COLLECTION_SPEC, resolve_query
from .text import company_brand

logger = get_logger('pipeline')

SUPPLEMENT_THRESHOLD = 3  # 单查询结果条数低于此值触发 firecrawl 搜索兜底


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


def _pick_targets(sources_by_section: list[list[SearchResult]], max_urls: int,
                  brand: str) -> list[str]:
    """选深抓目标：每章节配额封顶 + 全局 质量×相关性 排序，兼顾覆盖与质量。

    每章节最多 ceil(max_urls/章节数) 个候选进入池子，再按 score_source 全局取前 N——
    PDF 年报/财务域加分、命中目标品牌词加分，无品牌信号的别家年报被强降权，
    避免无关年报挤占深抓名额。
    """
    n_secs = max(1, len(sources_by_section))
    cap = max(1, math.ceil(max_urls / n_secs))
    pool: list[SearchResult] = []
    for sres in sources_by_section:
        dedup = {r.url: r for r in sres}.values()  # 章节内按 URL 去重
        ranked = sorted(dedup, key=lambda r: -score_source(r, brand))
        pool.extend(ranked[:cap])
    pool.sort(key=lambda r: -score_source(r, brand))
    picked: list[str] = []
    seen: set[str] = set()
    for r in pool:
        if r.url not in seen:
            seen.add(r.url)
            picked.append(r.url)
        if len(picked) >= max_urls:
            break
    return picked


def collect_facts(cfg, company: str, report_type: str, cache=None,
                  enable_extraction: bool | None = None, max_urls: int | None = None,
                  industry: str = '') -> dict | None:
    """industry：行业词（如"人工智能决策"），用于补齐 {industry} 纯行业查询；空则跳过。"""
    spec = COLLECTION_SPEC.get(report_type)
    if not spec:
        return None
    max_urls = max_urls or cfg.max_crawl_urls
    if enable_extraction is None:
        enable_extraction = cfg.enable_extraction

    # firecrawl 预算：给结构化抽取（最高价值阶段）预留配额，避免被搜索/抓取兜底耗光
    limit = cfg.max_firecrawl_calls
    reserve = min(cfg.extract_reserve if cfg.extract_reserve else limit // 2,
                  max(0, limit - 1))
    budget = Budget(limit, reserve=reserve)
    logger.info('采集 %s / %s（深抓上限 %d，firecrawl 预算 %d，抽取预留 %d）',
                company, report_type, max_urls, limit, reserve)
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
            if '{industry}' in q.template and not industry:
                continue  # 未指定行业，跳过纯行业查询
            rq = {'query': resolve_query(q, company, year, prev_year, industry),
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
            batch_out = None
            try:
                batch_out = searcher.batch_search_parallel(groups)
                inc('anysearch_batch_ok')
            except Exception:
                inc('anysearch_batch_fail')
            if batch_out is not None:
                for g, out in zip(groups, batch_out):
                    for rq, qres in zip(g, out):
                        merged = list(qres)
                        # 单查询结果过薄 → firecrawl 搜索兜底补源（受预算约束）
                        if len(merged) < SUPPLEMENT_THRESHOLD:
                            before = budget.used_now
                            fc_res = fc_searcher.search(rq['query'])
                            if budget.used_now > before:
                                inc('firecrawl_search_calls')
                            if fc_res:
                                merged.extend(fc_res)
                        results.extend(merged)
                        if cache is not None:
                            cache.set_search(report_type, name, rq['query'], merged)
            else:
                # 批量整体失败 → 对未缓存查询逐条 firecrawl 兜底
                for rq in uncached:
                    before = budget.used_now
                    fc_res = fc_searcher.search(rq['query'])
                    if budget.used_now > before:
                        inc('firecrawl_search_calls')
                    if fc_res:
                        results.extend(fc_res)

        # 去重（保序；anysearch 与 firecrawl 结果可能重叠）
        seen: set[str] = set()
        dedup: list[SearchResult] = []
        for r in results:
            if r.url not in seen:
                seen.add(r.url)
                dedup.append(r)
        results = dedup

        with _slock:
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
    brand = company_brand(company)
    targets = _pick_targets([s['sources'] for s in sections], max_urls, brand)
    html_urls = [u for u in targets if not _is_pdf_url(u)]
    pdf_urls = [u for u in targets if _is_pdf_url(u)]
    crawled: dict[str, str] = {}
    logger.info('深抓 %d 个 URL（HTML %d / PDF %d）', len(targets), len(html_urls), len(pdf_urls))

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
            before = budget.used_now
            fc_md = fc_fetch.fetch(u)
            attempted_fc = budget.used_now > before
            if fc_md:
                return u, fc_md, 'fc', attempted_fc
            md = as_extract.fetch(u)
            return (u, md, 'as', attempted_fc) if md else (u, None, None, attempted_fc)
        with ThreadPoolExecutor(max_workers=min(4, len(need_fb))) as ex:
            for u, md, src, attempted_fc in ex.map(_fallback, need_fb):
                if attempted_fc:
                    inc('firecrawl_fetch_calls')
                if md:
                    crawled[u] = md
                    if src == 'as':
                        inc('anysearch_extract_calls')
                    if cache is not None:
                        cache.set_fetch(u, md)
    timing['fetch_fallback'] = time.time() - t1

    # PDF（markitdown 本地 → firecrawl 兜底），并发解析
    pdf_todo = [u for u in pdf_urls if u not in crawled]
    if pdf_todo:
        def _parse_pdf(u):
            before = budget.used_now
            md = parse_pdf(cfg, u, budget)
            return u, md, budget.used_now > before
        with ThreadPoolExecutor(max_workers=min(4, len(pdf_todo))) as ex:
            for u, md, attempted_fc in ex.map(_parse_pdf, pdf_todo):
                if attempted_fc:
                    inc('firecrawl_fetch_calls')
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
        logger.info('结构化抽取 %d 个高价值章节（provider=%s）',
                    len([s for s in sections if s['name'] in EXTRACT_SCHEMAS]),
                    cfg.extraction_provider)
        by_name = {s['name']: s for s in sections}
        for name, schema in EXTRACT_SCHEMAS.items():
            s = by_name.get(name)
            if not s or not s['urls']:
                continue
            inc('extract_sections')
            # 按 质量×相关性 选来源（排除别家年报，避免空烧配额），缓存按 公司+当天+来源URL 区分
            src_urls = [r.url for r in relevant_sources(s['sources'], brand, 3)]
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
    logger.info('采集完成：%d 节 / 深抓 %d 页 / firecrawl %d 次（缓存命中 %d）',
                len(sections), len(crawled), budget.used_now, stats['cache_hits'])
    json_obj = build_json(company, report_type, sections, crawled, structured, stats, timing)
    return {'md': md_text, 'json': json_obj, 'sections': sections,
            'deep': crawled, 'stats': stats, 'timing': timing}
