"""Точечная правка Python-исходника build-скрипта.

Правки минимальные: в строковом литерале меняются только символы, которые
поменял пользователь (кавычки, перенос по строкам, f-выражения {…} и
экранирование остаются как были). Короткий diff — чище трёхстороннее
слияние с правками агента и понятнее ревью.

LiteralMap — карта «символ значения ↔ место в файле» для str-литерала
(в т.ч. неявная конкатенация "…" "…" через строки и f-строки).
"""
from __future__ import annotations

import ast
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

_PREFIX_RE = re.compile(r"([rRbBuUfF]{0,2})('''|\"\"\"|'|\")")
_SIMPLE_ESC = {"\\": "\\", "'": "'", '"': '"', "a": "\a", "b": "\b",
               "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}


@dataclass
class Edit:
    start: int
    end: int
    text: str
    why: str = ""


class PySource:
    def __init__(self, path: str, text: str):
        self.path = path
        self.text = text
        self.tree = ast.parse(text)
        self.line_starts = [0]
        for m in re.finditer("\n", text):
            self.line_starts.append(m.end())
        self.lines = text.split("\n")
        self.parents: Dict[Any, Any] = {}
        for node in ast.walk(self.tree):
            for ch in ast.iter_child_nodes(node):
                self.parents[ch] = node
        self._calls: Optional[List[ast.Call]] = None
        self._by_pos: Optional[Dict[Tuple, ast.Call]] = None

    # ------------------------------------------------------------ offsets
    def off(self, lineno: int, col_byte: int) -> int:
        line = self.lines[lineno - 1]
        col = len(line.encode("utf-8")[:col_byte].decode("utf-8", errors="ignore"))
        return self.line_starts[lineno - 1] + col

    def span(self, node) -> Tuple[int, int]:
        return (self.off(node.lineno, node.col_offset),
                self.off(node.end_lineno, node.end_col_offset))

    def line_of(self, offset: int) -> int:
        lo, hi = 0, len(self.line_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.line_starts[mid] <= offset:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    # -------------------------------------------------------------- calls
    def calls(self) -> List[ast.Call]:
        if self._calls is None:
            self._calls = [n for n in ast.walk(self.tree) if isinstance(n, ast.Call)]
        return self._calls

    def find_call(self, site: Dict[str, Any], method: str) -> Optional[ast.Call]:
        if site.get("col") is not None:
            if self._by_pos is None:
                self._by_pos = {(c.lineno, c.col_offset, c.end_lineno, c.end_col_offset): c
                                for c in self.calls()}
            key = (site["line"], site["col"], site.get("end_line"), site.get("end_col"))
            if key in self._by_pos:
                return self._by_pos[key]
        name = method.split(".")[-1]
        line = site.get("line")
        cands = [c for c in self.calls()
                 if c.lineno <= line <= c.end_lineno and func_name(c) == name]
        if len(cands) == 1:
            return cands[0]
        starting = [c for c in cands if c.lineno == line]
        return starting[0] if len(starting) == 1 else None

    @staticmethod
    def call_arg(call: ast.Call, name: str, pos_names: Sequence[str]):
        for kw in call.keywords:
            if kw.arg == name:
                return kw.value
        if name in pos_names:
            i = list(pos_names).index(name)
            if i < len(call.args) and not any(isinstance(a, ast.Starred)
                                              for a in call.args[:i + 1]):
                return call.args[i]
        return None

    def receiver(self, call: ast.Call) -> Optional[str]:
        """«r» в r.text(…), «r» в r.plot.line(…)."""
        f = call.func
        while isinstance(f, ast.Attribute):
            f = f.value
        if isinstance(f, ast.Name):
            return f.id
        return None

    def report_var(self) -> str:
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) \
                    and func_name(node.value) == "Report" and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name):
                return node.targets[0].id
        return "r"

    # --------------------------------------------------------- statements
    def stmt_of(self, node):
        cur = node
        while cur is not None and not isinstance(cur, ast.stmt):
            cur = self.parents.get(cur)
        return cur

    def scope_body(self, stmt) -> Optional[List[Any]]:
        parent = self.parents.get(stmt)
        if parent is None:
            return None
        for field in ("body", "orelse", "finalbody", "handlers"):
            body = getattr(parent, field, None)
            if isinstance(body, list) and stmt in body:
                return body
        return None

    def in_loop(self, node) -> bool:
        cur = self.parents.get(node)
        while cur is not None:
            if isinstance(cur, (ast.For, ast.AsyncFor, ast.While, ast.comprehension,
                                ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp,
                                ast.Lambda)):
                return True
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return False
            cur = self.parents.get(cur)
        return False

    def indent(self, stmt) -> str:
        line = self.lines[stmt.lineno - 1]
        return line[: len(line) - len(line.lstrip())]

    def alone(self, stmt) -> bool:
        s, e = self.span(stmt)
        before = self.text[self.line_starts[stmt.lineno - 1]:s]
        after_line_end = self.text.find("\n", e)
        after = self.text[e: after_line_end if after_line_end >= 0 else len(self.text)]
        return not before.strip() and (not after.strip() or after.strip().startswith("#"))

    def stmt_line_span(self, stmt) -> Tuple[int, int]:
        """Целые строки оператора (с переводом строки в конце)."""
        start = self.line_starts[stmt.lineno - 1]
        end_nl = self.text.find("\n", self.span(stmt)[1])
        end = len(self.text) if end_nl < 0 else end_nl + 1
        return start, end

    def delete_stmt(self, stmt, why: str = "") -> Optional[Edit]:
        if not self.alone(stmt):
            s, e = self.span(stmt)
            m = re.match(r"\s*;", self.text[e:])
            if m:
                return Edit(s, e + m.end(), "", why)
            return None
        body = self.scope_body(stmt)
        start, end = self.stmt_line_span(stmt)
        if body is not None and len(body) == 1:
            return Edit(start, end, self.indent(stmt) + "pass\n", why)
        return Edit(start, end, "", why)

    def insert_after(self, stmt, lines: Sequence[str], why: str = "") -> Edit:
        _, end = self.stmt_line_span(stmt)
        ind = self.indent(stmt)
        prefix = "" if self.text[:end].endswith("\n") or not end else "\n"
        body = "".join(ind + ln + "\n" if ln else "\n" for ln in lines)
        return Edit(end, end, prefix + body, why)

    def insert_before(self, stmt, lines: Sequence[str], why: str = "") -> Edit:
        start = self.line_starts[stmt.lineno - 1]
        ind = self.indent(stmt)
        return Edit(start, start, "".join(ind + ln + "\n" for ln in lines), why)

    def names_used_after(self, stmt, names: Sequence[str]) -> bool:
        s = self.span(stmt)[1]
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Name) and node.id in names and \
                    isinstance(node.ctx, ast.Load) and self.span(node)[0] >= s:
                return True
        return False

    # ----------------------------------------------------------- literals
    def resolve_str(self, node, call=None):
        """Строковый литерал за аргументом: сам литерал или единственное
        присваивание имени литералу в той же области видимости."""
        if is_str(node):
            return node
        if isinstance(node, ast.Name):
            scope = self._scope(call or node)
            assigns = []
            for n in ast.walk(scope):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and \
                        isinstance(n.targets[0], ast.Name) and n.targets[0].id == node.id:
                    assigns.append(n)
                elif isinstance(n, (ast.AugAssign, ast.AnnAssign, ast.For)) and \
                        _binds(n, node.id):
                    return None
            if len(assigns) == 1 and is_str(assigns[0].value):
                return assigns[0].value
        return None

    def _scope(self, node):
        cur = self.parents.get(node)
        while cur is not None and not isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                        ast.Module)):
            cur = self.parents.get(cur)
        return cur or self.tree

    def str_nodes_with_value(self, value: str) -> List[Any]:
        out = []
        for n in ast.walk(self.tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value == value:
                if not isinstance(self.parents.get(n), ast.JoinedStr):
                    out.append(n)
        return out

    def literal_map(self, node) -> "LiteralMap":
        return LiteralMap(self, node)


def func_name(call: ast.Call) -> str:
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return ""


def is_str(node) -> bool:
    return (isinstance(node, ast.Constant) and isinstance(node.value, str)) or \
        isinstance(node, ast.JoinedStr)


def _binds(n, name: str) -> bool:
    targets = []
    if isinstance(n, ast.AugAssign):
        targets = [n.target]
    elif isinstance(n, ast.AnnAssign):
        targets = [n.target]
    elif isinstance(n, ast.For):
        targets = [n.target]
    for t in targets:
        for x in ast.walk(t):
            if isinstance(x, ast.Name) and x.id == name:
                return True
    return False


# ------------------------------------------------------------ LiteralMap

@dataclass
class Piece:
    start: int
    end: int
    prefix: str
    quote: str
    raw: bool
    fstr: bool
    body_start: int
    body_end: int


@dataclass
class Tok:
    kind: str            # "c" — символ значения, "x" — поле f-строки {…}
    value: str
    start: int
    end: int
    piece: int


class LiteralMap:
    """Значение str-литерала по символам с местом каждого в файле."""

    def __init__(self, src: PySource, node):
        self.src = src
        self.node = node
        self.pieces: List[Piece] = []
        self.toks: List[Tok] = []
        self.ok = False
        try:
            s, e = src.span(node)
            self._scan(src.text, s, e)
            self.ok = self._verify(node)
        except (ValueError, IndexError):
            self.ok = False

    # -- разбор
    def _scan(self, text: str, s: int, e: int) -> None:
        i = s
        while i < e:
            c = text[i]
            if c in " \t\r\n\f":
                i += 1
                continue
            if c == "\\" and text[i + 1:i + 2] == "\n":
                i += 2
                continue
            if c == "#":
                nl = text.find("\n", i)
                i = e if nl < 0 else nl + 1
                continue
            m = _PREFIX_RE.match(text, i)
            if not m:
                raise ValueError(f"не строковый литерал в {i}")
            prefix, quote = m.group(1), m.group(2)
            raw = "r" in prefix.lower()
            fstr = "f" in prefix.lower()
            if "b" in prefix.lower():
                raise ValueError("bytes")
            body_start = m.end()
            j = body_start
            pi = len(self.pieces)
            while True:
                if j >= len(text):
                    raise ValueError("нет закрывающей кавычки")
                if text.startswith(quote, j):
                    break
                ch = text[j]
                if ch == "\\":
                    if raw:
                        self.toks.append(Tok("c", "\\", j, j + 1, pi))
                        nxt = text[j + 1]
                        self.toks.append(Tok("c", nxt, j + 1, j + 2, pi))
                        j += 2
                        continue
                    val, ln = _decode_escape(text, j)
                    if val is not None:
                        for k, vc in enumerate(val):
                            # многосимвольное значение одной escape-последовательности
                            self.toks.append(Tok("c", vc, j, j + ln, pi) if k == 0
                                             else Tok("c", vc, j + ln, j + ln, pi))
                    j += ln
                    continue
                if fstr and ch == "{":
                    if text[j + 1:j + 2] == "{":
                        self.toks.append(Tok("c", "{", j, j + 2, pi))
                        j += 2
                        continue
                    k = _field_end(text, j)
                    self.toks.append(Tok("x", text[j:k], j, k, pi))
                    j = k
                    continue
                if fstr and ch == "}" and text[j + 1:j + 2] == "}":
                    self.toks.append(Tok("c", "}", j, j + 2, pi))
                    j += 2
                    continue
                self.toks.append(Tok("c", ch, j, j + 1, pi))
                j += 1
            self.pieces.append(Piece(i, j + len(quote), prefix, quote, raw, fstr,
                                     body_start, j))
            i = j + len(quote)

    def _verify(self, node) -> bool:
        if isinstance(node, ast.Constant):
            return not any(t.kind == "x" for t in self.toks) and \
                "".join(t.value for t in self.toks) == node.value
        if isinstance(node, ast.JoinedStr):
            parts: List[Tuple[str, str]] = []
            for v in node.values:
                if isinstance(v, ast.Constant):
                    if parts and parts[-1][0] == "c":
                        parts[-1] = ("c", parts[-1][1] + v.value)
                    else:
                        parts.append(("c", v.value))
                else:
                    parts.append(("x", ""))
            mine: List[Tuple[str, str]] = []
            for t in self.toks:
                if t.kind == "c":
                    if mine and mine[-1][0] == "c":
                        mine[-1] = ("c", mine[-1][1] + t.value)
                    else:
                        mine.append(("c", t.value))
                else:
                    mine.append(("x", ""))
            return mine == parts
        return False

    # -- значение
    def items(self) -> List[Tuple[str, str]]:
        return [(t.kind, t.value) for t in self.toks]

    @property
    def multiline(self) -> bool:
        return len({self.src.line_of(p.start) for p in self.pieces}) > 1

    # -- правка
    def edit(self, a: int, b: int, new: Sequence[Tuple[str, str]], why: str = "") -> Optional[Edit]:
        """Заменить токены [a, b) на new (("c", символ) / ("x", исходник поля))."""
        if not self.toks:
            p = self.pieces[0]
            pi = 0
            start = end = p.body_start
        elif a < b:
            start, end = self.toks[a].start, self.toks[b - 1].end
            pi = self.toks[a].piece
            if self.toks[b - 1].piece != pi:
                p1, p2 = self.pieces[pi], self.pieces[self.toks[b - 1].piece]
                if (p1.prefix.lower(), p1.quote) != (p2.prefix.lower(), p2.quote):
                    return None
        else:
            if a < len(self.toks):
                tok = self.toks[a]
                start = end = tok.start
                pi = tok.piece
                # Вставка в конец куска — не в начало следующего (там кавычка).
                if a > 0 and self.toks[a - 1].piece != pi:
                    prev = self.toks[a - 1]
                    start = end = self.pieces[prev.piece].body_end
                    pi = prev.piece
            else:
                pi = len(self.pieces) - 1
                start = end = self.pieces[pi].body_end
        text = self._escape(new, self.pieces[pi])
        if text is None:
            return None
        return Edit(start, end, text, why)

    def _escape(self, new: Sequence[Tuple[str, str]], piece: Piece) -> Optional[str]:
        out = []
        triple = len(piece.quote) == 3
        q = piece.quote[0]
        for kind, val in new:
            if kind == "x":
                if not piece.fstr:
                    return None
                out.append(val)
                continue
            ch = val
            if piece.raw:
                if ch == q or ch == "\n" and not triple or ch == "\r":
                    return None
                out.append(ch)
                continue
            if ch == "\\":
                out.append("\\\\")
            elif ch == q:
                out.append("\\" + q)
            elif ch == "\n":
                out.append("\n" if triple else "\\n")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\t":
                out.append("\\t")
            elif piece.fstr and ch in "{}":
                out.append(ch * 2)
            elif ord(ch) < 32 or unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") \
                    or ord(ch) == 0xA0:
                out.append("\\u%04x" % ord(ch) if ord(ch) > 0xFF else "\\x%02x" % ord(ch))
            else:
                out.append(ch)
        res = "".join(out)
        if piece.raw and res.endswith("\\"):
            return None
        return res

    def render_whole(self, new: Sequence[Tuple[str, str]], why: str = "",
                     width: int = 88) -> Edit:
        """Литерал целиком заново (правку по месту сделать нельзя)."""
        s, e = self.src.span(self.node)
        fstr = any(k == "x" for k, _ in new)
        text = "".join(v for k, v in new if k == "c")
        want_raw = (self.pieces and self.pieces[0].raw and "\\" in text)
        piece = Piece(0, 0, ("f" if fstr else "") + ("r" if want_raw else ""), '"',
                      bool(want_raw), fstr, 0, 0)
        body = self._escape(new, piece)
        if body is None:
            piece = Piece(0, 0, "f" if fstr else "", '"', False, fstr, 0, 0)
            body = self._escape(new, piece)
        prefix = piece.prefix
        col = s - self.src.line_starts[self.src.line_of(s) - 1]
        parts = _wrap_body(body, width - col - len(prefix) - 2) if self.multiline or \
            col + len(body) + 2 > width + 20 else [body]
        if len(parts) > 1 and self.inside_brackets():
            pad = " " * col
            lit = ("\n" + pad).join(f'{prefix}"{p}"' for p in parts)
        else:
            lit = f'{prefix}"{body}"'
        return Edit(s, e, lit, why)

    def inside_brackets(self) -> bool:
        parent = self.src.parents.get(self.node)
        return isinstance(parent, (ast.Call, ast.List, ast.Tuple, ast.Dict, ast.Set,
                                   ast.keyword))


def _wrap_body(body: str, width: int) -> List[str]:
    width = max(width, 30)
    if len(body) <= width:
        return [body]
    parts, cur = [], ""
    for tok in re.findall(r"\S+\s*|\s+", body):
        if cur and len(cur) + len(tok) > width:
            parts.append(cur)
            cur = tok
        else:
            cur += tok
    if cur:
        parts.append(cur)
    # Не оставляем кусок, оканчивающийся обратным слешем экранирования.
    fixed = []
    for p in parts:
        if fixed and (len(fixed[-1]) - len(fixed[-1].rstrip("\\"))) % 2 == 1:
            fixed[-1] += p
        else:
            fixed.append(p)
    return fixed


def _decode_escape(text: str, j: int) -> Tuple[Optional[str], int]:
    nxt = text[j + 1]
    if nxt == "\n":
        return "", 2
    if nxt in _SIMPLE_ESC:
        return _SIMPLE_ESC[nxt], 2
    if nxt in "01234567":
        m = re.match(r"[0-7]{1,3}", text[j + 1:])
        return chr(int(m.group(0), 8)), 1 + len(m.group(0))
    if nxt == "x":
        return chr(int(text[j + 2:j + 4], 16)), 4
    if nxt == "u":
        return chr(int(text[j + 2:j + 6], 16)), 6
    if nxt == "U":
        return chr(int(text[j + 2:j + 10], 16)), 10
    if nxt == "N" and text[j + 2] == "{":
        k = text.index("}", j)
        return unicodedata.lookup(text[j + 3:k]), k - j + 1
    return "\\" + nxt, 2


def _field_end(text: str, j: int) -> int:
    """Конец поля f-строки {…}, начинающегося в j (индекс после «}»)."""
    depth = 0
    k = j
    while k < len(text):
        ch = text[k]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return k + 1
        elif ch in "'\"":
            q = text[k:k + 3] if text[k:k + 3] in ("'''", '"""') else ch
            k += len(q)
            while k < len(text) and not text.startswith(q, k):
                k += 2 if text[k] == "\\" else 1
            k += len(q)
            continue
        k += 1
    raise ValueError("поле f-строки без «}»")


# ------------------------------------------------------- list literals

def list_elts(node) -> Optional[List[Any]]:
    if isinstance(node, (ast.List, ast.Tuple)):
        return list(node.elts)
    return None


def delete_element(src: PySource, seq, idx: int, why: str = "") -> Edit:
    elts = seq.elts
    s, e = src.span(elts[idx])
    text = src.text
    if idx + 1 < len(elts):
        nxt = src.span(elts[idx + 1])[0]
        # строка элемента целиком, если элементы по одному на строке
        ls = src.line_starts[elts[idx].lineno - 1]
        if not text[ls:s].strip() and elts[idx + 1].lineno > elts[idx].end_lineno:
            ns = src.line_starts[elts[idx + 1].lineno - 1]
            return Edit(ls, ns, "", why)
        return Edit(s, nxt, "", why)
    if idx > 0:
        prev_end = src.span(elts[idx - 1])[1]
        m = re.match(r"\s*,", text[e:])
        tail = e + m.end() if m else e
        if elts[idx].lineno > elts[idx - 1].end_lineno and m:
            ls = src.line_starts[elts[idx].lineno - 1]
            le = text.find("\n", tail)
            return Edit(ls, le + 1 if le >= 0 else tail, "", why)
        return Edit(prev_end, e, "", why)
    m = re.match(r"\s*,", text[e:])
    return Edit(s, e + (m.end() if m else 0), "", why)


def insert_element(src: PySource, seq, after: int, code: str, why: str = "") -> Edit:
    """Вставить элемент code после elts[after] (after=-1 — в начало)."""
    elts = seq.elts
    text = src.text
    if not elts:
        s, e = src.span(seq)
        return Edit(s + 1, s + 1, code, why)
    multiline = len({x.lineno for x in elts}) == len(elts) and len(elts) > 1
    if after < 0:
        s = src.span(elts[0])[0]
        if multiline:
            ind = " " * (s - src.line_starts[elts[0].lineno - 1])
            return Edit(s, s, code + ",\n" + ind, why)
        return Edit(s, s, code + ", ", why)
    e = src.span(elts[after])[1]
    m = re.match(r"\s*,", text[e:])
    if multiline:
        ind_s = src.span(elts[after])[0]
        ind = " " * (ind_s - src.line_starts[elts[after].lineno - 1])
        if m:
            pos = e + m.end()
            return Edit(pos, pos, "\n" + ind + code + ",", why)
        return Edit(e, e, ",\n" + ind + code + ("," if after + 1 < len(elts) else ""), why)
    if m and after + 1 < len(elts):
        pos = e + m.end()
        return Edit(pos, pos, " " + code + ",", why)
    return Edit(e, e, ", " + code, why)


def insert_elements(src: PySource, seq, after: int, codes: Sequence[str], why: str = "") -> Edit:
    """Несколько элементов подряд после elts[after] — одной правкой."""
    first = insert_element(src, seq, after, codes[0], why)
    if len(codes) == 1:
        return first
    elts = seq.elts
    multiline = len({x.lineno for x in elts}) == len(elts) and len(elts) > 1
    if multiline:
        ref = elts[max(after, 0)]
        ind = " " * (src.span(ref)[0] - src.line_starts[ref.lineno - 1])
        text = first.text
        if text.endswith(","):
            text += "".join("\n" + ind + c + "," for c in codes[1:])
        else:
            text += "".join(",\n" + ind + c for c in codes[1:])
        return Edit(first.start, first.end, text, why)
    if first.text.startswith(", "):
        return Edit(first.start, first.end, first.text + "".join(", " + c for c in codes[1:]), why)
    return Edit(first.start, first.end, first.text + "".join(" " + c + "," for c in codes[1:]), why)


# ------------------------------------------------------------ helpers

def py_str(value: str, *, prefer_raw: bool = False) -> str:
    """Литерал для нового кода: двойные кавычки, raw — если в тексте LaTeX."""
    if prefer_raw and "\\" in value and '"' not in value and "\n" not in value \
            and not value.endswith("\\"):
        return 'r"' + value + '"'
    body = LiteralMap.__new__(LiteralMap)
    esc = LiteralMap._escape(body, [("c", c) for c in value],
                             Piece(0, 0, "", '"', False, False, 0, 0))
    return '"' + esc + '"'


def apply_edits(text: str, edits: Sequence[Edit]) -> Tuple[str, List[Edit]]:
    """Применить непересекающиеся правки; пересекающиеся вернуть отдельно."""
    ordered = sorted(edits, key=lambda e: (e.start, e.end))
    kept: List[Edit] = []
    clashed: List[Edit] = []
    last_end = -1
    for ed in ordered:
        if ed.start < last_end or (kept and ed.start == kept[-1].start == ed.end == kept[-1].end
                                   and ed.text == kept[-1].text):
            clashed.append(ed)
            continue
        kept.append(ed)
        last_end = max(last_end, ed.end)
    out = text
    for ed in reversed(kept):
        out = out[:ed.start] + ed.text + out[ed.end:]
    return out, clashed
