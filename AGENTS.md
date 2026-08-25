# Repository Guidelines

## Project Structure

Data collection and document production for the company-research skill (report generation happens in-conversation, no `claude -p` subprocess). The single deliverable is an **industry research report** (company overview content is woven into the industry chapters), produced as one Word file.

- `collector.py` — Entry + `clean_work()`. CLI: `python collector.py "公司" industry_report` (facts to `.work/`).
- `collect/` — Collection package:
  - `spec.py` — per-report-type chapter→query spec (`COLLECTION_SPEC`), year placeholders `{year}`/`{prev_year}`
  - `search.py` — anysearch `batch_search` parallel (primary) + firecrawl `/v2/search` (fallback) + vertical-domain discovery
  - `fetch.py` — crawl4ai `/crawl` batch (primary, with `crawler_config` for speed) + firecrawl scrape + anysearch extract (fallback chain)
  - `pdf.py` — markitdown local parse (SSL-tolerant, smart truncation) + firecrawl scrape fallback
  - `extract.py` — firecrawl `/v2/scrape` json format structured extraction (经营表现/股权结构/竞争格局/融资历史/对标分析)
  - `pipeline.py` — orchestration: parallel search → dedup fetch → extraction → md+json assembly; per-provider stats
  - `cache.py` — disk cache (search/fetch/extract, keyed by query+date, 24h TTL)
  - `http.py` / `anysearch.py` — shared HTTP with retry/backoff + firecrawl budget guard; anysearch JSON-RPC
  - `assemble.py` — facts.md (compat format) + facts.json dual output
- `converter.py` — Markdown to `.docx` (cover, TOC field, page numbers/header, tables with inline-markdown cells, auto Chinese heading numbers, link→text).
- `prompts/` — `industry_report.md` (sole report template, `{{COMPANY}}` placeholder; headings must not carry manual numbers).
- `output/` — delivery dir, only the final `.docx`. Ignored except `.gitkeep`.
- `.work/` — intermediate facts + report md, cleaned after docx generation (gitignored).
- `.cache/` — collection cache (gitignored).

## Commands

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt            # python-docx, markitdown[pdf]

python collector.py "小米" industry_report  # collect facts → .work/ (add --no-cache / --no-extract / --max-urls N)
# convert to final docx, then clean intermediates:
python -c "from converter import convert; convert('.work/小米_行业调研.md', 'output/小米_行业调研.docx')"
python -c "from collector import clean_work; clean_work('小米', 'industry_report')"
```

## Coding Style

Target Python 3.10+. PEP 8, 4-space indentation, UTF-8 source files, `snake_case` functions, `UPPER_CASE` constants. No formatter or linter configured. Provider calls go through `collect/http.py` / `collect/anysearch.py` (retry/backoff); firecrawl calls are budget-guarded.

## Commit Guidelines

Conventional commit messages. Do not commit API keys, generated reports, virtual environments, `.env`, `.cache`, `.work`, or output files.

## Security and Configuration

- API credentials live in the gitignored `.env` (anysearch key `as_sk_…`, firecrawl key `fc-…`, crawl4ai token from `docker inspect tender-crawl4ai`). Never hardcode credentials into code or tracked files.
- Structured extraction and fallback fetch use firecrawl cloud credits — bounded by `MAX_FIRECRAWL_CALLS` (default 12).
