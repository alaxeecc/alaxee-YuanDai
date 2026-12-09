"""她能读文档：PDF、Word、Excel、PowerPoint（2026-11-28）。

以前 read_file 碰到 .pdf / .docx / .xlsx 只会说“这是二进制文件，不能当文本读”，他发个合同、报表、课件过来，她只能干瞪眼。
- 转成文字：Word（段落、标题、列表、表格按顺序）、Excel（每个工作表一行一行，带行号；日期格式的格子写成日期）、
  PowerPoint（按放映顺序一张张，带备注）用 Python 自带的 zip / XML 读；PDF 用 pypdf（纯 Python，requirements.txt 里有）。
- 用在：read_file（读出来的文字照样能按行分段读）、search_files（在文档里找内容）、他在对话里发来的文件（见 attach_block）。
- 读不了的如实说：老格式 .doc / .xls / .ppt 让他另存为新格式；有密码的 PDF；扫描版 PDF（里面是图片，没有文字）。
- 防“炸弹”：zip 里单个部分解开超过 MAX_PART 不读；PDF 最多读 MAX_PDF_PAGES 页；Excel 最多 MAX_CELLS 个格子。
- 同一个文件（路径、大小、修改时间都没变）转过一次就记着，分段读、反复搜不重复转。
"""
from __future__ import annotations

import datetime as _dt
import re
import threading
import zipfile
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

DOCS = {".pdf": "PDF", ".docx": "Word 文档", ".docm": "Word 文档", ".xlsx": "Excel 表格", ".xlsm": "Excel 表格",
        ".pptx": "PPT", ".pptm": "PPT"}
LEGACY = {".doc": ("Word", ".docx"), ".xls": ("Excel", ".xlsx"), ".ppt": ("PowerPoint", ".pptx")}
MAX_PART = 200 * 1024 * 1024     # zip 里一个部分解开最多多大
MAX_PDF_PAGES = 300
MAX_CELLS = 200_000
MAX_DOC_BYTES = 60 * 1024 * 1024  # 比这大的文档不转（多半不是给人读的）
CACHE_SIZE = 24

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"


class DocError(Exception):
    """读不了（说给她听的原因，中文）。"""


@dataclass
class Extracted:
    kind: str           # “PDF”“Word 文档”……
    text: str
    units: int = 0      # 页数 / 工作表数 / 幻灯片数（Word 是段落数）
    unit: str = ""      # “页”“个工作表”“张幻灯片”“段”
    note: str = ""      # 额外的说明（扫描版、只读了前多少页……）

    def summary(self) -> str:
        bits = [self.kind]
        if self.units:
            bits.append(f"{self.units} {self.unit}")
        bits.append(f"约 {_chars(len(self.text))}")
        return "，".join(bits)


def _chars(n: int) -> str:
    return f"{n / 10000:.1f} 万字" if n >= 10000 else f"{n} 字"


def is_document(path: Path) -> bool:
    return Path(path).suffix.lower() in DOCS or Path(path).suffix.lower() in LEGACY


# ---------- 缓存 ----------
_cache: OrderedDict = OrderedDict()
_lock = threading.Lock()


def extract(path: Path) -> Extracted:
    """文档 → 文字。读不了抛 DocError（原因写给她看）。"""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in LEGACY:
        app, new = LEGACY[ext]
        raise DocError(f"这是老格式的 {app} 文件（{ext}），读不了；可以请他用 {app} 打开、另存为 {new} 再发")
    if ext not in DOCS:
        raise DocError(f"不认识的文档格式 {ext}")
    st = p.stat()
    if st.st_size > MAX_DOC_BYTES:
        raise DocError(f"文件太大了（{st.st_size // 1024 // 1024} MB），不转成文字")
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    if ext == ".pdf":
        out = _pdf(p)
    else:
        try:
            with zipfile.ZipFile(p) as z:
                out = {".docx": _docx, ".docm": _docx, ".xlsx": _xlsx, ".xlsm": _xlsx,
                       ".pptx": _pptx, ".pptm": _pptx}[ext](z)
        except zipfile.BadZipFile:
            raise DocError(f"文件坏了，或者其实不是 {DOCS[ext]}（打不开）") from None
        except KeyError as e:
            raise DocError(f"文件里缺了 {e}，可能坏了") from None
        except ET.ParseError:
            raise DocError("文件里的内容格式不对，可能坏了") from None
    with _lock:
        _cache[key] = out
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return out


def _part(z: zipfile.ZipFile, name: str) -> ET.Element:
    info = z.getinfo(name)
    if info.file_size > MAX_PART:
        raise DocError(f"文件里有一部分解开太大（{info.file_size // 1024 // 1024} MB），不读")
    return ET.fromstring(z.read(name))


def _has(z: zipfile.ZipFile, name: str) -> bool:
    try:
        z.getinfo(name)
        return True
    except KeyError:
        return False


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, tuple[str, str]]:
    """某个部分的关系表：Id → (指向的部分的完整路径, 类型的最后一段)。"""
    pp = PurePosixPath(part)
    rels = str(pp.parent / "_rels" / (pp.name + ".rels"))
    if not _has(z, rels):
        return {}
    out = {}
    for r in _part(z, rels).iter(PR + "Relationship"):
        target = r.get("Target", "")
        if r.get("TargetMode") == "External":
            continue
        full = target.lstrip("/") if target.startswith("/") else _norm(str(pp.parent / target))
        out[r.get("Id", "")] = (full, r.get("Type", "").rsplit("/", 1)[-1])
    return out


def _norm(path: str) -> str:
    parts: list[str] = []
    for s in path.split("/"):
        if s == "..":
            if parts:
                parts.pop()
        elif s and s != ".":
            parts.append(s)
    return "/".join(parts)


# ---------- Word ----------
def _w_text(el: ET.Element) -> str:
    out = []
    for n in el.iter():
        if n.tag == W + "t":
            out.append(n.text or "")
        elif n.tag == W + "tab":
            out.append("\t")
        elif n.tag in (W + "br", W + "cr"):
            out.append("\n")
    return "".join(out)


def _num_formats(z: zipfile.ZipFile) -> dict[tuple[str, str], str]:
    """numbering.xml：(numId, 层级) → 编号格式（decimal、bullet……）。"""
    if not _has(z, "word/numbering.xml"):
        return {}
    root = _part(z, "word/numbering.xml")
    abstract = {}
    for a in root.iter(W + "abstractNum"):
        for lvl in a.iter(W + "lvl"):
            fmt = lvl.find(W + "numFmt")
            abstract[(a.get(W + "abstractNumId"), lvl.get(W + "ilvl"))] = fmt.get(W + "val") if fmt is not None else "bullet"
    out = {}
    for n in root.iter(W + "num"):
        aid = n.find(W + "abstractNumId")
        for (a, lvl), fmt in abstract.items():
            if aid is not None and a == aid.get(W + "val"):
                out[(n.get(W + "numId"), lvl)] = fmt
    return out


def _docx(z: zipfile.ZipFile) -> Extracted:
    body = _part(z, "word/document.xml").find(W + "body")
    formats = _num_formats(z)
    counters: dict[tuple[str, str], int] = {}
    lines: list[str] = []
    paras = 0
    for el in list(body) if body is not None else []:
        if el.tag == W + "p":
            text = _w_text(el).strip()
            if not text:
                continue
            paras += 1
            style = el.find(f"{W}pPr/{W}pStyle")
            val = (style.get(W + "val") or "") if style is not None else ""
            m = re.match(r"(?i)(heading|标题)\s*(\d)", val)
            if m:
                text = "#" * min(6, int(m.group(2))) + " " + text
            elif val.lower() == "title":
                text = "# " + text
            elif el.find(f"{W}pPr/{W}numPr") is not None:
                num = el.find(f"{W}pPr/{W}numPr")
                nid, lvl = num.find(W + "numId"), num.find(W + "ilvl")
                key = (nid.get(W + "val") if nid is not None else "", lvl.get(W + "val") if lvl is not None else "0")
                pad = "  " * int(key[1] or 0) if str(key[1]).isdigit() else ""
                if formats.get(key, "bullet") in ("bullet", "none"):
                    text = pad + "- " + text
                else:                                  # 编号列表：按出现的顺序编号
                    counters[key] = counters.get(key, 0) + 1
                    text = pad + f"{counters[key]}. " + text
            lines.append(text)
        elif el.tag == W + "tbl":
            for tr in el.iter(W + "tr"):
                cells = [" ".join(_w_text(tc).split()) for tc in tr.findall(W + "tc")]
                if any(cells):
                    lines.append("| " + " | ".join(cells) + " |")
            lines.append("")
    text = "\n".join(lines).strip()
    return Extracted("Word 文档", text, paras, "段", "" if text else "文档里没有文字（可能只有图片）")


# ---------- Excel ----------
_DATE_IDS = set(range(14, 23)) | {45, 46, 47}


def _col(ref: str) -> int:
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return n


def _xl_date(v: float) -> str:
    d = _dt.datetime(1899, 12, 30) + _dt.timedelta(days=v)
    if abs(v - int(v)) < 1e-9:
        return d.strftime("%Y-%m-%d")
    if v < 1:
        return d.strftime("%H:%M")
    return d.strftime("%Y-%m-%d %H:%M")


def _num(s: str) -> str:
    try:
        f = float(s)
    except ValueError:
        return s
    if f.is_integer() and abs(f) < 1e15:
        return str(int(f))
    return f"{f:.10g}"


def _xlsx(z: zipfile.ZipFile) -> Extracted:
    shared: list[str] = []
    if _has(z, "xl/sharedStrings.xml"):
        for si in _part(z, "xl/sharedStrings.xml").iter(S + "si"):
            shared.append("".join(t.text or "" for t in si.iter(S + "t")))
    dates: set[int] = set()                       # 哪些样式是日期格式
    pcts: set[int] = set()                        # 哪些样式是百分比
    if _has(z, "xl/styles.xml"):
        st = _part(z, "xl/styles.xml")
        custom, codes = {}, {}
        for f in st.iter(S + "numFmt"):
            codes[int(f.get("numFmtId", "0"))] = f.get("formatCode", "")
            code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", f.get("formatCode", "")).lower()
            custom[int(f.get("numFmtId", "0"))] = bool(re.search(r"[ydh]", code)) or \
                ("m" in code and not re.search(r"[0#?]", code))
        xfs = st.find(S + "cellXfs")
        for i, xf in enumerate(list(xfs) if xfs is not None else []):
            fid = int(xf.get("numFmtId", "0"))
            if fid in _DATE_IDS or custom.get(fid):
                dates.add(i)
            elif fid in (9, 10) or "%" in codes.get(fid, ""):
                pcts.add(i)
    wb = _part(z, "xl/workbook.xml")
    rels = _rels(z, "xl/workbook.xml")
    out: list[str] = []
    cells = 0
    sheets = wb.find(S + "sheets")
    names = list(sheets) if sheets is not None else []
    note = ""
    for sh in names:
        name = sh.get("name", "")
        target = rels.get(sh.get(R + "id", ""), ("", ""))[0]
        if not target or not _has(z, target):
            continue
        rows: list[str] = []
        for row in _part(z, target).iter(S + "row"):
            vals: dict[int, str] = {}
            for c in row.findall(S + "c"):
                t, v = c.get("t", "n"), c.find(S + "v")
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(S + "t"))
                elif v is None or v.text is None:
                    f = c.find(S + "f")
                    if f is None or not f.text:
                        continue
                    val = "=" + f.text                # 公式还没算过（新生成的文件）：写公式本身
                elif t == "s":
                    i = int(v.text)
                    val = shared[i] if 0 <= i < len(shared) else ""
                elif t == "b":
                    val = "TRUE" if v.text == "1" else "FALSE"
                elif t in ("str", "e"):
                    val = v.text
                else:
                    try:
                        style = int(c.get("s", "0"))
                        val = _xl_date(float(v.text)) if style in dates else \
                            (_num(repr(round(float(v.text) * 100, 10))) + "%") if style in pcts else _num(v.text)
                    except (ValueError, OverflowError):
                        val = v.text
                val = " ".join(str(val).split())
                if val:
                    vals[_col(c.get("r", "")) or (max(vals) + 1 if vals else 1)] = val
            if not vals:
                continue
            cells += len(vals)
            rows.append(f"{row.get('r', '?')}: " + " | ".join(vals.get(i, "") for i in range(1, max(vals) + 1)))
            if cells >= MAX_CELLS:
                note = f"表格太大，只读了前 {MAX_CELLS} 个格子"
                break
        out.append(f"## 工作表：{name}（{len(rows)} 行有内容）")
        out += rows or ["（空的）"]
        out.append("")
        if note:
            break
    text = "\n".join(out).strip()
    return Extracted("Excel 表格", text, len(names), "个工作表",
                     note or "每行前面是 Excel 里的行号，格子之间用 | 隔开，空格子留空")


# ---------- PowerPoint ----------
def _a_paras(el: ET.Element) -> list[str]:
    out = []
    for p in el.iter(A + "p"):
        t = "".join(x.text or "" for x in p.iter(A + "t")).strip()
        if t:
            out.append(t)
    return out


def _pptx(z: zipfile.ZipFile) -> Extracted:
    pres = _part(z, "ppt/presentation.xml")
    rels = _rels(z, "ppt/presentation.xml")
    lst = pres.find(P + "sldIdLst")
    slides = [rels.get(s.get(R + "id", ""), ("", ""))[0] for s in (list(lst) if lst is not None else [])]
    out: list[str] = []
    n = 0
    for target in slides:
        if not target or not _has(z, target):
            continue
        n += 1
        out.append(f"--- 第 {n} 张幻灯片 ---")
        out += _a_paras(_part(z, target))
        for tgt, kind in _rels(z, target).values():
            if kind == "notesSlide" and _has(z, tgt):
                notes = [t for t in _a_paras(_part(z, tgt)) if not t.isdigit()]
                if notes:
                    out.append("（备注）" + " ".join(notes))
        out.append("")
    return Extracted("PPT", "\n".join(out).strip(), n, "张幻灯片")


# ---------- PDF ----------
def _pdf(p: Path) -> Extracted:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError:
        raise DocError("还没装读 PDF 的组件（pypdf）：重新双击“启动远黛”会自动装上") from None
    try:
        reader = PdfReader(str(p))
        if reader.is_encrypted:
            try:
                ok = reader.decrypt("")
            except Exception:  # noqa: BLE001
                ok = 0
            if not ok:
                raise DocError("这个 PDF 有密码，打不开；请他发一份没加密的")
        total = len(reader.pages)
        out, empty = [], 0
        for i, page in enumerate(reader.pages[:MAX_PDF_PAGES]):
            try:
                t = (page.extract_text() or "").strip()
            except Exception:  # noqa: BLE001 — 某一页坏了，跳过这页
                t = ""
            if len(t) < 5:
                empty += 1
            out.append(f"--- 第 {i + 1} 页 ---")
            out.append(t or "（这页没有文字，可能是图片）")
    except DocError:
        raise
    except (PdfReadError, ValueError, OSError) as e:
        raise DocError(f"PDF 打不开，可能坏了（{type(e).__name__}）") from None
    note = ""
    if total > MAX_PDF_PAGES:
        note = f"一共 {total} 页，只读了前 {MAX_PDF_PAGES} 页"
    if total and empty >= max(1, int(min(total, MAX_PDF_PAGES) * 0.8)):
        note = "这个 PDF 多半是扫描的图片，里面几乎没有文字，读不出内容（可以请他截图发过来，你就能看图）"
    return Extracted("PDF", "\n".join(out).strip(), total, "页", note)


# ---------- 他在对话里发来的文件 ----------
MAX_FILES = 6           # 一句话最多带几个文件
UPLOAD_MAX_BYTES = 50 * 1024 * 1024
FULL_CHARS = 8000        # 这么短的文件整个放进这句话
PREVIEW_CHARS = 3000     # 长的放开头这么多
TEXT_EXTS = {".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm", ".log", ".ini", ".toml",
             ".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".sql", ".sh", ".bat", ".ps1", ".srt"}


def size_text(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MB" if n >= 1024 * 1024 else f"{max(1, n // 1024)} KB"


def read_attached(path: Path) -> dict:
    """他发来的一个文件 → {name, path, size, kind, summary, text, note, error}（text 是转好的全文，可能很长）。"""
    from .tools import looks_binary, read_text
    p = Path(path)
    info = {"name": p.name, "path": str(p), "size": p.stat().st_size, "kind": "", "summary": "", "text": "",
            "note": "", "error": ""}
    try:
        if is_document(p):
            d = extract(p)
            info.update(kind=d.kind, summary=d.summary(), text=d.text, note=d.note)
        elif p.suffix.lower() in TEXT_EXTS or not looks_binary(p):
            text = read_text(p)[0]
            info.update(kind="文本文件", summary=f"文本文件，约 {_chars(len(text))}", text=text)
        else:
            info.update(kind="文件", error=f"这是 {p.suffix or '没有扩展名'} 的二进制文件，读不了里面的内容")
    except DocError as e:
        info.update(kind=DOCS.get(p.suffix.lower(), "文件"), error=str(e))
    except OSError as e:
        info.update(error=f"读不了：{e}")
    return info


def attach_block(files: list[dict], full: bool = True) -> str:
    """他这句话带的文件，给她看的那段。full=False（以前的话里）只写是什么、在哪，要看再用 read_file 读。"""
    if not files:
        return ""
    lines = ["〔他随这句话发来的文件（已经存好了，路径可以直接给 read_file / search_files 用）〕"]
    for f in files:
        if isinstance(f, str):   # 对话记录里她那句带的是路径字符串（agent 往历史写 list(result.files)）；他发来的那句是 dict
            f = {"name": Path(f).name, "path": f}
        head = f"- {f['name']}（{f.get('summary') or f.get('kind') or '文件'}，{size_text(int(f.get('size') or 0))}）：{f['path']}"
        lines.append(head)
        if f.get("error"):
            lines.append(f"  读不了：{f['error']}")
            continue
        if f.get("note"):
            lines.append(f"  注意：{f['note']}")
        if not full:
            continue
        text = str(f.get("text") or "")
        if len(text) <= FULL_CHARS:
            lines.append("  全文：\n" + text)
        else:
            lines.append(f"  开头（全文约 {_chars(len(text))}，这里只有开头；要看后面或者找某处，用 read_file 按行分段读、"
                         f"用 search_files 在这个文件里找，别凭开头猜后面的内容）：\n" + text[:PREVIEW_CHARS] + "\n  ……")
    if not full:
        lines.append("（内容这里没再放；要用到就用 read_file 再读一遍，别凭印象说）")
    return "\n".join(lines)


# ---------- 存他发来的文件（data/files/日期/文件名）----------
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(name: str) -> str:
    """文件名里去掉路径和 Windows 不允许的字符；太长截短（保留扩展名）。"""
    base = _BAD.sub("_", str(name or "").replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")
    if not base:
        return "文件"
    stem, dot, ext = base.rpartition(".")
    if not dot or not stem:
        return base[:120]
    return stem[:110] + "." + ext[:10]


def save_file(data: bytes, name: str, box: Path, now: float | None = None) -> str:
    """存到 box/YYYY-MM-DD/文件名（重名加“ (2)”），返回相对 box 的路径（用 / 分隔）。"""
    import time as _time
    day = _time.strftime("%Y-%m-%d", _time.localtime(now if now is not None else _time.time()))
    folder = Path(box) / day
    folder.mkdir(parents=True, exist_ok=True)
    name = safe_name(name)
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    target, n = folder / name, 2
    while target.exists():
        target = folder / (f"{stem} ({n}).{ext}" if ext else f"{stem} ({n})")
        n += 1
    target.write_bytes(data)
    return f"{day}/{target.name}"


def find_saved(rel: str, box: Path) -> Path | None:
    """相对路径 → 存好的文件；不在 box 里面（../ 之类）或不存在时返回 None。"""
    rel = str(rel or "").replace("\\", "/")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}/[^/]+", rel):
        return None
    root = Path(box).resolve()
    p = (root / rel).resolve()
    return p if p.parent.parent == root and p.is_file() else None
