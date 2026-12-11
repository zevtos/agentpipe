"""Обратный проход gr: правки отчёта (Word) → правки build-скрипта.

Снимок последней сборки знает, какой вызов скрипта дал каждый блок отчёта.
Версия из Word выравнивается со снимком по блокам; каждое изменение
переносится туда, откуда блок взялся:

* текст абзаца, заголовка, пункта списка, подписи, ячейки, строки кода —
  точечная правка строкового литерала в build.py или строк в .md;
* формула — LaTeX из OMML (с проверкой: из нового LaTeX скилл строит ту же
  формулу);
* поле титула — TitleConfig(...) в build.py или .gost-report.env курса;
* удалённый блок (вплоть до главы целиком) — удаление вызова / строк .md;
* вставленный блок — новый вызов в стиле скрипта (оформление из Word не
  переносится: его задаёт стиль);
* «todo: …» в тексте и комментарии Word — комментарии # TODO(gr) в скрипте.

Что перенести нельзя (вызов в цикле, правка подстановки {…}, правка списка
литературы), попадает в «спорные места» с текстом пользователя.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import omml as _omml
from . import pysrc as _py
from . import state as _state
from . import transfer as _tr
from .pysrc import Edit, PySource, Tok
from .units import IMG_CHAR, MATH_CHAR, Unit, norm, unit_key

TODO_TAG = "TODO(gr)"
_TODO_WORD = r"(?:todo|туду|тудушка)"
TODO_LINE = re.compile(r"^\s*(?://+\s*|#\s*)?" + _TODO_WORD + r"\b\s*[:\-–—.)]?\s*(.*?)\s*$",
                       re.I | re.S)
TODO_INLINE = re.compile(r"[\[({<]\s*" + _TODO_WORD + r"\s*[:\-–—]\s*(.+?)\s*[\])}>]"
                         r"|(?://+\s*)?\b" + _TODO_WORD + r"\s*[:\-–—]\s*(.+)$", re.I | re.S)
_MATH_BASE = 0xE100
_OPAQUE = _tr.OPAQUE_BASE
_INLINE_MATH = re.compile(r"(?<!\\)\$(.+?)(?<!\\)\$", re.S)
_MD_OPAQUE = re.compile(r"\[@[\w:.-]+(?:\s*;\s*@[\w:.-]+)*\]|(?<![\\\w])@(?:fig|tbl|eq|app):[\w.-]+")
_HEADING_NUM = re.compile(r"^\s*(?:\d+(?:\.\d+)*|[А-ЯЁA-Z](?:\.\d+)*)\.?\s+")
TEXTUAL = {"text", "task", "subtitle"}
HEADINGS = {"h1": 1, "h2": 2, "h3": 3}
LISTS = {"numbered", "bullet", "lettered"}
FIGURES = {"figure", "diagram"}
WORK_FIELDS = {"work_type", "work_number", "topic", "variant"}


class SyncError(RuntimeError):
    pass


@dataclass
class Item:
    where: str
    text: str


@dataclass
class Plan:
    docx: str
    edits: Dict[str, List[Edit]] = field(default_factory=dict)
    py_dels: Dict[str, List[Tuple[Any, str]]] = field(default_factory=dict)
    md_dels: Dict[str, List[Tuple[int, int, str]]] = field(default_factory=dict)
    new_files: Dict[str, bytes] = field(default_factory=dict)
    done: List[Item] = field(default_factory=list)
    todos: List[Item] = field(default_factory=list)
    disputed: List[Item] = field(default_factory=list)
    info: List[str] = field(default_factory=list)
    cur_units: List[Dict[str, Any]] = field(default_factory=list)
    changed: bool = False

    def has_edits(self) -> bool:
        return any(self.edits.values()) or any(self.py_dels.values()) or \
            any(self.md_dels.values()) or bool(self.new_files)


def short(text: str, n: int = 70) -> str:
    t = norm(text.replace(MATH_CHAR, "[формула]").replace(IMG_CHAR, "[рисунок]"))
    return t if len(t) <= n else t[: n - 1] + "…"


# ---------------------------------------------------------------- align

def _sim(a: Unit, b: Unit) -> float:
    if a.kind != b.kind:
        if {a.kind, b.kind} <= {"p"}:
            pass
        else:
            return 0.0
    if a.kind == "image":
        return 1.0 if a.images == b.images else 0.55
    if a.kind == "math":
        return SequenceMatcher(None, a.math[0][1] if a.math else "",
                               b.math[0][1] if b.math else "", autojunk=False).ratio()
    ka, kb = unit_key(a), unit_key(b)
    sm = SequenceMatcher(None, ka, kb, autojunk=False)
    if sm.real_quick_ratio() < 0.2:
        return 0.0
    r = sm.ratio()
    if a.level != b.level:
        r *= 0.8
    return r


def align(base: Sequence[Unit], cur: Sequence[Unit]) -> List[Tuple[str, Optional[int], Optional[int]]]:
    """Операции по порядку документа: eq / mod / del / ins."""
    kb = [unit_key(u) for u in base]
    kc = [unit_key(u) for u in cur]
    ops: List[Tuple[str, Optional[int], Optional[int]]] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, kb, kc, autojunk=False).get_opcodes():
        if tag == "equal":
            ops.extend(("eq", i1 + k, j1 + k) for k in range(i2 - i1))
        elif tag == "delete":
            ops.extend(("del", i, None) for i in range(i1, i2))
        elif tag == "insert":
            ops.extend(("ins", None, j) for j in range(j1, j2))
        else:
            ops.extend(_pair(base, cur, i1, i2, j1, j2))
    return ops


def _pair(base, cur, i1, i2, j1, j2):
    n, m = i2 - i1, j2 - j1
    same_shape = n == m and all(base[i1 + k].kind == cur[j1 + k].kind for k in range(n))
    if same_shape:
        return [("mod", i1 + k, j1 + k) for k in range(n)]
    if n * m > 6400:
        # Огромная переписка: по позиции, где блоки похожи; остальное — del/ins.
        out = []
        for k in range(max(n, m)):
            if k < n and k < m and _sim(base[i1 + k], cur[j1 + k]) >= 0.45:
                out.append(("mod", i1 + k, j1 + k))
            else:
                if k < n:
                    out.append(("del", i1 + k, None))
                if k < m:
                    out.append(("ins", None, j1 + k))
        return out
    # Порядок сохраняющее сопоставление с максимумом сходства (DP).
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    take = [[0] * (m + 1) for _ in range(n + 1)]
    sims = {}
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = sims[(i, j)] = _sim(base[i1 + i], cur[j1 + j])
            best, how = score[i + 1][j], 1
            if score[i][j + 1] > best:
                best, how = score[i][j + 1], 2
            if s >= 0.45 and s + score[i + 1][j + 1] > best:
                best, how = s + score[i + 1][j + 1], 3
            score[i][j], take[i][j] = best, how
    out = []
    i = j = 0
    while i < n or j < m:
        if i < n and j < m and take[i][j] == 3:
            out.append(("mod", i1 + i, j1 + j))
            i += 1
            j += 1
        elif i < n and (j >= m or take[i][j] == 1):
            out.append(("del", i1 + i, None))
            i += 1
        else:
            out.append(("ins", None, j1 + j))
            j += 1
    return out


# --------------------------------------------------------------- md span

class MdSpan:
    """Кусок .md как редактируемая строка: строки склеиваются пробелом,
    [@ключ] и @fig:… — неделимые подстановки."""

    def __init__(self, text: str, line_starts: List[int], l1: int, l2: int,
                 cut=None):
        self.text = text
        self.toks: List[Tok] = []
        self.ok = True
        lines = text.split("\n")
        for ln in range(l1, l2 + 1):
            if ln - 1 >= len(lines):
                break
            line = lines[ln - 1]
            base = line_starts[ln - 1]
            a, b = 0, len(line)
            if cut is not None:
                a, b = cut(ln, line)
            seg = line[a:b]
            lead = len(seg) - len(seg.lstrip())
            seg_s = seg.strip()
            cs = base + a + lead
            if self.toks:
                self.toks.append(Tok("c", " ", self.toks[-1].end, cs, 0))
            for k, ch in enumerate(seg_s):
                self.toks.append(Tok("c", ch, cs + k, cs + k + 1, 0))
        value = "".join(t.value for t in self.toks)
        for m in reversed(list(_MD_OPAQUE.finditer(value))):
            a, b = m.start(), m.end()
            tok = Tok("x", value[a:b], self.toks[a].start, self.toks[b - 1].end, 0)
            self.toks[a:b] = [tok]

    def items(self):
        return [(t.kind, t.value) for t in self.toks]

    def edit(self, a: int, b: int, new, why: str = "") -> Optional[Edit]:
        if a < b:
            start, end = self.toks[a].start, self.toks[b - 1].end
        elif a < len(self.toks):
            start = end = self.toks[a].start
        elif self.toks:
            start = end = self.toks[-1].end
        else:
            return None
        out = []
        for kind, val in new:
            if kind == "c":
                if val == "$":
                    out.append("\\$")
                elif val == "\n":
                    out.append(" ")
                else:
                    out.append(val)
            else:
                out.append(val)
        return Edit(start, end, "".join(out), why)


# ----------------------------------------------------------------- engine

class Engine:
    def __init__(self, script: Path, st: Dict[str, Any], docx: str):
        self.script = script
        self.st = st
        out = st["outputs"][docx]
        snap = _state.read_json(script, out.get("snapshot", ""))
        if snap is None:
            raise SyncError("нет снимка последней сборки")
        self.snap = snap
        self.settings = snap.get("settings", {})
        self.records: List[Dict[str, Any]] = snap.get("records", [])
        self.base = [Unit.from_json(u) for u in snap.get("units", [])]
        self.title = snap.get("title") or {}
        self.sources = st.get("sources", {})
        self.docx = docx
        self.plan = Plan(docx=docx)
        self._base_text: Dict[str, Optional[str]] = {}
        self._py: Dict[str, Optional[PySource]] = {}
        self._reg: Dict[str, str] = {}
        self._latex: Dict[str, str] = {}
        self._sites = Counter(_site_key(r["site"]) for r in self.records if r.get("site"))
        self._casing: Dict[str, str] = {}
        self._rec_units: Dict[int, List[int]] = {}
        for i, u in enumerate(self.base):
            self._rec_units.setdefault(u.rec, []).append(i)

    # -------------------------------------------------------- sources
    def base_text(self, file: str) -> Optional[str]:
        if file in self._base_text:
            return self._base_text[file]
        info = self.sources.get(file)
        text: Optional[str] = None
        if info is not None:
            if info.get("base"):
                text = _state.read_base(self.script, info["base"])
            elif info.get("sha256") is None:
                text = ""
        self._base_text[file] = text
        return text

    def py(self, file: str) -> Optional[PySource]:
        if file not in self._py:
            text = self.base_text(file)
            try:
                self._py[file] = PySource(file, text) if text is not None else None
            except SyntaxError:
                self._py[file] = None
        return self._py[file]

    def add(self, file: str, edit: Optional[Edit]) -> None:
        if edit is not None:
            self.plan.edits.setdefault(file, []).append(edit)

    def where(self, file: str, line: int) -> str:
        return f"{_rel(file, self.script)}:{line}"

    def done(self, file: str, line: int, text: str) -> None:
        self.plan.done.append(Item(self.where(file, line), text))

    def dispute(self, where: str, text: str) -> None:
        self.plan.disputed.append(Item(where, text))

    # ---------------------------------------------------- math tokens
    def mchar(self, key: str, latex: str = "") -> str:
        c = self._reg.get(key)
        if c is None:
            c = chr(_MATH_BASE + len(self._reg))
            self._reg[key] = c
        if latex and c not in self._latex:
            self._latex[c] = latex
        return c

    def utext(self, u: Unit, text: Optional[str] = None, maths=None) -> str:
        """Текст блока: формулы — по ключу (одинаковые в обеих версиях)."""
        maths = iter(u.math) if maths is None else maths
        out = []
        for ch in (u.text if text is None else text):
            if ch == MATH_CHAR:
                m = next(maths, None)
                out.append(self.mchar(m[0], m[1]) if m else ch)
            else:
                out.append(ch)
        return "".join(out)

    def tokenize(self, items) -> Tuple[str, Dict[str, Any]]:
        """Значение исходной строки → строка токенов для transfer:
        f-поля → непрозрачные знаки, $…$ → знак формулы по ключу."""
        out: List[str] = []
        back: Dict[str, Any] = {}
        i = 0
        lit = "".join(v if k == "c" else "\x00" for k, v in items)
        maths = {m.start(): m for m in _INLINE_MATH.finditer(lit) if "\x00" not in m.group(0)}
        k_opaque = 0
        while i < len(items):
            kind, val = items[i]
            if kind == "x":
                ch = chr(_OPAQUE + k_opaque)
                k_opaque += 1
                back[ch] = [items[i]]
                out.append(ch)
                i += 1
                continue
            m = maths.get(i)
            if m is not None:
                key = _omml.latex_canonical(m.group(1))
                if key is not None:
                    ch = self.mchar(key, m.group(1))
                    back.setdefault(ch, items[i:i + len(m.group(0))])
                    out.append(ch)
                    i += len(m.group(0))
                    continue
            out.append(val)
            i += 1
        return "".join(out), back

    def detokenize(self, tok: str, back: Dict[str, Any], *, md: bool = False) -> List[Tuple[str, str]]:
        items: List[Tuple[str, str]] = []
        for ch in tok:
            if ch in back:
                items.extend(back[ch])
            elif _MATH_BASE <= ord(ch) < _MATH_BASE + 0x1000:
                latex = self._latex.get(ch, "")
                items.append(("m", "$" + latex + "$"))
            elif ch == IMG_CHAR:
                continue
            elif ord(ch) in (0xA0, 0x202F):
                items.append(("c", " "))
            else:
                items.append(("c", ch))
        return items

    # ------------------------------------------------------ str editing
    def text_source(self, file: str, node):
        src = self.py(file)
        if src is None or node is None:
            return None
        lm = src.literal_map(node)
        return lm if lm.ok else None

    def rewrite(self, ts, new_items, why: str) -> Optional[List[Edit]]:
        """Минимальные правки строки ts до значения new_items."""
        flat_old = list(ts.items())
        flat_new: List[Tuple[str, str]] = []
        for k, v in new_items:
            if k == "m" and isinstance(ts, _py.LiteralMap):
                flat_new.extend(("c", c) for c in v)
            elif k == "m":
                flat_new.append(("m", v))
            else:
                flat_new.append((k, v))
        if flat_old == flat_new:
            return []
        edits: List[Edit] = []
        sm = SequenceMatcher(None, flat_old, flat_new, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            ed = ts.edit(i1, i2, flat_new[j1:j2], why)
            if ed is None:
                if isinstance(ts, _py.LiteralMap):
                    return [ts.render_whole(flat_new, why)]
                return None
            edits.append(ed)
        return edits

    def transfer_str(self, file: str, node_or_ts, old_r: str, new_r: str, *,
                     prefix: str = "", fix=None, md: bool = False,
                     why: str = "") -> Tuple[bool, List[str]]:
        """Перенести правку абзаца в строковый литерал / кусок .md.
        prefix — сгенерированное начало отрендеренного текста («Рисунок 1 — »)."""
        ts = node_or_ts if isinstance(node_or_ts, (MdSpan, _py.LiteralMap)) \
            else self.text_source(file, node_or_ts)
        if ts is None:
            return False, ["исходная строка не литерал"]
        tok, back = self.tokenize(ts.items())
        fields = [_tr.Field(None, prefix)] if prefix else []
        fields.append(_tr.Field("v", tok))
        res = _tr.transfer(fields, old_r, new_r, fix=fix)
        if res.issues:
            return False, res.issues
        for ig in res.ignored:
            self.plan.info.append(f"правка сгенерированного текста не переносится: {ig}")
        if not res.changed:
            return True, []
        items = self.detokenize(res.values["v"], back, md=md)
        edits = self.rewrite(ts, items, why)
        if edits is None:
            return False, ["не удалось записать строку"]
        for e in edits:
            self.add(file, e)
        return True, []

    # ------------------------------------------------------------- run
    def run(self, docx_path: Path) -> Plan:
        from .units import extract, open_docx
        doc = open_docx(docx_path)
        cur = extract(doc, title_page=self.settings.get("title_page", True),
                      continuation=self.settings.get("table_continuation_text"))
        self.cur = cur.units
        self.comments = cur.comments
        self.image_parts = cur.image_parts
        self.plan.cur_units = [u.to_json() for u in self.cur]
        self._build_casing()
        ops = align(self.base, self.cur)
        self.ops = ops
        mods: Dict[int, List[Tuple[int, int]]] = {}
        dels: Dict[int, List[int]] = {}
        runs: List[Tuple[int, List[int]]] = []
        anchor = -1
        self._clean: Dict[int, Optional[str]] = {}
        for tag, bi, ci in ops:
            if tag in ("eq", "mod"):
                anchor = bi
                self._comments_and_todos(bi, ci, tag)
                if tag == "mod":
                    cleaned = self._todo_split(bi, ci)
                    self._clean[ci] = cleaned
                    b, c = self.base[bi], self.cur[ci]
                    if b.kind == "p" and c.kind == "p":
                        same = cleaned is not None and cleaned == self.utext(b) and \
                            b.level == c.level and bool(b.list_kind) == bool(c.list_kind)
                    else:
                        same = unit_key(b) == unit_key(c)
                    if cleaned is not None and not same:
                        mods.setdefault(b.rec, []).append((bi, ci))
            elif tag == "del":
                anchor = bi
                dels.setdefault(self.base[bi].rec, []).append(bi)
            else:
                if runs and runs[-1][0] == anchor and runs[-1][1][-1] == ci - 1:
                    runs[-1][1].append(ci)
                else:
                    runs.append((anchor, [ci]))
        self.plan.changed = any(t != "eq" for t, _b, _c in ops) or \
            any(self.cur[c].comments for t, _b, c in ops if c is not None)
        recs = sorted(set(mods) | set(dels))
        for rid in recs:
            self._record(rid, mods.get(rid, []), dels.get(rid, []))
        for anchor_bi, cis in runs:
            self._insert_run(anchor_bi, cis)
        return self.plan

    # ------------------------------------------------------ dispatch
    def _record(self, rid: int, mods, dels) -> None:
        if rid == -2:
            for bi, ci in mods:
                self._title_mod(bi, ci)
            for bi in dels:
                self.dispute("титул", f"строка титула удалена: «{short(self.base[bi].text)}» "
                             "(титул задаётся полями TitleConfig / .gost-report.env)")
            return
        if rid < 0 or rid >= len(self.records):
            for bi, ci in mods:
                self.dispute("отчёт", f"блок без привязки к скрипту изменён: "
                             f"«{short(self.base[bi].text)}» → «{short(self.cur[ci].text)}»")
            for bi in dels:
                self.dispute("отчёт", f"блок без привязки к скрипту удалён: «{short(self.base[bi].text)}»")
            return
        rec = self.records[rid]
        if rec.get("md"):
            return self._md_record(rid, rec, mods, dels)
        m = rec["m"]
        all_units = self._rec_units.get(rid, [])
        if dels and len(dels) == len(all_units):
            return self._delete_record(rid, rec)
        method = m.split(".")[-1] if m.startswith("plot.") else m
        handler = {
            "text": self._h_text, "task": self._h_text, "subtitle": self._h_text,
            "h1": self._h_heading, "h2": self._h_heading, "h3": self._h_heading,
            "code": self._h_code,
            "figure": self._h_figure, "diagram": self._h_figure,
            "formula": self._h_formula, "math.formula": self._h_formula,
            "table": self._h_table,
            "numbered": self._h_list, "bullet": self._h_list, "lettered": self._h_list,
            "note": self._h_note, "example": self._h_note,
            "appendix": self._h_appendix,
            "toc": self._h_toc,
        }.get(m)
        if handler is None and m.startswith("plot."):
            handler = self._h_figure
        if handler is None:
            what = {"bib.references": "список литературы: правь r.bib.add(…) / sources.toml",
                    "volume_line": "строка объёма считается автоматически",
                    "keywords": "ключевые слова: поправь r.keywords(…)"}.get(m, f"вызов r.{m}")
            for bi, ci in mods:
                self.dispute(self._rec_where(rec), f"{what}; в Word: «{short(self.cur[ci].text)}»")
            for bi in dels:
                self.dispute(self._rec_where(rec), f"{what}; в Word удалено: «{short(self.base[bi].text)}»")
            return
        handler(rid, rec, mods, dels)

    def _rec_where(self, rec) -> str:
        site = rec.get("site")
        if site:
            return self.where(site["file"], site["line"])
        md = rec.get("md")
        if md and md.get("file"):
            return self.where(md["file"], md["start"])
        return "скрипт"

    def _call(self, rec) -> Tuple[Optional[PySource], Optional[ast.Call]]:
        site = rec.get("site")
        if not site:
            return None, None
        src = self.py(site["file"])
        if src is None:
            return None, None
        return src, src.find_call(site, rec["m"])

    def _arg(self, rec, name: str):
        src, call = self._call(rec)
        if call is None:
            return src, None
        pos = (rec.get("a") or {}).get("__pos__") or []
        node = src.call_arg(call, name, pos)
        if node is None:
            return src, None
        resolved = src.resolve_str(node, call)
        if resolved is None and _py.list_elts(node) is None:
            # значение из переменной/цикла: ищем литерал с тем же значением
            raw = (rec.get("a") or {}).get(name)
            if isinstance(raw, str):
                cands = src.str_nodes_with_value(raw)
                if len(cands) == 1:
                    return src, cands[0]
            return src, None
        return src, resolved if resolved is not None else node

    def _restructurable(self, rec) -> Optional[str]:
        """Причина, по которой вызов нельзя удалить/дополнить, или None."""
        site = rec.get("site")
        if not site:
            return "нет места вызова"
        if self._sites.get(_site_key(site), 0) > 1:
            return "вызов выполняется несколько раз (цикл или функция)"
        src, call = self._call(rec)
        if call is None:
            return "вызов не найден в исходнике (файл менялся?)"
        if src.in_loop(call):
            return "вызов внутри цикла"
        stmt = src.stmt_of(call)
        if stmt is None:
            return "нет оператора"
        if isinstance(stmt, ast.Expr) and stmt.value is call:
            return None
        if isinstance(stmt, ast.Assign) and stmt.value is call:
            return None
        return "вызов внутри выражения"

    # ------------------------------------------------------- deletion
    def _delete_record(self, rid: int, rec) -> None:
        texts = [short(self.base[i].text or "[" + self.base[i].kind + "]", 40)
                 for i in self._rec_units.get(rid, [])]
        why = self._restructurable(rec)
        label = f"r.{rec['m']}"
        if why is not None:
            self.dispute(self._rec_where(rec), f"в Word удалено «{texts[0]}», но {label}: {why}")
            return
        src, call = self._call(rec)
        stmt = src.stmt_of(call)
        if isinstance(stmt, ast.Assign):
            names = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
            if names and src.names_used_after(stmt, names):
                self.dispute(self._rec_where(rec),
                             f"в Word удалено «{texts[0]}», но результат {label} "
                             f"({', '.join(names)}) используется дальше в скрипте")
                return
        self.plan.py_dels.setdefault(src.path, []).append((stmt, rec["m"]))
        self.done(src.path, stmt.lineno, f"{label} удалён: «{texts[0]}»")

    # --------------------------------------------------------- textual
    def _h_text(self, rid, rec, mods, dels) -> None:
        for bi, ci in mods:
            b, c = self.base[bi], self.cur[ci]
            if c.level and c.level != b.level and rec["m"] == "text":
                self._rename(rec, f"h{c.level}", bi, ci)
            new_text = self._strip_todos(bi, ci)
            if new_text is None:
                continue
            a = rec.get("a") or {}
            if a.get("lead"):
                self._lead_text(rec, bi, ci, new_text)
                continue
            self._str_arg(rec, "text", bi, ci, new_text)

    def _lead_text(self, rec, bi, ci, new_text) -> None:
        src, node_t = self._arg(rec, "text")
        _s, node_l = self._arg(rec, "lead")
        if node_t is None or node_l is None:
            return self.dispute(self._rec_where(rec), f"абзац с lead= изменён: «{short(new_text)}»")
        lm_l, lm_t = src.literal_map(node_l), src.literal_map(node_t)
        if not (lm_l.ok and lm_t.ok):
            return self.dispute(self._rec_where(rec), f"абзац с lead= изменён: «{short(new_text)}»")
        tl, bl = self.tokenize(lm_l.items())
        tt, bt = self.tokenize(lm_t.items())
        res = _tr.transfer([_tr.Field("lead", tl), _tr.Field(None, " "), _tr.Field("text", tt)],
                           self.utext(self.base[bi]), new_text)
        if res.issues:
            return self.dispute(self._rec_where(rec), "; ".join(res.issues) + f": «{short(new_text)}»")
        for name, lm, back in (("lead", lm_l, bl), ("text", lm_t, bt)):
            eds = self.rewrite(lm, self.detokenize(res.values[name], back), "text")
            for e in eds or []:
                self.add(src.path, e)
        if res.changed:
            self.done(src.path, rec["site"]["line"], f"r.{rec['m']}: текст абзаца")

    def _str_arg(self, rec, name: str, bi: int, ci: int, new_text: str, *,
                 prefix: str = "", fix=None, label: str = "") -> bool:
        src, node = self._arg(rec, name)
        old_r = self.utext(self.base[bi])
        where = self._rec_where(rec)
        if node is None or not _py.is_str(node):
            self.dispute(where, f"{label or 'текст'} изменён в Word, но аргумент {name}= "
                         f"не строковый литерал: «{short(new_text)}»")
            return False
        ok, issues = self.transfer_str(src.path, node, old_r, new_text, prefix=prefix,
                                       fix=fix, why=rec["m"])
        if not ok:
            self.dispute(where, "; ".join(issues) + f": «{short(new_text)}»")
            return False
        if old_r != new_text:
            self.done(src.path, node.lineno, f"r.{rec['m']}: {label or 'текст'}")
        return True

    def _strip_todos(self, bi: Optional[int], ci: int) -> Optional[str]:
        if ci in getattr(self, "_clean", {}):
            return self._clean[ci]
        return self._todo_split(bi, ci)

    def _todo_split(self, bi: Optional[int], ci: int) -> Optional[str]:
        """Текст блока без «todo: …» (просьбы уходят в TODO). None — блок
        целиком просьба: текст не меняем."""
        c = self.cur[ci]
        text = self.utext(c)
        if c.code:
            return text
        base_text = self.utext(self.base[bi]) if bi is not None else ""
        m = TODO_LINE.match(text)
        if m and not TODO_LINE.match(base_text):
            self._todo_for(bi, ci, m.group(1), before=True)
            return None
        found = [mm for mm in TODO_INLINE.finditer(text)
                 if (mm.group(1) or mm.group(2) or "").strip()
                 and (mm.group(1) or mm.group(2)).strip() not in base_text]
        for mm in reversed(found):
            self._todo_for(bi, ci, (mm.group(1) or mm.group(2)).strip(), before=True)
            text = (text[:mm.start()].rstrip() + " " + text[mm.end():].lstrip()).strip()
        return text

    def _h_heading(self, rid, rec, mods, dels) -> None:
        for bi, ci in mods:
            b, c = self.base[bi], self.cur[ci]
            new_text = self._strip_todos(bi, ci)
            if new_text is None:
                continue
            if c.level and c.level != b.level and c.level <= 3:
                self._rename(rec, f"h{c.level}", bi, ci)
            elif not c.level and b.level:
                self._rename(rec, "text", bi, ci)
            old_r = self.utext(b)
            prefix = ""
            a = rec.get("a") or {}
            raw = a.get("text") if isinstance(a.get("text"), str) else ""
            m = _HEADING_NUM.match(old_r)
            if m and not _HEADING_NUM.match(raw or ""):
                prefix = m.group(0)
                if not new_text.startswith(prefix):
                    mm = _HEADING_NUM.match(new_text)
                    new_text = prefix + (new_text[mm.end():] if mm else new_text)
            upper = rec["m"] == "h1" and self.settings.get("h1_uppercase")
            fix = self._case_fix if upper else None
            self._str_arg(rec, "text", bi, ci, new_text, prefix=prefix, fix=fix,
                          label="заголовок")

    def _rename(self, rec, new_method: str, bi: int, ci: int) -> None:
        src, call = self._call(rec)
        if call is None or not isinstance(call.func, ast.Attribute):
            return self.dispute(self._rec_where(rec), f"стиль абзаца изменён на {new_method}")
        extra = [k.arg for k in call.keywords if k.arg not in ("text",)]
        if new_method == "text" and extra or new_method.startswith("h") and \
                [k for k in extra if k not in ("numbered", "toc")]:
            return self.dispute(self._rec_where(rec), f"стиль абзаца изменён на r.{new_method}")
        f = call.func
        s = src.off(f.end_lineno, f.end_col_offset) - len(f.attr)
        self.add(src.path, Edit(s, s + len(f.attr), new_method, "rename"))
        self.done(src.path, call.lineno, f"r.{rec['m']} → r.{new_method} (стиль абзаца в Word)")

    def _case_fix(self, text: str, at_start: bool = False) -> str:
        """Вставка в заголовок, который рендерится ПРОПИСНЫМИ: регистр слов
        берём из остального текста отчёта, иначе строчными; в начале
        заголовка — с заглавной."""
        def word(m):
            w = m.group(0)
            if not w.isupper():
                return w
            known = self._casing.get(w.lower())
            if known:
                return known
            return w.lower()
        out = re.sub(r"\w+", word, text)
        if at_start:
            m = re.search(r"\w", out)
            if m and out[m.start()].islower():
                out = out[:m.start()] + out[m.start()].upper() + out[m.start() + 1:]
        return out

    def _build_casing(self) -> None:
        cnt: Dict[str, Counter] = {}
        for u in self.cur:
            if u.level or u.kind != "p":
                continue
            for w in re.findall(r"\w+", u.text):
                if w.isupper() and len(w) > 1 or w[:1].isupper() and not w.isupper() or w.islower():
                    cnt.setdefault(w.lower(), Counter())[w] += 1
        for k, c in cnt.items():
            best, n = c.most_common(1)[0]
            if best != k and (best.isupper() or k.capitalize() == best):
                # «Linux», «ГОСТ»: имя собственное/аббревиатура встречается так
                if best.isupper() or sum(v for w, v in c.items() if w.islower()) == 0:
                    self._casing[k] = best

    # ------------------------------------------------------------ code
    def _h_code(self, rid, rec, mods, dels) -> None:
        units = self._rec_units.get(rid, [])
        lines = {bi: self.base[bi].text for bi in units}
        new_lines: Dict[int, Optional[str]] = dict(lines)
        for bi, ci in mods:
            new_lines[bi] = self.cur[ci].text
        for bi in dels:
            new_lines[bi] = None
        inserted = getattr(self, "_code_ins", {}).get(rid, {})
        out: List[str] = []
        for bi in units:
            if new_lines[bi] is not None:
                out.append(new_lines[bi])
            for ci in inserted.get(bi, []):
                out.append(self.cur[ci].text)
        new_code = "\n".join("" if t.strip() == "" else t.rstrip() for t in out)
        old_norm = "\n".join("" if t.strip() == "" else t.rstrip() for t in (lines[b] for b in units))
        if new_code == old_norm:
            return
        src, node = self._arg(rec, "code")
        if node is None or not _py.is_str(node):
            return self.dispute(self._rec_where(rec), "код изменён в Word, но аргумент не литерал")
        lm = src.literal_map(node)
        if not lm.ok or any(k == "x" for k, _ in lm.items()):
            return self.dispute(self._rec_where(rec), "код изменён в Word (f-строка/сложный литерал)")
        eds = self.rewrite(lm, [("c", ch) for ch in new_code], "code")
        for e in eds or []:
            self.add(src.path, e)
        self.done(src.path, node.lineno, "r.code: строки кода")

    # ---------------------------------------------------------- figure
    def _h_figure(self, rid, rec, mods, dels) -> None:
        units = self._rec_units.get(rid, [])
        caption_bi = units[-1] if units and self.base[units[-1]].kind == "p" else None
        for bi, ci in mods:
            b, c = self.base[bi], self.cur[ci]
            if b.kind == "image":
                self._image_changed(rec, b, c)
                continue
            new_text = self._strip_todos(bi, ci)
            if new_text is None:
                continue
            if bi == caption_bi:
                prefix = self._caption_prefix(self.utext(b), "figure_label")
                new_text = self._keep_prefix(new_text, prefix, "figure_label")
                self._str_arg(rec, "caption", bi, ci, new_text, prefix=prefix, label="подпись рисунка")
            else:
                self._str_arg(rec, "explication", bi, ci, new_text, label="пояснение к рисунку")
        for bi in dels:
            self.dispute(self._rec_where(rec), f"у рисунка удалена часть («{short(self.base[bi].text) or 'картинка'}»): "
                         "удали рисунок целиком или верни подпись")

    def _image_changed(self, rec, b: Unit, c: Unit) -> None:
        bd = (b.dims or [[0, 0]])[0]
        cd = (c.dims or [[0, 0]])[0]
        if bd[0] and cd[0] and abs(bd[0] / max(bd[1], 1) - cd[0] / max(cd[1], 1)) < 0.01 \
                and cd[0] <= bd[0]:
            self.plan.info.append("картинка рисунка пересжата Word (пропорции те же) — "
                                  "оставлен исходный файл")
            return
        path = self._save_image(c.images[0], "word")
        where = self._rec_where(rec)
        src, node = self._arg(rec, "image")
        if rec["m"] == "figure" and node is not None and isinstance(node, ast.Constant) \
                and isinstance(node.value, str) and path:
            lm = src.literal_map(node)
            if lm.ok:
                for e in self.rewrite(lm, [("c", ch) for ch in Path(path).name], "image") or []:
                    self.add(src.path, e)
                self.done(src.path, node.lineno, f"картинка рисунка заменена: {Path(path).name}")
                return
        self.dispute(where, f"картинку заменили в Word; новая сохранена в {path} — "
                     "подставь её в вызов (график/диаграмма строятся кодом)")

    def _save_image(self, sha: str, tag: str) -> Optional[str]:
        part = self.image_parts.get(sha)
        figures = self.settings.get("figures")
        if part is None or not figures:
            return None
        ext = Path(str(part.partname)).suffix or ".png"
        stem = Path(self.docx).stem
        name = f"{stem}-{tag}-{sha[:8]}{ext}"
        path = str(Path(figures) / name)
        self.plan.new_files[path] = part.blob
        return path

    def _caption_prefix(self, old_r: str, label_key: str) -> str:
        label = self.settings.get(label_key) or ("Рисунок" if label_key == "figure_label" else "Таблица")
        m = re.match(r"^\s*" + re.escape(label) + r"\s+\S+\s*[—–-]\s*", old_r)
        return m.group(0) if m else ""

    def _keep_prefix(self, new_text: str, prefix: str, label_key: str) -> str:
        if not prefix or new_text.startswith(prefix):
            return new_text
        label = self.settings.get(label_key) or ""
        m = re.match(r"^\s*(?:" + re.escape(label) + r"|Рис\.?|Табл\.?|Рисунок|Таблица)\s*[\dА-ЯA-Z.]*\s*[—–\-.:]?\s*",
                     new_text, re.I)
        return prefix + (new_text[m.end():] if m else new_text)

    # --------------------------------------------------------- formula
    def _h_formula(self, rid, rec, mods, dels) -> None:
        units = self._rec_units.get(rid, [])
        a = rec.get("a") or {}
        for bi, ci in mods:
            b, c = self.base[bi], self.cur[ci]
            if b.kind == "math":
                if c.kind != "math":
                    self.dispute(self._rec_where(rec), f"формулу заменили текстом: «{short(c.text)}»")
                    continue
                self._latex_changed(rec, b, c)
                continue
            new_text = self._strip_todos(bi, ci)
            if new_text is None:
                continue
            k = units.index(bi) - 1
            where = a.get("where")
            if isinstance(where, str):
                prefix = "где " if self.utext(b).startswith("где ") else ""
                if prefix and not new_text.startswith(prefix):
                    new_text = prefix + re.sub(r"^\s*где\s+", "", new_text)
                self._str_arg(rec, "where", bi, ci, new_text, prefix=prefix, label="расшифровка")
            elif isinstance(where, list):
                self._where_pair(rec, k, bi, ci, new_text)
        for bi in dels:
            self.dispute(self._rec_where(rec), f"у формулы удалена строка «{short(self.base[bi].text)}»")

    def _latex_changed(self, rec, b: Unit, c: Unit) -> None:
        where = self._rec_where(rec)
        new_key, new_conv = c.math[0][0], c.math[0][1]
        old_conv = b.math[0][1] if b.math else ""
        src, node = self._arg(rec, "latex")
        if node is None or not isinstance(node, ast.Constant):
            return self.dispute(where, f"формула изменена в Word: {new_conv} (аргумент не литерал)")
        lm = src.literal_map(node)
        if not lm.ok:
            return self.dispute(where, f"формула изменена в Word: {new_conv}")
        src_latex = "".join(v for _k, v in lm.items())
        cand = None
        res = _tr.transfer([_tr.Field("v", src_latex)], old_conv, new_conv, chars=True)
        if not res.issues and _omml.latex_canonical(res.values["v"]) == new_key:
            cand = res.values["v"]
        elif _omml.latex_canonical(new_conv) == new_key:
            cand = new_conv
        if cand is None:
            cand = new_conv
            self.dispute(where, f"формула переведена в LaTeX приближённо, проверь: {new_conv}")
        for e in self.rewrite(lm, [("c", ch) for ch in cand], "latex") or []:
            self.add(src.path, e)
        self.done(src.path, node.lineno, f"r.formula: {short(cand, 60)}")

    def _where_pair(self, rec, k: int, bi: int, ci: int, new_text: str) -> None:
        src, node = self._arg(rec, "where")
        elts = _py.list_elts(node) if node is not None else None
        if elts is None or k >= len(elts) or _py.list_elts(elts[k]) is None:
            return self.dispute(self._rec_where(rec), f"расшифровка изменена: «{short(new_text)}»")
        pair = _py.list_elts(elts[k])
        if len(pair) < 2 or not all(_py.is_str(x) for x in pair[:2]):
            return self.dispute(self._rec_where(rec), f"расшифровка изменена: «{short(new_text)}»")
        lm_s, lm_d = src.literal_map(pair[0]), src.literal_map(pair[1])
        if not (lm_s.ok and lm_d.ok):
            return self.dispute(self._rec_where(rec), f"расшифровка изменена: «{short(new_text)}»")
        sym_items = lm_s.items()
        sym_val = "".join(v for _k, v in sym_items)
        sym_tok, sym_back = self.tokenize(sym_items if "$" in sym_val else
                                          [("c", c) for c in "$" + sym_val + "$"])
        desc_tok, desc_back = self.tokenize(lm_d.items())
        dash = self.settings.get("dash") or "—"
        old_r = self.utext(self.base[bi])
        lead = "где " if old_r.startswith("где ") else ""
        fields = ([_tr.Field(None, lead)] if lead else []) + [
            _tr.Field("sym", sym_tok), _tr.Field(None, f" {dash} "), _tr.Field("desc", desc_tok)]
        res = _tr.transfer(fields, old_r, new_text)
        if res.issues:
            return self.dispute(self._rec_where(rec), "; ".join(res.issues) + f": «{short(new_text)}»")
        if not res.changed:
            return
        desc_items = self.detokenize(res.values["desc"], desc_back)
        if desc_items and desc_items[-1][1] in ";." and not lm_d.items()[-1:] == desc_items[-1:]:
            desc_items = desc_items[:-1]
        for e in self.rewrite(lm_d, desc_items, "where") or []:
            self.add(src.path, e)
        if res.values["sym"] != sym_tok:
            sym_new = self.detokenize(res.values["sym"], sym_back)
            text = "".join(v for _k, v in sym_new)
            if "$" not in sym_val:
                text = text.strip("$")
            for e in self.rewrite(lm_s, [("c", ch) for ch in text], "where") or []:
                self.add(src.path, e)
        self.done(src.path, pair[0].lineno, "r.formula: расшифровка")

    # ----------------------------------------------------------- table
    def _h_table(self, rid, rec, mods, dels) -> None:
        a = rec.get("a") or {}
        for bi, ci in mods:
            b, c = self.base[bi], self.cur[ci]
            if b.kind == "p":
                new_text = self._strip_todos(bi, ci)
                if new_text is None:
                    continue
                prefix = self._caption_prefix(self.utext(b), "table_label")
                new_text = self._keep_prefix(new_text, prefix, "table_label")
                self._str_arg(rec, "caption", bi, ci, new_text, prefix=prefix, label="подпись таблицы")
                continue
            if c.kind != "table":
                self.dispute(self._rec_where(rec), "таблицу заменили другим содержимым")
                continue
            self._table_rows(rec, b, c, bool(a.get("note")))
        for bi in dels:
            self.dispute(self._rec_where(rec), f"у таблицы удалена подпись «{short(self.base[bi].text)}»")

    def _cells(self, u: Unit) -> List[List[str]]:
        maths = iter(u.math)
        return [[self.utext(u, text=cell, maths=maths) for cell in row] for row in u.rows]

    def _table_rows(self, rec, b: Unit, c: Unit, has_note: bool) -> None:
        where = self._rec_where(rec)
        src, node = self._arg(rec, "rows")
        rows_node = node if _py.list_elts(node) is not None else None
        brows, crows = self._cells(b), self._cells(c)
        note_b = note_c = None
        if has_note:
            note_b = brows.pop() if brows else None
            if crows and len(crows[-1]) == 1 and len(brows[0] if brows else []) != 1:
                note_c = crows.pop()
        if note_b is not None and note_c is not None and note_b != note_c:
            label = (self.settings.get("note_label") or "Примечание")
            prefix_m = re.match(r"^\s*" + re.escape(label) + r"\s*[—–-]\s*", note_b[0])
            ok, issues = (False, ["нет литерала"])
            _s, nnode = self._arg(rec, "note")
            if nnode is not None and _py.is_str(nnode):
                ok, issues = self.transfer_str(src.path, nnode, note_b[0], note_c[0],
                                               prefix=prefix_m.group(0) if prefix_m else "")
            if not ok:
                self.dispute(where, f"примечание к таблице изменено: «{short(note_c[0])}»")
            else:
                self.done(src.path, nnode.lineno, "r.table: примечание")
        if brows == crows:
            return
        if rows_node is None:
            return self.dispute(where, "таблица изменена в Word, но rows не литерал: "
                                + "; ".join(" | ".join(short(x, 20) for x in r) for r in crows[:3]))
        elts = rows_node.elts
        if len(elts) != len(brows):
            return self.dispute(where, "таблица изменена в Word (строки не совпали со скриптом)")
        changed = 0
        ops = SequenceMatcher(None, ["\x1f".join(norm(x) for x in r) for r in brows],
                              ["\x1f".join(norm(x) for x in r) for r in crows], autojunk=False).get_opcodes()
        for tag, i1, i2, j1, j2 in ops:
            if tag == "equal":
                continue
            if tag == "replace" and i2 - i1 == j2 - j1:
                for k in range(i2 - i1):
                    changed += self._row_cells(src, elts[i1 + k], brows[i1 + k], crows[j1 + k], where)
                continue
            if tag in ("delete", "replace"):
                for i in range(i1, i2):
                    self.add(src.path, _py.delete_element(src, rows_node, i, "row"))
                    changed += 1
            if tag in ("insert", "replace"):
                code = ", ".join("[" + ", ".join(_py.py_str(self._plain(x)) for x in r) + "]"
                                 for r in crows[j1:j2])
                self.add(src.path, _py.insert_element(src, rows_node, i1 - 1, code, "row"))
                changed += 1
        if changed:
            self.done(src.path, rows_node.lineno, "r.table: ячейки/строки таблицы")

    def _row_cells(self, src, row_node, brow, crow, where) -> int:
        cells = _py.list_elts(row_node)
        if cells is None or len(cells) != len(brow):
            self.dispute(where, "строка таблицы изменена: " + " | ".join(short(x, 20) for x in crow))
            return 0
        if len(crow) != len(brow):
            if all(isinstance(x, ast.Constant) for x in cells):
                s, e = src.span(row_node)
                self.add(src.path, Edit(s, e, "[" + ", ".join(_py.py_str(self._plain(x)) for x in crow) + "]", "row"))
                return 1
            self.dispute(where, "число столбцов изменено: " + " | ".join(short(x, 20) for x in crow))
            return 0
        n = 0
        for cell_node, old, new in zip(cells, brow, crow):
            if norm(old) == norm(new):
                continue
            if not _py.is_str(cell_node):
                self.dispute(where, f"ячейка «{short(old, 30)}» → «{short(new, 30)}»: не литерал")
                continue
            ok, issues = self.transfer_str(src.path, cell_node, old, new, why="cell")
            if not ok:
                self.dispute(where, f"ячейка «{short(old, 30)}» → «{short(new, 30)}»: " + "; ".join(issues))
            else:
                n += 1
        return n

    def _plain(self, text: str) -> str:
        """Текст из Word → значение для скрипта: формулы — $LaTeX$."""
        out = []
        for ch in text:
            if _MATH_BASE <= ord(ch) < _MATH_BASE + 0x1000:
                out.append("$" + self._latex.get(ch, "") + "$")
            elif ch == IMG_CHAR:
                continue
            elif ord(ch) in (0xA0, 0x202F):
                out.append(" ")
            else:
                out.append(ch)
        return "".join(out)

    # ------------------------------------------------------------ list
    def _items_tree(self, rec):
        """Пункты списка в порядке вывода: (путь, узел-литерал)."""
        src, node = self._arg(rec, "items")
        if node is None or _py.list_elts(node) is None:
            return src, None, []
        flat: List[Tuple[Tuple[int, ...], Any, Any]] = []

        def walk(seq, path):
            for i, el in enumerate(seq.elts):
                if isinstance(el, ast.Tuple) and el.elts:
                    flat.append((path + (i,), el.elts[0], seq))
                    if len(el.elts) > 1 and _py.list_elts(el.elts[1]) is not None:
                        walk(el.elts[1], path + (i,))
                else:
                    flat.append((path + (i,), el, seq))
        walk(node, ())
        return src, node, flat

    def _h_list(self, rid, rec, mods, dels) -> None:
        src, node, flat = self._items_tree(rec)
        units = self._rec_units.get(rid, [])
        where = self._rec_where(rec)
        if node is None or len(flat) != len(units):
            for bi, ci in mods:
                self.dispute(where, f"пункт списка изменён: «{short(self.cur[ci].text)}» (items не литерал)")
            for bi in dels:
                self.dispute(where, f"пункт списка удалён: «{short(self.base[bi].text)}» (items не литерал)")
            return
        lettered = rec["m"] == "lettered"
        for bi, ci in mods:
            new_text = self._strip_todos(bi, ci)
            if new_text is None:
                continue
            k = units.index(bi)
            path, lit, _seq = flat[k]
            prefix = ""
            if lettered:
                m = re.match(r"^\s*[а-яёa-z]{1,2}\)\s*", self.utext(self.base[bi]))
                prefix = m.group(0) if m else ""
                if prefix and not new_text.startswith(prefix):
                    mm = re.match(r"^\s*[а-яёa-z]{1,2}\)\s*", new_text)
                    new_text = prefix + (new_text[mm.end():] if mm else new_text)
            if not _py.is_str(lit):
                self.dispute(where, f"пункт списка изменён: «{short(new_text)}» (не литерал)")
                continue
            ok, issues = self.transfer_str(src.path, lit, self.utext(self.base[bi]), new_text,
                                           prefix=prefix, why="item")
            if ok:
                self.done(src.path, lit.lineno, f"r.{rec['m']}: пункт {k + 1}")
            else:
                self.dispute(where, "; ".join(issues) + f": «{short(new_text)}»")
        for bi in sorted(dels, reverse=True):
            k = units.index(bi)
            path, lit, seq = flat[k]
            el = seq.elts[path[-1]]
            self.add(src.path, _py.delete_element(src, seq, path[-1], "item"))
            self.done(src.path, el.lineno, f"r.{rec['m']}: пункт удалён «{short(self.base[bi].text, 40)}»")

    # ------------------------------------------------------------ note
    def _h_note(self, rid, rec, mods, dels) -> None:
        a = rec.get("a") or {}
        units = self._rec_units.get(rid, [])
        label = self.settings.get("note_label") or "Примечание"
        for bi, ci in mods:
            new_text = self._strip_todos(bi, ci)
            if new_text is None:
                continue
            old_r = self.utext(self.base[bi])
            if isinstance(a.get("text"), str):
                m = re.match(r"^\s*" + re.escape(label) + r"\s*[—–-]\s*", old_r)
                prefix = m.group(0) if m else ""
                if prefix and not new_text.startswith(prefix):
                    new_text = prefix + re.sub(r"^\s*" + re.escape(label) + r"\s*[—–-]?\s*", "", new_text)
                self._str_arg(rec, "text", bi, ci, new_text, prefix=prefix, label="примечание")
            else:
                src, node = self._arg(rec, "text")
                k = units.index(bi) - 1
                elts = _py.list_elts(node) if node is not None else None
                if elts is None or k < 0 or k >= len(elts):
                    self.dispute(self._rec_where(rec), f"примечание изменено: «{short(new_text)}»")
                    continue
                m = re.match(r"^\s*\d+\.\s*", old_r)
                prefix = m.group(0) if m else ""
                ok, issues = self.transfer_str(src.path, elts[k], old_r, new_text, prefix=prefix)
                if ok:
                    self.done(src.path, elts[k].lineno, "r.note: пункт примечания")
                else:
                    self.dispute(self._rec_where(rec), "; ".join(issues))
        for bi in dels:
            self.dispute(self._rec_where(rec), f"часть примечания удалена: «{short(self.base[bi].text)}»")

    def _h_appendix(self, rid, rec, mods, dels) -> None:
        units = self._rec_units.get(rid, [])
        for bi, ci in mods:
            new_text = self._strip_todos(bi, ci)
            if new_text is None:
                continue
            if bi == units[-1]:
                self._str_arg(rec, "title", bi, ci, new_text, label="заголовок приложения")
            elif re.match(r"^\s*\(.*\)\s*$", self.base[bi].text):
                self._str_arg(rec, "status", bi, ci, new_text.strip(), prefix="", label="статус приложения")
            else:
                self.plan.info.append(f"«{short(self.base[bi].text)}» — обозначение приложения ставится автоматически")
        for bi in dels:
            self.dispute(self._rec_where(rec), f"у приложения удалена строка «{short(self.base[bi].text)}»")

    def _h_toc(self, rid, rec, mods, dels) -> None:
        for bi, ci in mods:
            self.plan.info.append(f"заголовок оглавления задаёт стиль (toc_title): «{short(self.cur[ci].text)}» не перенесён")

    # ------------------------------------------------------------- md
    def _md(self, file: str):
        text = self.base_text(file)
        if text is None:
            return None, None
        starts = [0] + [m.end() for m in re.finditer("\n", text)]
        return text, starts

    def _md_record(self, rid, rec, mods, dels) -> None:
        md = rec["md"]
        file = md.get("file")
        units = self._rec_units.get(rid, [])
        where = self.where(file, md["start"]) if file else "Markdown"
        text, starts = self._md(file) if file else (None, None)
        if text is None:
            for bi, ci in mods:
                self.dispute(where, f"Markdown изменён: «{short(self.cur[ci].text)}» (r.markdown строкой — правь вручную)")
            for bi in dels:
                self.dispute(where, f"Markdown удалён: «{short(self.base[bi].text)}»")
            return
        kind = md.get("kind")
        if dels and len(dels) == len(units):
            self.plan.md_dels.setdefault(file, []).append((md["start"], md["end"], kind))
            self.done(file, md["start"], f"блок Markdown удалён: «{short(self.base[units[0]].text or kind, 40)}»")
            return
        lines = text.split("\n")
        for bi, ci in mods:
            new_text = self._strip_todos(bi, ci)
            if new_text is None:
                continue
            old_r = self.utext(self.base[bi])
            span = None
            prefix = ""
            fix = None
            if kind == "paragraph":
                def cut(ln, line, last=md["end"]):
                    if ln == last:
                        m = re.search(r"\s*\{[^{}]*\}\s*$", line)
                        if m and re.search(r"\{\s*(?:\.\w+|align=\w+)", m.group(0)):
                            return 0, m.start()
                    return 0, len(line)
                span = MdSpan(text, starts, md["start"], md["end"], cut)
            elif kind == "heading":
                def cut(ln, line):
                    m = re.match(r"^\s*#{1,3}\s+", line)
                    a = m.end() if m else 0
                    mm = re.search(r"\s*\{[^{}]*\}\s*$", line)
                    return a, mm.start() if mm else len(line)
                span = MdSpan(text, starts, md["start"], md["start"], cut)
                m = _HEADING_NUM.match(old_r)
                if m and not _HEADING_NUM.match("".join(v for _k, v in span.items())):
                    prefix = m.group(0)
                    if not new_text.startswith(prefix):
                        mm = _HEADING_NUM.match(new_text)
                        new_text = prefix + (new_text[mm.end():] if mm else new_text)
                lvl = len(re.match(r"^\s*(#+)", lines[md["start"] - 1]).group(1))
                if lvl == 1 and self.settings.get("h1_uppercase"):
                    fix = self._case_fix
            elif kind == "list":
                k = units.index(bi)
                items = md.get("items") or []
                if k < len(items):
                    l1, l2 = items[k]

                    def cut(ln, line, first=l1):
                        if ln == first:
                            m = re.match(r"^(\s*)([-*–•]|\d+[.)]|[а-яё]\))\s+", line)
                            return (m.end() if m else 0), len(line)
                        return 0, len(line)
                    span = MdSpan(text, starts, l1, l2, cut)
                    m = re.match(r"^\s*[а-яёa-z]{1,2}\)\s*", old_r)
                    if m and not re.match(r"^\s*[а-яё]\)", "".join(v for _k, v in span.items())):
                        prefix = m.group(0)
            elif kind == "image" and self.base[bi].kind == "p":
                line = lines[md["start"] - 1]
                m = re.match(r"^(\s*!\[)(.*?)(\]\()", line)
                if m:
                    span = MdSpan(text, starts, md["start"], md["start"],
                                  lambda ln, l, a=m.start(2), b=m.end(2): (a, b))
                    prefix = self._caption_prefix(old_r, "figure_label")
                    new_text = self._keep_prefix(new_text, prefix, "figure_label")
            elif kind == "math" and self.base[bi].kind == "math":
                self._md_math(file, text, starts, md, self.base[bi], self.cur[ci])
                continue
            if span is None:
                self.dispute(where, f"Markdown ({kind}) изменён в Word: «{short(new_text)}» — поправь вручную")
                continue
            ok, issues = self.transfer_str(file, span, old_r, new_text, prefix=prefix, fix=fix,
                                           md=True)
            if ok:
                self.done(file, md["start"], f"Markdown ({kind}): текст")
            else:
                self.dispute(where, "; ".join(issues) + f": «{short(new_text)}»")
        if dels and kind == "list":
            items = md.get("items") or []
            for bi in dels:
                k = units.index(bi)
                if k < len(items):
                    self.plan.md_dels.setdefault(file, []).append((items[k][0], items[k][1], "item"))
                    self.done(file, items[k][0], f"Markdown: пункт удалён «{short(self.base[bi].text, 40)}»")
        elif dels:
            for bi in dels:
                self.dispute(where, f"часть блока Markdown удалена: «{short(self.base[bi].text)}»")

    def _md_math(self, file, text, starts, md, b: Unit, c: Unit) -> None:
        lines = text.split("\n")
        body = "\n".join(lines[md["start"] - 1:md["end"]])
        m = re.search(r"\$\$(.*?)\$\$", body, re.S)
        where = self.where(file, md["start"])
        if not m:
            return self.dispute(where, f"формула изменена: {c.math[0][1]}")
        new_key, new_conv = c.math[0][0], c.math[0][1]
        res = _tr.transfer([_tr.Field("v", m.group(1))], b.math[0][1], new_conv, chars=True)
        cand = res.values["v"] if not res.issues else None
        if cand is None or _omml.latex_canonical(cand) != new_key:
            cand = " " + new_conv + " "
        s = starts[md["start"] - 1] + m.start(1)
        self.add(file, Edit(s, s + len(m.group(1)), cand, "latex"))
        self.done(file, md["start"], f"Markdown: формула {short(cand.strip(), 50)}")

    # ----------------------------------------------------------- title
    def _title_mod(self, bi: int, ci: int) -> None:
        line = (self.title.get("lines") or {}).get(str(bi))
        new_text = self._strip_todos(bi, ci)
        if new_text is None:
            return
        if not line:
            return self.dispute("титул", f"строка титула изменена: «{short(new_text)}»")
        tpl = line["t"]
        values = self.title.get("values") or {}
        fields: List[_tr.Field] = []
        placeholders: Dict[str, str] = {}
        pos = 0
        for m in re.finditer(r"\{([A-Za-z_][A-Za-z0-9_]*)(?:\|([^{}]*))?\}", tpl):
            if m.start() > pos:
                fields.append(_tr.Field(None, tpl[pos:m.start()]))
            name = m.group(1)
            editable = name not in ("students", "teacher_line", "work_title", "teacher_regalia")
            value = values.get(name, "")
            if not value and m.group(2) is not None:
                value = placeholders[name] = m.group(2)      # «____» вместо пустого поля
            fields.append(_tr.Field(name if editable else None, value))
            pos = m.end()
        if pos < len(tpl):
            fields.append(_tr.Field(None, tpl[pos:]))
        old_r = self.utext(self.base[bi])
        fix = self._case_fix if line.get("caps") else None
        res = _tr.transfer(fields, old_r, new_text, fix=fix)
        if res.issues:
            return self.dispute("титул", "; ".join(res.issues) + f": «{short(new_text)}»")
        for ig in res.ignored:
            self.plan.info.append(f"на титуле правка текста шаблона не переносится: {ig}")
        for name, value in res.values.items():
            old = values.get(name, "")
            if name in placeholders and value == placeholders[name]:
                continue
            if value != old:
                self._title_write(name, old, value.strip())

    def _title_write(self, name: str, old: str, value: str) -> None:
        origins = self.title.get("origins") or {}
        origin = origins.get(name) or {"src": "empty"}
        src_kind = origin.get("src")
        known = set(self.settings.get("title_fields") or [])
        key = "GOST_REPORT_" + name.upper() if name in known or not known \
            else "GOST_REPORT_EXTRA_" + name.upper()
        if self.settings.get("use_env") is False:
            # Report(use_env=False): титул только из TitleConfig
            if name in known and self._title_config_edit(name, old, value):
                return
            return self.dispute("титул", f"{name}: «{old}» → «{value}» — впиши в TitleConfig(...)")
        if src_kind == "os":
            return self.dispute("титул", f"{name}: «{old}» → «{value}», но значение задано "
                                f"переменной окружения {key} — поменяй её")
        if src_kind == "build" or (src_kind in ("default", "profile", "empty") and name in WORK_FIELDS):
            if self._title_config_edit(name, old, value):
                return
        if src_kind == "global":
            self.plan.info.append(f"{key} задан в глобальном конфиге; для этого проекта "
                                  f"значение переопределено в .gost-report.env")
        env_file = origin.get("path") if src_kind == "subject" else self._subject_env()
        if not env_file:
            return self.dispute("титул", f"{name}: «{old}» → «{value}» — некуда записать")
        self._env_set(env_file, key, value, f"титул: {name} «{old}» → «{value}»")

    def _subject_env(self) -> Optional[str]:
        for f in self.sources:
            if f.endswith("/.gost-report.env") or f.endswith("\\.gost-report.env"):
                return f
        root = self.settings.get("root")
        return str(Path(root) / ".gost-report.env") if root else None

    def _title_config_edit(self, name: str, old: str, value: str) -> bool:
        main = str(self.script)
        src = self.py(main)
        if src is None:
            return False
        calls = [c for c in src.calls() if _py.func_name(c) == "TitleConfig"]
        if len(calls) != 1:
            return False
        call = calls[0]
        kw = next((k for k in call.keywords if k.arg == name), None)
        if kw is not None:
            if not _py.is_str(kw.value):
                return False
            lm = src.literal_map(kw.value)
            if not lm.ok:
                return False
            for e in self.rewrite(lm, [("c", ch) for ch in value], "title") or []:
                self.add(main, e)
            self.done(main, kw.value.lineno, f"титул: {name} «{old}» → «{value}»")
            return True
        if not call.keywords:
            return False
        last = call.keywords[-1]
        s, e = src.span(last.value)
        multiline = len({k.lineno for k in call.keywords}) == len(call.keywords) > 1
        if multiline:
            ind = " " * (src.off(last.value.lineno, last.value.col_offset)
                         - src.line_starts[last.lineno - 1] - len(last.arg) - 1)
            m = re.match(r"\s*,", src.text[e:])
            pos = e + (m.end() if m else 0)
            text = ("" if m else ",") + "\n" + ind + f"{name}={_py.py_str(value)},"
        else:
            pos, text = e, f", {name}={_py.py_str(value)}"
        self.add(main, Edit(pos, pos, text, "title"))
        self.done(main, last.lineno, f"титул: {name}=«{value}» (было «{old}»)")
        return True

    def _env_set(self, file: str, key: str, value: str, what: str) -> None:
        text = self.base_text(file)
        if text is None:
            text = ""
            self._base_text[file] = ""
            self.sources.setdefault(file, {"sha256": None})
        q = '"' if '"' not in value else "'"
        line_new = f"{key}={q}{value}{q}"
        ms = list(re.finditer(r"(?m)^[ \t]*(?:export[ \t]+)?" + re.escape(key) + r"[ \t]*=.*$", text))
        if ms:
            m = ms[-1]
            exp = "export " if m.group(0).lstrip().startswith("export") else ""
            self.add(file, Edit(m.start(), m.end(), exp + line_new, "env"))
            line = text[:m.start()].count("\n") + 1
        else:
            head = "" if text else "# gost-report: настройки предмета (ищется вверх от build.py)\n"
            sep = "" if not text or text.endswith("\n") else "\n"
            self.add(file, Edit(len(text), len(text), sep + head + line_new + "\n", "env"))
            line = text.count("\n") + (2 if head else 1)
        self.done(file, line, what)

    # ------------------------------------------------- comments / todo
    def _comments_and_todos(self, bi: int, ci: int, tag: str) -> None:
        c = self.cur[ci]
        for cid in c.comments:
            com = self.comments.get(cid)
            if com is None or not com.text.strip():
                continue
            who = f" ({com.author})" if com.author else ""
            self._todo_for(bi, ci, f"комментарий Word{who}: {com.text.strip()}", before=True)

    def _todo_for(self, bi: Optional[int], ci: Optional[int], text: str, *, before: bool,
                  anchor_after: Optional[int] = None) -> None:
        """# TODO(gr): text — над вызовом блока bi (или после anchor_after)."""
        text = " ".join(text.split())
        ctx_unit = self.base[bi] if bi is not None else (
            self.base[anchor_after] if anchor_after is not None and anchor_after >= 0 else None)
        ctx = f" [в отчёте у «{short(ctx_unit.text, 40)}»]" if ctx_unit is not None and ctx_unit.text else ""
        target = bi if bi is not None else anchor_after
        placed = False
        if target is not None and target >= 0:
            placed = self._place_todo(target, text, before=bi is not None, ctx=ctx)
        if not placed:
            main = str(self.script)
            src = self.py(main)
            if src is not None and src.tree.body:
                last = src.tree.body[-1]
                ed = src.insert_after(last, [f"# {TODO_TAG}: {text}{ctx}"], "todo")
                self.add(main, ed)
                self.plan.todos.append(Item(self.where(main, last.end_lineno + 1), text + ctx))
            else:
                self.plan.todos.append(Item("отчёт", text + ctx + " (не удалось вписать в скрипт)"))

    def _place_todo(self, bi: int, text: str, *, before: bool, ctx: str) -> bool:
        u = self.base[bi]
        if u.rec == -2:                       # титул: над TitleConfig(...)
            main = str(self.script)
            src = self.py(main)
            calls = [c for c in src.calls() if _py.func_name(c) == "TitleConfig"] if src else []
            if len(calls) == 1:
                top = src.stmt_of(calls[0])
                self.add(main, src.insert_before(top, _wrap_comment(f"# {TODO_TAG}: {text}", 96), "todo"))
                self.plan.todos.append(Item(self.where(main, top.lineno), text))
                return True
            return False
        rec = self.records[u.rec] if 0 <= u.rec < len(self.records) else None
        if rec is None:
            return False
        md = rec.get("md")
        if md and md.get("file"):
            file = md["file"]
            src_text, starts = self._md(file)
            if src_text is None:
                return False
            line = md["start"] if before else md["end"]
            pos = starts[line - 1] if before else (starts[line] if line < len(starts) else len(src_text))
            pre = "" if before or src_text[:pos].endswith("\n") else "\n"
            if not before:
                pre += "\n"                      # отдельным блоком после абзаца
            self.add(file, Edit(pos, pos, pre + f"<!-- {TODO_TAG}: {text} -->\n", "todo"))
            self.plan.todos.append(Item(self.where(file, line), text))
            return True
        src, call = self._call(rec)
        if call is None:
            return False
        stmt = src.stmt_of(call)
        # над циклом/функцией верхнего уровня, если вызов внутри них
        top = stmt
        while True:
            parent = src.parents.get(top)
            if parent is None or isinstance(parent, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)):
                break
            top = parent if isinstance(parent, ast.stmt) else src.stmt_of(parent)
        lines = _wrap_comment(f"# {TODO_TAG}: {text}", 96)
        if before or top is not stmt:
            self.add(src.path, src.insert_before(top, lines, "todo"))
            self.plan.todos.append(Item(self.where(src.path, top.lineno), text))
        else:
            self.add(src.path, src.insert_after(top, lines, "todo"))
            self.plan.todos.append(Item(self.where(src.path, top.end_lineno + 1), text))
        return True

    # ------------------------------------------------------- insertion
    def _insert_run(self, anchor_bi: int, cis: List[int]) -> None:
        units = [self.cur[ci] for ci in cis]
        anchor = self.base[anchor_bi] if anchor_bi >= 0 else None
        # TODO-абзацы и комментарии
        content: List[int] = []
        for ci in cis:
            u = self.cur[ci]
            for cid in u.comments:
                com = self.comments.get(cid)
                if com and com.text.strip():
                    who = f" ({com.author})" if com.author else ""
                    self._todo_for(None, None, f"комментарий Word{who}: {com.text.strip()}",
                                   before=False, anchor_after=anchor_bi)
            if u.kind == "p" and not u.code:
                m = TODO_LINE.match(self.utext(u))
                if m:
                    self._todo_for(None, None, m.group(1), before=False, anchor_after=anchor_bi)
                    continue
            if u.kind == "p" and not norm(u.text) and not u.code:
                continue
            content.append(ci)
        if not content:
            return
        # Пункты списка / строки кода, продолжающие блок-якорь
        if anchor is not None and 0 <= anchor.rec < len(self.records):
            rec = self.records[anchor.rec]
            if rec["m"] in LISTS and all(self.cur[ci].list_kind for ci in content) and not rec.get("md"):
                return self._insert_items(anchor_bi, rec, content)
            if rec["m"] == "code" and all(self.cur[ci].code for ci in content):
                self._code_ins = getattr(self, "_code_ins", {})
                self._code_ins.setdefault(anchor.rec, {}).setdefault(anchor_bi, []).extend(content)
                self._h_code(anchor.rec, rec, [], [])
                return
        target = self._insertion_point(anchor_bi)
        texts = " / ".join(short(self.cur[ci].text or "[" + self.cur[ci].kind + "]", 30) for ci in content[:3])
        if target is None:
            self.dispute("отчёт", f"вставлено в Word, но место в скрипте не определить: «{texts}»")
            return
        kind, file, info = target
        if kind == "md":
            lines = self._gen_md(content)
            text, starts = self._md(file)
            line = info
            pos = starts[line] if line < len(starts) else len(text)
            pre = "" if text[:pos].endswith("\n") or not text else "\n"
            self.add(file, Edit(pos, pos, pre + "\n" + "\n".join(lines) + "\n", "insert"))
            self.done(file, line + 1, f"Markdown: вставлено «{texts}»")
            return
        src, stmt, recv, after = info
        lines = self._gen_py(content, recv)
        if not lines:
            return
        ed = src.insert_after(stmt, lines, "insert") if after else src.insert_before(stmt, lines, "insert")
        self.add(src.path, ed)
        self.done(src.path, (stmt.end_lineno + 1) if after else stmt.lineno, f"вставлено: «{texts}»")

    def _insertion_point(self, anchor_bi: int):
        """Куда вставлять блоки после base[anchor_bi]: ("py", file,
        (src, stmt, receiver, after)) или ("md", file, строка)."""
        def py_target(rid, after):
            rec = self.records[rid]
            if self._restructurable(rec) is not None:
                return None
            src, call = self._call(rec)
            stmt = src.stmt_of(call)
            return ("py", src.path, (src, stmt, src.receiver(call) or src.report_var(), after))

        idx = anchor_bi
        if idx >= 0:
            u = self.base[idx]
            if 0 <= u.rec < len(self.records):
                units = self._rec_units.get(u.rec, [])
                rec = self.records[u.rec]
                if units and units[-1] == idx:
                    md = rec.get("md")
                    if md:
                        if not md.get("file"):
                            return None
                        if md.get("kind") == "list" and md.get("items"):
                            return ("md", md["file"], md["end"])
                        return ("md", md["file"], md["end"])
                    return py_target(u.rec, True)
                return None
        # перед первым блоком после места вставки (начало документа, после титула)
        nxt = next((i for i in range(max(anchor_bi + 1, 0), len(self.base))
                    if self.base[i].rec >= 0), None)
        if nxt is None:
            return None
        u = self.base[nxt]
        units = self._rec_units.get(u.rec, [])
        if not units or units[0] != nxt:
            return None
        rec = self.records[u.rec]
        md = rec.get("md")
        if md:
            return ("md", md["file"], md["start"] - 1) if md.get("file") else None
        return py_target(u.rec, False)

    def _insert_items(self, anchor_bi: int, rec, content: List[int]) -> None:
        src, node, flat = self._items_tree(rec)
        units = self._rec_units.get(self.base[anchor_bi].rec, [])
        if node is None or len(flat) != len(units):
            return self.dispute(self._rec_where(rec), "в список вставлены пункты, но items не литерал")
        k = units.index(anchor_bi)
        path, _lit, seq = flat[k]
        code = []
        for ci in content:
            t = self._plain(self._strip_marker(self.utext(self.cur[ci]), rec["m"]))
            code.append(_py.py_str(t))
        # вставка в тот же уровень вложенности, что и якорь
        idx = path[-1]
        self.add(src.path, _py.insert_elements(src, seq, idx, code, "item"))
        self.done(src.path, seq.elts[idx].lineno, f"r.{rec['m']}: добавлено пунктов {len(code)}")

    @staticmethod
    def _strip_marker(text: str, method: str) -> str:
        if method == "lettered":
            return re.sub(r"^\s*[а-яёa-z]{1,2}\)\s*", "", text)
        return text

    # ---------------------------------------------------- generation
    def _blocks(self, content: List[int]) -> List[Tuple[str, Any]]:
        """Вставленные блоки → вызовы: группы пунктов, кода, рисунок+подпись…"""
        out: List[Tuple[str, Any]] = []
        i = 0
        fig_label = self.settings.get("figure_label") or "Рисунок"
        tbl_label = self.settings.get("table_label") or "Таблица"
        while i < len(content):
            u = self.cur[content[i]]
            text = self.utext(u)
            if u.kind == "image":
                cap = ""
                if i + 1 < len(content):
                    nxt = self.utext(self.cur[content[i + 1]])
                    m = re.match(r"^\s*(?:" + re.escape(fig_label) + r"|Рис\.?)\s*[\dА-ЯA-Z.]*\s*[—–\-.:]?\s*(.*)$", nxt, re.I | re.S)
                    if m and self.cur[content[i + 1]].kind == "p":
                        cap = m.group(1)
                        i += 1
                out.append(("figure", (u, cap)))
                i += 1
                continue
            m = re.match(r"^\s*(?:" + re.escape(tbl_label) + r"|Табл\.?)\s*[\dА-ЯA-Z.]*\s*[—–\-.:]?\s*(.*)$", text, re.I | re.S)
            if u.kind == "p" and m and i + 1 < len(content) and self.cur[content[i + 1]].kind == "table":
                out.append(("table", (self.cur[content[i + 1]], m.group(1))))
                i += 2
                continue
            if u.kind == "table":
                out.append(("table", (u, "")))
                i += 1
                continue
            if u.kind == "math":
                where = None
                if i + 1 < len(content):
                    nxt = self.utext(self.cur[content[i + 1]])
                    if re.match(r"^\s*где\s", nxt):
                        where = re.sub(r"^\s*где\s+", "", nxt)
                        i += 1
                out.append(("formula", (u, where)))
                i += 1
                continue
            if u.level:
                out.append((f"h{min(u.level, 3)}", text))
                i += 1
                continue
            if u.code:
                lines = []
                while i < len(content) and self.cur[content[i]].code:
                    lines.append(self.cur[content[i]].text.rstrip())
                    i += 1
                out.append(("code", "\n".join(lines)))
                continue
            if u.list_kind:
                kind = u.list_kind
                items = []
                while i < len(content) and self.cur[content[i]].list_kind == kind:
                    items.append(self.utext(self.cur[content[i]]))
                    i += 1
                out.append((kind, items))
                continue
            if u.bold and re.match(r"^\s*Задание\b", text):
                out.append(("task", text))
            else:
                out.append(("text", text))
            i += 1
        return out

    def _gen_py(self, content: List[int], recv: str) -> List[str]:
        lines: List[str] = []
        for kind, data in self._blocks(content):
            if kind in ("text", "task", "h1", "h2", "h3"):
                text = self._plain(data)
                if kind == "h1" and self.settings.get("h1_uppercase") and text.isupper():
                    text = self._case_fix(text, True)
                lines.extend(_call_lines(recv, kind, text))
            elif kind == "code":
                lines.extend(_call_lines(recv, "code", data, code=True))
            elif kind in LISTS:
                items = [self._plain(self._strip_marker(t, kind)) for t in data]
                lines.append(f"{recv}.{kind}([")
                lines.extend(f"    {_py.py_str(t, prefer_raw='$' in t)}," for t in items)
                lines.append("])")
            elif kind == "figure":
                u, cap = data
                path = self._save_image(u.images[0], "word") if u.images else None
                if not path:
                    lines.append(f"# {TODO_TAG}: вставлен рисунок, но картинку не удалось извлечь")
                    continue
                if not cap:
                    lines.append(f"# {TODO_TAG}: подпись к рисунку {Path(path).name}")
                lines.append(f"{recv}.figure({_py.py_str(Path(path).name)}, "
                             f"{_py.py_str(self._plain(cap))})")
            elif kind == "table":
                u, cap = data
                rows = self._cells(u)
                lines.append(f"{recv}.table([")
                for r in rows:
                    lines.append("    [" + ", ".join(_py.py_str(self._plain(x), prefer_raw='$' in x) for x in r) + "],")
                lines.append(f"], caption={_py.py_str(self._plain(cap))})")
                if not cap:
                    lines.insert(len(lines) - len(rows) - 2, f"# {TODO_TAG}: подпись к таблице")
            elif kind == "formula":
                u, where = data
                latex = u.math[0][1] if u.math else ""
                arg = _py.py_str(latex, prefer_raw=True)
                if where:
                    lines.append(f"{recv}.formula({arg}, where={_py.py_str(self._plain(where), prefer_raw=True)})")
                else:
                    lines.append(f"{recv}.formula({arg})")
        return lines

    def _gen_md(self, content: List[int]) -> List[str]:
        out: List[str] = []
        for kind, data in self._blocks(content):
            if out:
                out.append("")
            if kind in ("text", "task"):
                out.append(_md_escape(self._plain(data)))
            elif kind in ("h1", "h2", "h3"):
                text = self._plain(data)
                if kind == "h1" and self.settings.get("h1_uppercase") and text.isupper():
                    text = self._case_fix(text, True)
                out.append("#" * int(kind[1]) + " " + text)
            elif kind == "code":
                out.extend(["```", data, "```"])
            elif kind in LISTS:
                for n, t in enumerate(data, 1):
                    t = _md_escape(self._plain(self._strip_marker(t, kind)))
                    mark = "-" if kind == "bullet" else (f"{n}." if kind == "numbered" else "а)")
                    out.append(f"{mark} {t}")
            elif kind == "figure":
                u, cap = data
                path = self._save_image(u.images[0], "word") if u.images else None
                if path:
                    out.append(f"![{self._plain(cap)}]({Path(path).name})")
                    if not cap:
                        out.append(f"<!-- {TODO_TAG}: подпись к рисунку -->")
            elif kind == "table":
                u, cap = data
                rows = self._cells(u)
                out.append(f"Таблица: {self._plain(cap)}")
                if rows:
                    out.append("| " + " | ".join(self._plain(x) for x in rows[0]) + " |")
                    out.append("|" + "|".join("---" for _ in rows[0]) + "|")
                    for r in rows[1:]:
                        out.append("| " + " | ".join(self._plain(x) for x in r) + " |")
            elif kind == "formula":
                u, where = data
                out.append("$$ " + (u.math[0][1] if u.math else "") + " $$")
                if where:
                    out.append("где " + self._plain(where))
        return out


# ------------------------------------------------------------ helpers

def _site_key(site: Dict[str, Any]) -> Tuple:
    return tuple(site.get(k) for k in ("file", "line", "col", "end_line", "end_col"))


def _rel(file: str, script: Path) -> str:
    p = Path(file)
    for base in (script.parent, script.parent.parent):
        try:
            return str(p.relative_to(base))
        except ValueError:
            continue
    return p.name


def _wrap_comment(text: str, width: int) -> List[str]:
    if len(text) <= width:
        return [text]
    out, cur = [], ""
    for w in text.split(" "):
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur)
            cur = "#   " + w
        else:
            cur = (cur + " " + w) if cur else w
    if cur:
        out.append(cur)
    return out


def _call_lines(recv: str, method: str, text: str, *, code: bool = False) -> List[str]:
    """r.text("…") в одну строку или с переносом литерала по словам."""
    raw = "$" in text and "\\" in text
    head = f"{recv}.{method}("
    lit = _py.py_str(text, prefer_raw=raw)
    if len(head) + len(lit) + 1 <= 92 and "\n" not in text:
        return [head + lit + ")"]
    if code:
        parts = [ln + "\n" for ln in text.split("\n")]
        parts[-1] = parts[-1][:-1]
        parts = [p for p in parts if p]
    else:
        parts = _py._wrap_body(text, 88 - len(head))
    lits = [_py.py_str(p, prefer_raw=raw) for p in parts] or ['""']
    pad = " " * len(head)
    out = [head + lits[0]] + [pad + x for x in lits[1:]]
    out[-1] += ")"
    return out


def _md_escape(text: str) -> str:
    return re.sub(r"(?<!\\)@(?=(?:fig|tbl|eq|app):)", r"\\@", text)
