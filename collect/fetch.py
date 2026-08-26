"""抓取层：crawl4ai /crawl 批量主力，firecrawl scrape 兜底，anysearch extract 末位。

- Crawl4aiFetcher：`POST /crawl {urls:[...]}` 一次批量（结果取 markdown.raw_markdown）；单 URL 走 /md（query 时 bm25 定向）。
- FirecrawlFetcher：单页 scrape（反爬/JS/难抓页兜底，受预算约束）。
- AnysearchExtractFetcher：末位降级（HTML only）。

抓取正文统一走 text.strip_nav_links（去导航/菜单行）+ smart_truncate（优先含财务关键词段落），不再一刀切前 N 字。
"""
from __future__ import annotations

import logging
import re

from .anysearch import rpc, rpc_text
from .http import firecrawl, post_json
from .log import get_logger
from .text import smart_truncate, strip_nav_links

logger = get_logger('fetch')

HTML_TEXT_LIMIT = 8000   # 单页 HTML 深抓输出上限
MIN_VALID = 50           # 低于此长度视为抓取失败


def _clean_html(md: str) -> str:
    """HTML 深抓正文清洗：去导航/菜单行 + 智能截断。"""
    return smart_truncate(strip_nav_links(md), HTML_TEXT_LIMIT)

# .pdf 结尾（容忍查询串/锚点），或 ?key=xxx.pdf 这类带参数的 PDF 链接
_PDF_RE = re.compile(r'\.pdf(?:\?|#|$)', re.IGNORECASE)
_QUERY_PDF_RE = re.compile(r'[?&][^=&\s]+=[^&\s]*\.pdf(?:\?|#|&|$)', re.IGNORECASE)


def _is_pdf_url(url: str) -> bool:
    return bool(_PDF_RE.search(url) or _QUERY_PDF_RE.search(url))


class Crawl4aiFetcher:
    def __init__(self, cfg) -> None:
        self.cfg = cfg

    def _headers(self) -> dict | None:
        if not self.cfg.crawl4ai_api_token:
            return None
        return {'Content-Type': 'application/json',
                'Authorization': f'Bearer {self.cfg.crawl4ai_api_token}'}

    def fetch_many(self, urls: list[str]) -> dict[str, str]:
        """批量 /crawl → {url: markdown}。整体失败返回 {}，单个 URL 失败自然缺席。"""
        out: dict[str, str] = {}
        if not urls:
            return out
        hdr = self._headers()
        if not hdr:
            return out
        try:
            # 默认等 network idle 约 90s/页；domcontentloaded + 20s 超时足够大部分研究页，快两个数量级
            d = post_json(self.cfg.crawl4ai_url + '/crawl',
                          {'urls': list(urls),
                           'crawler_config': {'wait_until': 'domcontentloaded',
                                              'page_timeout': 20000}},
                          headers=hdr, timeout=120, retries=1)
        except Exception:
            logger.warning('crawl4ai /crawl 批量抓取失败（%d 个 URL）', len(urls))
            return out
        for r in (d.get('results') or []):
            u = r.get('url')
            if not u:
                continue
            md = r.get('markdown') or {}
            text = (md.get('raw_markdown') or md.get('markdown_with_citations') or '').strip()
            if r.get('success') and len(text) >= MIN_VALID:
                out[u] = _clean_html(text)
        return out

    def fetch(self, url: str, query: str | None = None) -> str | None:
        """单 URL /md；query 存在时用 bm25 定向抽取。"""
        hdr = self._headers()
        if not hdr:
            return None
        body = {'url': url}
        if query:
            body.update({'f': 'bm25', 'q': query})
        try:
            d = post_json(self.cfg.crawl4ai_url + '/md', body,
                          headers=hdr, timeout=120, retries=1)
        except Exception:
            return None
        md = (d.get('markdown') or '').strip()
        return _clean_html(md) if len(md) >= MIN_VALID else None


class FirecrawlFetcher:
    def __init__(self, cfg, budget) -> None:
        self.cfg = cfg
        self.budget = budget

    def fetch(self, url: str) -> str | None:
        try:
            d = firecrawl(self.cfg, self.budget, '/scrape',
                          {'url': url, 'formats': ['markdown'], 'onlyMainContent': True},
                          timeout=60, retries=1)
            md = (d.get('data') or {}).get('markdown') or ''
            return _clean_html(md) if len(md) >= MIN_VALID else None
        except Exception:
            return None


class AnysearchExtractFetcher:
    def __init__(self, cfg) -> None:
        self.cfg = cfg

    def fetch(self, url: str) -> str | None:
        try:
            text = rpc_text(rpc(self.cfg, 'extract', {'url': url}, timeout=60, retries=1)).strip()
            return _clean_html(text) if len(text) >= MIN_VALID else None
        except Exception:
            return None
