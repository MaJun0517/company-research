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
- **TOC needs one F9 on first open.** `converter.py` inserts a Word TOC field; it shows a placeholder until you press F9 (or Word prompts to update fields).
- **Converter adds cover + TOC + body sections.** The md's first `# ` heading becomes the cover title; body page numbers restart at 1. A md with no h1 yields a plain document (no cover/TOC).
