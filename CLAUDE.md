# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目定位

本仓库是"企业调研报告"工具的数据采集与文档制作底座。报告生成由 **company-research skill** 在 Claude Code 会话内完成：skill 调用本仓库的 `collector.py` 采集数据 → 按 `prompts/` 模板撰写 markdown → 调用 `converter.py` 生成 Word。**不涉及任何 `claude -p` 子进程**（`runner.py` / `generator.py` 已移除）。

skill 有两处（内容一致）：
- 项目级：`.claude/skills/company-research/`（随仓库版本管理，本项目会话可用）
- 个人级：`~/.claude/skills/company-research/`（其它项目可用）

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
| `collector.py` + `collect/` | 数据采集。`collect/` 包三层编排：anysearch **batch_search** 并行搜索（firecrawl /v2/search 可选兜底）→ crawl4ai **/crawl 批量**深抓（firecrawl scrape / anysearch extract 兜底）+ markitdown PDF 解析 → **crawl4ai /llm 本地结构化抽取**（可切回 firecrawl /v2/scrape json）。产物 **facts.md + facts.json** 双输出，含重试/退避、来源统计、磁盘缓存（`.cache/` 24h）。`python collector.py "公司" <report_type>` 落盘到 `.work/`（中间产物），配置经 `.env`。 |
| `converter.py` | Markdown → Word。封面（文档类型标识+标题+日期）、Word 目录域（**缓存章节列表，打开即可见**，F9 刷新页码）、正文页码 + 页眉、差异化表格列宽、嵌套列表、标题专业化（自动中文序号）、链接渲染为"文字 (域名)"。A4 + 宋体正文/黑体标题，12pt 1.5 倍行距、首行缩进 2 字符。 |

## Prompts

报告产物为**单份行业调研报告**（公司概况内容融入行业章节，不单独成章），模板为 `prompts/industry_report.md`（`{{COMPANY}}` 占位，`{{COMPANY}}` 外无手写序号），结构：**摘要 → 行业定义/规模/政策/竞争/技术/商业模式 → 对标分析（公司概况核心落点）→ 风险与趋势**。标题序号由 converter 自动添加（一、/（一））。要求关键数据标注报告期（2024 年报 / 2025H1 / 2026E）、区分实际与预计。`collect/spec.py` 仍保留 `company_overview` 采集类型可作数据补充，但不生成独立报告。

## 数据采集（collector.py + collect/ 包）

- **搜索**：anysearch JSON-RPC `batch_search`（一次并行 2-5 条，章节级再并发），查询模板在 `collect/spec.py` 的 `COLLECTION_SPEC`（年份用 `{year}`/`{prev_year}` 运行时替换，不硬编码）。章节无结果时用 firecrawl `/v2/search` 兜底。key 用项目 `.env` 的 `ANYSEARCH_API_KEY`，无则复用 skill 的。
- **深抓**：crawl4ai Docker（`localhost:11237`）**`/crawl` 批量**（`crawler_config: {wait_until:"domcontentloaded", page_timeout:20000}`，避免默认 network idle 每页约 90s）抓 top URL 全文，取 `markdown.raw_markdown`；失败回退 firecrawl scrape（受 `MAX_FIRECRAWL_CALLS` 预算约束）→ anysearch extract。**选页按 质量×相关性**：`_pick_targets` 每章节配额封顶 + `score_source` 打分（`score_url` 质量 + 品牌词命中 +3，无品牌信号的别家年报 −6），取 `MAX_CRAWL_URLS` 个。单页上限 8000 字符，**导航清洗 + 智能截断**（`text.strip_nav_links` 去菜单行，`smart_truncate` 优先财务段）不再一刀切前 N 字。
- **PDF 解析**：`collect/pdf.py` 用 **markitdown** 本地解析（下载容忍 SSL 证书错误 + 2^n 重试，如 csrc.gov.cn 自签证书）；失败/扫描版回退 firecrawl scrape。**碎片清洗 + 智能截断**：`text.clean_pdf_fragments` 去掉 PPT 转 PDF 的乱序单字行，`smart_truncate` 优先保留含会计数据/财务指标段落，不再一刀切前 2 万字符。
- **结构化抽取**：`collect/extract.py` 对 经营表现/股权结构/竞争格局/融资历史/对标分析 抽结构化事实，**默认 crawl4ai `/llm` 本地抽取**（容器配 DeepSeek，`EXTRACTION_PROVIDER=crawl4ai`），可切回 firecrawl **`/v2/scrape` 的 `formats:[{type:"json", schema, prompt}]`**（`/v2/extract` 已废弃）。**选源走 `relevant_sources`**（质量×品牌相关性；**抽取优先 HTML**——PDF 年报对 /llm 与 firecrawl 抽取均不可靠，已降权；无品牌信号的别家年报最多保留 1 个）。firecrawl 路径走预留配额（`FIRE_CRAWL_EXTRACT_RESERVE`，默认预算一半），写入 facts.json 与 facts.md 的「结构化数据」块。
- **降级**：采集失败返回 `None`，skill 改用会话内 WebSearch / WebFetch。

## Gotchas

- **crawl4ai 批量用 `/crawl` 且必须带 `crawler_config`**：0.9.2 的 `/crawl` 返回 `markdown.raw_markdown`（嵌套 dict，不是字符串）；**必须传 `crawler_config: {wait_until:"domcontentloaded", page_timeout:20000}`**，否则默认等 network idle 每页约 90s，8 页深抓能到十几分钟。`/md` 仍可用于单页 bm25 定向抽取。
- **markitdown 是 PDF 数据的关键依赖**：`requirements.txt` 含 `markitdown[pdf]`，需装在 venv 和系统 python；缺失时 PDF 解析会静默降级为纯搜索，导致年报数据丢失。
- **`.env` 被 gitignore**：`CRAWL4AI_API_TOKEN` 从 `docker inspect tender-crawl4ai` 读出一次写入；`ANYSEARCH_API_KEY`（`as_sk_` 前缀）与 `FIRECRAWL_API_KEY`（`fc-` 前缀）由用户提供，**只写入 `.env`，不硬编码进代码**。
- **`.cache/` 被 gitignore**：搜索/抓取/抽取按 `查询+日期` 缓存 24h，二次运行秒级；`--no-cache` 强制重抓。
- **firecrawl 是云额度计费**：`/v2/scrape`、`/v2/search` 都按次计费，用 `MAX_FIRECRAWL_CALLS`（默认 12）护栏；`/v2/extract` 已废弃，结构化抽取用 `/v2/scrape` 的 json format。**Budget 预留配额**：普通兜底调用最多用到 `limit - reserve`，结构化抽取（reserved）可一直用到 limit，保证高价值阶段不被前面的兜底耗光。**HTTP 402（欠费/额度不足）会毒化本次运行**：`http.py` 检测到 402 后剩余 firecrawl 调用全部短路并告警，避免空烧配额。
- **crawl4ai `/llm` 本地抽取可替代 firecrawl**：容器配 LLM provider key（当前为 DeepSeek，`LLM_PROVIDER=deepseek/deepseek-chat`）后，`.env` 设 `EXTRACTION_PROVIDER=crawl4ai` + `CRAWL4AI_LLM=true`，结构化抽取走本地 Docker、免费不限量；firecrawl 欠费/停用时可无缝切换（`ENABLE_FIRECRAWL=false`）。注意：/llm 对 **PDF 年报抽取不可靠**（实测失败），抽取选源 `relevant_sources` 已降权 PDF 优先 HTML。
- **HTML 清洗走 `collect/text.py:strip_nav_links` + `smart_truncate`，PDF 另走 `clean_pdf_fragments`**：HTML 去导航菜单行、优先保留含财务关键词段落；PDF 去版式碎片行。改截断/清洗策略时把 `collect/cache.py` 的 `CACHE_VERSION` 递增，让旧缓存自动失效（当前 v4）。
- **报告生成不走 `claude -p` 子进程**：全部在会话内完成（skill 流程）；子进程的 WebSearch/WebFetch 在 DeepSeek 代理下不可用。
