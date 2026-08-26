# Repository Guidelines

## Project Structure

Data collection and document production for the company-research skill (report generation happens in-conversation, no `claude -p` subprocess). The single deliverable is an **industry research report** (company overview content is woven into the industry chapters), produced as one Word file.

- `collector.py` — Entry + `clean_work()`. CLI: `python collector.py "公司" industry_report [--industry "行业词"]` (facts to `.work/`).
- `collect/` — Collection package:
  - `spec.py` — per-report-type chapter→query spec (`COLLECTION_SPEC`), placeholders `{company}`/`{year}`/`{prev_year}`/`{industry}` (`{industry}` queries skipped when `--industry` not given)
  - `search.py` — anysearch `batch_search` parallel (primary) + firecrawl `/v2/search` (optional fallback) + vertical-domain discovery
  - `fetch.py` — crawl4ai `/crawl` batch (primary, with `crawler_config` for speed) + firecrawl scrape + anysearch extract (fallback chain); HTML cleaned via `text.strip_nav_links` + `smart_truncate`
  - `pdf.py` — markitdown local parse (SSL-tolerant, 2^n retry) + firecrawl scrape fallback; cleaned via `text.clean_pdf_fragments` + `smart_truncate`
  - `extract.py` — structured extraction via crawl4ai `/llm` (local, default) or firecrawl `/v2/scrape` json; `relevant_sources` picks HTML-first (PDF annual reports extract poorly)
  - `pipeline.py` — orchestration: parallel search → relevance-scored deep-crawl selection (`_pick_targets`) → extraction → md+json assembly; per-provider stats
  - `cache.py` — disk cache (search/fetch/extract, keyed by `CACHE_VERSION`+date, 24h TTL); bump `CACHE_VERSION` when content strategy changes
  - `http.py` / `anysearch.py` — shared HTTP with retry/backoff + firecrawl budget guard (extraction reserve, 402-poison); anysearch JSON-RPC
  - `text.py` — shared text utils: `company_brand`, `smart_truncate`, `strip_nav_links`, `clean_pdf_fragments`
  - `log.py` — package logger + CLI logging config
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

python collector.py "小米" industry_report  # collect facts → .work/ (add --no-cache / --no-extract / --max-urls N / --industry "行业词")
# convert to final docx, then clean intermediates:
python -c "from converter import convert; convert('.work/小米_行业调研.md', 'output/小米_行业调研.docx')"
python -c "from collector import clean_work; clean_work('小米', 'industry_report')"
```

## Coding Style

Target Python 3.10+. PEP 8, 4-space indentation, UTF-8 source files, `snake_case` functions, `UPPER_CASE` constants. No formatter or linter configured. Provider calls go through `collect/http.py` / `collect/anysearch.py` (retry/backoff); firecrawl calls are budget-guarded.

## Commit Guidelines

Conventional commit messages. Do not commit API keys, generated reports, virtual environments, `.env`, `.cache`, `.work`, or output files.

## Security and Configuration

- API credentials live in the gitignored `.env` (anysearch key `as_sk_…`, firecrawl key `fc-…`, crawl4ai token from `docker inspect tender-crawl4ai`, DeepSeek key in the crawl4ai container env). Never hardcode credentials into code or tracked files.
- firecrawl is **optional**: `ENABLE_FIRECRAWL=false` disables it entirely (search/fetch/PDF fallbacks degrade to local + anysearch). Structured extraction defaults to **local crawl4ai `/llm`** (container DeepSeek provider, `EXTRACTION_PROVIDER=crawl4ai`). firecrawl json extraction, when used, is bounded by `MAX_FIRECRAWL_CALLS` (default 12) with a reserved slice for extraction; HTTP 402 (out of credit) poisons the run.
