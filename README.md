# Company Research

> 输入公司名称，一键生成行业调研报告（公司概况内容融入行业章节），Word 文档直接可用。

## 使用方式（推荐：skill）

在 Claude Code 会话中输入 `/company-research`，提供公司名。skill 会在**会话内**完成：

1. **采集**：`python collector.py "<公司>" industry_report` → 中间产物 `.work/`（anysearch 并行搜索 + crawl4ai 批量深抓 + **crawl4ai /llm 本地结构化抽取** + markitdown PDF 解析；firecrawl 可选兜底，默认停用）
2. **撰写**：按 `prompts/industry_report.md` 模板写行业调研报告（公司概况融入对标分析/风险/趋势等章节）
3. **制作**：`converter.py` 转 Word（封面 / 目录 / 页码 / 页眉 / 表格 / 标题自动中文序号）
4. **清理**：转换成功后删除 `.work/` 中间产物

产出**单份** `.docx` 到 `output/`：`<公司名>_行业调研.docx`。

## 手动使用

```bash
# 1. 采集事实（行业调研为唯一报告数据源，已含公司特定查询）→ .work/<公司>_行业调研_调研数据.{md,json}
python collector.py "小米" industry_report
#   可选 --no-cache / --no-extract / --max-urls N / --industry "行业词"（补齐市场规模/政策等行业面查询）

# 2. 按 prompts/industry_report.md 模板撰写 markdown 到 .work/（一级标题 # 小米 所属行业调研报告）

# 3. 转 Word（交付物进 output/）
python -c "from converter import convert; convert('.work/小米_行业调研.md', 'output/小米_行业调研.docx')"

# 4. 清理中间产物
python -c "from collector import clean_work; clean_work('小米', 'industry_report')"
```

## 依赖

- **Python 3.10+**、`python-docx`、`markitdown[pdf]`（`pip install -r requirements.txt`，markitdown 需装在 venv 和系统 python 两边）
- **anysearch**：`~/.claude/skills/anysearch/`（API key 自动复用）；`ANYSEARCH_API_KEY` 可显式填 `.env`
- **crawl4ai**：Docker 容器 `tender-crawl4ai`（`localhost:11237`），token 写入 `.env`；容器已配 DeepSeek LLM（`/llm` 本地结构化抽取）
- **firecrawl**（可选，兜底抓取 + 结构化抽取）：`FIRECRAWL_API_KEY` 写入 `.env`，云额度计费；**默认停用**（`ENABLE_FIRECRAWL=false`），需要时改回 true

配置模板见 `.env.example`（复制为 `.env`）。

## 结构

```
company-research/
├── collector.py      # 入口 + clean_work()；CLI 采集
├── collect/          # 采集包：spec 查询规范 / search 搜索 / fetch 抓取 / pdf 解析 / extract 结构化抽取 / text 文本清洗 / log 日志 / pipeline 编排 / cache 缓存 / assemble 组装
├── converter.py      # Markdown → Word
├── prompts/          # 报告模板（industry_report.md）
├── output/           # 交付目录，只放最终 .docx
├── .work/            # 中间产物（facts、报告 md），用后清理（gitignored）
└── .cache/           # 采集缓存（搜索/抓取/抽取，24h，gitignored）
```

## 说明

- 报告生成**不走 `claude -p` 子进程**——由 company-research skill 在会话内完成
- 报告结构：封面 → 目录（打开即可见章节列表，F9 可刷新出页码）→ 摘要 → 章节正文 → 发展趋势与展望
- 标题序号由 converter 自动添加（一、/（一）），报告 md 不手写序号

## License

MIT
