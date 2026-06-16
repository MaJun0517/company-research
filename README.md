# Company Research

> Enter a company name, get a structured research report (company overview + industry analysis) in both Markdown and Word formats.

Powered by Claude Code's built-in search and writing capabilities.

## Prerequisites

- **[Claude Code CLI](https://docs.anthropic.com/claude-code)** installed and configured with an API key (Anthropic native or compatible third-party like DeepSeek)
- **Python 3.10+** installed
- **Tool permissions configured** — Add the following to `~/.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "WebSearch",
      "WebFetch",
      "Write",
      "Read"
    ]
  }
}
```

This allows `claude -p` (non-interactive mode) to search the web and write files automatically.

## Quick Start

```bash
# 1. Clone the project
git clone https://github.com/<username>/company-research.git
cd company-research

# 2. Install dependencies
pip install -r requirements.txt

# 3. Launch
python server.py
```

Open `http://localhost:8080` in your browser, enter a company name, and click Generate.

## What It Generates

| Report | Content |
|--------|---------|
| **Company Overview** | Basic info, shareholders, management, business lines, financials, funding history, latest news, risk analysis |
| **Industry Report** | Industry definition, market size, policy landscape, competitive analysis, tech trends, business models, benchmarking, outlook |

Each report is available in both `.md` and `.docx` formats for download.

## Preflight Checks

On startup, the tool automatically runs 8 environment checks:

- Claude Code CLI installed?
- `claude -p` (non-interactive mode) working? (API key configured?)
- Python version >= 3.10?
- Python dependencies installed?
- Port available?
- Network connectivity?
- Chinese filename support?
- Disk space sufficient?

Issues are flagged with severity levels (BLOCK / WARN / INFO) and fix suggestions.

## CLI Options

```bash
python server.py                  # Default: run checks + start server
python server.py --skip-check     # Skip preflight checks
python server.py --check-only     # Run checks only, don't start server
python server.py --port 9090      # Use a specific port
```

## Customizing Reports

Edit the prompt templates in `prompts/`:
- `company_overview.md` — Company overview prompt
- `industry_report.md` — Industry report prompt

The `{{COMPANY}}` placeholder is replaced with the user's input at runtime.

## FAQ

**Q: How long does it take to generate reports?**
A: Typically 3-8 minutes, depending on the company's information availability and network speed.

**Q: What languages are supported for company names?**
A: Both Chinese and English. Chinese companies tend to yield more detailed results.

**Q: Do I need any additional API keys?**
A: No. The tool only uses Claude Code's built-in capabilities. No external paid APIs.

**Q: What if one report fails?**
A: The tool gracefully degrades — if one report fails, the other is still downloadable. Both Markdown files are always saved even if Word conversion fails.

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python FastAPI + uvicorn |
| AI Engine | Claude Code CLI (`claude -p`) |
| Document Generation | python-docx |
| Frontend | Vanilla HTML/CSS/JS (zero framework) |

## Project Structure

```
company-research/
├── server.py              # FastAPI main entry
├── preflight.py           # Environment checker
├── runner.py              # Claude CLI subprocess wrapper
├── generator.py           # Parallel report scheduler
├── converter.py           # Markdown → Word converter
├── prompts/               # Prompt templates
├── static/                # Web UI
├── output/                # Generated reports
└── tests/                 # Test suite
```

## License

MIT
