# Local CLI Reduction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce the company-research app from a multi-user web app to a minimal single-user CLI (~450 lines Python) while preserving the report-generation core.

**Architecture:** Keep three cohesive modules — `runner.py` (Claude CLI wrapper), `converter.py` (markdown→docx), `generator.py` (orchestrator + CLI entry). Delete the entire web layer (FastAPI server, preflight checks, vanilla-JS frontend), all tests, and the 3-part industry prompt split. Both reports become single `claude -p` calls run in parallel with graceful degradation.

**Tech Stack:** Python 3.10+, `claude -p` subprocess, python-docx, asyncio.

## Global Constraints

- **No test files are created or kept** (user decision). Verification is via `python -m py_compile` and inline `python - <<'EOF'` assertions, plus a final user-run smoke test.
- **`runner.py` and `converter.py` are NOT modified** in this plan — only `generator.py`, `requirements.txt`, and docs.
- **`runner.py` must not pass `--dangerously-skip-permissions`** (permissions live globally in `~/.claude/settings.json`).
- Industry report uses a single call with `prompts/industry_report.md`; the 3-part templates are deleted.
- Keep: parallel generation (`asyncio.gather`), graceful degradation (one failure still saves the other), 1 retry (5s), file-snapshot fallback scanning project root + output dir.
- Output files: `output/{safe_company}_公司概况.docx` and `output/{safe_company}_行业调研.docx`; overwrite on re-run.
- All commands below run from the project root (`C:\Users\Ma191\Desktop\company-research`).

---

### Task 1: Remove web / preflight / frontend / tests / 3-part templates

**Files:**
- Delete: `server.py`, `preflight.py`, `pytest.ini`, `static/index.html`, `static/app.js`, `static/style.css`, `tests/__init__.py`, `tests/test_converter.py`, `tests/test_preflight.py`, `tests/test_runner.py`, `prompts/industry_report_part1.md`, `prompts/industry_report_part2.md`, `prompts/industry_report_part3.md`
- Modify: `requirements.txt`
- Cleanup (untracked): `__pycache__/`, `.pytest_cache/`

**Interfaces:**
- Consumes: nothing (deletions only).
- Produces: a repo with only `runner.py`, `converter.py`, `generator.py`, `prompts/company_overview.md`, `prompts/industry_report.md` as runnable code. `generator.py` still contains its old 3-part logic at this point — rewritten in Task 2.

- [ ] **Step 1: Delete the tracked files**

```bash
git rm server.py preflight.py pytest.ini \
  static/index.html static/app.js static/style.css \
  tests/__init__.py tests/test_converter.py tests/test_preflight.py tests/test_runner.py \
  prompts/industry_report_part1.md prompts/industry_report_part2.md prompts/industry_report_part3.md
```

- [ ] **Step 2: Remove the now-empty dirs and untracked caches**

```bash
rm -rf static tests __pycache__ .pytest_cache
```

- [ ] **Step 3: Trim requirements.txt**

Replace the entire file with:

```
python-docx>=1.1.0
```

- [ ] **Step 4: Verify remaining modules still compile and import**

Run from project root:

```bash
python -m py_compile runner.py converter.py generator.py
python -c "import runner, converter, generator; print('imports OK')"
```

Expected: no errors, prints `imports OK`. (`import generator` does not load prompts, so the deleted part files don't matter yet.)

- [ ] **Step 5: Commit**

```bash
git add -A requirements.txt
git commit -m "refactor: remove web server, preflight, frontend, tests, and 3-part industry templates"
```

---

### Task 2: Rewrite generator.py as orchestrator + CLI

**Files:**
- Rewrite: `generator.py`

**Interfaces:**
- Consumes: `runner.run_claude(prompt, timeout=600) -> str` (raises on failure), `converter.convert(md_path, docx_path)`, `prompts/company_overview.md`, `prompts/industry_report.md` (both contain `{{COMPANY}}`).
- Produces: `python generator.py "公司名" [--out DIR]` CLI. Module-level helpers: `_sanitize_filename(name) -> str`, `_load_prompt(filename, company) -> str`, `_snapshot_md_files(out_dir) -> set`, `_find_new_md_files(before, out_dir) -> set`, `_match_report_file(md_files, keywords) -> str | None`, `_run_with_retry(prompt, timeout=600) -> str`, `_generate_one(...) -> str`, `_run(company, out_dir) -> int`.

- [ ] **Step 1: Replace generator.py with the new content**

```python
"""企业调研报告生成 CLI：输入公司名，并行生成公司概况 + 行业调研两份 Word 报告"""
from __future__ import annotations

import argparse
import asyncio
import glob
import os
import sys

from runner import run_claude
from converter import convert

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
PROMPTS_DIR = os.path.join(PROJECT_ROOT, 'prompts')
OUTPUT_DIR = os.path.join(PROJECT_ROOT, 'output')


def _sanitize_filename(name: str) -> str:
    """清理公司名中的非法文件名字符，生成安全的文件名（最长 60 字）"""
    for ch in '<>:"/\\|?*':
        name = name.replace(ch, '')
    name = name.strip().strip('.')
    return name[:60]


def _load_prompt(filename: str, company: str) -> str:
    """加载 prompt 模板、替换 {{COMPANY}} 并追加反 Write 工具指令"""
    with open(os.path.join(PROMPTS_DIR, filename), 'r', encoding='utf-8') as f:
        template = f.read()
    template += ('\n\n**重要指令：你必须将完整报告内容直接输出在回复文本中，'
                 '不要使用任何工具将报告写入文件。所有报告内容必须直接出现在你的最终回复里，不要只输出摘要。**')
    return template.replace('{{COMPANY}}', company)


def _snapshot_md_files(out_dir: str) -> set:
    """记录项目根目录和输出目录下已有的 .md 文件（排除 README.md）"""
    existing = set()
    for search_dir in (PROJECT_ROOT, out_dir):
        for f in glob.glob(os.path.join(search_dir, '*.md')):
            abspath = os.path.abspath(f)
            if not abspath.endswith('README.md'):
                existing.add(abspath)
    return existing


def _find_new_md_files(before: set, out_dir: str) -> set:
    """返回快照之后新增的 .md 文件（Claude 通过 Write 工具输出）"""
    return _snapshot_md_files(out_dir) - before


def _match_report_file(md_files: set, keywords: list) -> str | None:
    """按关键词匹配新 .md 文件；无命中则返回最大的新文件（兜底）"""
    for filepath in md_files:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read(3000)
            if any(kw in content for kw in keywords):
                return filepath
        except Exception:
            continue
    if md_files:
        try:
            return max(md_files, key=lambda fp: os.path.getsize(fp))
        except Exception:
            return None
    return None


async def _run_with_retry(prompt: str, timeout: int = 600) -> str:
    """运行 Claude 任务，失败后重试一次"""
    last_error = None
    for attempt in range(2):
        try:
            return await run_claude(prompt, timeout=timeout)
        except Exception as e:
            last_error = e
            if attempt == 0:
                await asyncio.sleep(5)
    raise last_error


async def _generate_one(company: str, prompt_file: str, keywords: list,
                        filename: str, label: str, out_dir: str) -> str:
    """生成单份报告并保存 docx，返回文件路径"""
    print(f'正在生成：{label}...')
    prompt = _load_prompt(prompt_file, company)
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


async def _run(company: str, out_dir: str) -> int:
    """并行生成两份报告，支持优雅降级，返回进程退出码"""
    os.makedirs(out_dir, exist_ok=True)
    safe = _sanitize_filename(company)
    base_overview = f'{safe}_公司概况'
    base_industry = f'{safe}_行业调研'

    overview, industry = await asyncio.gather(
        _generate_one(company, 'company_overview.md', ['公司概况', '公司概况报告'],
                      base_overview, '公司概况报告', out_dir),
        _generate_one(company, 'industry_report.md', ['行业调研', '行业调研报告'],
                      base_industry, '行业调研报告', out_dir),
        return_exceptions=True,
    )

    errors = []
    if isinstance(overview, Exception):
        errors.append(f'公司概况生成失败: {overview}')
    if isinstance(industry, Exception):
        errors.append(f'行业报告生成失败: {industry}')

    for result in (overview, industry):
        if isinstance(result, str):
            print(f'✔ 已保存  {result}')

    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        if not (isinstance(overview, str) or isinstance(industry, str)):
            print('两份报告均生成失败。', file=sys.stderr)
            return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description='生成企业调研报告（公司概况 + 行业调研）')
    parser.add_argument('company', nargs='?', help='公司名称；不传则交互提示')
    parser.add_argument('--out', default=OUTPUT_DIR, help='输出目录（默认 output/）')
    args = parser.parse_args()

    company = args.company
    if not company:
        company = input('请输入公司名称: ').strip()
    if not company:
        parser.error('公司名称不能为空')

    out_dir = os.path.abspath(args.out)
    sys.exit(asyncio.run(_run(company, out_dir)))


if __name__ == '__main__':
    main()
```

- [ ] **Step 2: Verify syntax, imports, and pure helpers**

Run from project root:

```bash
python -m py_compile generator.py
python - <<'EOF'
from generator import _sanitize_filename, _load_prompt, _match_report_file

assert _sanitize_filename('a/b:c?d') == 'abcd'
assert _sanitize_filename('  小米  ') == '小米'
assert len(_sanitize_filename('x' * 100)) == 60

prompt = _load_prompt('company_overview.md', '小米')
assert '{{COMPANY}}' not in prompt
assert '小米' in prompt
assert '不要使用任何工具将报告写入文件' in prompt

import os, tempfile
d = tempfile.mkdtemp()
kw_file = os.path.join(d, 'kw.md')
big_file = os.path.join(d, 'big.md')
with open(kw_file, 'w', encoding='utf-8') as f:
    f.write('某公司概况报告内容')
with open(big_file, 'w', encoding='utf-8') as f:
    f.write('y' * 5000)
assert _match_report_file({kw_file, big_file}, ['公司概况']) == kw_file
assert _match_report_file({big_file}, ['行业调研']) == big_file

print('generator checks OK')
EOF
```

Expected: prints `generator checks OK`. No output is a failure.

- [ ] **Step 3: Commit**

```bash
git add generator.py
git commit -m "refactor: rewrite generator.py as orchestrator + CLI entry"
```

---

### Task 3: Update documentation

**Files:**
- Rewrite: `CLAUDE.md`, `README.md`, `使用说明书.md`
- Modify: `AGENTS.md`
- Verify only: `.gitignore` (already covers `output/*`, `__pycache__/`, `.pytest_cache/`, `*.pyc` — no change needed)

**Interfaces:**
- Consumes: the new CLI surface from Task 2 (`python generator.py "公司名" [--out DIR]`).
- Produces: docs that describe only the CLI; no references to server/preflight/static/Quick Setup/part templates remain.

- [ ] **Step 1: Rewrite CLAUDE.md**

Replace the entire file with:

```markdown
# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Activate virtual environment first
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Generate both reports for a company into output/
python generator.py "小米"

# With a custom output directory
python generator.py "小米" --out D:\报告
```

## Architecture

A personal CLI tool: given a company name, it generates two Word reports (company overview + industry analysis) by delegating research to the Claude Code CLI (`claude -p`). Pipeline: **company name → `claude -p` subprocess → markdown → python-docx → .docx in output/**.

### Core modules

| Module | Role |
|---|---|
| `generator.py` | Orchestrator + CLI entry. Loads prompt templates, runs both reports in parallel (`asyncio.gather`), supports graceful degradation, converts to DOCX, saves to `output/`. |
| `runner.py` | Async subprocess wrapper around `claude -p`. Finds the CLI binary (incl. Windows npm paths), sanitizes prompts, enforces 600s timeout. Raises `ClaudeRunnerError` on failure. |
| `converter.py` | Markdown → Word converter using python-docx. Handles headings (1-4), tables, code blocks, blockquotes, lists, inline formatting. A4 + 微软雅黑. |

### Prompts

`prompts/` holds two Markdown templates with a `{{COMPANY}}` placeholder:

- `company_overview.md` — company overview (8 sections).
- `industry_report.md` — industry analysis (9 sections, single call).

### Key design details

**Claude CLI output capture strategy.** `generator.py` snapshots `.md` files in both project root and `output/` before each `claude -p` call, then checks for new files afterward. Claude sometimes writes full reports via the Write tool rather than stdout — the generator prefers these filesystem artifacts when found, falling back to stdout. `_load_prompt` appends an instruction telling Claude to output everything in its reply and not use the Write tool; the snapshot is the safety net in case it ignores that.

**Retries & timeouts.** Every Claude call goes through `_run_with_retry` — one retry after a 5s sleep. Each `claude -p` call times out at 600s.

**Config lives outside the repo.** Credentials (`ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `ANTHROPIC_MODEL`) and tool permissions live in `~/.claude/settings.json`. The CLI has no config code.

## Gotchas

- **`runner.py` must NOT pass `--dangerously-skip-permissions`.** Permissions (`WebSearch`, `WebFetch`, `Write`, `Read`) are configured globally in `~/.claude/settings.json`; the flag would bypass them.
- **File snapshot must scan both project root and `output/`.** Claude's Write tool may target `output/` directly. Scanning only project root led to incomplete reports (stdout summary used instead of full file content).
- **Matched `.md` files are deleted after being read.** The snapshot artifacts are consumed once; don't expect them to persist.
```

- [ ] **Step 2: Rewrite README.md**

Replace the entire file with:

```markdown
# Company Research

> 输入公司名称，一键生成企业调研报告（公司概况 + 行业分析），Word 文档直接可用。

Powered by Claude Code CLI.

## Quick Start

```bash
pip install -r requirements.txt
python generator.py "小米"
```

生成的 `.docx` 在 `output/` 目录：`小米_公司概况.docx`、`小米_行业调研.docx`（微软雅黑，A4，可直接编辑打印）。

## CLI

```bash
python generator.py "小米"               # 生成两份报告到 output/
python generator.py                      # 交互输入公司名
python generator.py "小米" --out D:\报告  # 自定义输出目录
```

- 两份报告并行生成（通常 3-8 分钟）
- 一份失败时另一份仍会保存
- 重复生成同一家公司会覆盖旧文件

## Prerequisites

- **Python 3.10+**
- **Claude Code CLI**（`npm install -g @anthropic-ai/claude-code`）
- **API Key** 已配置在 `~/.claude/settings.json`（`ANTHROPIC_AUTH_TOKEN` / `ANTHROPIC_BASE_URL` / `ANTHROPIC_MODEL`，及 `permissions.allow` 里的 `WebSearch` / `WebFetch` / `Write` / `Read`）

## Customizing Reports

编辑 `prompts/` 目录中的模板：

- `company_overview.md` — 公司概况 prompt
- `industry_report.md` — 行业调研报告 prompt

`{{COMPANY}}` 占位符会在运行时替换为用户输入。

## Tech Stack

| Layer | Technology |
|-------|-----------|
| AI Engine | Claude Code CLI (`claude -p`) |
| Document Generation | python-docx |
| Runtime | Python 3.10+ |

## Project Structure

```
company-research/
├── generator.py      # CLI 入口 + 报告编排
├── runner.py         # Claude CLI 子进程封装
├── converter.py      # Markdown → Word 转换
├── prompts/          # Prompt 模板
└── output/           # 生成的报告
```

## License

MIT
```

- [ ] **Step 3: Rewrite 使用说明书.md**

Replace the entire file with:

```markdown
# Company Research 使用说明书

> 输入公司名称，一键生成企业调研报告（公司概况 + 行业分析），Word 文档直接可用。

## 环境要求

| 依赖 | 说明 |
|------|------|
| Python 3.10+ | 运行脚本 |
| Claude Code CLI | AI 引擎，执行搜索和写作 |
| API Key | 已配置在 `~/.claude/settings.json` |

安装 CLI：

```bash
npm install -g @anthropic-ai/claude-code
```

## 安装

```bash
python -m venv .venv
.venv\Scripts\activate     # Windows
pip install -r requirements.txt
```

## 使用

```bash
python generator.py "小米"               # 生成两份报告到 output/
python generator.py                      # 交互输入公司名
python generator.py "小米" --out D:\报告  # 自定义输出目录
```

两份报告并行生成（通常 3-8 分钟）：

- `output/小米_公司概况.docx` — 公司基本信息、股权结构、管理团队、主营业务、经营表现、融资历史、最新动态、风险
- `output/小米_行业调研.docx` — 行业定义、市场规模、政策环境、竞争格局、技术趋势、商业模式、对标分析、风险、展望

一份失败时另一份仍会保存。重复生成同一家公司会覆盖旧文件。

## 配置

凭据和工具权限在 `~/.claude/settings.json`：

```json
{
  "env": {
    "ANTHROPIC_AUTH_TOKEN": "your-api-key",
    "ANTHROPIC_BASE_URL": "https://api.deepseek.com/anthropic",
    "ANTHROPIC_MODEL": "deepseek-v4-pro"
  },
  "permissions": {
    "allow": ["WebSearch", "WebFetch", "Write", "Read"]
  }
}
```

## 自定义报告内容

编辑 `prompts/` 目录中的模板：

```
prompts/
├── company_overview.md    # 公司概况 prompt 模板
└── industry_report.md     # 行业调研报告 prompt 模板
```

模板中的 `{{COMPANY}}` 占位符会在运行时自动替换为公司名。

## 常见问题

**Q: 生成需要多长时间？**
A: 通常 3-8 分钟，取决于信息丰富程度和网络速度。

**Q: 一份报告失败了怎么办？**
A: 另一份仍会保存，失败原因打印在终端。

**Q: 报告在哪里？**
A: `output/` 目录下，格式为 `{公司名}_公司概况.docx` 和 `{公司名}_行业调研.docx`。

**Q: API Key 没配置怎么办？**
A: 手动编辑 `~/.claude/settings.json`，填入 `ANTHROPIC_AUTH_TOKEN`（和可选的 `ANTHROPIC_BASE_URL`、`ANTHROPIC_MODEL`）。
```

- [ ] **Step 4: Update AGENTS.md**

Replace the entire file with:

```markdown
# Repository Guidelines

## Project Structure

A personal CLI tool that generates Word research reports through the Claude Code CLI.

- `generator.py` - CLI entry point and report orchestration (parallel, graceful degradation).
- `runner.py` - Async wrapper around `claude -p`.
- `converter.py` - Markdown to `.docx` conversion.
- `prompts/` - Markdown prompt templates (`company_overview.md`, `industry_report.md`).
- `output/` - Generated reports; contents are ignored except `.gitkeep`.

## Commands

Set up and run the project locally:

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python generator.py "小米"     # Generate both reports into output/
python generator.py           # Interactive company-name prompt
```

## Coding Style

Target Python 3.10+. Follow PEP 8 with 4-space indentation, UTF-8 source files, `snake_case` functions and variables, `PascalCase` classes, and `UPPER_CASE` module constants. Match surrounding style, including type hints where present; no formatter or linter is configured.

## Commit Guidelines

Use conventional commit messages, as shown in the existing history:

```text
feat: add report generator
fix: use global settings.json permissions
docs: add README
refactor: remove web server layer
```

Do not commit API keys, generated reports, virtual environments, or local environment files.

## Security and Configuration

API credentials are read from `~/.claude/settings.json` outside the repository. Never add credentials, tokens, or provider-specific configuration to tracked files.
```

- [ ] **Step 5: Verify no stale references remain**

```bash
grep -rn "server\.py\|preflight\|static/\|Quick Setup\|industry_report_part\|/api/" README.md CLAUDE.md 使用说明书.md AGENTS.md
```

Expected: no matches. Then check nothing re-added test config:

```bash
python -m py_compile generator.py runner.py converter.py
```

Expected: no errors.

- [ ] **Step 6: Commit**

```bash
git add CLAUDE.md README.md 使用说明书.md AGENTS.md
git commit -m "docs: update README, manual, CLAUDE.md, and AGENTS.md for CLI-only usage"
```

---

### Task 4: End-to-end smoke test (manual, user-run)

**Files:** none.

**Interfaces:** Consumes the finished CLI from Task 2.

- [ ] **Step 1: Run the generator on a real company**

From project root:

```bash
python generator.py "小米"
```

Expected: prints `正在生成：公司概况报告...` and `正在生成：行业调研报告...`, then `✔ 已保存  output/小米_公司概况.docx` and `✔ 已保存  output/小米_行业调研.docx`.

- [ ] **Step 2: Verify the outputs**

Check `output/` contains both `.docx` files. Open `小米_行业调研.docx` and confirm: 微软雅黑 font, A4, tables render, headings are structured, sources listed. If only one report saved, confirm the other's error printed to stderr (graceful degradation working).

- [ ] **Step 3: Verify overwrite behavior**

Re-run `python generator.py "小米"` and confirm the two files in `output/` are regenerated (modified timestamps), not duplicated.

No commit for this task.
