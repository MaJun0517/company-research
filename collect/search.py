"""搜索层：anysearch batch_search 并行主力 + firecrawl /v2/search 兜底。

- AnysearchSearcher：按 ≤5 条/批调用 batch_search（服务器端并行），章节级再并发；垂直域经 get_sub_domains 缓存发现。
- FirecrawlSearcher：anysearch 无结果时用云搜索补源（受 firecrawl 预算约束）。
"""
from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

from .anysearch import rpc, rpc_text
from .http import firecrawl
from .spec import BATCH_MAX


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str

    def _asdict(self) -> dict:
        return asdict(self)


class AnysearchSearcher:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._sub_domains: dict[str, list[dict]] | None = None  # 懒加载 + 进程内缓存

    # ---- 垂直域目录（best-effort，缓存） ----
    def get_sub_domains(self, domains: list[str] | None = None) -> dict[str, list[dict]]:
        if self._sub_domains is not None:
            return self._sub_domains
        domains = domains or ['finance', 'business']
        self._sub_domains = {}
        try:
            result = rpc(self.cfg, 'get_sub_domains', {'domains': domains})
            self._sub_domains = _parse_sub_domains(rpc_text(result))
        except Exception:
            pass
        return self._sub_domains

    def resolve_vertical(self, domain: str) -> dict | None:
        """为垂直域挑 sub_domain。

        只接受无必填参数的 sub_domain——自由文本公司查询无法填 ticker/cn_code/type 等结构化参数，
        带必填参数的 sub_domain 一旦套用会导致 batch 校验失败。无合适者返回 None（降级为通用搜索）。
        """
        table = self.get_sub_domains()
        cands = [c for c in table.get(domain, []) if not c.get('required_params')]
        if not cands:
            return None
        # 优先描述匹配企业/公司
        for c in cands:
            desc = (c.get('description') or '').lower()
            if any(k in desc for k in ('company', 'enterprise', 'corporate', '企业', '公司')):
                return c
        return cands[0]

    # ---- 批量搜索 ----
    def batch_search(self, queries: list[dict]) -> list[list[SearchResult]]:
        """单次 batch_search（≤5 条），返回按输入顺序对齐的结果列表。"""
        if not queries:
            return []
        try:
            result = rpc(self.cfg, 'batch_search', {'queries': queries})
            text = rpc_text(result)
            return _parse_batch_text(text, len(queries))
        except Exception:
            return [[] for _ in queries]

    def batch_search_parallel(self, query_groups: list[list[dict]]) -> list[list[list[SearchResult]]]:
        """多批并发；返回按批对齐的 批->查询->结果。"""
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(query_groups)))) as ex:
            return list(ex.map(self.batch_search, query_groups))


def _parse_batch_text(text: str, n_queries: int) -> list[list[SearchResult]]:
    """解析 batch_search 单次响应：'## Query N: ...' 分段，每段内含 '### N. title' + '- **URL**: url' + snippet。"""
    out: list[list[SearchResult]] = [[] for _ in range(n_queries)]
    for block in re.split(r'\n(?=##\s*Query\s*\d+:)', text):
        m = re.match(r'##\s*Query\s*(\d+):', block)
        if not m:
            continue
        idx = int(m.group(1)) - 1
        if not (0 <= idx < n_queries):
            continue
        out[idx] = _parse_results_block(block[m.end():])
    return out


def _parse_results_block(body: str) -> list[SearchResult]:
    results = []
    for block in re.split(r'\n(?=###\s+\d+\.\s)', body):
        m = re.match(r'###\s+\d+\.\s*(.+?)\n', block)
        if not m:
            continue
        um = re.search(r'\*\*URL\*\*:\s*(\S+)', block)
        if not um:
            continue
        # snippet：去掉 URL 那一行
        snippet = re.sub(r'^-\s*\*\*URL\*\*:[^\n]*\n?', '', block[m.end():], count=1).strip()[:500]
        results.append(SearchResult(m.group(1).strip(), um.group(1).strip(), snippet))
    return results


def _parse_sub_domains(text: str) -> dict[str, list[dict]]:
    """解析 get_sub_domains markdown：'## <domain> Domain Capabilities' + '### <sub_domain>' + '**Parameters:**'。

    返回 {domain: [{sub_domain, description, required_params}]}
    """
    table: dict[str, list[dict]] = {}
    domain: str | None = None
    cur: dict | None = None
    in_params = False
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r'^##\s+(\S+)\s+Domain', line)
        if m:
            domain = m.group(1)
            table.setdefault(domain, [])
            cur = None
            in_params = False
            continue
        if domain is None:
            continue
        m = re.match(r'^###\s+(\S+)', line)
        if m:
            cur = {'sub_domain': m.group(1), 'description': '', 'required_params': []}
            table[domain].append(cur)
            in_params = False
            continue
        if cur is None:
            continue
        if line.startswith('**') and 'parameter' in line.lower():
            in_params = True
            continue
        if in_params:
            m = re.match(r'^-\s*`?([\w_]+)`?\s*\(required\)', line)
            if m:
                cur['required_params'].append(m.group(1))
        elif line and not line.startswith('-'):
            cur['description'] += ' ' + line
    return {k: v for k, v in table.items() if v}


class FirecrawlSearcher:
    def __init__(self, cfg, budget) -> None:
        self.cfg = cfg
        self.budget = budget

    def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        if not self.cfg.firecrawl_api_key:
            return []
        try:
            d = firecrawl(self.cfg, self.budget, '/search',
                          {'query': query, 'limit': limit}, timeout=60, retries=1)
        except Exception:
            return []
        # v2: data.web = [{url,title,description,position}, ...]
        web = (d.get('data') or {}).get('web') or []
        out = []
        for item in web:
            if not isinstance(item, dict):
                continue
            url = item.get('url')
            if not url:
                continue
            out.append(SearchResult(item.get('title') or url,
                                    url,
                                    (item.get('description') or '')[:500]))
        return out
