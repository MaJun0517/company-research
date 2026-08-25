"""组装：facts.md（格式与旧版兼容）+ facts.json（结构化）双产物。"""
from __future__ import annotations

import re
from datetime import date


def _md_table(headers: list[str], rows: list[list]) -> str:
    if not headers:
        return ''
    esc = lambda c: str(c).replace('|', '\\|').replace('\n', ' ')
    out = ['| ' + ' | '.join(headers) + ' |', '|' + '---|' * len(headers)]
    for r in rows:
        out.append('| ' + ' | '.join(esc(x) for x in r) + ' |')
    return '\n'.join(out)


def _structured_to_md(obj) -> str:
    """结构化 dict/列表 → 一组 markdown 表格。"""
    if obj is None:
        return ''
    lines: list[str] = []
    if isinstance(obj, dict):
        scalars = {k: v for k, v in obj.items() if not isinstance(v, (list, dict))}
        if scalars:
            lines.append(_md_table(['字段', '值'], [[k, v] for k, v in scalars.items()]))
        for k, v in obj.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                headers = list(dict.fromkeys(h for x in v for h in x.keys()))
                rows = [[x.get(h, '') for h in headers] for x in v]
                lines.append(f'**{k}**')
                lines.append(_md_table(headers, rows))
            elif isinstance(v, dict):
                lines.append(f'**{k}**')
                lines.append(_md_table(['字段', '值'], [[a, b] for a, b in v.items()]))
            elif isinstance(v, list) and v:
                lines.append(f'**{k}**: {", ".join(str(x) for x in v)}')
    return '\n\n'.join(lines)


def _demote_headings(text: str, levels: int = 3) -> str:
    """深抓页面标题降级 N 级，避免与 facts 结构（### 章节 / ### 深抓 URL）冲突。"""
    out = []
    for line in text.split('\n'):
        m = re.match(r'^(#{1,6})(\s+.*)$', line)
        if m:
            n = min(6, len(m.group(1)) + levels)
            line = '#' * n + m.group(2)
        out.append(line)
    return '\n'.join(out)


def build_md(company: str, report_type: str, sections: list[dict],
             crawled: dict[str, str], structured: dict) -> str:
    parts = [f'# {company} 调研数据（采集时间：{date.today().isoformat()}）', '']
    for s in sections:
        parts.append(f'### {s["name"]}')
        lines = []
        for r in s['sources']:
            lines.append(f'- [{r.title}]({r.url}) — {r.snippet}')
        if not lines:
            lines.append('- （本章节无有效来源）')
        parts.append('\n'.join(lines))
        if structured.get(s['name']):
            parts.append('')
            parts.append('**结构化数据**')
            parts.append(_structured_to_md(structured[s['name']]))
        parts.append('')
    if crawled:
        parts.append('## 关键页面全文')
        parts.append('')
        for url, md in crawled.items():
            parts.append(f'### {url}')
            parts.append(_demote_headings(md))
            parts.append('')
    return '\n'.join(parts).strip() + '\n'


def build_json(company: str, report_type: str, sections: list[dict],
               crawled: dict[str, str], structured: dict, stats: dict, timing: dict) -> dict:
    secs = []
    for s in sections:
        secs.append({
            'name': s['name'],
            'queries': s['queries'],
            'sources': [r._asdict() for r in s['sources']],
            'deep_crawl': {u: crawled[u] for u in s['urls'] if u in crawled},
            'structured': structured.get(s['name']),
        })
    return {
        'company': company,
        'report_type': report_type,
        'collected_at': date.today().isoformat(),
        'sections': secs,
        'stats': stats,
        'timing': timing,
    }
