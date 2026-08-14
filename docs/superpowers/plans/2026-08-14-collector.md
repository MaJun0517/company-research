# 数据采集层（anysearch + crawl4ai）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Python-side data collection layer to `generator.py` — anysearch for search, crawl4ai (Docker) for page fetching — producing a `facts.md` that is injected into the `claude -p` prompt as authoritative research context.

**Architecture:** New `collector.py` calls anysearch's JSON-RPC (`tools/call`) per query, parses the returned markdown into `{title, url, snippet}`, fetches top URLs via crawl4ai's `/crawl` endpoint (Bearer token), and assembles a per-report `facts.md`. `generator._generate_one` runs the collector (in a thread) before `run_claude`, injects facts into the prompt, and persists `facts.md` next to the docx. Any collector failure degrades to current behavior.

**Tech Stack:** Python 3.10+ stdlib (`urllib`, `json`, `re` — no new deps), anysearch JSON-RPC (`https://api.anysearch.com/mcp`), crawl4ai Docker API (`http://localhost:11237`).

## Global Constraints

- **No test files** (user decision). Verify via inline `python - <<'EOF'` assertions and real runs.
- **Do not modify** `runner.py`, `converter.py`, or `prompts/*`.
- **No new pip dependencies** — use stdlib `urllib` (venv only has python-docx).
- **Vertical search is deferred** (spec decision 4): `COLLECTION_SPEC` keeps a vertical hint field, but v1 issues general search for every query (finance/business verticals are US-centric; Chinese companies lack ticker params). Falls back to general.
- **v1 uses per-query `search` calls** (robust to partial failure) instead of `batch_search` — batching is a v2 optimization.
- **Degradation**: any failure in `collect()` → return `None` → prompt without facts (identical to current behavior).
- `.env` is gitignored (already in `.gitignore`); `.env.example` is committed.
- All commands run from `C:\Users\Ma191\Desktop\company-research`.

---

### Task 1: Create collector.py

**Files:**
- Create: `collector.py`

**Interfaces:**
- Consumes: anysearch JSON-RPC at `ANYSEARCH_ENDPOINT`, crawl4ai at `CRAWL4AI_URL` + `CRAWL4AI_API_TOKEN`, `.env` file.
- Produces: `collect(company: str, report_type: str) -> str | None` — facts markdown string (or `None`). `report_type ∈ {'company_overview', 'industry_report'}`.

- [ ] **Step 1: Write collector.py**

```python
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
```

- [ ] **Step 2: Verify with a real collection run**

Run from project root:

```bash
python - <<'EOF'
import collector, re
facts = collector.collect('小米', 'company_overview')
assert facts, 'collect should return non-empty facts'
assert '# 小米 调研数据' in facts
assert re.search(r'\[[^\]]+\]\(https?://[^)]+\)', facts), 'facts 应含来源链接'
n_links = len(re.findall(r'\]\(https?://', facts))
print(f'overview facts OK, {n_links} 来源链接, {len(facts)} 字符')
print(facts[:300].replace(chr(10),' | '))
EOF
```

Expected: prints `overview facts OK, N 来源链接, ...` and the facts header. If anysearch fails on network, the facts may be empty → debug `_anysearch_call`/`_parse_search_md` against a live response.

Then verify the industry spec too (`collector.collect('小米', 'industry_report')`).

- [ ] **Step 3: Verify crawl4ai degradation**

Temporarily set a bad URL and confirm `collect()` still returns search-only facts:

```bash
python - <<'EOF'
import collector, os
os.environ['CRAWL4AI_URL'] = 'http://127.0.0.1:1'
os.environ['CRAWL4AI_API_TOKEN'] = 'bad'
facts = collector.collect('小米', 'company_overview')
assert facts and '关键页面全文' not in facts, '坏 crawl4ai 时应仍返回搜索 facts'
print('crawl4ai 降级 OK')
EOF
```

- [ ] **Step 4: Commit**

```bash
git add collector.py
git commit -m "feat: add data collector (anysearch + crawl4ai) producing facts.md"
```

---

### Task 2: Wire collector into generator.py

**Files:**
- Modify: `generator.py`

**Interfaces:**
- Consumes: `collector.collect(company, report_type) -> str | None`.
- Produces: `python generator.py "公司" [--out DIR] [--no-collect]`; `_load_prompt(filename, company, facts=None)`; `_generate_one(..., report_type, no_collect)`.

- [ ] **Step 1: Add the import**

At the top of `generator.py`, after `from converter import convert`:

```python
from collector import collect
```

- [ ] **Step 2: Extend `_load_prompt` with a facts parameter**

Replace the current `_load_prompt` with:

```python
def _load_prompt(filename: str, company: str, facts: str | None = None) -> str:
    """加载 prompt 模板、替换 {{COMPANY}}、注入采集 facts、追加反 Write 工具指令"""
    with open(os.path.join(PROMPTS_DIR, filename), 'r', encoding='utf-8') as f:
        template = f.read()
    prompt = template.replace('{{COMPANY}}', company)
    if facts:
        prompt += (f'\n\n以下是已采集的 {company} 调研数据（含来源）。请优先基于这些数据撰写报告，'
                   f'逐项引用并保留来源链接；数据不足的章节可自行联网搜索补充。'
                   f'请勿编造采集数据中未包含的具体数字。\n\n'
                   f'=== 调研数据开始 ===\n{facts}\n=== 调研数据结束 ===')
    prompt += ('\n\n**重要指令：你必须将完整报告内容直接输出在回复文本中，'
               '不要使用任何工具将报告写入文件。所有报告内容必须直接出现在你的最终回复里，不要只输出摘要。**')
    return prompt
```

- [ ] **Step 3: Extend `_generate_one` to collect before composing**

Replace the current `_generate_one` with:

```python
async def _generate_one(company: str, prompt_file: str, keywords: list,
                        filename: str, label: str, out_dir: str,
                        report_type: str, no_collect: bool = False) -> str:
    """生成单份报告并保存 docx，返回文件路径"""
    print(f'正在生成：{label}...')
    facts = None
    if not no_collect:
        try:
            facts = await asyncio.to_thread(collect, company, report_type)
            if facts:
                facts_path = os.path.join(out_dir, filename + '_调研数据.md')
                with open(facts_path, 'w', encoding='utf-8') as f:
                    f.write(facts)
        except Exception as e:
            print(f'（采集跳过，使用 claude 自带搜索: {e}）', file=sys.stderr)

    prompt = _load_prompt(prompt_file, company, facts)
    before = _snapshot_md_files(out_dir)
    md_content = await _run_with_retry(prompt)

    # Claude 可能用 Write 工具写出比 stdout 更完整的 .md 文件，优先采用
    new_files = _find_new_md_files(before, out_dir)
    matched = _match_report_file(new_files, keywords)
    if matched:
        with open(matched, 'r', encoding='utf-8') as f:
            md_content = f.read()
        os.remove(matched)

    md_path = os.path.join(out_dir, filename + '.md')
    docx_path = os.path.join(out_dir, filename + '.docx')
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md_content)
    convert(md_path, docx_path)
    os.remove(md_path)
    return docx_path
```

- [ ] **Step 4: Update `_run` to thread `no_collect` through**

Replace the `_run` signature and the `asyncio.gather` call:

```python
async def _run(company: str, out_dir: str, no_collect: bool = False) -> int:
    """并行生成两份报告，支持优雅降级，返回进程退出码"""
    os.makedirs(out_dir, exist_ok=True)
    safe = _sanitize_filename(company)
    base_overview = f'{safe}_公司概况'
    base_industry = f'{safe}_行业调研'

    overview, industry = await asyncio.gather(
        _generate_one(company, 'company_overview.md', ['公司概况', '公司概况报告'],
                      base_overview, '公司概况报告', out_dir, 'company_overview', no_collect),
        _generate_one(company, 'industry_report.md', ['行业调研', '行业调研报告'],
                      base_industry, '行业调研报告', out_dir, 'industry_report', no_collect),
        return_exceptions=True,
    )
```

(The rest of `_run` — error aggregation, exit code — is unchanged.)

- [ ] **Step 5: Add the `--no-collect` CLI flag**

In `main()`, after the `--out` argument, add:

```python
    parser.add_argument('--no-collect', action='store_true', help='跳过数据采集（用 claude 自带搜索）')
```

And change the final call:

```python
    out_dir = os.path.abspath(args.out)
    sys.exit(asyncio.run(_run(company, out_dir, args.no_collect)))
```

- [ ] **Step 6: Verify syntax and prompt injection**

```bash
python -m py_compile generator.py collector.py
python - <<'EOF'
from generator import _load_prompt
p = _load_prompt('company_overview.md', '小米', facts='## 测试\n- [来源](https://x.com) — 片段')
assert '=== 调研数据开始 ===' in p
assert 'https://x.com' in p
assert '不要使用任何工具将报告写入文件' in p
assert p.index('=== 调研数据开始 ===') < p.index('不要使用任何工具'), 'facts 应在反 Write 指令前'
# 无 facts 时保持原样
p2 = _load_prompt('company_overview.md', '小米')
assert '=== 调研数据开始 ===' not in p2
print('prompt injection OK')
EOF
```

- [ ] **Step 7: Verify integration with a stubbed collector**

```bash
python - <<'EOF'
import asyncio, os, tempfile, generator
from docx import Document

async def fake_run(prompt, timeout=600):
    assert '=== 调研数据开始 ===' in prompt, 'prompt 应含采集数据'
    if '公司概况' in prompt:
        return '# 测试公司 公司概况\n\n## 基本信息\n来自采集的数据'
    return '# 测试公司 所属行业调研报告\n\n## 一、行业定义\n来自采集的数据'

def fake_collect(company, report_type):
    return '## 采集\n- [来源](https://x.com) — 片段'

generator.run_claude = fake_run
generator._run_with_retry = fake_run
generator.collect = fake_collect

out = tempfile.mkdtemp()
assert asyncio.run(generator._run('测试公司', out)) == 0
for f in ('测试公司_公司概况.docx', '测试公司_行业调研.docx'):
    p = os.path.join(out, f)
    assert os.path.exists(p) and os.path.getsize(p) > 1000, f'{f} 缺失'
for f in ('测试公司_公司概况_调研数据.md', '测试公司_行业调研_调研数据.md'):
    assert os.path.exists(os.path.join(out, f)), f'{f} 应落盘'
print('generator + collector integration OK')
EOF
```

- [ ] **Step 8: Commit**

```bash
git add generator.py
git commit -m "feat: inject collected facts into report prompts; add --no-collect flag"
```

---

### Task 3: Config files

**Files:**
- Create: `.env.example` (committed)
- Create: `.env` (gitignored, contains the real token)

**Interfaces:** Consumes `CRAWL4AI_API_TOKEN` from the `tender-crawl4ai` container.

- [ ] **Step 1: Write `.env.example`**

```
# 复制为 .env 并填写实际值（.env 已被 .gitignore 忽略）
ANYSEARCH_ENDPOINT=https://api.anysearch.com/mcp
ANYSEARCH_API_KEY=
CRAWL4AI_URL=http://localhost:11237
CRAWL4AI_API_TOKEN=
```

- [ ] **Step 2: Write `.env` with the real token**

```bash
TOKEN=$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' tender-crawl4ai | grep '^CRAWL4AI_API_TOKEN=' | cut -d= -f2-)
printf 'ANYSEARCH_ENDPOINT=https://api.anysearch.com/mcp\nANYSEARCH_API_KEY=\nCRAWL4AI_URL=http://localhost:11237\nCRAWL4AI_API_TOKEN=%s\n' "$TOKEN" > .env
```

- [ ] **Step 3: Verify config is picked up**

```bash
python - <<'EOF'
import collector
cfg = collector._load_config()
assert cfg['CRAWL4AI_URL'] == 'http://localhost:11237'
assert cfg['CRAWL4AI_API_TOKEN'], 'token 应已读取'
assert cfg['ANYSEARCH_ENDPOINT'].startswith('https://')
print('config OK, crawl4ai token 已配置')
EOF
```

- [ ] **Step 4: Commit `.env.example` only** (`.env` stays untracked/gitignored)

```bash
git add .env.example
git commit -m "chore: add .env.example for collector config"
```

---

### Task 4: End-to-end verification

**Files:** none.

**Interfaces:** Consumes the finished collector + generator from Tasks 1-3.

- [ ] **Step 1: `--no-collect` sanity check (fast)**

```bash
python generator.py "测试公司" --no-collect
```

Expected: runs without collector; still generates both docx via claude's own search.

- [ ] **Step 2: Degradation at collector level (fast, no claude call)**

```bash
python - <<'EOF'
import collector, os
os.environ['CRAWL4AI_URL'] = 'http://127.0.0.1:1'
os.environ['CRAWL4AI_API_TOKEN'] = 'bad'
f1 = collector.collect('小米', 'company_overview')
f2 = collector.collect('小米', 'industry_report')
assert f1 and f2, 'crawl4ai 坏掉时仍应返回搜索 facts'
assert '关键页面全文' not in f1
print('degradation OK (anysearch 独立于 crawl4ai)')
EOF
```

- [ ] **Step 3: Full end-to-end with collection (acceptance, user-initiated)**

```bash
python generator.py "小米"
```

Expected (3-8 min): prints collection progress, generates both docx; `output/` contains `小米_公司概况_调研数据.md` and `小米_行业调研_调研数据.md`; open a docx to confirm the body cites collected sources. This is the user's acceptance run — run it when ready.

No commit for this task.
