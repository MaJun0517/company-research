"""Markdown → Word 文档转换器"""
import re
import os
from datetime import date
from urllib.parse import urlparse
from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def _style_document(doc):
    """默认样式：宋体正文(中文) + Times New Roman(西文)，12pt，1.5 倍行距"""
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Times New Roman'
    font.size = Pt(12)
    style.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    style.paragraph_format.line_spacing = 1.5


def _set_page_setup(doc):
    """A4 纸张，2.5cm 页边距"""
    for section in doc.sections:
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(2.5)
        section.bottom_margin = Cm(2.5)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(2.5)


def _add_run_to_cell(cell, text, bold=False, size=10.5, header=False):
    """向表格单元格添加格式化文本（表头黑体，正文宋体，单倍行距）。

    解析行内 markdown：**粗体** / *斜体* / `代码` / [文字](链接)，
    避免 `**小米**` 等标记原样落进 Word 表格。
    """
    cell.text = ''
    p = cell.paragraphs[0]
    p.paragraph_format.line_spacing = 1.0
    token_re = re.compile(r'(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\))')
    for part in token_re.split(text):
        if not part:
            continue
        run_bold = bold
        run_italic = False
        run_text = part
        if part.startswith('**') and part.endswith('**') and len(part) > 4:
            run_text = part[2:-2]
            run_bold = True
        elif part.startswith('*') and part.endswith('*') and len(part) > 2:
            run_text = part[1:-1]
            run_italic = True
        elif part.startswith('`') and part.endswith('`'):
            run_text = part[1:-1]
        elif part.startswith('[') and '](' in part:
            m = re.match(r'\[([^\]]*)\]\([^)]*\)', part)
            run_text = m.group(1) if m else part
        run = p.add_run(run_text)
        run.bold = run_bold
        run.italic = run_italic
        run.font.size = Pt(size)
        run.font.name = 'Times New Roman'
        run._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体' if header else '宋体')


def _is_table_separator(line: str) -> bool:
    """判断是否是表格分隔行，如 | --- | :--- | ---: | :---: | 等"""
    stripped = line.strip()
    if not stripped.startswith('|') or not stripped.endswith('|'):
        return False
    # 分隔行的每个单元格只包含 - : 和空格
    cells = stripped.split('|')[1:-1]
    if not cells:
        return False
    for cell in cells:
        if not re.match(r'^[\s\-:]+$', cell):
            return False
    # 至少包含一个 -
    return any('-' in cell for cell in cells)


def _parse_table(lines):
    """解析 markdown 表格行，返回 (headers, rows) 或 (None, None)"""
    # 过滤掉分隔行
    clean = [l.strip() for l in lines if l.strip() and not _is_table_separator(l)]
    if len(clean) < 1:
        return None, None
    headers = [c.strip() for c in clean[0].split('|')[1:-1]]
    rows = []
    for line in clean[1:]:
        cells = [c.strip() for c in line.split('|')[1:-1]]
        if len(cells) == len(headers):
            rows.append(cells)
    if not headers:
        return None, None
    return headers, rows


def _set_run_font(run, size=None, east='宋体', west='Times New Roman', bold=None):
    """统一设置 run 的中英文字体（中文 eastAsia / 西文 ascii·hAnsi）"""
    run.font.name = west
    run._element.rPr.rFonts.set(qn('w:eastAsia'), east)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold


def _set_first_line_indent(paragraph):
    """首行缩进 2 字符（firstLineChars=200，随字号自适应）"""
    pPr = paragraph._p.get_or_add_pPr()
    ind = pPr.find(qn('w:ind'))
    if ind is None:
        ind = OxmlElement('w:ind')
        pPr.append(ind)
    ind.set(qn('w:firstLineChars'), '200')
    ind.set(qn('w:firstLine'), '480')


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


def _style_headings(doc):
    """标题专业化：黑体、藏青、加粗、字号分级，无首行缩进"""
    sizes = {1: 18, 2: 16, 3: 14, 4: 13, 5: 12, 6: 12}
    for level, size in sizes.items():
        style = doc.styles[f'Heading {level}']
        font = style.font
        font.name = 'Times New Roman'
        font.size = Pt(size)
        font.bold = True
        font.color.rgb = RGBColor(31, 78, 121)
        style.element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
        style.paragraph_format.first_line_indent = Cm(0)


def _set_update_fields(doc):
    """设置 w:updateFields，让 Word/WPS 打开时自动刷新所有域（目录、页码）"""
    settings = doc.settings.element
    update_fields = settings.find(qn('w:updateFields'))
    if update_fields is None:
        update_fields = OxmlElement('w:updateFields')
        settings.append(update_fields)
    update_fields.set(qn('w:val'), 'true')


def _set_table_widths(table, headers, rows):
    """按列内容长度启发式分配列宽（合计 16cm，每列 ≥2cm）"""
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
        table.columns[ci].width = Cm(w)  # 设网格列宽 gridCol
        for row in table.rows:
            row.cells[ci].width = Cm(w)  # 设单元格宽度 tcW


def _add_formatted_paragraph(doc, text: str, style=None, bold_pattern=True, preserve_urls=True, code_pattern=True):
    """
    添加段落并处理内联格式：**粗体**、[链接](url)、`代码`

    - bold_pattern: 是否解析 **粗体**
    - preserve_urls: 是否保留 URL（[text](url) → text (url)）
    - code_pattern: 是否解析 `代码`
    """
    p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    if style is None:
        _set_first_line_indent(p)

    if not text:
        return p

    # 先处理链接 [text](url) → text (域名)，在解析粗体之前完成
    if preserve_urls:
        text = _link_to_domain(text)

    # 分段解析 **bold** 和 `code`
    # 使用正则找出所有 token 并依次添加 run
    token_pattern = re.compile(
        r'(\*\*(.+?)\*\*)|'   # **bold** (group 1=full, group 2=content)
        r'(`(.+?)`)'           # `code`  (group 3=full, group 4=content)
    )

    last_end = 0
    for match in token_pattern.finditer(text):
        # 添加匹配前的普通文本
        if match.start() > last_end:
            normal_text = text[last_end:match.start()]
            run = p.add_run(normal_text)
            _set_run_font(run)

        if match.group(1) and bold_pattern:  # **bold**
            run = p.add_run(match.group(2))
            run.bold = True
            _set_run_font(run)
        elif match.group(3) and code_pattern:  # `code`
            run = p.add_run(match.group(4))
            run.font.name = 'Consolas'
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(60, 60, 60)
        else:
            # 回退：直接添加原文
            run = p.add_run(match.group(0))
            _set_run_font(run)

        last_end = match.end()

    # 添加剩余的普通文本
    if last_end < len(text):
        run = p.add_run(text[last_end:])
        _set_run_font(run)

    return p


def _extract_title(lines):
    """取首个一级标题作为封面标题，并从正文中移除该行"""
    for i, line in enumerate(lines):
        m = re.match(r'^#\s+(.+)$', line.strip())
        if m:
            return m.group(1).strip(), lines[:i] + lines[i + 1:]
    return None, lines


def _add_cover(doc, title):
    """封面：文档类型标识 + 居中大标题 + 调研日期"""
    today = date.today().strftime('%Y年%m月%d日')
    for _ in range(3):
        doc.add_paragraph()
    # 文档类型标识
    p0 = doc.add_paragraph()
    p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run0 = p0.add_run('企业调研报告')
    _set_run_font(run0, size=14, east='黑体', bold=True)
    run0.font.color.rgb = RGBColor(31, 78, 121)
    doc.add_paragraph()
    # 主标题
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(title)
    _set_run_font(run, size=22, east='黑体', bold=True)
    doc.add_paragraph()
    # 调研日期
    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run2 = p2.add_run(f'调研日期：{today}')
    _set_run_font(run2, size=14)
    doc.add_page_break()


def _collect_headings(lines):
    """扫描正文的 1-3 级标题，返回 [(level, text)]，用于目录缓存"""
    headings = []
    for line in lines:
        m = re.match(r'^(#{1,3})\s+(.+)', line.strip())
        if m:
            headings.append((len(m.group(1)), m.group(2).strip()))
    return headings


def _cn_num(n: int) -> str:
    """阿拉伯数字 1-99 → 中文数字（一、二、…、十、十一…）"""
    digits = '零一二三四五六七八九'
    if n <= 10:
        return '十' if n == 10 else digits[n]
    if n < 20:
        return '十' + digits[n % 10]
    if n < 100:
        tens, ones = n // 10, n % 10
        return digits[tens] + '十' + (digits[ones] if ones else '')
    return str(n)


def _heading_prefix(level: int, counters: list, min_level: int) -> str:
    """按相对层级返回标题序号前缀（一、/（一）/ 1. /（1））"""
    counters[level - 1] += 1
    for l in range(level, len(counters)):
        counters[l] = 0
    n = counters[level - 1]
    rel = level - min_level
    if rel == 0:
        return f'{_cn_num(n)}、'
    if rel == 1:
        return f'（{_cn_num(n)}）'
    if rel == 2:
        return f'{n}. '
    if rel == 3:
        return f'（{n}）'
    return ''


def _add_toc(doc, headings):
    """目录页：标题 + Word TOC 域。域结果缓存章节列表（打开即可见），F9 可刷新页码。"""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run('目录')
    _set_run_font(run, size=16, east='黑体', bold=True)
    run.font.color.rgb = RGBColor(31, 78, 121)
    # TOC 域：begin + instr + separate
    toc_p = doc.add_paragraph()
    r = toc_p.add_run()._r
    fld_begin = OxmlElement('w:fldChar')
    fld_begin.set(qn('w:fldCharType'), 'begin')
    instr = OxmlElement('w:instrText')
    instr.set(qn('xml:space'), 'preserve')
    instr.text = r'TOC \o "1-3" \h \z \u'
    fld_sep = OxmlElement('w:fldChar')
    fld_sep.set(qn('w:fldCharType'), 'separate')
    r.append(fld_begin)
    r.append(instr)
    r.append(fld_sep)
    # 缓存条目：章节列表（打开即可见，无需刷新）
    last_p = toc_p
    for level, text in headings:
        ep = doc.add_paragraph()
        ep.paragraph_format.left_indent = Cm(0.5 * (level - 1))
        run = ep.add_run(text)
        _set_run_font(run, size=10.5)
        run.bold = (level == 1)
        last_p = ep
    # field end（放在最后一个条目段落）
    end_r = last_p.add_run()._r
    fld_end = OxmlElement('w:fldChar')
    fld_end.set(qn('w:fldCharType'), 'end')
    end_r.append(fld_end)


def _add_page_field(paragraph):
    """在段落后插入 PAGE 域（当前页号）"""
    run = paragraph.add_run()
    r = run._r
    fld_begin = OxmlElement('w:fldChar')
    fld_begin.set(qn('w:fldCharType'), 'begin')
    instr = OxmlElement('w:instrText')
    instr.set(qn('xml:space'), 'preserve')
    instr.text = 'PAGE'
    fld_end = OxmlElement('w:fldChar')
    fld_end.set(qn('w:fldCharType'), 'end')
    r.append(fld_begin)
    r.append(instr)
    r.append(fld_end)


def _restart_page_numbering(section):
    """让 section 页码从 1 重新开始"""
    sectPr = section._sectPr
    pg_num_type = sectPr.find(qn('w:pgNumType'))
    if pg_num_type is None:
        pg_num_type = OxmlElement('w:pgNumType')
        sectPr.append(pg_num_type)
    pg_num_type.set(qn('w:start'), '1')


def _setup_body_section(doc, header_text):
    """新建正文 section：页眉（标题）+ 页脚页码 + 页码从 1 重计"""
    section = doc.add_section()
    # 页眉：标题 · 调研日期（9pt 居中）
    header = section.header
    header.is_linked_to_previous = False
    hp = header.paragraphs[0]
    hp.text = ''
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = hp.add_run(header_text)
    _set_run_font(run, size=9)
    # 页眉底部深蓝细分隔线（0.5pt）
    pPr = hp._p.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '4')
    bottom.set(qn('w:space'), '4')
    bottom.set(qn('w:color'), '1F4E79')
    pBdr.append(bottom)
    pPr.append(pBdr)
    # 页脚：第 X 页
    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0]
    p.text = ''
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run('第 ')
    _add_page_field(p)
    p.add_run(' 页')
    _restart_page_numbering(section)
    return section


def _repeat_header_row(row):
    """表头跨页重复：给首行加 w:tblHeader"""
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement('w:tblHeader')
    tbl_header.set(qn('w:val'), 'true')
    tr_pr.append(tbl_header)


def convert(md_path: str, docx_path: str):
    """将 markdown 文件转换为 Word 文档"""
    with open(md_path, 'r', encoding='utf-8') as f:
        content = f.read()

    doc = Document()
    _style_document(doc)
    _style_headings(doc)
    _set_update_fields(doc)
    _set_page_setup(doc)

    lines = content.split('\n')
    title, lines = _extract_title(lines)
    headings = _collect_headings(lines)
    min_level = min((l for l, _ in headings), default=1)
    heading_counters = [0] * 6
    if title:
        _add_cover(doc, title)
        _add_toc(doc, headings)
        today = date.today().strftime('%Y年%m月%d日')
        _setup_body_section(doc, f'{title} · 调研日期：{today}')

    i = 0
    in_code = False
    code_lines = []

    while i < len(lines):
        line = lines[i]

        # 代码块
        if line.startswith('```'):
            if in_code:
                code_text = '\n'.join(code_lines)
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(1.5)
                run = p.add_run(code_text)
                run.font.name = 'Consolas'
                run.font.size = Pt(9)
                run.font.color.rgb = RGBColor(60, 60, 60)
                code_lines = []
                in_code = False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_lines.append(line)
            i += 1
            continue

        # 表格：缓冲连续的表格行
        if line.strip().startswith('|') and line.strip().endswith('|'):
            table_buffer = [line]
            # 向后收集所有连续的表格行
            while i + 1 < len(lines) and lines[i + 1].strip().startswith('|') and lines[i + 1].strip().endswith('|'):
                i += 1
                table_buffer.append(lines[i])
            # 解析并生成表格
            headers, rows = _parse_table(table_buffer)
            if headers and rows:
                table = doc.add_table(rows=1 + len(rows), cols=len(headers),
                                      style='Light Grid Accent 1')
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                _set_table_widths(table, headers, rows)  # 按内容启发式设列宽
                for ci, h in enumerate(headers):
                    _add_run_to_cell(table.rows[0].cells[ci], h, bold=True, header=True)
                _repeat_header_row(table.rows[0])  # 表头跨页重复
                for ri, row in enumerate(rows):
                    for ci, val in enumerate(row):
                        _add_run_to_cell(table.rows[ri + 1].cells[ci], val)
                doc.add_paragraph()  # 表后空行
            i += 1
            continue

        stripped = line.strip()

        # 标题 — 使用通用正则匹配，支持 1-6 级（样式已由 _style_headings 统一）
        heading_match = re.match(r'^(#{1,6})\s+(.+)', stripped)
        if heading_match:
            level = len(heading_match.group(1))
            prefix = _heading_prefix(level, heading_counters, min_level)
            # 去掉标题手写序号（"1. 标题"→"标题"），避免与自动中文序号叠加成"一、1. 标题"
            # 要求标点后必须有空格，避免误伤 "2.1 产业链" 这类小数标题
            heading_text = re.sub(r'^\d+\s*[.、)]\s+', '', heading_match.group(2))
            doc.add_heading(prefix + heading_text, level=level)

        # 引用
        elif stripped.startswith('> '):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(1.5)
            quote_text = re.sub(r'^>\s*', '', stripped)  # 支持嵌套引用 > > text
            run = p.add_run(quote_text)
            _set_run_font(run)
            run.italic = True
            run.font.color.rgb = RGBColor(85, 85, 85)

        # 分割线
        elif re.match(r'^[-*_]{3,}$', stripped):
            doc.add_paragraph('─' * 60)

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

        # 普通段落
        elif stripped:
            _add_formatted_paragraph(doc, stripped)

        i += 1

    os.makedirs(os.path.dirname(os.path.abspath(docx_path)), exist_ok=True)
    doc.save(docx_path)


def _add_formatted_runs_to_paragraph(paragraph, text: str):
    """
    向已有段落添加格式化的 run（粗体保留）。
    用于列表项 —— 列表段落已由 doc.add_paragraph(style='List Bullet') 创建。
    """
    token_pattern = re.compile(
        r'(\*\*(.+?)\*\*)|'   # **bold**
        r'(`(.+?)`)'           # `code`
    )

    last_end = 0
    for match in token_pattern.finditer(text):
        if match.start() > last_end:
            normal_text = text[last_end:match.start()]
            run = paragraph.add_run(normal_text)
            _set_run_font(run)

        if match.group(1):  # **bold**
            run = paragraph.add_run(match.group(2))
            run.bold = True
            _set_run_font(run)
        elif match.group(3):  # `code`
            run = paragraph.add_run(match.group(4))
            run.font.name = 'Consolas'
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(60, 60, 60)

        last_end = match.end()

    if last_end < len(text):
        run = paragraph.add_run(text[last_end:])
        _set_run_font(run)
