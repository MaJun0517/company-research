# Company Research

> 输入公司名称，一键生成企业调研报告（公司概况 + 行业分析），Word 文档直接可用。

## 使用方式（推荐：skill）

在 Claude Code 会话中输入 `/company-research`，提供公司名。skill 会在**会话内**完成：

1. **采集**：调用本仓库 `collector.py`（anysearch 搜索 + crawl4ai 深抓）→ facts.md
2. **撰写**：按 `prompts/` 模板写报告（摘要 → 正文 → 综合评估/结论）
3. **制作**：`converter.py` 转 Word（封面 / 目录 / 页码 / 页眉 / 表格 / 链接域名化）

产出两份 `.docx` 到 `output/`：`<公司名>_公司概况.docx`、`<公司名>_行业调研.docx`。

## 手动使用

```bash
# 1. 采集事实
python collector.py "小米" company_overview
python collector.py "小米" industry_report

# 2. 按 prompts/ 模板撰写 markdown 到 output/（一级标题 # 小米 公司概况 等）

# 3. 转 Word
python -c "from converter import convert; convert('output/小米_公司概况.md', 'output/小米_公司概况.docx')"
python -c "from converter import convert; convert('output/小米_行业调研.md', 'output/小米_行业调研.docx')"
```

## 依赖

- **Python 3.10+**、`python-docx`（`pip install -r requirements.txt`）
- **anysearch**：`~/.claude/skills/anysearch/`（含 API key，自动复用）
- **crawl4ai**：Docker 容器 `tender-crawl4ai`（`localhost:11237`），token 写入 `.env`（见 `.env.example`）

## 结构

```
company-research/
├── collector.py      # 数据采集（anysearch + crawl4ai → facts.md）
├── converter.py      # Markdown → Word
├── prompts/          # 报告模板（company_overview.md / industry_report.md）
├── output/           # 生成的报告与调研数据
└── .env.example      # 采集配置模板（复制为 .env）
```

## 说明

- 报告生成**不走 `claude -p` 子进程**——由 company-research skill 在会话内完成
- 报告结构：封面 → 目录（打开即可见章节列表，F9 可刷新出页码）→ 摘要 → 正文 → 综合评估/结论

## License

MIT
