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
        assert os.path.getsize(docx_path) > 1000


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
