---
name: company-research
description: 企业调研报告生成器（公司概况 + 行业分析 Word 文档）。仅通过 /company-research 显式调用，不自动触发。在本会话内完成调研、撰写与 Word 生成。
---

# company-research（企业调研报告生成）

手动触发：`/company-research`。仅当用户显式调用本 skill 时才执行。

## 输入
- 公司名称（必填）。若用户未提供，先询问。

## 流程（全部在本会话内完成，不调用任何 claude 子进程）

### 1. 采集数据
在仓库目录 `C:\Users\Ma191\Desktop\company-research` 执行：

```bash
python collector.py "<公司名>" company_overview
python collector.py "<公司名>" industry_report
```

生成 `output/<公司名>_公司概况_调研数据.md` 和 `output/<公司名>_行业调研_调研数据.md`（anysearch + crawl4ai + markitdown PDF 解析采集的事实与来源）。

若采集失败（无 facts 文件或命令报错），直接跳到第 3 步，用你自己的 WebSearch / WebFetch 调研补充。

### 2. 读取 facts
读取两份 facts 文件，作为撰写的权威数据源。

### 3. 撰写报告 markdown
依据 `prompts/company_overview.md` 和 `prompts/industry_report.md` 的结构要求，撰写两份报告：

- `output/<公司名>_公司概况.md`
- `output/<公司名>_行业调研.md`

要求：
- 开头用 `# <公司名> 公司概况` / `# <公司名> 所属行业调研报告` 作为一级标题
- 优先采用 facts 中的数据与来源；数据不足的章节可自行用 WebSearch / WebFetch 补充
- 按模板结构：报告摘要 → 章节正文 → 综合评估 / 结论
- 关键数据标注报告期，来源保留 URL

### 4. 转换为 Word
```bash
python -c "from converter import convert; convert('output/<公司名>_公司概况.md', 'output/<公司名>_公司概况.docx')"
python -c "from converter import convert; convert('output/<公司名>_行业调研.md', 'output/<公司名>_行业调研.docx')"
```

### 5. 汇报
向用户汇报两份 `.docx` 的完整路径，并询问是否用 `explorer.exe "C:\Users\Ma191\Desktop\company-research\output"` 打开。

## 错误处理
- 采集失败 → 用 WebSearch / WebFetch 自行调研后继续
- 转换失败 → 汇报 stderr 错误
- 公司名含非法字符 → 转达报错信息

## 约束
- 不修改仓库中的 converter.py / collector.py / prompts 模板
- 不自动触发：除非用户显式输入 `/company-research`
- 全部在本会话完成，不调用 `claude -p` 子进程
