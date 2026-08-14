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
