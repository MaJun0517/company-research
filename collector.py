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
    """读取配置。优先级：环境变量 > 项目 .env > anysearch skill .env > 默认值。"""
    cfg = {
        'ANYSEARCH_ENDPOINT': 'https://api.anysearch.com/mcp',
        'CRAWL4AI_URL': 'http://localhost:11237',
        'CRAWL4AI_API_TOKEN': '',
        'ANYSEARCH_API_KEY': '',
    }

    def _parse_env(path: str):
        if not os.path.exists(path):
            return
        with open(path, encoding='utf-8-sig') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, _, v = line.partition('=')
                v = v.strip().strip('"').strip("'")
                if v:  # 只接受非空值，避免空占位覆盖已配置项
                    cfg[k.strip()] = v

    # anysearch skill 的 .env 含 API key（匿名限流过低，采集器直接复用）
    _parse_env(os.path.join(os.path.expanduser('~'), '.claude', 'skills', 'anysearch', '.env'))
    _parse_env(os.path.join(PROJECT_ROOT, '.env'))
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


def _parse_pdf(cfg, url: str) -> str | None:
    """下载 PDF 并用 markitdown 解析为 markdown；失败返回 None"""
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = resp.read()
        if not data:
            return None
        import tempfile
        tmp = tempfile.NamedTemporaryFile(suffix='.pdf', delete=False)
        tmp.write(data)
        tmp.close()
        try:
            from markitdown import MarkItDown
            result = MarkItDown().convert(tmp.name)
            text = (result.text_content or '').strip()
        finally:
            os.unlink(tmp.name)
        # 年报类 PDF 内容量大，提高上限以覆盖主要会计数据表（约前 2 万字符）
        return text[:20000] if text else None
    except Exception:
        return None


def _is_pdf_url(url: str) -> bool:
    """判断 URL 是否为 PDF（路径含 .pdf 或 content-type 为 pdf 的常见形式）"""
    return bool(re.search(r'\.pdf([?#]|$)', url, re.IGNORECASE))


def _crawl4ai_md(cfg, url: str) -> str | None:
    """crawl4ai /md 端点：url -> markdown；无 token、空壳或失败返回 None"""
    if not cfg.get('CRAWL4AI_API_TOKEN'):
        return None
    try:
        req = urllib.request.Request(cfg['CRAWL4AI_URL'] + '/md',
                                     data=json.dumps({'url': url}).encode('utf-8'),
                                     headers={'Content-Type': 'application/json',
                                              'Authorization': f'Bearer {cfg["CRAWL4AI_API_TOKEN"]}'})
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        md = (data.get('markdown') or '').strip()
        return md if len(md) >= 50 else None
    except Exception:
        return None


def _extract(cfg, url: str) -> str | None:
    """抓取单页为 markdown。PDF 走 markitdown；否则 crawl4ai /md（JS 渲染），失败回退 anysearch extract。"""
    if _is_pdf_url(url):
        md = _parse_pdf(cfg, url)
        if md:
            return md
    md = _crawl4ai_md(cfg, url)
    if md:
        return md[:8000]
    try:
        result = _anysearch_call(cfg, 'extract', {'url': url})
        text = _rpc_text(result).strip()
        return text[:8000] if text else None
    except Exception:
        return None


def _fetch_pages(cfg, urls: list) -> dict:
    """逐个 URL 抓取为 markdown（单个失败不影响其他），返回 {url: markdown}"""
    out = {}
    for url in urls:
        md = _extract(cfg, url)
        if md:
            out[url] = md
    return out


GAP_THRESHOLD = 3    # 章节来源链接 < 3 视为缺口
MAX_SUPPLEMENTS = 2  # 每份报告最多补充章节数


def detect_gaps(facts: str, report_type: str) -> list[tuple[str, str]]:
    """解析 facts，返回缺口章节 [(章节名, 该章节首个查询模板)]"""
    if not facts:
        return []
    valid = {sname for sname, _ in COLLECTION_SPEC.get(report_type, [])}
    gaps = []
    for block in re.split(r'\n(?=###\s)', facts):
        m = re.match(r'###\s+(\S.*?)\n', block)
        if not m:
            continue
        section = m.group(1).strip()
        if section not in valid:  # 跳过深抓/全文等非采集章节
            continue
        if len(re.findall(r'\]\(https?://', block)) < GAP_THRESHOLD:
            for sname, queries in COLLECTION_SPEC.get(report_type, []):
                if sname == section and queries:
                    gaps.append((section, queries[0][0]))
                    break
    return gaps


def supplement_section(facts: str, section: str, block: str) -> str:
    """把补充块插入指定章节末尾（不覆盖原内容），返回新 facts"""
    marker = f'### {section}\n'
    idx = facts.find(marker)
    if idx == -1:
        return facts + '\n' + block
    end = facts.find('\n### ', idx + len(marker))
    if end == -1:
        end = len(facts)
    return facts[:end] + '\n' + block + facts[end:]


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
        crawled = _fetch_pages(cfg, crawl_urls[:5])
        if crawled:
            deep = ['## 关键页面全文']
            for url, md in crawled.items():
                deep.append(f'### {url}\n{md}')
            body += '\n\n' + '\n\n'.join(deep)

    # 无任何真实结果（全查询失败）时视为采集失败，返回 None
    if not re.search(r'\]\(https?://', body):
        return None
    header = f'# {company} 调研数据（采集时间：{date.today().isoformat()}）\n'
    return header + '\n\n' + body


def _safe_name(name: str) -> str:
    """清理文件名中的非法字符（Windows），截断 60 字"""
    for ch in '<>:"/\\|?*':
        name = name.replace(ch, '')
    return name.strip().strip('.')[:60]


def write_facts(company: str, report_type: str, out_dir: str = None) -> str | None:
    """采集并落盘 facts，返回文件路径；无结果返回 None"""
    facts = collect(company, report_type)
    if not facts:
        return None
    out_dir = out_dir or os.path.join(PROJECT_ROOT, 'output')
    os.makedirs(out_dir, exist_ok=True)
    label = '公司概况' if report_type == 'company_overview' else '行业调研'
    path = os.path.join(out_dir, f'{_safe_name(company)}_{label}_调研数据.md')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(facts)
    return path


if __name__ == '__main__':
    import sys
    # 用法: python collector.py "公司名" [company_overview|industry_report]
    if len(sys.argv) < 2:
        print('用法: python collector.py "公司名" [company_overview|industry_report]', file=sys.stderr)
        sys.exit(1)
    company = sys.argv[1]
    report_type = sys.argv[2] if len(sys.argv) > 2 else 'company_overview'
    path = write_facts(company, report_type)
    if path:
        print(f'facts 已写入: {path}')
    else:
        print(f'采集失败（{company} / {report_type}）：无有效结果', file=sys.stderr)
        sys.exit(1)
