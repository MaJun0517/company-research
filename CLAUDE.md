# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目定位

本仓库是"企业调研报告"工具的数据采集与文档制作底座。报告生成由 **company-research skill** 在 Claude Code 会话内完成：skill 调用本仓库的 `collector.py` 采集数据 → 按 `prompts/` 模板撰写 markdown → 调用 `converter.py` 生成 Word。**不涉及任何 `claude -p` 子进程**（`runner.py` / `generator.py` 已移除）。

skill 只有一处：项目级 `.claude/skills/company-research/`（随仓库版本管理，本项目会话可用）。不再维护个人级 `~/.claude/skills/` 副本。

## Commands

```bash
# 激活虚拟环境 + 安装依赖（python-docx + markitdown[pdf]）
.venv\Scripts\activate
pip install -r requirements.txt

# 采集行业调研事实（唯一报告数据源，已含公司特定查询）→ .work/<公司>_行业调研_调研数据.{md,json}（中间产物）
# 可加 --no-cache / --no-extract / --max-urls N / --industry 行业词（补齐市场规模/政策等"行业面"查询）
python collector.py "小米" industry_report

# 可选：仅采集公司概况事实（供行业报告补充公司数据）
python collector.py "小米" company_overview

# 交付：output/ 只放最终 Word；转完 docx 后清理中间产物（.work/ 清空）
python -c "from converter import convert; convert('.work/<公司>_行业调研.md', 'output/<公司>_行业调研.docx')"
python -c "from collector import clean_work; clean_work('<公司>', 'industry_report')"

# 配置：复制 .env.example 为 .env，填 CRAWL4AI_API_TOKEN / FIRECRAWL_API_KEY（anysearch key 可复用 skill 的）
# 停用 firecrawl：设 ENABLE_FIRECRAWL=false（全链路降级为本地+anysearch）+ EXTRACTION_PROVIDER=off（抽取关闭）
```

## 核心模块

| 模块 | 角色 |
|---|---|
| `collector.py` + `collect/` | 数据采集。anysearch `batch_search` 并行搜索（firecrawl /v2/search 可选兜底）→ crawl4ai `/crawl` 批量深抓（firecrawl scrape / anysearch extract 兜底）+ markitdown PDF 解析 → **crawl4ai /llm 本地结构化抽取**（可切回 firecrawl /v2/scrape json）。产物 **facts.md + facts.json** 双输出，含重试/退避、来源统计、磁盘缓存（`.cache/` 24h）。落盘到 `.work/`（中间产物），配置经 `.env`。 |
| `converter.py` | Markdown → Word。封面、Word 目录域（缓存章节列表，打开即可见，F9 刷新页码）、正文页码 + 页眉、差异化表格列宽、嵌套列表、标题专业化（自动中文序号）、链接渲染为"文字 (域名)"。A4 + 宋体正文/黑体标题，12pt 1.5 倍行距、首行缩进 2 字符。 |

## Prompts

报告产物为**单份行业调研报告**（公司概况内容融入行业章节，不单独成章），模板为 `prompts/industry_report.md`（`{{COMPANY}}` 占位，`{{COMPANY}}` 外无手写序号），结构：**摘要 → 行业定义/规模/政策/竞争/技术/商业模式 → 对标分析（公司概况核心落点）→ 风险与趋势**。标题序号由 converter 自动添加（一、/（一））。要求关键数据标注报告期（2024 年报 / 2025H1 / 2026E）、区分实际与预计。`collect/spec.py` 仍保留 `company_overview` 采集类型可作数据补充，但不生成独立报告。

## 数据采集与注意事项

- **搜索**：anysearch `batch_search` 并行为主，firecrawl `/v2/search` 兜底；查询模板在 `collect/spec.py`（年份用 `{year}`/`{prev_year}` 运行时替换）。
- **深抓**：crawl4ai Docker `/crawl` 批量（**必须带 `crawler_config`**，见 Gotchas），失败回退 firecrawl scrape → anysearch extract。选页按 质量×相关性（`_pick_targets` 配额 + `score_source` 打分），上限 `MAX_CRAWL_URLS`。
- **PDF**：markitdown 本地解析（SSL 容忍 + 2^n 重试），失败/扫描版回退 firecrawl scrape。
- **结构化抽取**：`collect/extract.py`，默认 crawl4ai `/llm` 本地（容器配 DeepSeek），可切 firecrawl `/v2/scrape` json；选源 `relevant_sources` **优先 HTML**（PDF 年报对 /llm 与 firecrawl 抽取均不可靠，已降权）。
- **清洗/截断**：HTML 走 `text.strip_nav_links` + `smart_truncate`，PDF 走 `text.clean_pdf_fragments` + `smart_truncate`，均优先保留财务段落。
- **降级**：采集失败返回 `None`，skill 改用会话内 WebSearch / WebFetch。

## Gotchas（关键坑）

- **crawl4ai `/crawl` 必须带 `crawler_config: {wait_until:"domcontentloaded", page_timeout:20000}`**：否则默认等 network idle 每页约 90s，8 页深抓能到十几分钟；0.9.2 返回 `markdown.raw_markdown`（嵌套 dict，不是字符串）。
- **markitdown 是 PDF 关键依赖**（`markitdown[pdf]`，需装在 venv 与系统 python 两边）：缺失时 PDF 解析静默降级为纯搜索，年报数据丢失。
- **`.env` / `.cache/` 均 gitignore**：key 只写 `.env`（`CRAWL4AI_API_TOKEN` 从 `docker inspect tender-crawl4ai` 读一次；`ANYSEARCH_API_KEY`、`FIRECRAWL_API_KEY` 由用户提供）；缓存按 `查询+日期` 24h，`--no-cache` 强制重抓。
- **firecrawl 云额度计费**：`MAX_FIRECRAWL_CALLS`（默认 12）护栏 + 抽取预留配额（`FIRE_CRAWL_EXTRACT_RESERVE`，默认预算一半）；**HTTP 402 会毒化本次运行**（剩余调用短路告警）；`/v2/extract` 已废弃，用 `/v2/scrape` 的 json format。
- **crawl4ai `/llm` 本地抽取可替代 firecrawl**（免费不限量）：`.env` 设 `EXTRACTION_PROVIDER=crawl4ai`；firecrawl 欠费时 `ENABLE_FIRECRAWL=false` 全链路降级为本地+anysearch。注意 /llm 对 **PDF 年报抽取不可靠**（已降权 PDF）。
- **改清洗/截断策略时递增 `collect/cache.py` 的 `CACHE_VERSION`**（当前 v4），让旧缓存自动失效。
- **报告生成不走 `claude -p` 子进程**：全部在会话内完成（skill 流程）；子进程的 WebSearch/WebFetch 在 DeepSeek 代理下不可用。
