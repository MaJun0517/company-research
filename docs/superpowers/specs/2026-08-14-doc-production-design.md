# 文档制作优化设计文档

- 日期：2026-08-14
- 状态：设计已获用户批准，待实现

## 背景

`converter.py`（P2 后）已具备封面、目录、页码、表头跨页、h1-h6 映射。本轮提升成品 Word 文档质量，共 5 项 converter 优化 + 1 项 prompt 模板措辞更新。

## 决策记录

1. **链接呈现**：不做可点击超链接。`[标题](url)` → `标题 (域名)`（`urlparse` 取 netloc，去 `www.`）。
2. **标题专业化**：Heading 1-6 统一微软雅黑、黑色、加粗、字号分级（18/16/14/13/12/11pt），去默认蓝色。
3. **表格列宽**：按每列最大内容长度启发式分配 16cm（A4 内容宽），每列 ≥2cm 后归一化；`autofit=False` + 逐单元格设宽。
4. **页眉**：正文 section 页眉显示 `标题 · 调研日期`（9pt 居中）；封面+目录区无页眉。
5. **嵌套列表**：按前导空格（2 空格/级）识别层级，映射 `List Bullet/Number {2,3}` 嵌套样式。
6. **模板措辞更新**：两个 prompt 模板开头从"请**搜索并撰写**"改为与采集流程对齐的措辞（兼容有无 facts 两种模式）。

## 改动明细

### converter.py

**1. 链接文字+域名**

新增：
```python
from urllib.parse import urlparse

def _link_to_domain(text: str) -> str:
    """把 markdown 链接 [text](url) 替换为 text (域名)，去噪"""
    def repl(m):
        label = m.group(1).strip()
        url = m.group(2).strip()
        try:
            netloc = urlparse(url).netloc
            domain = netloc[4:] if netloc.startswith('www.') else netloc
            return f'{label} ({domain})' if domain else f'{label} ({url})'
        except Exception:
            return f'{label} ({url})'
    return re.sub(r'\[([^\]]*?)\]\(([^)]*?)\)', repl, text)
```

替换 `_add_formatted_paragraph` 中 `re.sub(r'\[([^\]]*?)\]\(([^)]*?)\)', r'\1 (\2)', text)` 为 `text = _link_to_domain(text)`；列表分支同样调用。

**2. 标题专业化**

新增 `_style_headings(doc)`，在 `convert()` 里 `_style_document(doc)` 后调用：
```python
def _style_headings(doc):
    sizes = {1: 18, 2: 16, 3: 14, 4: 13, 5: 12, 6: 11}
    for level, size in sizes.items():
        style = doc.styles[f'Heading {level}']
        font = style.font
        font.name = '微软雅黑'
        font.size = Pt(size)
        font.bold = True
        font.color.rgb = RGBColor(0, 0, 0)
        style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
```

标题分支简化为 `h = doc.add_heading(heading_match.group(2), level=level)`（样式已统一，去掉逐 run `_set_run_font` 循环）。

**3. 表格列宽**

表格创建后按内容启发式分配：
```python
from docx.shared import Cm

def _set_table_widths(table, headers, rows):
    col_lens = [len(h) for h in headers]
    for row in rows:
        for ci, cell in enumerate(row):
            if ci < len(col_lens):
                col_lens[ci] = max(col_lens[ci], len(cell))
    total = sum(max(l, 1) for l in col_lens)
    widths = [max(2.0, 16.0 * max(l, 1) / total) for l in col_lens]
    scale = 16.0 / sum(widths)
    widths = [w * scale for w in widths]
    table.autofit = False
    for ci, w in enumerate(widths):
        for row in table.rows:
            row.cells[ci].width = Cm(w)
```

`convert()` 表格分支：创建表格后调用 `_set_table_widths(table, headers, rows)`。

**4. 页眉**

`_setup_body_section(doc, header_text)` 增加页眉（9pt 居中）：
```python
header = section.header
header.is_linked_to_previous = False
hp = header.paragraphs[0]
hp.text = ''
hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = hp.add_run(header_text)
_set_run_font(run, size=9)
```

`convert()` 调用改为 `_setup_body_section(doc, f'{title} · 调研日期：{date.today().strftime("%Y年%m月%d日")}')`。

**5. 嵌套列表**

替换现有的无序/数字列表两个分支，统一为一个分支（按 `line` 前导空格判断层级）：
```python
# 列表（含嵌套：2 空格/级，最高 3 级）
elif re.match(r'^(\s*)([-*]|\d+\.)\s', line):
    indent = len(line) - len(line.lstrip())
    level = min(indent // 2, 3)
    marker = line.lstrip()
    if re.match(r'^[-*]\s', marker):
        style = 'List Bullet' if level == 0 else f'List Bullet {level + 1}'
    else:
        style = 'List Number' if level == 0 else f'List Number {level + 1}'
    text = re.sub(r'^([-*]|\d+\.)\s+', '', marker)
    text = _link_to_domain(text)
    text = re.sub(r'`(.+?)`', r'\1', text)
    p = doc.add_paragraph(style=style)
    p.clear()
    _add_formatted_runs_to_paragraph(p, text)
```

### prompts/

**6. 模板措辞更新**

- `company_overview.md` 首行改为：
  > 你是企业调研分析师。请撰写"{{COMPANY}}"的公司概况报告。若已提供调研数据，请优先采用其中的事实与来源；数据不足的章节可自行联网搜索补充。报告中尽量保留原始链接来源。
- `industry_report.md` 首行改为：
  > 你是行业研究分析师。请撰写"{{COMPANY}}"所属行业的行业调研报告。若已提供调研数据，请优先采用其中的事实与来源；数据不足的章节可自行联网搜索补充。报告中尽量保留原始链接来源。

措辞兼容两种模式：有 facts（采集注入）时优先用采集数据；无 facts（`--no-collect`）时 claude 自行搜索。

## 验证

样例 markdown 转换后逐项断言：
1. 链接输出 `标题 (域名)`（无完整 URL）
2. 标题 run 颜色为黑色、加粗
3. 表格列宽有差异（`column.width` 不同）
4. 页眉段落含标题与日期
5. 嵌套 `  - 子项` 使用 `List Bullet 2` 样式
6. 模板首行含"若已提供调研数据"、不含"请搜索并撰写"

## 不在范围

- 可点击 Word 超链接（用户明确不要）
- 图表支持（E，缓）
- generator.py / collector.py 改动
