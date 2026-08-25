"""PDF 解析：markitdown 本地默认，firecrawl scrape 兜底（扫描版/加密年报）。

不做一刀切前 2 万字符：智能截断优先保留含会计数据/财务指标的段落。
"""
from __future__ import annotations

import os
import re
import ssl
import tempfile
import urllib.request

from .http import firecrawl

PDF_TEXT_LIMIT = 20000  # 单份 PDF 输出字符上限
MIN_VALID_PDF = 300     # 低于此长度视为解析失败，触发 firecrawl 兜底
MAX_PDF_BYTES = 40_000_000  # 单份 PDF 下载上限（约 40MB）

# 部分政府/机构站点证书链破损（如 csrc.gov.cn 自签证书），本地解析需容忍 SSL 错误
_UNVERIFIED_CTX = ssl._create_unverified_context()

# 年报关键财务段关键词（用于智能截断保留）
FINANCE_KEYWORDS = [
    '主要会计数据', '财务指标', '营业收入', '净利润', '总资产', '净资产',
    '资产负债率', '基本每股收益', '毛利率', '经营活动现金流量', '资产负债表',
    '利润表', '现金流量表', '合并利润表', '扣除非经常性损益',
]


def _markitdown_parse(url: str) -> str | None:
    """下载 PDF 并用 markitdown 转 markdown；失败返回 None。"""
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=60, context=_UNVERIFIED_CTX) as resp:
            clen = resp.headers.get('Content-Length')
            if clen and clen.isdigit() and int(clen) > MAX_PDF_BYTES:
                return None
            data = resp.read(MAX_PDF_BYTES + 1)
        if not data or len(data) > MAX_PDF_BYTES:
            return None
        tmp = tempfile.NamedTemporaryFile(suffix='.pdf', delete=False)
        tmp.write(data)
        tmp.close()
        try:
            from markitdown import MarkItDown
            result = MarkItDown().convert(tmp.name)
            return (result.text_content or '').strip() or None
        finally:
            os.unlink(tmp.name)
    except Exception:
        return None


def _smart_truncate(text: str, limit: int = PDF_TEXT_LIMIT) -> str:
    """优先保留开头 + 含财务关键词的段落；否则取前 limit 字符。"""
    if not text or len(text) <= limit:
        return text
    paras = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    best: tuple[int, int] | None = None  # (score, index)
    for i, p in enumerate(paras):
        score = sum(p.count(kw) for kw in FINANCE_KEYWORDS)
        if score and (best is None or score > best[0]):
            best = (score, i)
    head = '\n\n'.join(paras[:3])
    if best:
        chunk = '\n\n'.join(paras[best[1]:best[1] + 8])
        if len(chunk) <= limit - len(head) - 2:
            return (head + '\n\n' + chunk)[:limit]
        return chunk[:limit]
    return text[:limit]


def parse_pdf(cfg, url: str, budget) -> str | None:
    """markitdown 默认 → firecrawl scrape 兜底。返回 markdown（智能截断）。"""
    md = _markitdown_parse(url)
    if md and len(md) >= MIN_VALID_PDF:
        return _smart_truncate(md)
    # firecrawl 兜底（扫描版年报；受预算约束）。收紧超时，避免 gov 站点不可达时挂太久
    if cfg.firecrawl_api_key:
        try:
            d = firecrawl(cfg, budget, '/scrape',
                          {'url': url, 'formats': ['markdown'], 'onlyMainContent': True},
                          timeout=45, retries=0)
            fc = (d.get('data') or {}).get('markdown') or ''
            if len(fc) >= MIN_VALID_PDF:
                return _smart_truncate(fc)
        except Exception:
            pass
    return _smart_truncate(md) if md else None
