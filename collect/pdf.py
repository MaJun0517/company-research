"""PDF 解析：markitdown 本地默认，firecrawl scrape 兜底（扫描版/加密年报）。

不做一刀切截断：text.smart_truncate 优先保留含会计数据/财务指标的段落。
下载容忍 SSL 证书错误（如 csrc.gov.cn 自签证书），按 2^n 退避重试。
"""
from __future__ import annotations

import logging
import os
import ssl
import tempfile
import time
import urllib.error
import urllib.request

from .http import firecrawl
from .log import get_logger
from .text import clean_pdf_fragments, smart_truncate

logger = get_logger('pdf')

PDF_TEXT_LIMIT = 20000  # 单份 PDF 输出字符上限
MIN_VALID_PDF = 300     # 低于此长度视为解析失败，触发 firecrawl 兜底
MAX_PDF_BYTES = 40_000_000  # 单份 PDF 下载上限（约 40MB）
DOWNLOAD_RETRIES = 2    # 下载重试次数（指数退避）

# 部分政府/机构站点证书链破损（如 csrc.gov.cn 自签证书），本地解析需容忍 SSL 错误
_UNVERIFIED_CTX = ssl._create_unverified_context()

_warned_markitdown = False


def _download(url: str) -> bytes | None:
    """下载 PDF（容忍 SSL 证书错误，2^n 退避重试）；失败返回 None。"""
    last: BaseException | None = None
    for attempt in range(DOWNLOAD_RETRIES + 1):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=60, context=_UNVERIFIED_CTX) as resp:
                clen = resp.headers.get('Content-Length')
                if clen and clen.isdigit() and int(clen) > MAX_PDF_BYTES:
                    return None
                data = resp.read(MAX_PDF_BYTES + 1)
            if data and len(data) <= MAX_PDF_BYTES:
                return data
            return None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
            if attempt < DOWNLOAD_RETRIES:
                time.sleep(2 ** attempt)
                continue
    logger.debug('PDF 下载失败 %s: %s', url, last)
    return None


def _markitdown_parse(url: str) -> str | None:
    """下载 PDF 并用 markitdown 转 markdown；失败返回 None。"""
    global _warned_markitdown
    try:
        from markitdown import MarkItDown
    except ImportError:
        if not _warned_markitdown:
            _warned_markitdown = True
            logger.warning('markitdown 未安装（pip install "markitdown[pdf]"）——'
                           'PDF 解析降级为 firecrawl，年报数据可能丢失')
        return None
    data = _download(url)
    if not data:
        return None
    tmp = tempfile.NamedTemporaryFile(suffix='.pdf', delete=False)
    tmp.write(data)
    tmp.close()
    try:
        result = MarkItDown().convert(tmp.name)
        return (result.text_content or '').strip() or None
    except Exception:
        return None
    finally:
        os.unlink(tmp.name)


def _clean(md: str) -> str:
    """PDF 文本清洗：去版式碎片行后再智能截断。"""
    if not md:
        return ''
    return smart_truncate(clean_pdf_fragments(md), PDF_TEXT_LIMIT)


def parse_pdf(cfg, url: str, budget) -> str | None:
    """markitdown 默认 → firecrawl scrape 兜底。返回 markdown（清洗 + 智能截断）。"""
    md = _markitdown_parse(url)
    if md and len(md) >= MIN_VALID_PDF:
        return _clean(md)
    # firecrawl 兜底（扫描版年报；受预算约束）。收紧超时，避免 gov 站点不可达时挂太久
    if getattr(cfg, 'enable_firecrawl', True) and cfg.firecrawl_api_key:
        try:
            d = firecrawl(cfg, budget, '/scrape',
                          {'url': url, 'formats': ['markdown'], 'onlyMainContent': True},
                          timeout=45, retries=0)
            fc = (d.get('data') or {}).get('markdown') or ''
            if len(fc) >= MIN_VALID_PDF:
                return _clean(fc)
        except Exception:
            pass
    return _clean(md) if md else None
