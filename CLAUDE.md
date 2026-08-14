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

# Skip data collection (use claude's own WebSearch only)
python generator.py "小米" --no-collect
```

## Architecture

A personal CLI tool: given a company name, it generates two Word reports (company overview + industry analysis) by delegating research to the Claude Code CLI (`claude -p`). Pipeline: **company name → `claude -p` subprocess → markdown → python-docx → .docx in output/**.

### Core modules

| Module | Role |
|---|---|
| `generator.py` | Orchestrator + CLI entry. Loads prompt templates, runs both reports in parallel (`asyncio.gather`), supports graceful degradation, converts to DOCX, saves to `output/`. |
| `runner.py` | Async subprocess wrapper around `claude -p`. Finds the CLI binary (incl. Windows npm paths), sanitizes prompts, enforces 600s timeout. Raises `ClaudeRunnerError` on failure. |
| `collector.py` | Data collection layer. Calls anysearch (JSON-RPC, `~/.claude/skills/anysearch`) for search + page extraction, assembles a `facts.md` injected into prompts. Degrades to claude's own WebSearch on any failure. Config via `.env` (see `.env.example`). |
| `converter.py` | Markdown → Word converter using python-docx. Handles headings (1-4), tables, code blocks, blockquotes, lists, inline formatting. A4 + 微软雅黑. |

### Prompts

`prompts/` holds two Markdown templates with a `{{COMPANY}}` placeholder:

- `company_overview.md` — company overview (8 sections).
- `industry_report.md` — industry analysis (9 sections, single call).

### Key design details

**Claude CLI output capture strategy.** `generator.py` snapshots `.md` files in both project root and `output/` before each `claude -p` call, then checks for new files afterward. Claude sometimes writes full reports via the Write tool rather than stdout — the generator prefers these filesystem artifacts when found, falling back to stdout. `_load_prompt` appends an instruction telling Claude to output everything in its reply and not use the Write tool; the snapshot is the safety net in case it ignores that.

**Data collection (facts injection).** Before composing, `generator.py` runs `collector.collect(company, report_type)` in a thread (parallel across the two reports). The resulting `facts.md` — per-section search results + deep page content — is injected into the prompt as authoritative context ("优先基于采集数据撰写，可自行搜索补充"). Sections with <3 source links are flagged as gaps and get a targeted **WebSearch supplement** via a nested `claude -p` call (max 2 sections/report, search-only prompt, 90s timeout). Facts are persisted to `output/{filename}_调研数据.md`. Any collector failure degrades to plain claude search; `--no-collect` disables it entirely.

**Deep page fetch.** `collector.py` fetches the top URLs' full text via crawl4ai's `/md` endpoint (`POST {CRAWL4AI_URL}/md {"url":...}`) with the Bearer token from `.env`, falling back to anysearch `extract`. Do NOT use crawl4ai `/crawl` for markdown — in 0.9.2 it returns a ~5-char empty shell (markdown generation is not run there). The anysearch API key is reused from `~/.claude/skills/anysearch/.env` (anonymous rate limits are too low for batch collection).

**Retries & timeouts.** Every Claude call goes through `_run_with_retry` — one retry after a 5s sleep. Each `claude -p` call times out at 600s.

**Config lives outside the repo.** Credentials (`ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `ANTHROPIC_MODEL`) and tool permissions live in `~/.claude/settings.json`. The CLI has no config code.

## Gotchas

- **`runner.py` must NOT pass `--dangerously-skip-permissions`.** Permissions (`WebSearch`, `WebFetch`, `Write`, `Read`) are configured globally in `~/.claude/settings.json`; the flag would bypass them.
- **File snapshot must scan both project root and `output/`.** Claude's Write tool may target `output/` directly. Scanning only project root led to incomplete reports (stdout summary used instead of full file content).
- **Matched `.md` files are deleted after being read.** The snapshot artifacts are consumed once; don't expect them to persist.
- **TOC needs one F9 on first open.** `converter.py` inserts a Word TOC field; it shows a placeholder until you press F9 (or Word prompts to update fields).
- **Converter adds cover + TOC + body sections.** The md's first `# ` heading becomes the cover title; body page numbers restart at 1. A md with no h1 yields a plain document (no cover/TOC).
