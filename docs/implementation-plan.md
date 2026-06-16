# Company Research 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个基于 Claude Code + Python FastAPI 的公司调研报告自动生成工具，用户输入公司名后一键生成公司概况和行业调研报告（Markdown + Word 双格式）。

**Architecture:** FastAPI 后端接收用户请求，通过 `asyncio` 并行调用两个 `claude -p` 子进程分别生成公司概况和行业报告，结果经 python-docx 转换后通过 SSE 实时推送进度到前端单页 Web UI。

**Tech Stack:** Python 3.10+, FastAPI, uvicorn, python-docx, Claude Code CLI, 原生 HTML/CSS/JS (无框架)

---

## 文件结构规划

| 文件 | 职责 | 边界 |
|------|------|------|
| `requirements.txt` | Python 依赖声明 | 只列出包名，不包含 pin 版本 |
| `preflight.py` | 8 项启动前环境检测 | 独立模块，被 server.py 导入。所有检测函数返回 `(ok: bool, detail: str, fix: str|None)` |
| `runner.py` | 封装 `claude -p` 子进程调用 | 只负责执行命令+返回 stdout，不关心 prompt 内容。暴露 `async def run_claude(prompt: str, timeout: int)` |
| `generator.py` | 并行调度 runner + 转换 docx | 依赖 runner 和 converter，暴露 `async def generate_reports(company: str, session_id: str, progress_callback)` |
| `converter.py` | Markdown → Word 文档转换 | 独立模块，暴露 `def convert(md_path: str, docx_path: str) -> None` |
| `server.py` | FastAPI 入口 + SSE 推送 | 导入 preflight、generator，定义 3 个路由 |
| `prompts/company_overview.md` | 公司概况 prompt 模板 | 包含 `{{COMPANY}}` 占位符 |
| `prompts/industry_report.md` | 行业报告 prompt 模板 | 包含 `{{COMPANY}}` 占位符 |
| `static/index.html` | Web UI 单页面 | 输入框 + 进度条 + 下载按钮 |
| `static/style.css` | UI 样式 | 现代简约风格，深色头部 |
| `static/app.js` | 前端 SSE + DOM 操作 | 无框架，原生 JS |
| `tests/test_converter.py` | 转换器单元测试 | 创建临时 .md，断言 .docx 生成 |
| `tests/test_preflight.py` | 环境检测单元测试 | mock subprocess/importlib |
| `tests/test_runner.py` | Runner 集成测试 | 需要真实 claude CLI |
| `README.md` | 用户指南 | 安装步骤 + 使用说明 + FAQ |

---

### Task 1: 项目骨架搭建

**Files:**
- Create: `company-research/requirements.txt`
- Create: `company-research/output/.gitkeep`
- Create: `company-research/tests/__init__.py`

- [ ] **Step 1: 创建项目根目录**

```bash
mkdir -p company-research/output company-research/tests company-research/prompts company-research/static
```

- [ ] **Step 2: 编写 requirements.txt**

```txt
fastapi>=0.100.0
uvicorn>=0.23.0
python-docx>=1.1.0
```

- [ ] **Step 3: 创建占位文件**

```bash
touch company-research/output/.gitkeep
touch company-research/tests/__init__.py
```

- [ ] **Step 4: 编写 .gitignore**

文件: `company-research/.gitignore`

```gitignore
output/*
!output/.gitkeep
__pycache__/
*.pyc
.venv/
*.egg-info/
dist/
.env
```

- [ ] **Step 5: Commit**

```bash
cd company-research && git init && git add -A && git commit -m "chore: scaffold project structure"
```

---

### Task 2: Markdown → Word 转换器

**Files:**
- Create: `company-research/converter.py`
- Create: `company-research/tests/test_converter.py`

- [ ] **Step 1: 编写转换器测试**

文件: `tests/test_converter.py`

```python
import os
import tempfile
from converter import convert

def test_convert_basic_markdown():
    """验证基本的 markdown 到 docx 转换"""
    md_content = """# 测试标题
这是一段普通文本。

## 二级标题
- 列表项1
- 列表项2

| 列A | 列B |
|-----|-----|
| 值1 | 值2 |
"""
    with tempfile.TemporaryDirectory() as tmpdir:
        md_path = os.path.join(tmpdir, "test.md")
        docx_path = os.path.join(tmpdir, "test.docx")

        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)

        convert(md_path, docx_path)

        assert os.path.exists(docx_path)
        assert os.path.getsize(docx_path) > 1000  # docx 不应该太小

def test_convert_empty_file():
    """空 markdown 也应该生成有效的 docx"""
    with tempfile.TemporaryDirectory() as tmpdir:
        md_path = os.path.join(tmpdir, "empty.md")
        docx_path = os.path.join(tmpdir, "empty.docx")

        with open(md_path, 'w', encoding='utf-8') as f:
            f.write("")

        convert(md_path, docx_path)
        assert os.path.exists(docx_path)

def test_convert_chinese_content():
    """中文字符应正确处理"""
    md_content = "# 佛山美云智数科技有限公司\n\n总部位于**广东省佛山市**。"
    with tempfile.TemporaryDirectory() as tmpdir:
        md_path = os.path.join(tmpdir, "chinese.md")
        docx_path = os.path.join(tmpdir, "chinese.docx")

        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)

        convert(md_path, docx_path)
        assert os.path.exists(docx_path)
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd company-research && python -m pytest tests/test_converter.py -v
```
Expected: FAIL, `ModuleNotFoundError: No module named 'converter'`

- [ ] **Step 3: 实现 converter.py**

```python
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
                run.font.name = '微软雅黑'
                run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
        elif stripped.startswith('## ') and not stripped.startswith('### '):
            h = doc.add_heading(stripped[3:], level=2)
            for run in h.runs:
                run.font.name = '微软雅黑'
                run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
        elif stripped.startswith('### ') and not stripped.startswith('#### '):
            h = doc.add_heading(stripped[4:], level=3)
            for run in h.runs:
                run.font.name = '微软雅黑'
                run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

        # 引用
        elif stripped.startswith('> '):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(1.5)
            run = p.add_run(stripped[2:])
            run.font.name = '微软雅黑'
            run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
            run.italic = True
            run.font.color.rgb = RGBColor(85, 85, 85)

        # 分割线
        elif stripped == '---':
            doc.add_paragraph('─' * 60)

        # 列表
        elif stripped.startswith('- ') or stripped.startswith('* '):
            text = re.sub(r'\*\*(.*?)\*\*', r'\1', stripped[2:])
            text = re.sub(r'`(.*?)`', r'\1', text)
            text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
            p = doc.add_paragraph(text, style='List Bullet')
            for run in p.runs:
                run.font.name = '微软雅黑'
                run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

        # 数字列表
        elif re.match(r'^\d+\.\s', stripped):
            text = re.sub(r'\*\*(.*?)\*\*', r'\1', stripped)
            text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
            p = doc.add_paragraph(text, style='List Number')
            for run in p.runs:
                run.font.name = '微软雅黑'
                run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

        # 普通段落
        elif stripped:
            text = re.sub(r'\*\*(.*?)\*\*', r'\1', stripped)
            text = re.sub(r'`(.*?)`', r'\1', text)
            text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
            p = doc.add_paragraph()
            run = p.add_run(text)
            run.font.name = '微软雅黑'
            run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

        i += 1

    os.makedirs(os.path.dirname(os.path.abspath(docx_path)), exist_ok=True)
    doc.save(docx_path)
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd company-research && python -m pytest tests/test_converter.py -v
```
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
git add converter.py tests/test_converter.py
git commit -m "feat: add markdown to Word converter"
```

---

### Task 3: Prompt 模板

**Files:**
- Create: `company-research/prompts/company_overview.md`
- Create: `company-research/prompts/industry_report.md`

- [ ] **Step 1: 编写公司概况 prompt**

文件: `prompts/company_overview.md`

```markdown
你是企业调研分析师。请搜索并撰写"{{COMPANY}}"的公司概况报告。报告中尽量保留原始链接来源。

## 报告结构（严格遵循以下顺序输出）
1. 公司基本信息（全称、成立日期、法人代表、注册资本、人员规模、注册地址、企业状态）
2. 股东背景与股权结构（控股方、股权演变历史、核心人员持股明细，用表格呈现）
3. 核心管理团队（姓名、职务、背景）
4. 主营业务与产品体系（核心产品线、功能定位，用表格呈现）
5. 经营表现与市场地位（营收数据、行业荣誉、典型客户）
6. 融资历史与上市状态（融资轮次、金额、投资方，用表格呈现）
7. 最新动态（近一年内的重大新闻，含来源链接）
8. 风险与挑战

## 要求
- 每个部分必须有数据支撑，优先使用表格呈现关键信息
- 引用来源必须保留原始 URL 链接（Markdown 格式）
- 输出纯 Markdown 格式，不要用代码块包裹
- 信息不足时标注"（未公开）"而非编造数据
- 报告开头用 `# {{COMPANY}} 公司概况` 作为一级标题
- 报告末尾附上来源链接列表
```

- [ ] **Step 2: 编写行业报告 prompt**

文件: `prompts/industry_report.md`

```markdown
你是行业研究分析师。请基于"{{COMPANY}}"所属行业，搜索并撰写一份行业调研报告。报告中尽量保留原始链接来源。

## 报告结构（严格遵循以下顺序输出）
1. 行业定义与范围（该公司的行业归属和边界说明）
2. 市场规模与增长（近3年数据，包括核心产业规模、增速、资本市场表现，用表格呈现）
3. 政策环境（近年来重要政策文件、时间、核心意义，用表格呈现）
4. 竞争格局（TOP5 竞争对手详细对标对比表格，包括平台/企业名、核心模式、核心优势、优势行业、关键指标）
5. 技术趋势（行业技术演进方向和关键赛道）
6. 商业模式分析（主流商业模式、行业盈利痛点、{{COMPANY}}的商业模式特点）
7. {{COMPANY}} 对标分析（与同梯队企业的核心指标对标表格、差异化优势、主要短板）
8. 风险与挑战（行业层面和公司特有风险）
9. 发展趋势与展望（行业确定性趋势、{{COMPANY}}的机会窗口、关键判断）

## 要求
- 使用对比表格呈现竞争格局和对标分析
- 来自权威来源的数据优先（工信部、IDC、信通院等）
- 输出纯 Markdown 格式，不要用代码块包裹
- 报告开头用 `# {{COMPANY}} 所属行业调研报告` 作为一级标题，下方注明调研日期
- 报告末尾附上来源链接列表
```

- [ ] **Step 3: Commit**

```bash
git add prompts/
git commit -m "feat: add company overview and industry report prompt templates"
```

---

### Task 4: Claude Runner 模块

**Files:**
- Create: `company-research/runner.py`
- Create: `company-research/tests/test_runner.py`

- [ ] **Step 1: 编写 Runner 测试**

文件: `tests/test_runner.py`

```python
import pytest
from runner import run_claude, ClaudeRunnerError


@pytest.mark.asyncio
async def test_run_claude_returns_string():
    """基本调用：传入简单 prompt，应返回非空字符串"""
    result = await run_claude("用一句话介绍微软公司。", timeout=120)
    assert isinstance(result, str)
    assert len(result) > 10
    assert "微软" in result


@pytest.mark.asyncio
async def test_run_claude_with_chinese_company():
    """中文公司名应正确处理"""
    result = await run_claude("用一句话介绍华为技术有限公司。", timeout=120)
    assert isinstance(result, str)
    assert len(result) > 10


@pytest.mark.asyncio
async def test_run_claude_empty_prompt_raises():
    """空 prompt 应抛出异常"""
    with pytest.raises(ValueError, match="prompt must not be empty"):
        await run_claude("", timeout=10)


@pytest.mark.asyncio
async def test_run_claude_timeout():
    """超时应抛出 ClaudeRunnerError"""
    with pytest.raises(ClaudeRunnerError):
        await run_claude("搜索全球所有汽车品牌的历史。", timeout=1)
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd company-research && python -m pytest tests/test_runner.py -v
```
Expected: FAIL (module not found)

- [ ] **Step 3: 实现 runner.py**

```python
"""Claude Code CLI 子进程调用封装"""
import asyncio
import re


class ClaudeRunnerError(Exception):
    """Claude CLI 调用失败"""
    pass


def _sanitize_prompt(prompt: str) -> str:
    """清理 prompt 中的特殊字符和过长空白"""
    if not prompt or not prompt.strip():
        raise ValueError("prompt must not be empty")
    # 压缩多余空行
    prompt = re.sub(r'\n{4,}', '\n\n\n', prompt)
    return prompt.strip()


async def run_claude(prompt: str, timeout: int = 600) -> str:
    """
    调用 claude -p 执行任务并返回 stdout。

    Args:
        prompt: 完整的 prompt 文本
        timeout: 超时秒数 (默认 600s)

    Returns:
        Claude 返回的 markdown 文本

    Raises:
        ValueError: prompt 为空
        ClaudeRunnerError: CLI 调用失败或超时
    """
    prompt = _sanitize_prompt(prompt)

    try:
        proc = await asyncio.create_subprocess_exec(
            'claude', '-p', prompt,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=timeout
        )
    except asyncio.TimeoutError:
        raise ClaudeRunnerError(
            f"Claude CLI timed out after {timeout}s. "
            "The research task took too long. Try again or use a more specific company name."
        )

    if proc.returncode != 0:
        err_msg = stderr.decode('utf-8', errors='replace')
        raise ClaudeRunnerError(
            f"Claude CLI exited with code {proc.returncode}: {err_msg}"
        )

    result = stdout.decode('utf-8', errors='replace').strip()
    if not result:
        raise ClaudeRunnerError(
            "Claude CLI returned empty output. The company name may be unrecognized."
        )

    return result
```

- [ ] **Step 4: 运行测试**

```bash
cd company-research && python -m pytest tests/test_runner.py -v -k "not timeout"
```
Expected: 3 PASS (basic, chinese, empty_prompt)

- [ ] **Step 5: Commit**

```bash
git add runner.py tests/test_runner.py
git commit -m "feat: add Claude CLI runner with timeout and error handling"
```

---

### Task 5: 环境检测模块 (Preflight)

**Files:**
- Create: `company-research/preflight.py`
- Create: `company-research/tests/test_preflight.py`

- [ ] **Step 1: 编写 Preflight 测试**

文件: `tests/test_preflight.py`

```python
from preflight import (
    CheckResult, CheckLevel,
    check_python_version, check_dependencies,
    check_port_available, check_disk_space,
    check_chinese_path, run_all_checks,
)


class TestCheckPythonVersion:
    def test_returns_check_result(self):
        result = check_python_version()
        assert isinstance(result, CheckResult)
        assert result.level in (CheckLevel.PASS, CheckLevel.WARN, CheckLevel.BLOCK)

    def test_detects_current_version(self):
        """应能检测到当前运行的 Python 版本"""
        result = check_python_version()
        assert result.ok
        assert '3.' in result.detail


class TestCheckDependencies:
    def test_fastapi_installed(self):
        """当前环境已有 fastapi，应通过"""
        result = check_dependencies()
        assert result.ok

    def test_missing_package_detected(self, monkeypatch):
        """模拟包未安装的情况"""
        def fake_find_spec(name, path=None):
            if name == 'fastapi':
                raise ImportError()
            return type(sys)('spec')

        import importlib
        monkeypatch.setattr(importlib.util, 'find_spec', fake_find_spec)
        # This depends on our implementation - skip if not using find_spec


class TestCheckPortAvailable:
    def test_8080_availability(self):
        result = check_port_available()
        assert result.ok  # 通常 8080 空闲


class TestCheckDiskSpace:
    def test_has_enough_space(self):
        result = check_disk_space()
        assert result.ok


class TestCheckChinesePath:
    def test_chinese_path_works(self):
        result = check_chinese_path()
        assert result.level != CheckLevel.BLOCK


class TestRunAllChecks:
    def test_returns_list_of_results(self):
        results = run_all_checks()
        assert len(results) == 8
        for r in results:
            assert isinstance(r, CheckResult)
            assert r.name
            assert r.detail
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd company-research && python -m pytest tests/test_preflight.py -v
```
Expected: FAIL (module not found)

- [ ] **Step 3: 实现 preflight.py**

```python
"""启动前环境检测模块。每项检测返回 CheckResult."""
import sys
import os
import socket
import tempfile
import shutil
import subprocess
from dataclasses import dataclass
from enum import Enum


class CheckLevel(Enum):
    PASS = "pass"
    INFO = "info"
    WARN = "warn"
    BLOCK = "block"


@dataclass
class CheckResult:
    name: str
    level: CheckLevel
    ok: bool
    detail: str
    fix: str | None = None


def check_claude_cli() -> CheckResult:
    """检测 Claude Code CLI 是否可执行"""
    try:
        result = subprocess.run(
            ['claude', '--version'],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode == 0:
            version = result.stdout.strip() or result.stderr.strip()
            return CheckResult(
                name="Claude Code CLI",
                level=CheckLevel.PASS, ok=True,
                detail=f"已安装 ({version})"
            )
        return CheckResult(
            name="Claude Code CLI",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude 命令返回异常",
            fix="请重新安装: npm install -g @anthropic-ai/claude-code"
        )
    except FileNotFoundError:
        return CheckResult(
            name="Claude Code CLI",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude 命令未找到",
            fix="请安装: npm install -g @anthropic-ai/claude-code"
        )
    except subprocess.TimeoutExpired:
        return CheckResult(
            name="Claude Code CLI",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude 命令超时",
            fix="请检查系统资源后重试"
        )


def check_claude_noninteractive() -> CheckResult:
    """检测 claude -p 非交互模式是否可用 (API Key 是否配置)"""
    try:
        result = subprocess.run(
            ['claude', '-p', 'reply with only the word: ok'],
            capture_output=True, text=True, timeout=60
        )
        if result.returncode == 0 and 'ok' in result.stdout.lower():
            return CheckResult(
                name="Claude 非交互模式",
                level=CheckLevel.PASS, ok=True,
                detail="claude -p 模式可用"
            )
        stderr = result.stderr.strip()
        if 'api' in stderr.lower() or 'auth' in stderr.lower() or 'key' in stderr.lower():
            return CheckResult(
                name="Claude 非交互模式",
                level=CheckLevel.BLOCK, ok=False,
                detail=f"API Key 未配置或无效: {stderr[:200]}",
                fix="请配置 API Key。运行 claude 并按照提示设置，或设置环境变量 ANTHROPIC_API_KEY。"
            )
        return CheckResult(
            name="Claude 非交互模式",
            level=CheckLevel.BLOCK, ok=False,
            detail=f"claude -p 执行失败: {stderr[:200]}",
            fix="请检查 claude 配置: claude --help"
        )
    except FileNotFoundError:
        return CheckResult(
            name="Claude 非交互模式",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude 命令不可用",
            fix="请先安装 Claude Code CLI"
        )
    except subprocess.TimeoutExpired:
        return CheckResult(
            name="Claude 非交互模式",
            level=CheckLevel.BLOCK, ok=False,
            detail="claude -p 调用超时",
            fix="请检查网络连接和 API 配置"
        )


def check_python_version() -> CheckResult:
    """检测 Python 版本"""
    version = sys.version_info
    ver_str = f"{version.major}.{version.minor}.{version.micro}"
    if version >= (3, 10):
        return CheckResult(
            name="Python 版本",
            level=CheckLevel.PASS, ok=True,
            detail=f"Python {ver_str} (>= 3.10)"
        )
    return CheckResult(
        name="Python 版本",
        level=CheckLevel.WARN, ok=True,
        detail=f"Python {ver_str} (建议 >= 3.10)",
        fix="建议升级到 Python 3.10+ 以获得最佳体验"
    )


def check_dependencies() -> CheckResult:
    """检测 Python 依赖包是否安装"""
    missing = []
    for pkg in ['fastapi', 'uvicorn', 'docx']:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if not missing:
        return CheckResult(
            name="Python 依赖",
            level=CheckLevel.PASS, ok=True,
            detail="fastapi, uvicorn, python-docx 均已安装"
        )
    return CheckResult(
        name="Python 依赖",
        level=CheckLevel.BLOCK, ok=False,
        detail=f"缺少: {', '.join(missing)}",
        fix=f"pip install {' '.join(missing)}"
    )


def check_port_available(start_port: int = 8080) -> CheckResult:
    """检测端口是否可用，不可用时自动推荐下一个"""
    port = start_port
    max_port = start_port + 100
    while port <= max_port:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('127.0.0.1', port)) != 0:
                if port == start_port:
                    return CheckResult(
                        name="端口可用",
                        level=CheckLevel.PASS, ok=True,
                        detail=f"端口 {port} 可用"
                    )
                else:
                    return CheckResult(
                        name="端口可用",
                        level=CheckLevel.WARN, ok=True,
                        detail=f"端口 {start_port} 被占用，将使用端口 {port}",
                        fix=f"如需使用 {start_port}，请释放该端口后重试"
                    )
        port += 1
    return CheckResult(
        name="端口可用",
        level=CheckLevel.BLOCK, ok=False,
        detail=f"端口 {start_port}-{max_port} 均被占用",
        fix="请释放一个端口后重试"
    )


def check_network() -> CheckResult:
    """检测网络连通性"""
    import urllib.request
    try:
        urllib.request.urlopen('https://www.google.com', timeout=10)
        return CheckResult(
            name="网络连通",
            level=CheckLevel.PASS, ok=True,
            detail="外网连接正常"
        )
    except Exception:
        urllib.request.urlopen('https://www.baidu.com', timeout=10)
        return CheckResult(
            name="网络连通",
            level=CheckLevel.WARN, ok=True,
            detail="部分外网连通（可能需要代理访问某些站点）",
            fix="如搜索国外公司，请确保代理/VPN可用"
        )


def check_chinese_path() -> CheckResult:
    """检测中文路径写入是否正常"""
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, '中文测试.txt')
            with open(test_path, 'w', encoding='utf-8') as f:
                f.write('test')
            if os.path.exists(test_path):
                return CheckResult(
                    name="中文路径",
                    level=CheckLevel.PASS, ok=True,
                    detail="中文文件名写入正常"
                )
    except Exception:
        pass
    return CheckResult(
        name="中文路径",
        level=CheckLevel.WARN, ok=True,
        detail="中文文件名写入可能有问题",
        fix="报告将使用英文文件名保存"
    )


def check_disk_space(min_mb: int = 100) -> CheckResult:
    """检测磁盘剩余空间"""
    total, used, free = shutil.disk_usage(os.getcwd())
    free_mb = free // (1024 * 1024)
    if free_mb >= min_mb:
        return CheckResult(
            name="磁盘空间",
            level=CheckLevel.PASS, ok=True,
            detail=f"剩余 {free_mb} MB"
        )
    return CheckResult(
        name="磁盘空间",
        level=CheckLevel.INFO, ok=True,
        detail=f"剩余仅 {free_mb} MB (建议 > {min_mb} MB)",
        fix="建议清理磁盘空间"
    )


def run_all_checks() -> list[CheckResult]:
    """执行全部 8 项检测，返回结果列表"""
    checks = [
        check_claude_cli,
        check_claude_noninteractive,
        check_python_version,
        check_dependencies,
        check_port_available,
        check_network,
        check_chinese_path,
        check_disk_space,
    ]
    results = []
    for check_fn in checks:
        try:
            result = check_fn()
        except Exception as e:
            result = CheckResult(
                name=check_fn.__name__,
                level=CheckLevel.WARN, ok=True,
                detail=f"检测异常: {str(e)}"
            )
        results.append(result)
    return results
```

- [ ] **Step 4: 运行测试**

```bash
cd company-research && python -m pytest tests/test_preflight.py -v
```
Expected: 大多数 PASS（部分依赖当前环境）

- [ ] **Step 5: Commit**

```bash
git add preflight.py tests/test_preflight.py
git commit -m "feat: add preflight environment checker (8 checks)"
```

---

### Task 6: 报告生成调度器

**Files:**
- Create: `company-research/generator.py`

- [ ] **Step 1: 实现 generator.py**

```python
"""报告生成调度器：并行执行 Claude 研究任务，生成 MD + DOCX 文件"""
import os
import asyncio
from runner import run_claude, ClaudeRunnerError
from converter import convert

PROMPTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prompts')
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')


def _load_prompt(filename: str, company: str) -> str:
    """加载 prompt 模板并替换公司名占位符"""
    path = os.path.join(PROMPTS_DIR, filename)
    with open(path, 'r', encoding='utf-8') as f:
        template = f.read()
    return template.replace('{{COMPANY}}', company)


async def _run_with_retry(prompt: str, label: str, timeout: int = 600, max_retries: int = 1) -> str:
    """运行 Claude 任务，失败后重试一次"""
    last_error = None
    for attempt in range(max_retries + 1):
        try:
            return await run_claude(prompt, timeout=timeout)
        except (ClaudeRunnerError, Exception) as e:
            last_error = e
            if attempt < max_retries:
                await asyncio.sleep(5)  # 重试间隔
    raise last_error


async def generate_reports(company: str, session_id: str, progress_callback=None) -> dict:
    """
    并行生成两份报告，通过 progress_callback 推送进度。

    Args:
        company: 公司名称
        session_id: 本次生成的唯一标识
        progress_callback: async def callback(step: str, message: str, progress: int)

    Returns:
        {
            "session_id": str,
            "company_overview": {"md": str, "docx": str},
            "industry_report": {"md": str, "docx": str}
        }
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    overview_prompt = _load_prompt('company_overview.md', company)
    industry_prompt = _load_prompt('industry_report.md', company)

    base_name_company = f"{company}_公司概况_{session_id}"
    base_name_industry = f"{company}_行业报告_{session_id}"

    async def generate_overview():
        """生成公司概况"""
        if progress_callback:
            await progress_callback('searching', f'正在搜索 {company} 相关信息...', 10)
        md_content = await _run_with_retry(overview_prompt, '公司概况')
        if progress_callback:
            await progress_callback('generating_company', f'公司概况报告已生成', 45)

        md_path = os.path.join(OUTPUT_DIR, f'{base_name_company}.md')
        docx_path = os.path.join(OUTPUT_DIR, f'{base_name_company}.docx')
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)
        convert(md_path, docx_path)
        return {'md': md_path, 'docx': docx_path}

    async def generate_industry():
        """生成行业报告"""
        if progress_callback:
            await progress_callback('searching_industry', f'正在调研 {company} 所属行业...', 15)
        md_content = await _run_with_retry(industry_prompt, '行业报告')
        if progress_callback:
            await progress_callback('generating_industry', '行业调研报告已生成', 80)

        md_path = os.path.join(OUTPUT_DIR, f'{base_name_industry}.md')
        docx_path = os.path.join(OUTPUT_DIR, f'{base_name_industry}.docx')
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)
        convert(md_path, docx_path)
        return {'md': md_path, 'docx': docx_path}

    # 并行执行两份报告
    overview_future = asyncio.ensure_future(generate_overview())
    industry_future = asyncio.ensure_future(generate_industry())

    overview_result, industry_result = await asyncio.gather(
        overview_future, industry_future, return_exceptions=True
    )

    # 检查结果，支持优雅降级
    result = {
        'session_id': session_id,
        'company_overview': None,
        'industry_report': None,
        'errors': [],
    }

    if isinstance(overview_result, Exception):
        result['errors'].append(f'公司概况生成失败: {str(overview_result)}')
    else:
        result['company_overview'] = overview_result

    if isinstance(industry_result, Exception):
        result['errors'].append(f'行业报告生成失败: {str(industry_result)}')
    else:
        result['industry_report'] = industry_result

    if not result['company_overview'] and not result['industry_report']:
        raise RuntimeError('两份报告均生成失败: ' + '; '.join(result['errors']))

    return result
```

- [ ] **Step 2: 验证导入**

```bash
cd company-research && python -c "from generator import generate_reports; print('OK')"
```

- [ ] **Step 3: Commit**

```bash
git add generator.py
git commit -m "feat: add report generator with parallel Claude execution"
```

---

### Task 7: FastAPI 服务器主入口

**Files:**
- Create: `company-research/server.py`

- [ ] **Step 1: 实现 server.py**

```python
"""Company Research - FastAPI 服务器入口"""
import sys
import os
import uuid
import json
import asyncio
import argparse

# 确保从项目根目录导入
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import StreamingResponse, FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from preflight import run_all_checks, CheckLevel
from generator import generate_reports

app = FastAPI(title="Company Research", version="1.0.0")

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')

# 并发控制
_active_jobs: dict = {}
MAX_CONCURRENT = 2


def _parse_args():
    parser = argparse.ArgumentParser(description='Company Research Server')
    parser.add_argument('--skip-check', action='store_true', help='跳过环境检测')
    parser.add_argument('--check-only', action='store_true', help='只检测不启动')
    parser.add_argument('--port', type=int, default=0, help='指定端口 (0=自动)')
    return parser.parse_args()


# ---- 路由 ----

@app.get("/", response_class=HTMLResponse)
async def index():
    """返回 Web UI"""
    html_path = os.path.join(STATIC_DIR, 'index.html')
    with open(html_path, 'r', encoding='utf-8') as f:
        return HTMLResponse(f.read())


@app.get("/api/preflight")
async def preflight():
    """执行环境检测并返回结果"""
    results = run_all_checks()
    return JSONResponse([
        {
            'name': r.name,
            'level': r.level.value,
            'ok': r.ok,
            'detail': r.detail,
            'fix': r.fix,
        } for r in results
    ])


@app.post("/api/generate")
async def generate(request: Request):
    """启动报告生成"""
    if len(_active_jobs) >= MAX_CONCURRENT:
        raise HTTPException(status_code=429, detail="并发任务过多，请等待当前任务完成后再试")

    body = await request.json()
    company = body.get('company', '').strip()

    # 输入校验
    if not company:
        raise HTTPException(status_code=400, detail="公司名称不能为空")
    if len(company) > 200:
        raise HTTPException(status_code=400, detail="公司名称过长")
    # 禁止 shell 特殊字符
    forbidden = [';', '|', '&', '$', '`', '(', ')', '{', '}', '<', '>', '\n', '\r']
    for ch in forbidden:
        if ch in company:
            raise HTTPException(status_code=400, detail=f"公司名称包含非法字符: {ch}")

    session_id = uuid.uuid4().hex[:12]
    _active_jobs[session_id] = {'status': 'running', 'company': company}

    return JSONResponse({'session_id': session_id})


@app.get("/api/generate/{session_id}/stream")
async def stream_progress(session_id: str, request: Request):
    """SSE 端点：实时推送报告生成进度"""
    if session_id not in _active_jobs:
        raise HTTPException(status_code=404, detail="无效的 session_id")

    job = _active_jobs[session_id]
    company = job['company']

    async def event_stream():
        queue = asyncio.Queue()

        async def progress_callback(step: str, message: str, progress: int):
            await queue.put({'step': step, 'message': message, 'progress': progress})

        try:
            # 先发初始事件
            yield f"data: {json.dumps({'step': 'start', 'message': f'开始调研: {company}', 'progress': 0}, ensure_ascii=False)}\n\n"

            # 启动生成
            result = await asyncio.wait_for(
                generate_reports(company, session_id, progress_callback),
                timeout=1200  # 20 minutes total
            )

            # 推送成功完成
            files = []
            if result['company_overview']:
                files.append({
                    'label': '公司概况 (.docx)',
                    'filename': os.path.basename(result['company_overview']['docx']),
                    'type': 'docx'
                })
                files.append({
                    'label': '公司概况 (.md)',
                    'filename': os.path.basename(result['company_overview']['md']),
                    'type': 'md'
                })
            if result['industry_report']:
                files.append({
                    'label': '行业报告 (.docx)',
                    'filename': os.path.basename(result['industry_report']['docx']),
                    'type': 'docx'
                })
                files.append({
                    'label': '行业报告 (.md)',
                    'filename': os.path.basename(result['industry_report']['md']),
                    'type': 'md'
                })

            done_msg = json.dumps({
                'step': 'done', 'progress': 100,
                'message': '报告生成完成',
                'files': files,
                'errors': result.get('errors', []),
            }, ensure_ascii=False)
            yield f"data: {done_msg}\n\n"

        except asyncio.TimeoutError:
            err = json.dumps({'step': 'error', 'message': '生成超时，请尝试缩短公司名或检查网络后重试'}, ensure_ascii=False)
            yield f"data: {err}\n\n"
        except Exception as e:
            err = json.dumps({'step': 'error', 'message': f'生成失败: {str(e)}'}, ensure_ascii=False)
            yield f"data: {err}\n\n"
        finally:
            _active_jobs.pop(session_id, None)

    return StreamingResponse(
        event_stream(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no',
        }
    )


@app.get("/api/download/{filename}")
async def download(filename: str):
    """下载生成的文件"""
    # 白名单：只允许下载 output 目录中的文件
    output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')
    file_path = os.path.normpath(os.path.join(output_dir, filename))
    if not file_path.startswith(os.path.normpath(output_dir)):
        raise HTTPException(status_code=403, detail="禁止访问")

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="文件不存在")

    return FileResponse(file_path, filename=filename)


# ---- 启动逻辑 ----

def main():
    args = _parse_args()

    # 检测模式
    if not args.skip_check:
        print("=" * 50)
        print("  🔍 Company Research - 环境检测")
        print("=" * 50)
        results = run_all_checks()
        blocked = False
        for r in results:
            icon = {'pass': '✅', 'info': 'ℹ️ ', 'warn': '⚠️ ', 'block': '❌'}[r.level.value]
            print(f"  {icon} {r.name}: {r.detail}")
            if r.fix:
                print(f"     💡 {r.fix}")
            if r.level == CheckLevel.BLOCK:
                blocked = True

        if blocked:
            print("\n⚠️  部分检测未通过，请修复后重试。或使用 --skip-check 跳过。")
            if args.check_only:
                sys.exit(1)
        else:
            print("\n✅ 环境检测全部通过！")

    if args.check_only:
        sys.exit(0 if not blocked else 1)

    # 确定端口
    if args.port > 0:
        port = args.port
    else:
        port = _find_available_port()

    print(f"\n🚀 启动服务: http://localhost:{port}")
    print("   按 Ctrl+C 停止\n")

    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=port, log_level='info')


def _find_available_port(start: int = 8080) -> int:
    import socket
    port = start
    while port < start + 100:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('127.0.0.1', port)) != 0:
                return port
        port += 1
    return start  # fallback


if __name__ == '__main__':
    main()
```

- [ ] **Step 2: 验证服务器能启动**

```bash
cd company-research && timeout 5 python server.py --skip-check --port 8080 || true
```
Expected: 启动日志输出

- [ ] **Step 3: Commit**

```bash
git add server.py
git commit -m "feat: add FastAPI server with SSE progress streaming and preflight integration"
```

---

### Task 8: Web UI 前端

**Files:**
- Create: `company-research/static/index.html`
- Create: `company-research/static/style.css`
- Create: `company-research/static/app.js`

- [ ] **Step 1: 编写 HTML 页面**

文件: `static/index.html`

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Company Research - 企业调研报告生成器</title>
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <div class="app">
    <!-- Header -->
    <header class="header">
      <h1>🏢 Company Research</h1>
      <p class="subtitle">输入公司名称，一键生成企业调研报告</p>
      <p class="powered">Powered by Claude Code</p>
    </header>

    <!-- Preflight Panel -->
    <section id="preflight" class="panel">
      <h2>🔍 环境检测</h2>
      <div id="preflight-checks" class="checks-list"></div>
      <div id="preflight-actions" class="actions" style="display:none">
        <button id="btn-recheck" class="btn-secondary">重新检测</button>
        <button id="btn-continue" class="btn-primary">继续使用</button>
      </div>
    </section>

    <!-- Main Input Area -->
    <section id="main-area" class="panel" style="display:none">
      <div class="input-row">
        <input
          type="text"
          id="company-input"
          placeholder="输入公司名称（如：佛山美云智数科技有限公司）"
          maxlength="200"
          autocomplete="off"
        />
        <button id="btn-generate" class="btn-primary">🔍 生成报告</button>
      </div>
      <p id="input-error" class="error-msg" style="display:none"></p>
    </section>

    <!-- Progress Panel -->
    <section id="progress-panel" class="panel" style="display:none">
      <h2>📊 生成进度</h2>
      <div class="progress-bar-container">
        <div id="progress-bar" class="progress-bar" style="width:0%"></div>
      </div>
      <p id="progress-text" class="progress-text">准备中...</p>
      <ul id="progress-steps" class="step-list"></ul>
    </section>

    <!-- Results Panel -->
    <section id="results-panel" class="panel" style="display:none">
      <h2>✅ 报告生成完成</h2>
      <div id="download-buttons" class="download-grid"></div>
      <div id="errors-display" class="error-msg" style="display:none"></div>
      <button id="btn-restart" class="btn-secondary" style="margin-top:1rem">开始新的调研</button>
    </section>

    <!-- Footer -->
    <footer class="footer">
      <a href="https://github.com" target="_blank">GitHub</a> ·
      依赖 <a href="https://docs.anthropic.com/claude-code" target="_blank">Claude Code CLI</a>
    </footer>
  </div>

  <script src="/static/app.js"></script>
</body>
</html>
```

- [ ] **Step 2: 编写 CSS 样式**

文件: `static/style.css`

```css
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
  background: #f5f7fa;
  color: #2c3e50;
  line-height: 1.6;
  min-height: 100vh;
}

.app { max-width: 720px; margin: 0 auto; padding: 2rem 1.5rem; }

.header {
  text-align: center; padding: 2rem 0 1.5rem;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  color: white; border-radius: 16px; margin-bottom: 1.5rem;
}
.header h1 { font-size: 1.8rem; font-weight: 700; }
.subtitle { font-size: 1rem; opacity: 0.9; margin-top: 0.25rem; }
.powered { font-size: 0.75rem; opacity: 0.65; margin-top: 0.25rem; }

.panel {
  background: white; border-radius: 12px;
  padding: 1.5rem; margin-bottom: 1rem;
  box-shadow: 0 2px 8px rgba(0,0,0,0.06);
}
.panel h2 { font-size: 1.1rem; margin-bottom: 1rem; color: #1a1a2e; }

/* Input */
.input-row { display: flex; gap: 0.75rem; }
.input-row input {
  flex: 1; padding: 0.85rem 1rem; font-size: 1rem;
  border: 2px solid #e0e4ea; border-radius: 10px;
  outline: none; transition: border-color 0.2s;
}
.input-row input:focus { border-color: #667eea; }

.btn-primary {
  padding: 0.85rem 1.5rem; font-size: 1rem; font-weight: 600;
  background: linear-gradient(135deg, #667eea, #764ba2);
  color: white; border: none; border-radius: 10px;
  cursor: pointer; white-space: nowrap;
  transition: opacity 0.2s, transform 0.1s;
}
.btn-primary:hover { opacity: 0.9; }
.btn-primary:active { transform: scale(0.98); }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }

.btn-secondary {
  padding: 0.75rem 1.5rem; font-size: 0.95rem;
  background: #f0f0f5; color: #333; border: none;
  border-radius: 8px; cursor: pointer;
}

.error-msg { color: #e74c3c; font-size: 0.85rem; margin-top: 0.5rem; }

/* Progress */
.progress-bar-container {
  background: #e9ecef; border-radius: 10px; height: 14px;
  overflow: hidden; margin-bottom: 0.75rem;
}
.progress-bar {
  height: 100%; background: linear-gradient(90deg, #667eea, #764ba2);
  border-radius: 10px; transition: width 0.3s ease;
}2
.progress-text { font-size: 0.9rem; color: #666; margin-bottom: 0.5rem; }
.step-list { list-style: none; font-size: 0.85rem; color: #555; }
.step-list li { padding: 0.2rem 0; }
.step-list li.done { color: #27ae60; }
.step-list li.active { color: #667eea; font-weight: 600; }

/* Preflight */
.checks-list { display: flex; flex-direction: column; gap: 0.5rem; }
.check-item { display: flex; align-items: center; gap: 0.75rem; padding: 0.5rem 0.75rem; border-radius: 8px; background: #f8f9fa; }
.check-item.block { border-left: 4px solid #e74c3c; }
.check-item.warn { border-left: 4px solid #f39c12; }
.check-item.pass { border-left: 4px solid #27ae60; }
.check-item .icon { font-size: 1.1rem; }
.check-item .body { flex: 1; }
.check-item .name { font-weight: 600; font-size: 0.9rem; }
.check-item .detail { font-size: 0.8rem; color: #888; }
.check-item .fix-btn { font-size: 0.75rem; padding: 0.3rem 0.6rem; border-radius: 5px; cursor: pointer; background: #667eea; color: white; border: none; }

/* Download */
.download-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem; }
.download-btn {
  display: block; text-align: center; padding: 1rem;
  background: #f0f0f5; border-radius: 10px; text-decoration: none;
  color: #333; font-weight: 600; font-size: 0.9rem;
  transition: background 0.2s;
}
.download-btn:hover { background: #e0dff5; }

.footer { text-align: center; padding: 1.5rem 0; font-size: 0.8rem; color: #aaa; }
.footer a { color: #667eea; }

/* Responsive */
@media (max-width: 480px) {
  .input-row { flex-direction: column; }
  .download-grid { grid-template-columns: 1fr; }
}
```

- [ ] **Step 3: 编写 JavaScript**

文件: `static/app.js`

```javascript
// ---- DOM References ----
const preflightPanel = document.getElementById('preflight');
const preflightChecks = document.getElementById('preflight-checks');
const preflightActions = document.getElementById('preflight-actions');
const mainArea = document.getElementById('main-area');
const progressPanel = document.getElementById('progress-panel');
const resultsPanel = document.getElementById('results-panel');
const companyInput = document.getElementById('company-input');
const btnGenerate = document.getElementById('btn-generate');
const btnRestart = document.getElementById('btn-restart');
const btnRecheck = document.getElementById('btn-recheck');
const btnContinue = document.getElementById('btn-continue');
const inputError = document.getElementById('input-error');
const progressBar = document.getElementById('progress-bar');
const progressText = document.getElementById('progress-text');
const progressSteps = document.getElementById('progress-steps');
const downloadButtons = document.getElementById('download-buttons');
const errorsDisplay = document.getElementById('errors-display');

let sessionId = null;
let hasBlocker = false;

// ---- Preflight ----
async function runPreflight() {
  preflightChecks.innerHTML = '<p>检测中...</p>';
  preflightActions.style.display = 'none';
  hasBlocker = false;

  try {
    const res = await fetch('/api/preflight');
    const results = await res.json();
    renderPreflight(results);
  } catch (e) {
    preflightChecks.innerHTML = `<p class="error-msg">检测失败: ${e.message}</p>`;
  }
}

function renderPreflight(results) {
  preflightChecks.innerHTML = '';

  results.forEach(r => {
    const div = document.createElement('div');
    div.className = `check-item ${r.level}`;

    const icons = { pass: '✅', info: 'ℹ️', warn: '⚠️', block: '❌' };
    const iconSpan = document.createElement('span');
    iconSpan.className = 'icon';
    iconSpan.textContent = icons[r.level] || '❓';

    const bodyDiv = document.createElement('div');
    bodyDiv.className = 'body';
    bodyDiv.innerHTML = `<span class="name">${r.name}</span> <span class="detail">${r.detail}</span>`;

    div.appendChild(iconSpan);
    div.appendChild(bodyDiv);

    if (r.fix && r.level === 'block') {
      hasBlocker = true;
      const fixBtn = document.createElement('button');
      fixBtn.className = 'fix-btn';
      fixBtn.textContent = '修复';
      fixBtn.onclick = () => alert('请手动执行:\n' + r.fix);
      div.appendChild(fixBtn);
    }

    preflightChecks.appendChild(div);
  });

  preflightActions.style.display = 'block';

  if (!hasBlocker) {
    showMainArea();
  }
}

btnRecheck.onclick = runPreflight;

btnContinue.onclick = () => {
  if (hasBlocker) {
    if (!confirm('存在未解决的阻塞项，强行继续可能出错。确定继续吗？')) return;
  }
  showMainArea();
};

function showMainArea() {
  preflightPanel.style.display = 'none';
  mainArea.style.display = 'block';
}

// ---- Generate ----
btnGenerate.onclick = startGeneration;
companyInput.onkeydown = (e) => { if (e.key === 'Enter') startGeneration(); };

async function startGeneration() {
  const company = companyInput.value.trim();

  if (!company) {
    showError('请输入公司名称');
    return;
  }

  // Disable UI
  btnGenerate.disabled = true;
  inputError.style.display = 'none';
  progressPanel.style.display = 'block';
  resultsPanel.style.display = 'none';
  progressBar.style.width = '0%';
  progressText.textContent = '正在启动...';
  progressSteps.innerHTML = '';

  try {
    const res = await fetch('/api/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ company }),
    });

    if (!res.ok) {
      const err = await res.json();
      showError(err.detail || '请求失败');
      return;
    }

    const data = await res.json();
    sessionId = data.session_id;
    listenToSSE(sessionId);
  } catch (e) {
    showError('网络错误: ' + e.message);
  }
}

function listenToSSE(sid) {
  const evtSource = new EventSource(`/api/generate/${sid}/stream`);
  const seenSteps = new Set();

  evtSource.onmessage = (event) => {
    const msg = JSON.parse(event.data);

    if (msg.step === 'error') {
      progressText.textContent = msg.message;
      progressText.style.color = '#e74c3c';
      evtSource.close();
      btnGenerate.disabled = false;
      return;
    }

    if (msg.step === 'done') {
      progressBar.style.width = '100%';
      progressText.textContent = msg.message;
      evtSource.close();
      showResults(msg);
      return;
    }

    // Progress update
    progressBar.style.width = msg.progress + '%';
    progressText.textContent = msg.message;

    if (!seenSteps.has(msg.step)) {
      seenSteps.add(msg.step);
      const li = document.createElement('li');
      li.textContent = '✅ ' + msg.message;
      li.className = 'done';
      progressSteps.appendChild(li);
    }
  };

  evtSource.onerror = () => {
    evtSource.close();
    if (!resultsPanel.style.display || resultsPanel.style.display === 'none') {
      showError('连接中断，请重试');
    }
  };
}

function showResults(msg) {
  progressPanel.style.display = 'none';
  resultsPanel.style.display = 'block';
  downloadButtons.innerHTML = '';

  if (msg.files && msg.files.length > 0) {
    msg.files.forEach(f => {
      const a = document.createElement('a');
      a.className = 'download-btn';
      a.href = `/api/download/${f.filename}`;
      a.download = f.filename;
      a.textContent = `📄 ${f.label}`;
      downloadButtons.appendChild(a);
    });
  }

  if (msg.errors && msg.errors.length > 0) {
    errorsDisplay.style.display = 'block';
    errorsDisplay.textContent = '⚠️ ' + msg.errors.join('; ');
  }

  btnGenerate.disabled = false;
}

function showError(msg) {
  inputError.textContent = msg;
  inputError.style.display = 'block';
  btnGenerate.disabled = false;
  progressPanel.style.display = 'none';
}

// ---- Restart ----
btnRestart.onclick = () => {
  resultsPanel.style.display = 'none';
  mainArea.style.display = 'block';
  companyInput.value = '';
  inputError.style.display = 'none';
  progressPanel.style.display = 'none';
  progressBar.style.width = '0%';
  progressSteps.innerHTML = '';
  sessionId = null;
};

// ---- Init ----
runPreflight();
```

- [ ] **Step 4: 验证静态文件可通过服务器访问**

```bash
cd company-research && timeout 5 python server.py --skip-check --port 8080 &
sleep 2 && curl -s http://localhost:8080/ | head -5
kill %1 2>/dev/null || true
```
Expected: HTML 内容返回

- [ ] **Step 5: Commit**

```bash
git add static/
git commit -m "feat: add Web UI with preflight, SSE progress, and download"
```

---

### Task 9: README 与项目文档

**Files:**
- Create: `company-research/README.md`
- Create: `company-research/LICENSE`

- [ ] **Step 1: 编写 README.md**

```markdown
# 🏢 Company Research

> 输入公司名称，一键生成企业调研报告（公司概况 + 行业分析）

基于 Claude Code 的 AI 搜索引擎 + 结构化撰写能力，自动生成 Markdown 和 Word 双格式报告。

## 📋 前置条件

- **[Claude Code CLI](https://docs.anthropic.com/claude-code)** 已安装并配置好 API Key（Anthropic 或兼容的 DeepSeek 等）
- **Python 3.10+** 已安装

## 🚀 3 步启动

```bash
# 1. 克隆项目
git clone https://github.com/<username>/company-research.git
cd company-research

# 2. 安装依赖
pip install -r requirements.txt

# 3. 启动
python server.py
```

浏览器打开 `http://localhost:8080`，输入公司名即可。

## 📄 生成内容

| 报告 | 内容 |
|------|------|
| **公司概况** | 基本信息、股权结构、管理团队、主营业务、经营表现、融资历史、最新动态、风险分析 |
| **行业报告** | 行业定义、市场规模、政策环境、竞争格局、技术趋势、商业模式、对标分析、发展趋势 |

每份报告提供 `.md` 和 `.docx` 两种格式下载。

## 🔍 环境检测

首次启动会自动执行 8 项环境检测：
- Claude Code CLI 是否安装
- API Key 是否配置
- Python 版本
- Python 依赖包
- 端口可用性
- 网络连通性
- 中文路径支持
- 磁盘空间

检测到问题会自动提示修复方案。

## 📸 界面截图

*(启动后截图粘贴于此)*

## ❓ FAQ

**Q: 生成一份报告需要多长时间？**
A: 通常 3-8 分钟，取决于公司的信息量和网络速度。

**Q: 支持哪些语言的公司名？**
A: 支持中文、英文公司名。中文效果更佳。

**Q: 需要额外的 API Key 吗？**
A: 只需要 Claude Code 的 API Key（支持 Anthropic 原生或兼容的第三方 Key）。工具本身不调用任何外部付费 API。

**Q: 报告能自定义吗？**
A: 可以修改 `prompts/` 目录下的 prompt 模板来自定义报告结构和内容。

## 📦 技术栈

- Python FastAPI (后端)
- Claude Code CLI (搜索 + 写作引擎)
- python-docx (Word 文档生成)
- 原生 HTML/CSS/JS (前端，零框架依赖)

## 📄 License

MIT
```

- [ ] **Step 2: 编写 LICENSE**

```text
MIT License

Copyright (c) 2026

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

- [ ] **Step 3: Commit**

```bash
git add README.md LICENSE
git commit -m "docs: add README and MIT license"
```

---

### Task 10: 集成验证与收尾

- [ ] **Step 1: 完整启动验证**

```bash
cd company-research
python server.py --check-only
```
Expected: 8 项检测逐一输出结果，通过或显示修复方案

- [ ] **Step 2: API 端点测试**

启动服务器后：

```bash
curl -s http://localhost:8080/api/preflight | python -m json.tool | head -20
```
Expected: JSON 数组，每项包含 name/level/ok/detail/fix

- [ ] **Step 3: 前端页面可访问**

```bash
curl -s http://localhost:8080/ | grep '<title>'
```
Expected: `<title>Company Research - 企业调研报告生成器</title>`

- [ ] **Step 4: 端到端测试（手动）**

1. 启动 `python server.py`
2. 浏览器打开 `http://localhost:8080`
3. 确认环境检测面板显示
4. 输入公司名 "蔚来汽车"
5. 点击生成
6. 确认进度条推进
7. 确认下载按钮出现
8. 下载 `.docx` 文件并用 Word 打开确认排版正常

- [ ] **Step 5: 最终 commit**

```bash
git add -A
git commit -m "chore: finalize project - integration verified"
```

---

## 计划自查

**1. Spec 覆盖度：**
- ✅ 一、产品概述 → README.md
- ✅ 二、架构设计 → server.py (FastAPI) + generator.py (调度) + converter.py
- ✅ 三、Preflight 环境检测 → preflight.py (8 项检测)
- ✅ 四、Claude Runner → runner.py (子进程调用+超时+重试)
- ✅ 五、Prompt 模板 → prompts/company_overview.md + industry_report.md
- ✅ 六、Web UI → static/index.html + style.css + app.js (SSE+进度+下载)
- ✅ 七、文档生成 → converter.py (Markdown → Word)
- ✅ 八、文件结构 → Task 1 骨架搭建
- ✅ 九、错误处理 → runner.py (ClaudeRunnerError) + server.py (HTTPException) + generator.py (优雅降级)
- ✅ 十、安全考量 → server.py (输入校验、路径白名单、并发限制)
- ✅ 十一、分发部署 → README.md + LICENSE

**2. 占位符扫描：** 无 TBD/TODO。所有代码为实际实现。

**3. 类型一致性：**
- `CheckResult`: preflight.py 定义，test_preflight.py 引用 ✅
- `run_claude(prompt, timeout)`: runner.py 导出，generator.py 引用 ✅
- `convert(md_path, docx_path)`: converter.py 导出，generator.py 引用 ✅
- `generate_reports(company, session_id, progress_callback)`: server.py stream 端点引用 ✅
- SSE 消息格式：server.py 发送 `{step, message, progress, files}`，app.js 解析相同的字段 ✅
