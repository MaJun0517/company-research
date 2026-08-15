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

# 采集公司概况事实（anysearch + crawl4ai + markitdown PDF）→ output/<公司>_公司概况_调研数据.md
python collector.py "小米" company_overview

# 采集行业调研事实
python collector.py "小米" industry_report

# markdown → Word（封面/目录/页码/表格/页眉）
python -c "from converter import convert; convert('output/小米_公司概况.md', 'output/小米_公司概况.docx')"

# 配置：复制 .env.example 为 .env，填 CRAWL4AI_API_TOKEN（anysearch key 自动复用 skill 的）
```

## 核心模块

| 模块 | 角色 |
|---|---|
| `collector.py` | 数据采集。anysearch JSON-RPC 搜索 + crawl4ai `/md` 深抓 + **markitdown PDF 解析**（年报/审计报告），组装 facts.md。`python collector.py "公司" <report_type>` 落盘到 `output/`。配置经 `.env`。 |
| `converter.py` | Markdown → Word。封面（文档类型标识+标题+日期）、Word 目录域（**缓存章节列表，打开即可见**，F9 刷新页码）、正文页码 + 页眉、差异化表格列宽、嵌套列表、标题专业化（自动中文序号）、链接渲染为"文字 (域名)"。A4 + 宋体正文/黑体标题，12pt 1.5 倍行距、首行缩进 2 字符。 |

## Prompts

`prompts/` 两个模板（`{{COMPANY}}` 占位）：`company_overview.md`（公司概况）、`industry_report.md`（行业调研）。结构均为 **摘要 → 章节正文 → 综合评估/结论**，要求关键数据标注报告期（2024 年报 / 2025H1 / 2026E）、区分实际与预计。

## 数据采集（collector.py）

- **搜索**：anysearch JSON-RPC（`tools/call`，工具 `search`），按 `COLLECTION_SPEC` 章节查询模板逐条搜索；API key 复用 `~/.claude/skills/anysearch/.env`（匿名限流过低）。
- **深抓**：crawl4ai Docker（`localhost:11237`）`/md` 端点抓 top URL 全文；失败回退 anysearch `extract`。
- **PDF 解析**：URL 为 PDF（年报/半年报/审计报告）时用 **markitdown** 解析为 markdown（上限 2 万字符，覆盖主要会计数据表）。
- **降级**：采集失败返回 `None`，skill 改用会话内 WebSearch / WebFetch。

## Gotchas

- **crawl4ai 必须用 `/md` 端点，不是 `/crawl`**：0.9.2 的 `/crawl` 不生成 markdown（返回 ~5 字符空壳），`POST /md {"url": ...}` 才返回真实 markdown。
- **markitdown 是 PDF 数据的关键依赖**：`requirements.txt` 含 `markitdown[pdf]`，需装在 venv 和系统 python；缺失时 PDF 解析会静默降级为纯搜索，导致年报数据丢失。
- **`.env` 被 gitignore**：`CRAWL4AI_API_TOKEN` 从 `docker inspect tender-crawl4ai` 读出一次写入；`ANYSEARCH_API_KEY` 留空（自动复用 anysearch skill 的）。
- **报告生成不走 `claude -p` 子进程**：全部在会话内完成（skill 流程）；子进程的 WebSearch/WebFetch 在 DeepSeek 代理下不可用。
