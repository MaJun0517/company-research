"""数据采集器：anysearch 搜索 + crawl4ai 抓取，组装 facts.md（失败降级返回 None）"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import date

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# 每报告类型：章节 -> [(查询模板, 垂直域或 None)]；垂直域 v1 暂不启用
COLLECTION_SPEC = {
    "company_overview": [
        ("基本信息", [("{company} 公司 成立时间 注册资本 法人代表", None)]),
        ("股权结构", [("{company} 股权结构 主要股东 持股比例", "finance")]),
        ("管理团队", [("{company} 管理层 高管 简介 背景", None)]),
        ("主营业务", [("{company} 主营业务 产品线 业务板块", "business")]),
        ("经营表现", [("{company} 营业收入 净利润 2024 2025", "finance"),
                       ("{company} 行业排名 市场份额", None)]),
        ("融资历史", [("{company} 融资 投资方 IPO 上市", "finance")]),
        ("最新动态", [("{company} 最新新闻 2025 2026", None)]),
        ("风险与挑战", [("{company} 风险 挑战 争议 处罚", None)]),
    ],
    "industry_report": [
        ("行业定义", [("{company} 所属行业 产业链 上下游 细分", "business")]),
        ("市场规模", [("{company} 所属行业 市场规模 2024 2025 增速", "finance")]),
        ("政策环境", [("{company} 所属行业 政策 监管 2024 2025", None)]),
        ("竞争格局", [("{company} 竞争对手 市场份额 排名", "business")]),
        ("技术趋势", [("{company} 所属行业 技术趋势 数字化 AI", None)]),
        ("商业模式", [("{company} 所属行业 商业模式 盈利模式", "business")]),
        ("对标分析", [("{company} 对标 同行 指标比较", "finance")]),
        ("风险与挑战", [("{company} 所属行业 风险 挑战", None)]),
        ("发展趋势", [("{company} 所属行业 发展趋势 展望 2026", None)]),
    ],
}


def _load_config() -> dict:
    """读取 .env（简易解析，'#' 注释），环境变量优先"""
    cfg = {
        'ANYSEARCH_ENDPOINT': 'https://api.anysearch.com/mcp',
        'CRAWL4AI_URL': 'http://localhost:11237',
        'CRAWL4AI_API_TOKEN': '',
        'ANYSEARCH_API_KEY': '',
    }
    env_path = os.path.join(PROJECT_ROOT, '.env')
    if os.path.exists(env_path):
        with open(env_path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, _, v = line.partition('=')
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    for k in cfg:
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


def _anysearch_call(cfg, tool: str, arguments: dict):
    """调用 anysearch JSON-RPC，返回 result（不含 error 时）"""
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": tool, "arguments": arguments}}
    req = urllib.request.Request(cfg['ANYSEARCH_ENDPOINT'],
                                 data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    if cfg.get('ANYSEARCH_API_KEY'):
        req.add_header('Authorization', f'Bearer {cfg["ANYSEARCH_API_KEY"]}')
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    if 'error' in data:
        raise RuntimeError(str(data['error']))
    return data['result']


def _rpc_text(result) -> str:
    """提取 tools/call 响应 result.content[].text"""
    parts = []
    for item in result.get('content', []):
        if isinstance(item, dict) and item.get('text'):
            parts.append(item['text'])
    return '\n'.join(parts)


def _parse_search_md(text: str) -> list:
    """解析 anysearch 结果 markdown 为 [{title, url, snippet}]"""
    results = []
    for block in re.split(r'\n(?=###\s+\d+\.\s)', text):
        m = re.match(r'###\s+\d+\.\s*(.+?)\n', block)
        if not m:
            continue
        um = re.search(r'\*\*URL\*\*:\s*(\S+)', block)
        if not um:
            continue
        snippet = block[m.end():].strip()
        results.append({'title': m.group(1).strip(),
                        'url': um.group(1).strip(),
                        'snippet': snippet[:500]})
    return results


def _search(cfg, query: str, max_results: int = 5) -> list:
    """单查询搜索，返回解析后的结果列表"""
    result = _anysearch_call(cfg, 'search', {'query': query, 'max_results': max_results})
    return _parse_search_md(_rpc_text(result))


def _crawl(cfg, urls: list) -> dict:
    """crawl4ai 抓取 URL，返回 {url: markdown}；无 token 或失败返回 {}"""
    if not cfg.get('CRAWL4AI_API_TOKEN'):
        return {}
    req = urllib.request.Request(cfg['CRAWL4AI_URL'] + '/crawl',
                                 data=json.dumps({'urls': urls, 'priority': 5}).encode('utf-8'),
                                 headers={'Content-Type': 'application/json',
                                          'Authorization': f'Bearer {cfg["CRAWL4AI_API_TOKEN"]}'})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    out = {}
    for r in data.get('results', []):
        url = r.get('url', '')
        md = (r.get('markdown') or r.get('cleaned_html') or '').strip()
        if url and md:
            out[url] = md[:8000]
    return out


def collect(company: str, report_type: str) -> str | None:
    """采集指定报告类型的数据，返回 facts markdown；失败返回 None"""
    spec = COLLECTION_SPEC.get(report_type)
    if not spec:
        return None
    cfg = _load_config()
    sections = []
    crawl_urls = []

    for section, queries in spec:
        lines = []
        for q_template, _vertical in queries:
            query = q_template.replace('{company}', company)
            try:
                for r in _search(cfg, query)[:3]:
                    lines.append(f'- [{r["title"]}]({r["url"]}) — {r["snippet"]}')
                    if r['url'] not in crawl_urls:
                        crawl_urls.append(r['url'])
            except Exception as e:
                lines.append(f'- 查询失败（{query}）: {e}')
        sections.append(f'### {section}\n' + '\n'.join(lines))

    body = '\n\n'.join(sections)

    if crawl_urls:
        try:
            crawled = _crawl(cfg, crawl_urls[:5])
            if crawled:
                deep = ['## 关键页面全文']
                for url, md in crawled.items():
                    deep.append(f'### {url}\n{md}')
                body += '\n\n' + '\n\n'.join(deep)
        except Exception as e:
            body += f'\n\n（页面全文抓取失败: {e}）'

    if not body.strip():
        return None
    header = f'# {company} 调研数据（采集时间：{date.today().isoformat()}）\n'
    return header + '\n\n' + body
