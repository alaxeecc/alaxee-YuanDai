"""她能做文档（doc_writer.py）：Markdown → Word / Excel，写完读回来核对；make_document 工具；检查员核对生成的文件。"""
from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from yuandai.config import load_settings
from yuandai.doc_writer import _sheet_names, cell_value, write_docx, write_xlsx, xlsx_sheets
from yuandai.documents import extract
from yuandai.tools import ToolRegistry
from yuandai.verify import objective_checks

REPORT = """# 十一月工作总结

## 一、完成的事
本月完成了 **三个功能**，详见 [项目页](https://example.com)，代码在 `yuandai/`。

1. 读文档
2. 收文件
   - 拖进来也行
3. 心情

- 圆点一
- 圆点二

再来一个编号：

1. 重新从一开始
2. 第二项

| 功能 | 用时（天） | 完成度 |
|---|---:|---|
| 读文档 | 2 | 100% |
| 管道\\|符号 | 1.5 | 90% |

> 引用一句话

```
print("hello")
```

---
2026.11.28 写于上海
"""


def _well_formed(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.endswith((".xml", ".rels")):
                ET.fromstring(z.read(name))          # 每个部分都是合法的 XML
        return z.namelist()


def test_word_from_markdown_reads_back(tmp_path):
    p = tmp_path / "总结.docx"
    write_docx(p, REPORT)
    names = _well_formed(p)
    assert {"[Content_Types].xml", "word/document.xml", "word/styles.xml", "word/numbering.xml"} <= set(names)
    text = extract(p).text
    lines = text.splitlines()
    assert lines[0] == "# 十一月工作总结" and lines[1] == "## 一、完成的事"
    assert "本月完成了 三个功能，详见 项目页（https://example.com），代码在 yuandai/。" in text   # 标记去掉了
    assert "1. 读文档\n2. 收文件\n  - 拖进来也行\n3. 心情\n- 圆点一\n- 圆点二" in text          # 编号、缩进的小项接着编
    assert "1. 重新从一开始\n2. 第二项" in text                                                # 新的编号列表从 1 开始
    assert "| 功能 | 用时（天） | 完成度 |" in text and "| 管道|符号 | 1.5 | 90% |" in text
    assert "引用一句话" in text and 'print("hello")' in text and "2026.11.28 写于上海" in text  # 年份开头不当编号
    xml = zipfile.ZipFile(p).read("word/document.xml").decode()
    assert 'w:val="Title"' in xml and 'w:val="Quote"' in xml and 'w:val="Code"' in xml and "<w:tblHeader/>" in xml
    assert xml.count("<w:startOverride") == 0 and zipfile.ZipFile(p).read("word/numbering.xml").decode().count("<w:startOverride") == 2


def test_excel_values_and_sheets(tmp_path):
    assert cell_value("32.5") == ("n", "32.5", 5)
    assert cell_value("1,280") == ("n", "1280", 6)
    assert cell_value("00123")[0] == "s" and cell_value("110101199001011234")[0] == "s"   # 编号、身份证号照旧当文字
    assert cell_value("12%") == ("n", "0.12", 8) and cell_value("3.5%")[2] == 3
    assert cell_value("2026-11-28") == ("n", "46354", 2) and cell_value("2026年1月5日")[2] == 2
    assert cell_value("2026-02-30")[0] == "s"
    assert cell_value("=SUM(C2:C3)") == ("f", "SUM(C2:C3)", 5) and cell_value("") == ("", "", 0)
    assert _sheet_names(["开销", "开销", "a/b*c", ""]) == ["开销", "开销 (2)", "a_b_c", "Sheet4"]
    p = tmp_path / "账.xlsx"
    n = write_xlsx(p, """## 开销
| 日期 | 项目 | 金额 | 占比 |
|---|---|---|---|
| 2026-11-27 | **午饭** | 32.5 | 12% |
| 2026-11-28 | 打车 | 18 | 3.5% |
|  | 合计 | =SUM(C2:C3) |  |

| x | y |
|--|--|
| 1 | 2 |
""")
    assert n == 2
    _well_formed(p)
    text = extract(p).text
    assert "## 工作表：开销（4 行有内容）" in text and "## 工作表：Sheet2" in text
    assert "2: 2026-11-27 | 午饭 | 32.5 | 12%" in text and "3: 2026-11-28 | 打车 | 18 | 3.5%" in text
    assert "4:  | 合计 | =SUM(C2:C3)" in text
    sheet = zipfile.ZipFile(p).read("xl/worksheets/sheet1.xml").decode()
    assert 'state="frozen"' in sheet and "<f>SUM(C2:C3)</f>" in sheet and 'customWidth="1"' in sheet
    assert 'fullCalcOnLoad="1"' in zipfile.ZipFile(p).read("xl/workbook.xml").decode()      # 打开时 Excel 自己算公式
    # 不是表格：按 CSV / TSV 读
    assert xlsx_sheets("姓名,年龄\n小明,12\n") == [("", [["姓名", "年龄"], ["小明", "12"]])]
    assert xlsx_sheets("a\tb\n1\t2") == [("", [["a", "b"], ["1", "2"]])]
    with pytest.raises(ValueError):
        write_xlsx(tmp_path / "空.xlsx", "   ")


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    (tmp_path / "work").mkdir()
    cfg.write_text(f"working_dir: {tmp_path / 'work'}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def test_make_document_tool(settings, tmp_path):
    tools = ToolRegistry(settings)
    out = tools.call("make_document", {"path": "报告/总结.docx", "content": REPORT})
    assert out.startswith("已生成 ") and "（Word 文档，" in out and "# 十一月工作总结" in out
    assert (settings.working_dir / "报告" / "总结.docx").is_file()
    # 不悄悄覆盖；明确说覆盖才覆盖
    assert "已经有 总结.docx" in tools.call("make_document", {"path": "报告/总结.docx", "content": "# 新的"})
    assert "# 新的" in tools.call("make_document", {"path": "报告/总结.docx", "content": "# 新的", "overwrite": True})
    out = tools.call("make_document", {"path": "账.xlsx", "content": "| a | b |\n|--|--|\n| 1 | 2 |"})
    assert "（Excel 表格，1 个工作表" in out and "2: 1 | 2" in out
    assert tools.call("make_document", {"path": "a.pptx", "content": "x"}).startswith("错误")
    assert tools.call("make_document", {"path": "b.docx", "content": "  "}).startswith("错误")
    assert tools.call("make_document", {"path": "c.xlsx", "content": " \n "}).startswith("错误")
    assert not (settings.working_dir / "c.xlsx").exists() and not list(settings.working_dir.glob("*.tmp"))
    assert "不允许" in tools.call("make_document", {"path": str(tmp_path / "外面.docx"), "content": "x"})
    assert "make_document" in tools.call("write_file", {"path": "d.docx", "content": "x"})
    # 检查员：生成的文件在、打得开
    trace = [{"name": "make_document", "args": {"path": "账.xlsx", "content": "…"}, "result": out}]
    checks = objective_checks(trace, settings.working_dir, read_only=lambda n: n == "read_file")
    assert checks[0]["ok"] is True and "Excel 表格" in checks[0]["detail"]
    (settings.working_dir / "账.xlsx").write_bytes(b"broken")
    assert objective_checks(trace, settings.working_dir)[0]["ok"] is False


def test_real_office_libraries_can_open_them(tmp_path):
    """装了 python-docx / openpyxl 时（不是必需的依赖）：用它们打开再核对一遍。"""
    docx = pytest.importorskip("docx")
    openpyxl = pytest.importorskip("openpyxl")
    write_docx(tmp_path / "a.docx", REPORT)
    d = docx.Document(str(tmp_path / "a.docx"))
    assert d.paragraphs[0].style.name == "Title" and len(d.tables) == 1
    write_xlsx(tmp_path / "a.xlsx", "| 日期 | 金额 |\n|--|--|\n| 2026-11-28 | 1,280 |")
    ws = openpyxl.load_workbook(str(tmp_path / "a.xlsx")).active
    assert ws["B2"].value == 1280 and ws.freeze_panes == "A2"
