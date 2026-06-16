"""Markdown → Word 文档转换器"""
import re
import os
from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn


def _style_document(doc):
    """设置默认样式：微软雅黑 10.5pt"""
    style = doc.styles['Normal']
    font = style.font
    font.name = '微软雅黑'
    font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')


def _set_page_margins(doc):
    """A4 纸张，2.5cm 页边距"""
    for section in doc.sections:
        section.top_margin = Cm(2.5)
        section.bottom_margin = Cm(2.5)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(2.5)


def _add_run_to_cell(cell, text, bold=False, size=9):
    """向表格单元格添加格式化文本"""
    cell.text = ''
    run = cell.paragraphs[0].add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = '微软雅黑'
    run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')


def _parse_table(lines):
    """解析 markdown 表格行，返回 (headers, rows) 或 (None, None)"""
    clean = [l.strip() for l in lines if l.strip() and not l.strip().startswith('|--')]
    if len(clean) < 2:
        return None, None
    headers = [c.strip() for c in clean[0].split('|')[1:-1]]
    rows = []
    for line in clean[1:]:
        cells = [c.strip() for c in line.split('|')[1:-1]]
        if len(cells) == len(headers):
            rows.append(cells)
    return headers, rows


def _set_run_font(run, font_name='微软雅黑', size=None):
    """统一设置 run 的中英文字体"""
    run.font.name = font_name
    run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    if size:
        run.font.size = Pt(size)


def convert(md_path: str, docx_path: str):
    """将 markdown 文件转换为 Word 文档"""
    with open(md_path, 'r', encoding='utf-8') as f:
        content = f.read()

    doc = Document()
    _style_document(doc)
    _set_page_margins(doc)

    lines = content.split('\n')
    i = 0
    in_code = False
    code_lines = []
    table_buffer = []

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
            table_buffer.append(line)
            if i + 1 < len(lines) and lines[i + 1].strip().startswith('|'):
                i += 1
                continue
            else:
                headers, rows = _parse_table(table_buffer)
                if headers and rows:
                    table = doc.add_table(rows=1 + len(rows), cols=len(headers),
                                          style='Light Grid Accent 1')
                    table.alignment = WD_TABLE_ALIGNMENT.CENTER
                    for ci, h in enumerate(headers):
                        _add_run_to_cell(table.rows[0].cells[ci], h, bold=True)
                    for ri, row in enumerate(rows):
                        for ci, val in enumerate(row):
                            _add_run_to_cell(table.rows[ri + 1].cells[ci], val)
                    doc.add_paragraph()  # 表后空行
                table_buffer = []
                i += 1
                continue

        stripped = line.strip()

        # 标题
        if stripped.startswith('# ') and not stripped.startswith('## '):
            h = doc.add_heading(stripped[2:], level=1)
            for run in h.runs:
                _set_run_font(run)
        elif stripped.startswith('## ') and not stripped.startswith('### '):
            h = doc.add_heading(stripped[3:], level=2)
            for run in h.runs:
                _set_run_font(run)
        elif stripped.startswith('### ') and not stripped.startswith('#### '):
            h = doc.add_heading(stripped[4:], level=3)
            for run in h.runs:
                _set_run_font(run)

        # 引用
        elif stripped.startswith('> '):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(1.5)
            run = p.add_run(stripped[2:])
            _set_run_font(run)
            run.italic = True
            run.font.color.rgb = RGBColor(85, 85, 85)

        # 分割线
        elif stripped == '---':
            doc.add_paragraph('─' * 60)

        # 无序列表
        elif stripped.startswith('- ') or stripped.startswith('* '):
            text = re.sub(r'\*\*(.*?)\*\*', r'\1', stripped[2:])
            text = re.sub(r'`(.*?)`', r'\1', text)
            text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
            p = doc.add_paragraph(text, style='List Bullet')
            for run in p.runs:
                _set_run_font(run)

        # 数字列表
        elif re.match(r'^\d+\.\s', stripped):
            text = re.sub(r'\*\*(.*?)\*\*', r'\1', stripped)
            text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
            p = doc.add_paragraph(text, style='List Number')
            for run in p.runs:
                _set_run_font(run)

        # 普通段落
        elif stripped:
            text = re.sub(r'\*\*(.*?)\*\*', r'\1', stripped)
            text = re.sub(r'`(.*?)`', r'\1', text)
            text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
            p = doc.add_paragraph()
            run = p.add_run(text)
            _set_run_font(run)

        i += 1

    os.makedirs(os.path.dirname(os.path.abspath(docx_path)), exist_ok=True)
    doc.save(docx_path)
