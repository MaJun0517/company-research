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
