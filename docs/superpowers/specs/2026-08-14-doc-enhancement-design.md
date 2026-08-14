# Word 文档增强（封面 / 目录 / 页码 / 表格 / 标题）设计文档

- 日期：2026-08-14
- 状态：设计已获用户批准，待实现

## 背景

`converter.py` 生成的 `.docx` 是"裸"文档：无封面、目录、页码；表格表头跨页不重复；h5/h6 标题层级被压缩丢失。P2 为文档制作链路补齐正式报告骨架。

## 决策记录

1. **目录**：Word TOC 字段（`TOC \o "1-3"`），收录正文 1-3 级标题。首次打开需按 F9 刷新。
2. **标题来源**：取 md 首行 `# `（h1）作为封面标题；若无 h1 则退回当前行为（无封面/目录）。
3. **页码**：封面 + 目录区无页码；正文区页脚"第 X 页"并从 1 重新编号（两个 section）。
4. **修改范围**：仅 `converter.py`，签名 `convert(md_path, docx_path)` 不变。
5. **h5/h6**：python-docx 默认模板含 Heading 1-9（已验证），h5 → Heading 5、h6 → Heading 6，不再压缩。

## 改动明细

1. **封面页**：首行 h1 居中作大标题（微软雅黑 22pt 粗体），下方"调研日期：YYYY年MM月DD日"（14pt）。后分页。
2. **目录页**："目录"标题 + TOC 字段（`TOC \o "1-3" \h \z \u`）。后分页。
3. **页码**：
   - 前段 section（封面 + 目录）：页脚为空。
   - 后段 section（正文）：页脚"第 X 页"（PAGE 字段），`w:pgNumType start=1` 重新编号。
4. **表格表头跨页重复**：每张表首行加 `w:tblHeader`，跨页自动重复。
5. **标题映射**：`#{1,6}` → Heading 1-6 一一对应（不再压到 4）。

## 验证

- `python -m py_compile converter.py`
- 桩冒烟测试：生成 docx 后用 python-docx 打开，断言封面标题、日期、TOC 字段、页脚 PAGE 字段、表头 tblHeader、Heading 5/6 均真实存在。

## 文档更新

- `CLAUDE.md` gotchas 增加一条："打开 docx 后按 F9 刷新目录（TOC 字段首次不显示）。"

## 不在范围

- 图表 / 图片支持
- 封面样式 / 字体个性化
- 列表嵌套修复（另行评估）
- `generator.py` / `runner.py` 改动
