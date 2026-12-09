"""Нормализованное содержимое .docx: последовательность блоков («units»).

Один и тот же экстрактор работает по документу в памяти (r.save(): снимок
базы с привязкой блоков к вызовам build-скрипта) и по файлу, который правили
в Word. Сравниваются только эти блоки, поэтому служебное не считается правкой:

* результат «летучих» полей (оглавление TOC, PAGE, NUMPAGES, PAGEREF, REF…):
  Word заполняет их при открытии, текст не наш;
* оформление: шрифты, кегль, интервалы, rsid, закладки, проверка орфографии;
* разбивка формулы на m:r (сравнение по каноническому ключу, см. omml.py);
* таблица, разрезанная проходом вёрстки с «Продолжение таблицы N», — одна;
* пустые абзацы (интервалы — забота стиля, а не текста).
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import omml as _omml

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = _omml.M_NS
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
V_NS = "urn:schemas-microsoft-com:vml"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_W = "{%s}" % W_NS
_M = "{%s}" % M_NS

RT_COMMENTS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"

#: Знак формулы и картинки внутри текста абзаца (Private Use Area).
MATH_CHAR = chr(0xE000)
IMG_CHAR = chr(0xE001)

EXTRACTOR_VERSION = 1

VOLATILE_FIELDS = {
    "TOC", "PAGE", "NUMPAGES", "SECTIONPAGES", "PAGEREF", "REF", "NOTEREF",
    "SEQ", "STYLEREF", "DATE", "TIME", "SAVEDATE", "PRINTDATE", "CREATEDATE",
    "EDITTIME", "FILENAME", "FILESIZE", "NUMWORDS", "NUMCHARS", "DOCPROPERTY",
    "INFO", "SECTION", "TA", "TC", "XE", "INDEX", "TOA", "LISTNUM", "AUTONUM",
}
MONO_FONTS = {
    "courier new", "courier", "consolas", "menlo", "monaco", "lucida console",
    "dejavu sans mono", "liberation mono", "jetbrains mono", "source code pro",
    "pt mono", "andale mono", "fira code", "fira mono", "sf mono", "roboto mono",
    "ubuntu mono", "cascadia code", "cascadia mono", "noto sans mono",
}
_ZERO_WIDTH = dict.fromkeys([0x00AD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF])
_NBSP = str.maketrans({chr(0x00A0): " ", chr(0x202F): " ", chr(0x2007): " ",
                       chr(0x2009): " "})
_WS = re.compile(r"\s+")
_DISPLAY_REST = re.compile(r"^[\s,.;:]*(?:\(\s*[0-9А-ЯЁA-Z]+(?:[.,][0-9]+)*\s*\))?[\s,.;:]*$")


@dataclass
class Unit:
    kind: str                       # p | math | image | table
    text: str = ""                  # p: текст, формулы — MATH_CHAR, картинки — IMG_CHAR
    math: List[List[str]] = field(default_factory=list)   # [[canonical, latex], …]
    images: List[str] = field(default_factory=list)       # sha1 картинок по порядку
    dims: List[List[int]] = field(default_factory=list)   # [ширина, высота] в пикселях
    rows: List[List[str]] = field(default_factory=list)   # table: тексты ячеек
    style: str = ""                 # имя стиля абзаца (lower)
    level: int = 0                  # уровень заголовка 1..3 (0 — не заголовок)
    toc: bool = True                # заголовок попадает в оглавление
    list_kind: str = ""             # numbered | bullet | lettered | ""
    ilvl: int = 0
    code: bool = False              # весь текст моноширинным шрифтом
    bold: bool = False              # весь текст жирный
    italic: bool = False
    section: int = 0
    comments: List[str] = field(default_factory=list)     # id комментариев Word
    # Привязка к вызову build-скрипта (только у снимка базы).
    rec: int = -1
    idx: int = 0

    def to_json(self) -> Dict[str, Any]:
        d = asdict(self)
        out = {k: v for k, v in d.items()
               if k in ("kind", "rec", "idx") or v not in ("", [], 0, False)}
        if out.get("toc") is True:
            out.pop("toc")
        return out

    @classmethod
    def from_json(cls, d: Dict[str, Any]) -> "Unit":
        u = cls(kind=d["kind"])
        for k, v in d.items():
            setattr(u, k, v)
        if "toc" not in d:
            u.toc = True
        if "rec" not in d:
            u.rec = -1
        return u


@dataclass
class Comment:
    id: str
    author: str
    text: str


@dataclass
class Extracted:
    units: List[Unit]
    comments: Dict[str, Comment]
    #: id блока → элемент XML (только при извлечении из документа в памяти).
    elements: List[Any] = field(default_factory=list)
    #: sha1 → (часть, rId) для выгрузки картинок, вставленных в Word.
    image_parts: Dict[str, Any] = field(default_factory=dict)


def norm(text: str) -> str:
    """Ключ сравнения текста: NFC, неразрывные пробелы, схлопнутые пробелы."""
    text = unicodedata.normalize("NFC", text).translate(_ZERO_WIDTH).translate(_NBSP)
    return _WS.sub(" ", text).strip()


def unit_key(u: Unit) -> str:
    """Ключ блока для выравнивания версий: содержимое без оформления."""
    if u.kind == "math":
        return "m:" + "|".join(m[0] for m in u.math)
    if u.kind == "image":
        return "i:" + ",".join(u.images)
    if u.kind == "table":
        maths = iter(m[0] for m in u.math)
        rows = []
        for row in u.rows:
            cells = []
            for c in row:
                cells.append(_with_keys(c, maths))
            rows.append("\x1f".join(cells))
        return "t:" + "\x1e".join(rows)
    maths = iter(m[0] for m in u.math)
    text = _with_keys(u.text, maths, code=u.code)
    if u.level:
        kind = "h%d" % u.level
    elif u.code:
        kind = "c"
    elif u.list_kind:
        kind = "l"
    else:
        kind = "p"
    return kind + ":" + text


def _with_keys(text: str, maths, code: bool = False) -> str:
    out = []
    for ch in text:
        if ch == MATH_CHAR:
            out.append("\x10" + next(maths, "?") + "\x11")
        else:
            out.append(ch)
    s = "".join(out)
    if code:
        s = unicodedata.normalize("NFC", s).translate(_ZERO_WIDTH).translate(_NBSP)
        return s.rstrip()
    return norm(s)


def same_content(a: List[Unit], b: List[Unit]) -> bool:
    """Одинаковы ли версии по содержимому (без оформления, оглавления и
    номеров страниц). Комментарии Word — тоже содержимое: это просьбы."""
    if any(u.comments for u in b):
        return False
    return [unit_key(u) for u in a] == [unit_key(u) for u in b]


# ------------------------------------------------------------------ styles

class _Styles:
    def __init__(self, document):
        self.by_id: Dict[str, Dict[str, Any]] = {}
        try:
            root = document.styles.element
        except Exception:
            root = None
        if root is None:
            return
        for st in root.findall(_W + "style"):
            sid = st.get(_W + "styleId") or ""
            name_el = st.find(_W + "name")
            name = (name_el.get(_W + "val") if name_el is not None else sid) or sid
            based = st.find(_W + "basedOn")
            ppr = st.find(_W + "pPr")
            rpr = st.find(_W + "rPr")
            outline = None
            numpr = None
            if ppr is not None:
                ol = ppr.find(_W + "outlineLvl")
                if ol is not None:
                    try:
                        outline = int(ol.get(_W + "val"))
                    except (TypeError, ValueError):
                        outline = None
                numpr = ppr.find(_W + "numPr")
            self.by_id[sid] = {
                "name": name.lower(),
                "based": based.get(_W + "val") if based is not None else None,
                "outline": outline,
                "numpr": numpr,
                "font": _font_of(rpr),
                "bold": _flag(rpr, "b"),
            }

    def chain(self, sid: Optional[str]) -> Iterator[Dict[str, Any]]:
        seen = set()
        while sid and sid in self.by_id and sid not in seen:
            seen.add(sid)
            st = self.by_id[sid]
            yield st
            sid = st["based"]

    def heading_level(self, sid: Optional[str]) -> Tuple[int, bool]:
        """(уровень 1..9 или 0, в оглавлении ли)."""
        toc = True
        for st in self.chain(sid):
            if st["outline"] == 9:
                toc = False
            m = re.fullmatch(r"(?:heading|заголовок)\s*(\d)", st["name"])
            if m:
                return int(m.group(1)), toc
            if st["outline"] is not None and st["outline"] < 9:
                return st["outline"] + 1, toc
        return 0, toc

    def name(self, sid: Optional[str]) -> str:
        if sid and sid in self.by_id:
            return self.by_id[sid]["name"]
        return ""

    def numpr(self, sid: Optional[str]):
        for st in self.chain(sid):
            if st["numpr"] is not None:
                return st["numpr"]
        return None

    def font(self, sid: Optional[str]) -> str:
        for st in self.chain(sid):
            if st["font"]:
                return st["font"]
        return ""


def _flag(rpr, name: str) -> Optional[bool]:
    if rpr is None:
        return None
    el = rpr.find(_W + name)
    if el is None:
        return None
    return (el.get(_W + "val") or "true").lower() not in ("0", "false", "off", "none")


def _font_of(rpr) -> str:
    if rpr is None:
        return ""
    f = rpr.find(_W + "rFonts")
    if f is None:
        return ""
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        v = f.get(_W + attr)
        if v:
            return v.lower()
    return ""


class _Numbering:
    def __init__(self, document):
        self.fmt: Dict[Tuple[str, int], str] = {}
        try:
            root = document.part.numbering_part.element
        except Exception:
            return
        abstract: Dict[str, Dict[int, str]] = {}
        for an in root.findall(_W + "abstractNum"):
            aid = an.get(_W + "abstractNumId")
            lv = {}
            for lvl in an.findall(_W + "lvl"):
                try:
                    il = int(lvl.get(_W + "ilvl") or 0)
                except ValueError:
                    il = 0
                nf = lvl.find(_W + "numFmt")
                lv[il] = nf.get(_W + "val") if nf is not None else "decimal"
            abstract[aid] = lv
        for num in root.findall(_W + "num"):
            nid = num.get(_W + "numId")
            ref = num.find(_W + "abstractNumId")
            if ref is None:
                continue
            for il, f in abstract.get(ref.get(_W + "val"), {}).items():
                self.fmt[(nid, il)] = f

    def kind(self, num_id: str, ilvl: int) -> str:
        f = self.fmt.get((num_id, ilvl)) or self.fmt.get((num_id, 0)) or "decimal"
        if f == "bullet":
            return "bullet"
        if "letter" in f.lower() or f in ("russianLower", "russianUpper"):
            return "lettered"
        if f == "none":
            return ""
        return "numbered"


# ------------------------------------------------------------- extraction

class _Walker:
    def __init__(self, document, *, title_section: bool):
        self.doc = document
        self.styles = _Styles(document)
        self.numbering = _Numbering(document)
        self.fields: List[Dict[str, Any]] = []
        self.title_section = title_section
        self.section = 0
        self.image_parts: Dict[str, Any] = {}
        self.image_dims: Dict[str, List[int]] = {}
        try:
            self.part = document.part
        except Exception:
            self.part = None

    # -- поля
    def _hidden(self) -> bool:
        for f in self.fields:
            if f["phase"] == "instr" or f["volatile"]:
                return True
        return False

    def _fld(self, el) -> None:
        t = el.get(_W + "fldCharType")
        if t == "begin":
            self.fields.append({"instr": "", "phase": "instr", "volatile": False})
        elif t == "separate" and self.fields:
            top = self.fields[-1]
            top["phase"] = "result"
            top["volatile"] = _volatile(top["instr"])
        elif t == "end" and self.fields:
            self.fields.pop()

    # -- картинки
    def _image(self, el) -> Optional[str]:
        rid = None
        for blip in el.iter("{%s}blip" % A_NS):
            rid = blip.get("{%s}embed" % R_NS) or blip.get("{%s}link" % R_NS)
            if rid:
                break
        if rid is None:
            for im in el.iter("{%s}imagedata" % V_NS):
                rid = im.get("{%s}id" % R_NS)
                if rid:
                    break
        if rid is None or self.part is None:
            return None
        try:
            blob = self.part.related_parts[rid].blob
        except Exception:
            return None
        h = hashlib.sha1(blob).hexdigest()
        self.image_parts.setdefault(h, self.part.related_parts[rid])
        if h not in self.image_dims:
            try:
                from docx.image.image import Image
                im = Image.from_blob(blob)
                self.image_dims[h] = [int(im.px_width), int(im.px_height)]
            except Exception:
                self.image_dims[h] = [0, 0]
        return h

    # -- абзац
    def paragraph(self, p) -> Unit:
        u = Unit(kind="p", section=self.section)
        ppr = p.find(_W + "pPr")
        sid = None
        num_id, ilvl = None, 0
        if ppr is not None:
            ps = ppr.find(_W + "pStyle")
            sid = ps.get(_W + "val") if ps is not None else None
            np_ = ppr.find(_W + "numPr")
            if np_ is not None:
                nid = np_.find(_W + "numId")
                il = np_.find(_W + "ilvl")
                num_id = nid.get(_W + "val") if nid is not None else None
                try:
                    ilvl = int(il.get(_W + "val")) if il is not None else 0
                except (TypeError, ValueError):
                    ilvl = 0
        if num_id is None:
            snp = self.styles.numpr(sid)
            if snp is not None:
                nid = snp.find(_W + "numId")
                num_id = nid.get(_W + "val") if nid is not None else None
        u.style = self.styles.name(sid)
        level, toc = self.styles.heading_level(sid)
        if ppr is not None:
            ol = ppr.find(_W + "outlineLvl")
            if ol is not None:
                try:
                    v = int(ol.get(_W + "val"))
                    if v < 9:
                        level = level or v + 1
                    else:
                        toc = False
                except (TypeError, ValueError):
                    pass
        u.level, u.toc = (level if level <= 3 else 0), toc
        if num_id and num_id != "0":
            u.list_kind = self.numbering.kind(num_id, ilvl)
            u.ilvl = ilvl
        style_font = self.styles.font(sid)
        style_bold = any(st["bold"] for st in self.styles.chain(sid))
        buf: List[str] = []
        fonts: List[str] = []
        self._ws_fonts: List[str] = []
        bolds: List[bool] = []
        italics: List[bool] = []
        self._walk(p, u, buf, fonts, bolds, italics, style_font, style_bold)
        text = "".join(buf).translate(_ZERO_WIDTH)
        u.text = text
        mono = fonts or self._ws_fonts
        u.code = bool(mono) and all(f in MONO_FONTS for f in mono)
        u.bold = bool(bolds) and all(bolds)
        u.italic = bool(italics) and all(italics)
        if u.math and not u.images:
            rest = text.replace(MATH_CHAR, "")
            if _DISPLAY_REST.match(rest) and not u.level:
                u.kind = "math"
                u.text = rest.strip()
                if len(u.math) > 1:
                    keys = "".join(m[0] for m in u.math)
                    latex = " ".join(m[1] for m in u.math)
                    u.math = [[keys, latex]]
        u.dims = [self.image_dims.get(h, [0, 0]) for h in u.images]
        if u.images and not norm(text.replace(IMG_CHAR, "")):
            u.kind = "image"
            u.text = ""
        if ppr is not None and ppr.find(_W + "sectPr") is not None:
            self.section += 1
        return u

    def _walk(self, el, u, buf, fonts, bolds, italics, style_font, style_bold) -> None:
        for ch in el:
            tag = ch.tag if isinstance(ch.tag, str) else ""
            if tag == _W + "pPr" or tag == _W + "rPr":
                continue
            if tag == _W + "r":
                self._run(ch, u, buf, fonts, bolds, italics, style_font, style_bold)
            elif tag in (_W + "del", _W + "moveFrom"):
                continue
            elif tag in (_M + "oMath", _M + "oMathPara"):
                if self._hidden():
                    continue
                elems = [ch] if tag == _M + "oMath" else ch.findall(_M + "oMath")
                if not elems:
                    continue
                u.math.append([_omml.canonical(elems), _omml.to_latex(elems)])
                buf.append(MATH_CHAR)
            elif tag == _W + "fldSimple":
                instr = ch.get(_W + "instr") or ""
                if _volatile(instr):
                    continue
                self._walk(ch, u, buf, fonts, bolds, italics, style_font, style_bold)
            elif tag in (_W + "commentRangeStart",):
                cid = ch.get(_W + "id")
                if cid is not None and cid not in u.comments:
                    u.comments.append(cid)
            elif tag == "{%s}AlternateContent" % MC_NS:
                choice = ch.find("{%s}Choice" % MC_NS)
                if choice is not None:
                    self._walk(choice, u, buf, fonts, bolds, italics, style_font, style_bold)
            elif tag in (_W + "bookmarkStart", _W + "bookmarkEnd", _W + "proofErr",
                         _W + "commentRangeEnd", _W + "permStart", _W + "permEnd"):
                continue
            else:
                # hyperlink, ins, moveTo, smartTag, customXml, sdt/sdtContent, …
                self._walk(ch, u, buf, fonts, bolds, italics, style_font, style_bold)

    def _run(self, r, u, buf, fonts, bolds, italics, style_font, style_bold) -> None:
        rpr = r.find(_W + "rPr")
        font = _font_of(rpr) or style_font
        bold = _flag(rpr, "b")
        bold = style_bold if bold is None else bold
        italic = bool(_flag(rpr, "i"))
        for ch in r:
            tag = ch.tag if isinstance(ch.tag, str) else ""
            if tag == _W + "fldChar":
                self._fld(ch)
                continue
            if tag == _W + "instrText":
                if self.fields and self.fields[-1]["phase"] == "instr":
                    self.fields[-1]["instr"] += ch.text or ""
                continue
            if tag == _W + "r":           # вложенный run (так строит r.toc())
                self._run(ch, u, buf, fonts, bolds, italics, style_font, style_bold)
                continue
            if tag == _W + "commentReference":
                cid = ch.get(_W + "id")
                if cid is not None and cid not in u.comments:
                    u.comments.append(cid)
                continue
            if self._hidden():
                continue
            text = None
            if tag == _W + "t":
                text = ch.text or ""
            elif tag == _W + "tab" or tag == _W + "ptab":
                text = "\t"
            elif tag == _W + "br":
                if (ch.get(_W + "type") or "textWrapping") == "textWrapping":
                    text = "\n"
            elif tag == _W + "cr":
                text = "\n"
            elif tag == _W + "noBreakHyphen":
                text = "-"
            elif tag == _W + "sym":
                try:
                    code = int(ch.get(_W + "char") or "", 16)
                    text = chr(code) if code < 0xF000 else ""
                except ValueError:
                    text = ""
            elif tag in (_W + "drawing", _W + "pict", _W + "object"):
                h = self._image(ch)
                if h:
                    u.images.append(h)
                    buf.append(IMG_CHAR)
                continue
            elif tag == "{%s}AlternateContent" % MC_NS:
                choice = ch.find("{%s}Choice" % MC_NS)
                if choice is not None:
                    h = self._image(choice)
                    if h:
                        u.images.append(h)
                        buf.append(IMG_CHAR)
                continue
            if text:
                buf.append(text)
                if text.strip():
                    fonts.append(font or "")
                    bolds.append(bool(bold))
                    italics.append(italic)
                elif text == " ":
                    self._ws_fonts.append(font or "")

    # -- таблица
    def table(self, tbl) -> Unit:
        u = Unit(kind="table", section=self.section)
        for tr in tbl.findall(_W + "tr"):
            row: List[str] = []
            for tc in tr.findall(_W + "tc"):
                parts = []
                for p in tc.iter(_W + "p"):
                    pu = self.paragraph_nested(p)
                    parts.append(pu.text)
                    u.math.extend(pu.math)
                    u.images.extend(pu.images)
                row.append("\n".join(parts).strip("\n"))
            u.rows.append(row)
        return u

    def paragraph_nested(self, p) -> Unit:
        section = self.section
        pu = self.paragraph(p)
        self.section = section
        return pu


def _volatile(instr: str) -> bool:
    words = instr.strip().split()
    return bool(words) and words[0].upper().lstrip("\\") in VOLATILE_FIELDS


def _iter_blocks(container) -> Iterator[Any]:
    for ch in container:
        tag = ch.tag if isinstance(ch.tag, str) else ""
        if tag in (_W + "p", _W + "tbl"):
            yield ch
        elif tag == _W + "sdt":
            content = ch.find(_W + "sdtContent")
            if content is not None:
                yield from _iter_blocks(content)
        elif tag in (_W + "customXml", _W + "ins", _W + "moveTo"):
            yield from _iter_blocks(ch)


def extract(document, *, title_page: bool = True,
            continuation: Optional[str] = None) -> Extracted:
    """Блоки документа python-docx в порядке следования.

    title_page — первая секция титульная: её таблицы (город/год) читаются
    как абзацы. continuation — шаблон «Продолжение таблицы {n}» профиля:
    части разрезанной таблицы склеиваются."""
    body = document.element.body
    walker = _Walker(document, title_section=title_page)
    units: List[Unit] = []
    elements: List[Any] = []
    cont_re = _continuation_re(continuation)
    for el in _iter_blocks(body):
        if el.tag == _W + "tbl":
            if title_page and walker.section == 0:
                for p in el.iter(_W + "p"):
                    pu = walker.paragraph_nested(p)
                    pu.section = 0
                    if _meaningful(pu):
                        units.append(pu)
                        elements.append(p)
                continue
            tu = walker.table(el)
            # Продолжение таблицы: [таблица][«Продолжение таблицы N»][таблица]
            if (cont_re is not None and len(units) >= 2 and units[-1].kind == "p"
                    and cont_re.match(norm(units[-1].text))
                    and units[-2].kind == "table"):
                prev = units[-2]
                head = 0
                while (head < len(prev.rows) and head < len(tu.rows)
                       and prev.rows[head] == tu.rows[head] and head < 3):
                    head += 1
                prev.rows.extend(tu.rows[head:])
                prev.math.extend(tu.math)
                prev.images.extend(tu.images)
                units.pop()
                elements.pop()
                continue
            units.append(tu)
            elements.append(el)
            continue
        pu = walker.paragraph(el)
        if _meaningful(pu):
            units.append(pu)
            elements.append(el)
    comments = _comments(document)
    return Extracted(units=units, comments=comments, elements=elements,
                     image_parts=walker.image_parts)


def _meaningful(u: Unit) -> bool:
    if u.kind in ("math", "image", "table"):
        return True
    if u.code:
        return True
    return bool(norm(u.text)) or bool(u.comments)


def _continuation_re(template: Optional[str]):
    """«Продолжение таблицы {n}» → регулярка по нормализованному тексту."""
    parts = (template or "Продолжение таблицы {n}").split("{n}")
    pieces = [re.escape(norm(p)).replace(r"\ ", r"\s+") for p in parts]
    return re.compile("^" + r"\s*\S+\s*".join(pieces) + "$", re.IGNORECASE)


def _comments(document) -> Dict[str, Comment]:
    out: Dict[str, Comment] = {}
    try:
        rels = document.part.rels
    except Exception:
        return out
    for rel in rels.values():
        if getattr(rel, "reltype", "") != RT_COMMENTS or rel.is_external:
            continue
        try:
            from lxml import etree
            root = etree.fromstring(rel.target_part.blob)
        except Exception:
            continue
        for c in root.findall(_W + "comment"):
            cid = c.get(_W + "id") or ""
            texts = []
            for p in c.iter(_W + "p"):
                texts.append("".join(t.text or "" for t in p.iter(_W + "t")))
            out[cid] = Comment(id=cid, author=c.get(_W + "author") or "",
                               text="\n".join(t for t in texts if t.strip()).strip())
    return out


def open_docx(path):
    from docx import Document
    return Document(str(path))
