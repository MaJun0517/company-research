# Repository Guidelines

## Project Structure

Data collection and document production for the company-research skill (report generation happens in-conversation, no `claude -p` subprocess).

- `collector.py` - Data collection: anysearch search + crawl4ai deep fetch, assembles facts.md. CLI: `python collector.py "公司" <report_type>`.
- `converter.py` - Markdown to `.docx` conversion (cover, TOC field, page numbers/header, tables, nested lists, heading styles).
- `prompts/` - Report templates (`company_overview.md`, `industry_report.md`), `{{COMPANY}}` placeholder.
- `output/` - Generated facts and reports; contents are ignored except `.gitkeep`.

## Commands

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python collector.py "小米" company_overview     # collect facts for a report type
python collector.py "小米" industry_report
# convert markdown (in output/) to docx:
python -c "from converter import convert; convert('output/小米_公司概况.md', 'output/小米_公司概况.docx')"
```

## Coding Style

Target Python 3.10+. PEP 8, 4-space indentation, UTF-8 source files, `snake_case` functions, `UPPER_CASE` constants. No formatter or linter configured.

## Commit Guidelines

Conventional commit messages. Do not commit API keys, generated reports, virtual environments, `.env`, or local environment files.

## Security and Configuration

- API credentials live in `~/.claude/settings.json` and `~/.claude/skills/anysearch/.env` (outside the repo); `CRAWL4AI_API_TOKEN` goes in the gitignored `.env`.
- Never add credentials to tracked files.
