"""她能做文档：Word（.docx）和 Excel（.xlsx）（2026-11-28）。

他常说“帮我整理成 Excel”“写一份 Word 的报告”。以前她只能写 .md / .csv（write_file 写 .docx 写出来打不开，已经拦下），
做 Word / Excel 得开着“允许运行命令”再用技能——默认是关的。这里用 Python 自带的 zip / XML 直接生成，不用装任何东西：

- Word：她写 Markdown——# 标题（1–6 级）、段落、- 列表、1. 编号列表（每个列表重新从 1 编）、| 表格 |（第一行是表头，加粗、底色、
  跨页重复）、**加粗**、*斜体*、`代码`、``` 代码块、> 引用、--- 分隔线、[文字](链接)。中文用微软雅黑，A4 纸。
- Excel：她写 Markdown 表格（“## 名字”放在表格前面就是工作表名，几个表格就几个工作表），不是表格就按 CSV 读。
  数字写成数字（能求和；0 开头的编号、超过 15 位的长数字照旧当文字，不会被改掉），12% 写成百分比，2026-11-28 写成日期，
  = 开头写成公式（打开时 Excel 自己算）；表头加粗、有底色、冻结；列宽按内容算（中文算两格）。
- 写完马上用 documents.extract 读回来，把读到的开头交给她核对（写错了她自己看得到）。
- 已有同名文件不覆盖，除非她明确说 overwrite（覆盖前该先问他）。
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import io
import os
import re
import stat
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

FORMATS = {".docx": "Word 文档", ".xlsx": "Excel 表格"}
MAX_CONTENT = 2_000_000

# ---------------------------------------------------------------- 公用
CT_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def _x(s: str) -> str:
    """XML 里的文字：转义，去掉 XML 不允许的控制字符。"""
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", str(s))
    return escape(s, {'"': "&quot;"})


def digest_stream(stream) -> str:
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(65536), b''):
        h.update(chunk)
    return h.hexdigest()


def matches_staged(tmp: Path, proof: dict) -> bool:
    """临时名可能已易主。先检查目录项，再核对实际打开的文件和读完后的目录项。"""
    def matches(info):
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_ino != 0
                and not (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                and [info.st_dev, info.st_ino] == proof['identity'] and info.st_size == proof['size'])

    if not matches(tmp.lstat()):
        return False

    def open_regular(path, flags):
        return os.open(path, flags | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))

    with open(tmp, 'rb', opener=open_regular) as stream:
        if not matches(os.fstat(stream.fileno())) or digest_stream(stream) != proof['digest']:
            return False
    return matches(tmp.lstat())


def publish_file(tmp: Path, path: Path, overwrite: bool, proof: dict) -> None:
    """首次写入和续办都在保存进度、检查权限之后核对原件，再做同目录改名。"""
    # 检查停止信号等外部回调应在调用前完成，核验后不再回调。
    if not matches_staged(tmp, proof):
        raise OSError('临时文档已变化，未写入目标文件。')
    if overwrite:
        tmp.replace(path)
    elif os.name == 'nt':
        tmp.rename(path)  # Windows rename 遇到已存在的目标抛 FileExistsError
    else:
        # 与批次物化一样，使用不替换目标的原子 rename。成功后临时名必定消失。
        import ctypes
        import errno
        libc = ctypes.CDLL(None, use_errno=True)
        src, dst = os.fsencode(tmp), os.fsencode(path)
        sys.audit('os.rename', str(tmp), str(path), -1, -1)
        if sys.platform.startswith('linux') and hasattr(libc, 'renameat2'):
            result = libc.renameat2(-100, src, -100, dst, 1)  # AT_FDCWD, RENAME_NOREPLACE
        elif sys.platform == 'darwin' and hasattr(libc, 'renamex_np'):
            result = libc.renamex_np(src, dst, 4)  # RENAME_EXCL
        else:
            raise OSError(errno.ENOTSUP, '当前系统不支持安全的不覆盖写入')
        if result != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(path))


def _pkg(path: Path, parts: dict[str, str], overwrite: bool) -> None:
    from .pulse import current
    # 停止后旧线程可能仍在收尾，不能与下一次写入共用临时文件。
    proof = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            with zipfile.ZipFile(f, 'w', zipfile.ZIP_DEFLATED) as z:
                for name, text in parts.items():
                    z.writestr(name, text)
            # 从创建时的句柄取凭据，不能按路径重新打开后再认领文件。
            f.seek(0)
            info = os.fstat(f.fileno())
            proof = {'staged': tmp.name, 'identity': [info.st_dev, info.st_ino],
                     'size': info.st_size, 'digest': digest_stream(f)}
        pulse = current()
        if pulse and pulse.publish_document:
            pulse.publish_document(tmp, path, proof)
        else:
            publish_file(tmp, path, overwrite, proof)
    except BaseException:
        # 成功改名已消耗临时名。出错或撤回时只清理仍可确认的本次文件。
        try:
            if proof is not None and matches_staged(tmp, proof):
                tmp.unlink()
        except OSError:
            pass  # 无法确认或清理时保留现场，原始错误交给调用方。
        raise


def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(s))


def _split_row(line: str) -> list[str]:
    """| a | b\\|c | → ["a", "b|c"]"""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells, cur, i = [], "", 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            cur += "|"
            i += 2
            continue
        if s[i] == "|":
            cells.append(cur.strip())
            cur = ""
        else:
            cur += s[i]
        i += 1
    cells.append(cur.strip())
    return cells


_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _is_table_start(lines: list[str], i: int) -> bool:
    return "|" in lines[i] and i + 1 < len(lines) and bool(_SEP.match(lines[i + 1])) and "|" in lines[i + 1] + lines[i]


def _table_at(lines: list[str], i: int) -> tuple[list[list[str]], int]:
    """从第 i 行起的 Markdown 表格 → (行, 下一行的位置)。"""
    rows = [_split_row(lines[i])]
    j = i + 2
    while j < len(lines) and "|" in lines[j] and lines[j].strip():
        rows.append(_split_row(lines[j]))
        j += 1
    n = max(len(r) for r in rows)
    return [r + [""] * (n - len(r)) for r in rows], j


# ---------------------------------------------------------------- Word
W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
FONT = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="微软雅黑" w:cs="Calibri"/>'
MONO = '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:eastAsia="微软雅黑" w:cs="Consolas"/>'

NUMBERED = r"^\d{1,3}(?:[.)]\s+|、\s*)"     # “1. ”“2) ”“3、”；“2026.11.28”这种不算
_INLINE = re.compile(r"(\*\*(.+?)\*\*|__(.+?)__|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)|(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w))")


def _runs(text: str, bold: bool = False) -> str:
    """一行 Markdown 里的加粗、斜体、代码、链接 → Word 的 run。"""
    out, pos = [], 0

    def run(t: str, b=False, i=False, mono=False) -> str:
        if not t:
            return ""
        rpr = (MONO if mono else "") + ("<w:b/><w:bCs/>" if b or bold else "") + ("<w:i/><w:iCs/>" if i else "") \
            + ('<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/>' if mono else "")
        return (f"<w:r>{'<w:rPr>' + rpr + '</w:rPr>' if rpr else ''}"
                f'<w:t xml:space="preserve">{_x(t)}</w:t></w:r>')
    for m in _INLINE.finditer(text):
        out.append(run(text[pos:m.start()]))
        if m.group(2) or m.group(3):
            out.append(run(m.group(2) or m.group(3), b=True))
        elif m.group(4):
            out.append(run(m.group(4), mono=True))
        elif m.group(5):
            out.append(run(m.group(5)) + run(f"（{m.group(6)}）"))
        elif m.group(7):
            out.append(run(m.group(7), i=True))
        pos = m.end()
    out.append(run(text[pos:]))
    return "".join(out)


def _p(runs: str, style: str = "", num: tuple[int, int] | None = None, border: bool = False,
       jc: str = "") -> str:
    ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") \
        + (f'<w:numPr><w:ilvl w:val="{num[1]}"/><w:numId w:val="{num[0]}"/></w:numPr>' if num else "") \
        + ('<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="BFBFBF"/></w:pBdr>' if border else "") \
        + (f'<w:jc w:val="{jc}"/>' if jc else "")
    return f"<w:p>{'<w:pPr>' + ppr + '</w:pPr>' if ppr else ''}{runs}</w:p>"


def _docx_table(rows: list[list[str]]) -> str:
    n = len(rows[0])
    widths = [max(4, min(40, max(_width(r[c]) for r in rows))) for c in range(n)]
    total = 9000                                           # A4 去掉页边距大约 9000 dxa
    cols = [max(600, int(total * w / sum(widths))) for w in widths]
    grid = "".join(f'<w:gridCol w:w="{c}"/>' for c in cols)
    trs = []
    for k, row in enumerate(rows):
        tcs = []
        for c, cell in enumerate(row):
            shade = '<w:shd w:val="clear" w:color="auto" w:fill="F8E1EC"/>' if k == 0 else ""
            tcs.append(f'<w:tc><w:tcPr><w:tcW w:w="{cols[c]}" w:type="dxa"/>{shade}</w:tcPr>'
                       + _p(_runs(cell, bold=k == 0), style="TableText") + "</w:tc>")
        trs.append(f"<w:tr>{'<w:trPr><w:tblHeader/></w:trPr>' if k == 0 else ''}{''.join(tcs)}</w:tr>")
    return ('<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="0" w:type="auto"/>'
            '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="1" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/>'
            f"</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{''.join(trs)}</w:tbl>")


def docx_body(markdown: str) -> tuple[str, list[int]]:
    """Markdown → document.xml 的 body 内容，以及编号列表用到的 numId（每个编号列表一个，重新从 1 编）。"""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    numbered: list[int] = []
    current_num = 0                   # 正在写的编号列表的 numId（空行或别的段落打断后重新开始）
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                out.append(_p(_runs_code(lines[j]), style="Code"))
                j += 1
            i, current_num = j + 1, 0
            continue
        if _is_table_start(lines, i):
            rows, i = _table_at(lines, i)
            out.append(_docx_table(rows))
            current_num = 0
            continue
        if not s:
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        indent = (len(line) - len(line.lstrip(" "))) // 2
        if m:
            level = len(m.group(1))
            out.append(_p(_runs(m.group(2).strip("# ")), style="Title" if level == 1 and not out else f"Heading{level}"))
            current_num = 0
        elif re.match(r"^([-*_])\1{2,}$", s.replace(" ", "")):
            out.append(_p("", border=True))
            current_num = 0
        elif re.match(r"^[-*+]\s+", s):
            out.append(_p(_runs(re.sub(r"^[-*+]\s+(\[[ xX]\]\s+)?", "", s)), style="ListParagraph",
                          num=(1, min(indent, 2))))
            if indent == 0:
                current_num = 0               # 顶格的圆点列表把编号列表打断了，后面的编号重新从 1 开始
        elif re.match(NUMBERED, s):
            if not current_num:               # 新的编号列表（中间只隔空行、缩进的小项时接着编）
                numbered.append(len(numbered) + 2)
                current_num = numbered[-1]
            out.append(_p(_runs(re.sub(NUMBERED, "", s)), style="ListParagraph", num=(current_num, min(indent, 2))))
        elif s.startswith(">"):
            out.append(_p(_runs(s.lstrip("> ")), style="Quote"))
            current_num = 0
        else:
            out.append(_p(_runs(s)))
            if indent == 0:
                current_num = 0
        i += 1
    if not out or out[-1].startswith("<w:tbl>"):
        out.append(_p(""))
    return "".join(out), numbered


def _runs_code(line: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{_x(line)}</w:t></w:r>' if line else ""


def _heading_style(level: int) -> str:
    size = {1: 32, 2: 28, 3: 26, 4: 24, 5: 22, 6: 22}[level]
    return (f'<w:style w:type="paragraph" w:styleId="Heading{level}"><w:name w:val="heading {level}"/>'
            '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/>'
            f'<w:pPr><w:keepNext/><w:keepLines/><w:spacing w:before="{240 if level <= 2 else 160}" w:after="120"/>'
            f'<w:outlineLvl w:val="{level - 1}"/></w:pPr>'
            f'<w:rPr><w:b/><w:bCs/><w:color w:val="{"8C2F5B" if level <= 2 else "404040"}"/>'
            f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr></w:style>')


STYLES = (CT_HEAD + f'<w:styles {W_NS}>'
          f'<w:docDefaults><w:rPrDefault><w:rPr>{FONT}<w:sz w:val="22"/><w:szCs w:val="22"/>'
          '<w:lang w:val="en-US" w:eastAsia="zh-CN"/></w:rPr></w:rPrDefault>'
          '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="312" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
          '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
          '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
          '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:after="240"/><w:jc w:val="center"/></w:pPr>'
          '<w:rPr><w:b/><w:bCs/><w:color w:val="8C2F5B"/><w:sz w:val="40"/><w:szCs w:val="40"/></w:rPr></w:style>'
          + "".join(_heading_style(k) for k in range(1, 7)) +
          '<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/>'
          '<w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:after="60"/></w:pPr></w:style>'
          '<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/>'
          '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:ind w:left="567"/></w:pPr>'
          '<w:rPr><w:i/><w:iCs/><w:color w:val="595959"/></w:rPr></w:style>'
          '<w:style w:type="paragraph" w:styleId="Code"><w:name w:val="Code"/><w:basedOn w:val="Normal"/>'
          '<w:pPr><w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
          f'<w:rPr>{MONO}<w:sz w:val="19"/><w:szCs w:val="19"/></w:rPr></w:style>'
          '<w:style w:type="paragraph" w:styleId="TableText"><w:name w:val="Table Text"/><w:basedOn w:val="Normal"/>'
          '<w:pPr><w:spacing w:before="40" w:after="40" w:line="264" w:lineRule="auto"/></w:pPr></w:style>'
          '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:uiPriority w:val="99"/>'
          '<w:semiHidden/><w:unhideWhenUsed/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar>'
          '<w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/>'
          '<w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
          '<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:basedOn w:val="TableNormal"/>'
          '<w:uiPriority w:val="59"/><w:tblPr><w:tblBorders>'
          + "".join(f'<w:{b} w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
                    for b in ("top", "left", "bottom", "right", "insideH", "insideV")) +
          '</w:tblBorders></w:tblPr></w:style></w:styles>')


def _numbering(numbered: list[int]) -> str:
    def lvls(fmt: str) -> str:
        out = []
        for k in range(3):
            text = ("•", "◦", "▪")[k] if fmt == "bullet" else f"%{k + 1}."
            out.append(f'<w:lvl w:ilvl="{k}"><w:start w:val="1"/><w:numFmt w:val="{fmt if fmt == "bullet" else ("decimal", "lowerLetter", "lowerRoman")[k]}"/>'
                       f'<w:lvlText w:val="{text}"/><w:lvlJc w:val="left"/>'
                       f'<w:pPr><w:ind w:left="{420 * (k + 1)}" w:hanging="420"/></w:pPr></w:lvl>')
        return "".join(out)
    nums = '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>' + "".join(
        f'<w:num w:numId="{n}"><w:abstractNumId w:val="1"/>'
        '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>' for n in numbered)
    return (CT_HEAD + f'<w:numbering {W_NS}>'
            f'<w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{lvls("bullet")}</w:abstractNum>'
            f'<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>{lvls("decimal")}</w:abstractNum>'
            f"{nums}</w:numbering>")


def write_docx(path: Path, markdown: str, *, overwrite: bool = True) -> None:
    body, numbered = docx_body(markdown)
    sect = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="851" w:footer="992" w:gutter="0"/>'
            "</w:sectPr>")
    _pkg(path, {
        "[Content_Types].xml": CT_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
        "</Types>",
        "_rels/.rels": CT_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>",
        "word/_rels/document.xml.rels": CT_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>'
        "</Relationships>",
        "word/document.xml": CT_HEAD + f"<w:document {W_NS}><w:body>{body}{sect}</w:body></w:document>",
        "word/styles.xml": STYLES,
        "word/numbering.xml": _numbering(numbered),
    }, overwrite)


# ---------------------------------------------------------------- Excel
S_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R_NS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
# 样式编号：0 默认；1 表头；2 日期；3 百分比（两位小数）；4 正文文字；5 数字；6 千分位整数；7 千分位小数；8 百分比（整数）
X_STYLES = (CT_HEAD + f'<styleSheet {S_NS}><numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>'
            '<fonts count="2"><font><sz val="11"/><name val="微软雅黑"/><family val="2"/></font>'
            '<font><b/><sz val="11"/><name val="微软雅黑"/><family val="2"/></font></fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FFF8E1EC"/><bgColor indexed="64"/></patternFill></fill></fills>'
            '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
            '<border><left style="thin"><color rgb="FFD9D9D9"/></left><right style="thin"><color rgb="FFD9D9D9"/></right>'
            '<top style="thin"><color rgb="FFD9D9D9"/></top><bottom style="thin"><color rgb="FFD9D9D9"/></bottom><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="9"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
            '<alignment vertical="center" wrapText="1"/></xf>'
            '<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
            '<xf numFmtId="10" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1">'
            '<alignment vertical="center" wrapText="1"/></xf>'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>'
            '<xf numFmtId="3" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
            '<xf numFmtId="4" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
            '<xf numFmtId="9" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/></cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')

_NUM = re.compile(r"^[-+]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$")
_PCT = re.compile(r"^[-+]?\d+(\.\d+)?%$")
_DATE = re.compile(r"^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?$")


def cell_value(text: str) -> tuple[str, str, int]:
    """格子里的文字 → (类型, 值, 样式)。类型：s 文字、n 数字、f 公式、空字符串表示空格子。"""
    s = str(text).strip()
    if not s:
        return "", "", 0
    if s.startswith("=") and len(s) > 1:
        return "f", s[1:], 5
    if _NUM.match(s):
        digits = s.lstrip("+-").replace(",", "")
        whole = digits.split(".")[0]
        if (len(whole) > 1 and whole.startswith("0")) or len(whole.replace(".", "")) > 15:
            return "s", s, 4                         # 0 开头的编号、身份证号这类：照旧当文字
        v = float(digits) * (-1 if s.startswith("-") else 1)
        style = (7 if "." in digits else 6) if "," in s else 5
        return "n", (str(int(v)) if v.is_integer() and "." not in digits else repr(v)), style
    if _PCT.match(s):
        return "n", repr(round(float(s[:-1]) / 100, 12)), 3 if "." in s else 8
    m = _DATE.match(s)
    if m:
        try:
            d = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return "n", str((d - _dt.date(1899, 12, 30)).days), 2
        except ValueError:
            pass
    return "s", s, 4


def _col(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _clean_text(s: str) -> str:
    """表格里 Markdown 的加粗、代码标记去掉（Excel 里留着 ** 很难看）。"""
    return re.sub(r"\*\*(.+?)\*\*|`([^`]+)`", lambda m: m.group(1) or m.group(2), s)


def xlsx_sheets(content: str) -> list[tuple[str, list[list[str]]]]:
    """Markdown 表格（前面的 ## 标题是工作表名）→ [(名字, 行)]；没有表格就按 CSV 读成一个工作表。"""
    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sheets, name, i = [], "", 0
    while i < len(lines):
        s = lines[i].strip()
        m = re.match(r"^#{1,6}\s+(.*)$", s)
        if m:
            name = m.group(1).strip("# ")
            i += 1
            continue
        if _is_table_start(lines, i):
            rows, i = _table_at(lines, i)
            sheets.append((name, [[_clean_text(c) for c in r] for r in rows]))
            name = ""
            continue
        i += 1
    if not sheets:
        text = content.strip()
        if not text:
            return []
        dialect = "excel-tab" if "\t" in text.split("\n")[0] else "excel"
        rows = [r for r in csv.reader(io.StringIO(text), dialect=dialect) if any(c.strip() for c in r)]
        if rows:
            n = max(len(r) for r in rows)
            sheets.append(("", [r + [""] * (n - len(r)) for r in rows]))
    return sheets


def _sheet_names(names: list[str]) -> list[str]:
    out = []
    for k, n in enumerate(names, 1):
        n = re.sub(r"[\[\]:*?/\\]", "_", n).strip("' ")[:31] or f"Sheet{k}"
        base, j = n, 2
        while n.lower() in (x.lower() for x in out):
            suffix = f" ({j})"
            n = base[:31 - len(suffix)] + suffix
            j += 1
        out.append(n)
    return out


def _sheet_xml(rows: list[list[str]]) -> str:
    n = max(len(r) for r in rows)
    widths = [min(60, max(6, max(_width(r[c]) if c < len(r) else 0 for r in rows) + 2)) for c in range(n)]
    cols = "".join(f'<col min="{c + 1}" max="{c + 1}" width="{w}" customWidth="1"/>' for c, w in enumerate(widths))
    xml_rows = []
    for k, row in enumerate(rows, 1):
        cells = []
        for c, text in enumerate(row, 1):
            kind, val, style = cell_value(text)
            ref = f"{_col(c)}{k}"
            if k == 1 and len(rows) > 1:
                kind, val, style = ("s", str(text).strip(), 1) if str(text).strip() else ("", "", 1)
            if not kind:
                if style == 1:
                    cells.append(f'<c r="{ref}" s="1"/>')
                continue
            if kind == "s":
                cells.append(f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{_x(val)}</t></is></c>')
            elif kind == "f":
                cells.append(f'<c r="{ref}" s="{style}"><f>{_x(val)}</f></c>')
            else:
                cells.append(f'<c r="{ref}" s="{style}"><v>{val}</v></c>')
        xml_rows.append(f'<row r="{k}">{"".join(cells)}</row>')
    frozen = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
              '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/></sheetView></sheetViews>') if len(rows) > 1 else \
        '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
    return (CT_HEAD + f'<worksheet {S_NS} {R_NS}><dimension ref="A1:{_col(n)}{len(rows)}"/>{frozen}'
            f'<sheetFormatPr defaultRowHeight="16.5"/><cols>{cols}</cols><sheetData>{"".join(xml_rows)}</sheetData>'
            '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/></worksheet>')


def write_xlsx(path: Path, content: str, *, overwrite: bool = True) -> int:
    sheets = [(n, r) for n, r in xlsx_sheets(content) if r]
    if not sheets:
        raise ValueError("没有可写的表格：用 Markdown 表格（| 表头 | … | 下一行 |---|---|）或 CSV")
    names = _sheet_names([n for n, _ in sheets])
    parts = {
        "[Content_Types].xml": CT_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{k}.xml" '
                  'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                  for k in range(1, len(sheets) + 1)) + "</Types>",
        "_rels/.rels": CT_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>",
        "xl/_rels/workbook.xml.rels": CT_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(f'<Relationship Id="rId{k}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                  f'Target="worksheets/sheet{k}.xml"/>' for k in range(1, len(sheets) + 1))
        + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
          'Target="styles.xml"/></Relationships>',
        "xl/workbook.xml": CT_HEAD + f'<workbook {S_NS} {R_NS}><bookViews><workbookView/></bookViews><sheets>'
        + "".join(f'<sheet name="{_x(n)}" sheetId="{k}" r:id="rId{k}"/>' for k, n in enumerate(names, 1))
        + '</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>',
        "xl/styles.xml": X_STYLES,
    }
    for k, (_, rows) in enumerate(sheets, 1):
        parts[f"xl/worksheets/sheet{k}.xml"] = _sheet_xml(rows)
    _pkg(path, parts, overwrite)
    return len(sheets)


# ---------------------------------------------------------------- 工具
def make(path: Path, content: str, *, overwrite: bool = True) -> str:
    """生成文档，读回来核对。返回给她看的结果。"""
    ext = path.suffix.lower()
    if ext == ".docx":
        write_docx(path, content, overwrite=overwrite)
    elif ext == ".xlsx":
        write_xlsx(path, content, overwrite=overwrite)
    else:
        raise ValueError(f"make_document 只做 .docx 和 .xlsx（{ext or '没有扩展名'} 不行）")
    from .documents import extract
    d = extract(path)
    head = "\n".join(d.text.splitlines()[:12])
    return (f"已生成 {path}（{d.summary()}）。读回来的开头，核对一下内容和格式对不对：\n{head}"
            + ("\n…" if len(d.text.splitlines()) > 12 else ""))
