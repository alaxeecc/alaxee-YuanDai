"""她能读文档（documents.py）：Word / Excel / PPT / PDF 转成文字；read_file、search_files 能用；他在对话里发文件。"""
from __future__ import annotations

import base64
import json
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai.agent import Agent, plain_context
from yuandai.config import load_settings
from yuandai.documents import DocError, attach_block, extract, find_saved, read_attached, safe_name, save_file
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry

CT = '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'
RELNS = "http://schemas.openxmlformats.org/package/2006/relationships"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _zip(path, parts: dict[str, str]):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", CT)
        for name, text in parts.items():
            z.writestr(name, text)
    return path


def _rels(*items):
    body = "".join(f'<Relationship Id="{i}" Type="{RT}/{t}" Target="{target}"/>' for i, t, target in items)
    return f'<Relationships xmlns="{RELNS}">{body}</Relationships>'


def make_docx(path):
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def p(text, style="", num=False):
        ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:numPr><w:numId w:val=\"1\"/></w:numPr>" if num else "")
        return f'<w:p><w:pPr>{ppr}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>'
    cell = lambda t: f"<w:tc><w:p><w:r><w:t>{t}</w:t></w:r></w:p></w:tc>"  # noqa: E731
    body = (p("租房合同", "Heading1") + p("第一条 租金每月 4500 元，押一付三。") + p("押金在退房后 7 日内退还", num=True)
            + "<w:p/>" + f"<w:tbl><w:tr>{cell('项目')}{cell('金额')}</w:tr><w:tr>{cell('违约金')}{cell('两个月租金')}</w:tr></w:tbl>"
            + p("第二条 违约责任见上表。"))
    return _zip(path, {"word/document.xml": f'<w:document {W}><w:body>{body}</w:body></w:document>'})


def make_xlsx(path):
    S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    R = f'xmlns:r="{RT}"'
    wb = f'<workbook {S} {R}><sheets><sheet name="开销" sheetId="1" r:id="rId1"/><sheet name="空表" sheetId="2" r:id="rId2"/></sheets></workbook>'
    shared = f'<sst {S}><si><t>日期</t></si><si><t>项目</t></si><si><t>金额</t></si><si><r><t>午</t></r><r><t>饭</t></r></si></sst>'
    styles = (f'<styleSheet {S}><numFmts><numFmt numFmtId="164" formatCode="yyyy&quot;年&quot;m&quot;月&quot;d&quot;日&quot;"/>'
              '</numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="2"/></cellXfs></styleSheet>')
    sheet1 = (f'<worksheet {S}><sheetData>'
              '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
              '<row r="2"><c r="A2" s="1"><v>46353</v></c><c r="B2" t="s"><v>3</v></c><c r="C2" s="3"><v>32.5</v></c></row>'
              '<row r="3"><c r="A3" s="2"><v>46354</v></c><c r="B3" t="inlineStr"><is><t>打车</t></is></c><c r="D3"><v>18</v></c></row>'
              '<row r="4"><c r="C4" t="b"><v>1</v></c></row>'
              '</sheetData></worksheet>')
    sheet2 = f'<worksheet {S}><sheetData/></worksheet>'
    return _zip(path, {"xl/workbook.xml": wb, "xl/_rels/workbook.xml.rels": _rels(("rId1", "worksheet", "worksheets/sheet1.xml"),
                                                                                 ("rId2", "worksheet", "worksheets/sheet2.xml")),
                       "xl/sharedStrings.xml": shared, "xl/styles.xml": styles,
                       "xl/worksheets/sheet1.xml": sheet1, "xl/worksheets/sheet2.xml": sheet2})


def make_pptx(path):
    NS = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" ' f'xmlns:r="{RT}"')

    def slide(*texts):
        ps = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in texts)
        return f"<p:sld {NS}><p:cSld><p:spTree><p:sp><p:txBody>{ps}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    pres = f'<p:presentation {NS}><p:sldIdLst><p:sldId id="257" r:id="rId3"/><p:sldId id="256" r:id="rId2"/></p:sldIdLst></p:presentation>'
    return _zip(path, {
        "ppt/presentation.xml": pres,
        "ppt/_rels/presentation.xml.rels": _rels(("rId2", "slide", "slides/slide1.xml"), ("rId3", "slide", "slides/slide2.xml")),
        "ppt/slides/slide1.xml": slide("第二季度复盘", "收入增长 12%"),
        "ppt/slides/slide2.xml": slide("目录"),
        "ppt/slides/_rels/slide1.xml.rels": _rels(("rId1", "notesSlide", "../notesSlides/notesSlide1.xml")),
        "ppt/notesSlides/notesSlide1.xml": slide("这里强调一下华东区", "1"),
    })


def make_pdf(path, pages=("Hello Yuandai, page one.", "Rent is 4500 per month.")):
    """手写一个最小的 PDF（Helvetica 英文），pypdf 能抽出文字。"""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objs.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objs)} 0 R "
                    f"/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        body = o if isinstance(o, bytes) else o.encode()
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
    return path


def test_word_excel_ppt_pdf_become_text(tmp_path):
    d = extract(make_docx(tmp_path / "合同.docx"))
    assert d.kind == "Word 文档" and d.text.splitlines()[0] == "# 租房合同"
    assert "- 押金在退房后 7 日内退还" in d.text and "| 违约金 | 两个月租金 |" in d.text
    assert d.text.index("第一条") < d.text.index("| 项目") < d.text.index("第二条")      # 段落和表格按原来的顺序

    x = extract(make_xlsx(tmp_path / "开销.xlsx"))
    assert x.units == 2 and "## 工作表：开销（4 行有内容）" in x.text and "## 工作表：空表（0 行有内容）" in x.text
    assert "1: 日期 | 项目 | 金额" in x.text
    assert "2: 2026-11-27 | 午饭 | 32.5" in x.text                  # 日期格式的格子写成日期；富文本拼起来
    assert "3: 2026-11-28 | 打车 |  | 18" in x.text                  # 自定义日期格式；空格子留位置
    assert "4:  |  | TRUE" in x.text

    s = extract(make_pptx(tmp_path / "复盘.pptx"))
    assert s.units == 2
    lines = s.text.splitlines()
    assert lines[0] == "--- 第 1 张幻灯片 ---" and lines[1] == "目录"            # 按放映顺序，不按文件名
    assert "第二季度复盘" in s.text and "（备注）这里强调一下华东区" in s.text

    pdf = extract(make_pdf(tmp_path / "a.pdf"))
    assert pdf.kind == "PDF" and pdf.units == 2 and "--- 第 2 页 ---" in pdf.text and "Rent is 4500" in pdf.text
    assert "2 页" in pdf.summary()


def test_what_cannot_be_read_is_said_plainly(tmp_path):
    (tmp_path / "old.doc").write_bytes(b"\xd0\xcf\x11\xe0 old word")
    with pytest.raises(DocError, match="另存为 .docx"):
        extract(tmp_path / "old.doc")
    (tmp_path / "bad.docx").write_bytes(b"not a zip")
    with pytest.raises(DocError, match="坏了"):
        extract(tmp_path / "bad.docx")
    scan = extract(make_pdf(tmp_path / "scan.pdf", pages=("", "", "")))
    assert "扫描" in scan.note


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    (tmp_path / "work").mkdir()
    cfg.write_text(f"working_dir: {tmp_path / 'work'}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def test_tools_read_and_search_documents(settings):
    work = settings.working_dir
    make_docx(work / "合同.docx")
    (work / "资料").mkdir()
    make_xlsx(work / "资料" / "开销.xlsx")
    tools = ToolRegistry(settings)
    out = tools.call("read_file", {"path": "合同.docx"})
    assert out.startswith("（Word 文档，") and "│ # 租房合同" in out
    out = tools.call("read_file", {"path": "合同.docx", "start_line": 3, "max_lines": 1})
    assert "    3│ - 押金" in out and "已显示 3-3" in out
    hits = tools.call("search_files", {"pattern": "打车"})
    assert "开销.xlsx:" in hits and "打车" in hits
    assert "合同.docx:" in tools.call("search_files", {"pattern": "违约金"})
    # 写 Word 只会写出打不开的文件：拦下来，告诉她该怎么办
    assert tools.call("write_file", {"path": "新.docx", "content": "你好"}).startswith("错误")
    assert not (work / "新.docx").exists()
    (work / "旧.xls").write_bytes(b"\xd0\xcf\x11\xe0")
    assert "另存为 .xlsx" in tools.call("read_file", {"path": "旧.xls"})


def test_received_files_are_readable_but_nothing_else_outside(settings, tmp_path):
    box = settings.data_dir / "files"
    rel = save_file(make_docx(tmp_path / "x.docx").read_bytes(), "合同.docx", box)
    assert rel.endswith("/合同.docx") and save_file(b"1", "合同.docx", box).endswith("/合同 (2).docx")
    path = find_saved(rel, box)
    tools = ToolRegistry(settings)
    assert "租房合同" in tools.call("read_file", {"path": str(path)})
    assert "租房合同" in tools.call("search_files", {"pattern": "租房", "path": str(path.parent)})
    secret = tmp_path / "secret.txt"
    secret.write_text("别看", encoding="utf-8")
    assert "不允许" in tools.call("read_file", {"path": str(secret)})
    assert "不允许" in tools.call("write_file", {"path": str(path.parent / "x.txt"), "content": "x"})   # 只能读
    # 路径安全
    assert find_saved("../secret.txt", box) is None and find_saved("2026-01-01/../../secret.txt", box) is None
    assert safe_name("..\\..\\a:b?.pdf") == "a_b_.pdf" and safe_name("") == "文件"


def test_she_reads_attached_files_before_answering(settings, tmp_path):
    box = settings.data_dir / "files"
    doc = find_saved(save_file(make_docx(tmp_path / "x.docx").read_bytes(), "合同.docx", box), box)
    long_txt = find_saved(save_file(("很长的一行字\n" * 3000).encode(), "长.txt", box), box)
    exe = find_saved(save_file(b"MZ\x00\x00binary", "a.exe", box), box)
    llm = MockLLM([{"role": "assistant", "content": "押一付三，违约金是两个月租金。"},
                   {"role": "assistant", "content": "第二条说违约责任见表。"}])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    steps = []
    r = agent.chat("帮我看看这份合同", files=[str(doc), str(long_txt), str(exe)], on_step=steps.append)
    assert r.ok
    sent = llm.calls[0][-1]["content"]
    assert sent.startswith("帮我看看这份合同\n\n〔他随这句话发来的文件")
    assert "合同.docx（Word 文档，" in sent and "全文：\n# 租房合同" in sent and "| 违约金 | 两个月租金 |" in sent
    assert "长.txt（文本文件" in sent and "这里只有开头" in sent and sent.count("很长的一行字") < 500
    assert "a.exe" in sent and "读不了" in sent
    assert [s.data["state"] for s in steps if s.kind == "attach"] == ["reading", "done"] * 3
    user = agent.history[0]
    assert [f["name"] for f in user["files"]] == ["合同.docx", "长.txt", "a.exe"] and "text" not in user["files"][0]
    agent.log_turn("帮我看看这份合同", r.answer, r)
    rec = json.loads(settings.chat_log.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["files"][0].startswith("合同.docx（Word 文档")
    # 下一句：以前的话里只说是什么、在哪（全文不再塞进上下文），要用再读
    agent.chat("第二条说的啥")
    ctx = llm.calls[1]
    earlier = next(m["content"] for m in ctx[1:-1] if m["role"] == "user")
    assert str(doc) in earlier and "read_file" in earlier and "租房合同" not in earlier
    assert "〔他随这句话" not in ctx[-1]["content"]
    assert attach_block([]) == "" and "合同.docx" in plain_context(agent.history)[0]["content"]
    assert read_attached(doc)["summary"].startswith("Word 文档")


@pytest.fixture
def env(tmp_path):
    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    client = TestClient(create_app(state, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                        base_url="http://127.0.0.1:8765")
    client.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                       "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                       "working_dir": str(work), "temperature": 0.3, "permissions": {"allow_shell": False}})
    return {"client": client, "state": state}


def test_web_upload_then_chat_with_file(env, tmp_path):
    c, st = env["client"], env["state"]
    data = make_xlsx(tmp_path / "x.xlsx").read_bytes()
    r = c.post("/api/files", json={"name": "C:\\fake\\十一月开销.xlsx",
                                   "data": "data:application/octet-stream;base64," + base64.b64encode(data).decode()})
    assert r.status_code == 200
    up = r.json()
    assert up["name"] == "十一月开销.xlsx" and up["path"].endswith("/十一月开销.xlsx")
    assert c.get(f"/api/files/{up['path']}").content == data
    assert c.get("/api/files/../config.yaml").status_code == 404
    st.agent.llm = MockLLM([{"role": "assistant", "content": "午饭 32.5，打车 18。"}])
    with c.stream("POST", "/api/chat", json={"message": "", "files": [up["path"]]}) as resp:
        assert resp.status_code == 200
        events = [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ")]
    assert [e["state"] for e in events if e["type"] == "attach"] == ["reading", "done"]
    assert events[-1]["ok"] is True
    sent = st.agent.llm.calls[0][-1]["content"]
    assert sent.startswith("（发来文件：十一月开销.xlsx）") and "2: 2026-11-27 | 午饭 | 32.5" in sent
    hist = c.get("/api/history").json()["messages"]
    assert hist[0]["files"][0]["name"] == "十一月开销.xlsx"
    assert c.post("/api/chat", json={"message": "看", "files": ["2026-01-01/没有.pdf"]}).status_code == 400
