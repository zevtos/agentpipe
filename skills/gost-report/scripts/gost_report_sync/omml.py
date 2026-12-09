"""OMML (формулы Word) → канонический ключ и обратно в LaTeX.

Word при сохранении переписывает формулу: склеивает соседние m:r, добавляет
m:ctrlPr и шрифт Cambria Math, может заменить скобки-символы на объект m:d.
Поэтому формулы сравниваются по каноническому ключу (структура + символы, без
оформления), а изменённая формула переводится в LaTeX для build-скрипта.

Обратное отображение символов берётся из таблицы самого latex2mathml, чтобы
LaTeX → OMML → LaTeX сходилось с прямым конвертером скилла.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_M = "{%s}" % M_NS


def _tag(el) -> str:
    t = el.tag if isinstance(el.tag, str) else ""
    return t[len(_M):] if t.startswith(_M) else ""


def _child(el, name: str):
    return el.find(_M + name)


def _prop(el, pr: str, name: str, default: Optional[str] = None) -> Optional[str]:
    pr_el = el.find(_M + pr)
    if pr_el is None:
        return default
    v = pr_el.find(_M + name)
    if v is None:
        return default
    return v.get(_M + "val", default if default is not None else "")


def _on(el, pr: str, name: str) -> bool:
    v = _prop(el, pr, name)
    return v is not None and v.lower() not in ("0", "off", "false")


# ---------------------------------------------------------------- canonical

_INVISIBLE = dict.fromkeys(map(ord, "\u2061\u2062\u2063\u2064\u200b\u200c\u200d\ufeff"))
_SPACES = re.compile(r"[\s\u00a0\u2000-\u200a\u202f\u205f\u3000]+")
_CANON_CHARS = str.maketrans({"-": "−", "*": "∗", "'": "′",
                              "´": "′"})

# Акценты: spacing-форма и combining-форма — один знак.
_ACCENTS = {
    "\u0302": "hat", "^": "hat", "ˆ": "hat",
    "\u0304": "bar", "\u0305": "bar", "¯": "bar",
    "\u20d7": "vec", "→": "vec", "\u20d1": "vec",
    "\u0303": "tilde", "~": "tilde", "˜": "tilde",
    "\u0307": "dot", "˙": "dot",
    "\u0308": "ddot", "¨": "ddot",
    "\u030c": "check", "ˇ": "check",
    "\u0301": "acute", "´": "acute",
    "\u0300": "grave", "`": "grave",
    "\u0306": "breve", "˘": "breve",
}


def _run_text(r) -> str:
    out = []
    for el in r.iter():
        if not isinstance(el.tag, str):
            continue
        if el.tag in (_M + "t", "{%s}t" % W_NS):
            out.append(el.text or "")
    return "".join(out)


def _canon_text(text: str) -> str:
    text = _SPACES.sub("", text.translate(_INVISIBLE))
    return text.translate(_CANON_CHARS)


def canonical(elements: Iterable) -> str:
    """Структурный ключ формулы: одинаков для исходного OMML и того же
    OMML после сохранения в Word (склейка run'ов, ctrlPr, шрифты)."""
    return "".join(_canon(el) for el in elements)


def _canon_children(el, names=None) -> str:
    out = []
    for ch in el:
        t = _tag(ch)
        if not t or t.endswith("Pr"):
            continue
        if names is not None and t not in names:
            continue
        out.append(_canon(ch))
    return "".join(out)


def _wrap(name: str, *parts: str) -> str:
    return "\x01" + name + "".join("\x02" + p for p in parts) + "\x03"


def _canon(el) -> str:
    t = _tag(el)
    if not t:
        return ""
    if t == "r":
        return _canon_text(_run_text(el))
    if t in ("oMathPara", "oMath", "e", "num", "den", "sub", "sup", "deg",
             "lim", "fName", "box", "phant", "borderBox", "argPr"):
        if t == "argPr":
            return ""
        return _canon_children(el)
    if t == "f":
        typ = _prop(el, "fPr", "type", "bar") or "bar"
        num, den = _child(el, "num"), _child(el, "den")
        return _wrap("f" if typ != "lin" else "flin",
                     _canon(num) if num is not None else "",
                     _canon(den) if den is not None else "")
    if t in ("sSup", "sSub", "sSubSup", "sPre"):
        parts = []
        for name in ("e", "sub", "sup"):
            c = _child(el, name)
            parts.append(_canon(c) if c is not None else "")
        e, sub, sup = parts
        return _wrap("s", e, sub, sup) if t != "sPre" else _wrap("pre", e, sub, sup)
    if t == "rad":
        deg = _child(el, "deg")
        d = "" if (_on(el, "radPr", "degHide") or deg is None) else _canon(deg)
        e = _child(el, "e")
        return _wrap("rad", d, _canon(e) if e is not None else "")
    if t == "nary":
        chr_ = _prop(el, "naryPr", "chr", "∫") or "∫"
        sub, sup, e = _child(el, "sub"), _child(el, "sup"), _child(el, "e")
        return _wrap("nary", chr_,
                     "" if _on(el, "naryPr", "subHide") or sub is None else _canon(sub),
                     "" if _on(el, "naryPr", "supHide") or sup is None else _canon(sup),
                     _canon(e) if e is not None else "")
    if t == "d":
        beg = _prop(el, "dPr", "begChr", "(")
        end = _prop(el, "dPr", "endChr", ")")
        sep = _prop(el, "dPr", "sepChr", "|")
        es = [_canon(c) for c in el if _tag(c) == "e"]
        # Скобки-объект и скобки-символы — одно и то же: растяжимость это вёрстка.
        return _canon_text(beg or "") + _canon_text(sep or "").join(es) + _canon_text(end or "")
    if t == "acc":
        chr_ = _prop(el, "accPr", "chr", "\u0302") or "\u0302"
        e = _child(el, "e")
        return _wrap("acc", _ACCENTS.get(chr_, chr_), _canon(e) if e is not None else "")
    if t == "bar":
        pos = _prop(el, "barPr", "pos", "bot") or "bot"
        e = _child(el, "e")
        return _wrap("bar", pos, _canon(e) if e is not None else "")
    if t == "groupChr":
        chr_ = _prop(el, "groupChrPr", "chr", "⏟") or "⏟"
        pos = _prop(el, "groupChrPr", "pos", "bot") or "bot"
        e = _child(el, "e")
        return _wrap("grp", chr_, pos, _canon(e) if e is not None else "")
    if t in ("limLow", "limUpp"):
        e, lim = _child(el, "e"), _child(el, "lim")
        return _wrap(t, _canon(e) if e is not None else "",
                     _canon(lim) if lim is not None else "")
    if t == "func":
        return _canon_children(el, ("fName", "e"))
    if t == "m":
        rows = []
        for mr in el:
            if _tag(mr) == "mr":
                rows.append("\x04".join(_canon(c) for c in mr if _tag(c) == "e"))
        return _wrap("m", "\x05".join(rows))
    if t == "eqArr":
        return _wrap("eqarr", "\x05".join(_canon(c) for c in el if _tag(c) == "e"))
    return _canon_children(el)


# ---------------------------------------------------------------- LaTeX

_FUNCS = {"sin", "cos", "tan", "tg", "cot", "ctg", "sec", "csc", "arcsin",
          "arccos", "arctan", "arctg", "arcctg", "sinh", "cosh", "tanh", "th",
          "sh", "ch", "cth", "coth", "log", "ln", "lg", "exp", "lim", "max",
          "min", "sup", "inf", "det", "dim", "ker", "deg", "gcd", "arg",
          "Pr", "hom", "liminf", "limsup"}
# Функции, которых нет в LaTeX как команд — пишем \operatorname.
_OPERATORNAME = {"tg", "ctg", "arctg", "arcctg", "th", "sh", "ch", "cth"}

_PREFERRED = {
    "→": r"\to", "←": r"\leftarrow", "⇒": r"\Rightarrow",
    "⇔": r"\Leftrightarrow", "≤": r"\leq", "≥": r"\geq",
    "≠": r"\neq", "≈": r"\approx", "·": r"\cdot",
    "⋅": r"\cdot", "×": r"\times", "÷": r"\div",
    "∞": r"\infty", "∂": r"\partial", "∇": r"\nabla",
    "±": r"\pm", "∓": r"\mp", "∈": r"\in", "∉": r"\notin",
    "⊂": r"\subset", "⊆": r"\subseteq", "∪": r"\cup",
    "∩": r"\cap", "∅": r"\emptyset", "∀": r"\forall",
    "∃": r"\exists", "…": r"\ldots", "⋯": r"\cdots",
    "≡": r"\equiv", "∼": r"\sim", "∝": r"\propto",
    "′": "'", "−": "-", "∗": "*", "‖": r"\|",
    "⟨": r"\langle", "⟩": r"\rangle", "⌊": r"\lfloor",
    "⌋": r"\rfloor", "⌈": r"\lceil", "⌉": r"\rceil",
    "ε": r"\varepsilon", "ϵ": r"\epsilon", "φ": r"\varphi",
    "ϕ": r"\phi", "°": r"^{\circ}",
    "ℝ": r"\mathbb{R}", "ℕ": r"\mathbb{N}", "ℤ": r"\mathbb{Z}",
    "ℚ": r"\mathbb{Q}", "ℂ": r"\mathbb{C}", "ℙ": r"\mathbb{P}",
}
# Черта над / под выражением: latex2mathml даёт m:limUpp / m:limLow с таким знаком.
_BAR_CHARS = {"―", "‾", "¯", "_", "—", "─", "\u0332"}
_SPACE_CMDS = {"\u2003": r"\quad", "\u2005": r"\;", "\u205f": r"\:",
               "\u2009": r"\,", "\u2002": r"\enspace", " ": " "}
_ESCAPE = {"{": r"\{", "}": r"\}", "%": r"\%", "#": r"\#", "&": r"\&",
           "_": r"\_", "$": r"\$", "\\": r"\backslash"}
_NARY = {"∑": r"\sum", "∏": r"\prod", "∐": r"\coprod",
         "∫": r"\int", "∬": r"\iint", "∭": r"\iiint",
         "∮": r"\oint", "⋃": r"\bigcup", "⋂": r"\bigcap",
         "⨁": r"\bigoplus", "⨂": r"\bigotimes", "⨀": r"\bigodot"}
_ACC_CMD = {"hat": r"\hat", "bar": r"\bar", "vec": r"\vec", "tilde": r"\tilde",
            "dot": r"\dot", "ddot": r"\ddot", "check": r"\check",
            "acute": r"\acute", "grave": r"\grave", "breve": r"\breve"}
_DELIM = {"(": "(", ")": ")", "[": "[", "]": "]", "{": r"\{", "}": r"\}",
          "|": "|", "‖": r"\|", "⟨": r"\langle", "⟩": r"\rangle",
          "⌊": r"\lfloor", "⌋": r"\rfloor", "⌈": r"\lceil",
          "⌉": r"\rceil", "": "."}
_MATRIX_ENV = {("(", ")"): "pmatrix", ("[", "]"): "bmatrix",
               ("{", "}"): "Bmatrix", ("|", "|"): "vmatrix",
               ("‖", "‖"): "Vmatrix"}

_SYMBOLS: Optional[Dict[str, str]] = None


def _symbol_map() -> Dict[str, str]:
    """Юникод → команда LaTeX по таблице latex2mathml (обратная к прямой)."""
    global _SYMBOLS
    if _SYMBOLS is not None:
        return _SYMBOLS
    table: Dict[str, str] = {}
    try:
        from latex2mathml.symbols_parser import SYMBOLS
    except Exception:
        SYMBOLS = {}
    for cmd, code in SYMBOLS.items():
        if not cmd.startswith("\\") or not re.fullmatch(r"\\[A-Za-z]+", cmd):
            continue
        try:
            ch = chr(int(code, 16))
        except (TypeError, ValueError):
            continue
        cur = table.get(ch)
        if cur is None or len(cmd) < len(cur):
            table[ch] = cmd
    table.update(_PREFERRED)
    _SYMBOLS = table
    return table


def _is_cyr(ch: str) -> bool:
    return "Ѐ" <= ch <= "ӿ"


class _Out:
    """Склейка LaTeX-токенов: пробел после команды перед буквой."""

    def __init__(self):
        self.parts: List[str] = []

    def add(self, s: str) -> None:
        if not s:
            return
        if self.parts:
            prev = self.parts[-1]
            if re.search(r"\\[A-Za-z]+$", prev) and s[0].isalpha():
                self.parts.append(" ")
        self.parts.append(s)

    def text(self) -> str:
        return "".join(self.parts)


def _letters_latex(word: str, plain: bool) -> str:
    if any(_is_cyr(c) for c in word):
        return r"\text{" + word + "}"
    if plain:
        if word in _FUNCS:
            return (r"\operatorname{%s}" % word) if word in _OPERATORNAME else "\\" + word
        return r"\mathrm{" + word + "}"
    return word


def _run_latex(r) -> str:
    text = _run_text(r).translate(_INVISIBLE)
    rpr = r.find(_M + "rPr")
    plain = False
    normal_text = False
    if rpr is not None:
        sty = rpr.find(_M + "sty")
        if sty is not None and sty.get(_M + "val") in ("p", "b"):
            plain = True
        if rpr.find(_M + "nor") is not None:
            normal_text = True
    if normal_text and text.strip() or plain and any(_is_cyr(c) for c in text):
        return r"\text{" + text.replace("\\", r"\backslash ") + "}"
    syms = _symbol_map()
    out = _Out()
    i = 0
    while i < len(text):
        ch = text[i]
        if ch.isalpha() and ch.isascii() or _is_cyr(ch):
            j = i
            while j < len(text) and (text[j].isascii() and text[j].isalpha() or _is_cyr(text[j])):
                j += 1
            word = text[i:j]
            if plain and len(word) > 1 or any(_is_cyr(c) for c in word):
                out.add(_letters_latex(word, plain))
            elif plain:
                for c in word:
                    out.add(r"\mathrm{" + c + "}")
            else:
                out.add(word)
            i = j
            continue
        if ch == "\\":
            # Неизвестная latex2mathml команда осталась текстом: \arg и т.п.
            m = re.match(r"\\[A-Za-z]+", text[i:])
            if m:
                out.add(m.group(0))
                i += len(m.group(0))
                continue
        if ch in _SPACE_CMDS:
            out.add(_SPACE_CMDS[ch] if ch != " " else "")
        elif ch in _ESCAPE:
            out.add(_ESCAPE[ch])
        elif ch.isascii():
            out.add(ch)
        elif ch in syms:
            out.add(syms[ch])
        else:
            out.add(ch)
        i += 1
    return out.text()


def to_latex(elements: Iterable) -> str:
    """OMML → LaTeX (без обрамляющих $). Несколько m:oMath (перенесённая
    по строкам формула) склеиваются пробелом."""
    return " ".join(s for s in (_latex(el).strip() for el in elements) if s)


def _group(s: str) -> str:
    s = s.strip()
    if len(s) == 1 or re.fullmatch(r"\\[A-Za-z]+", s):
        return s
    return "{" + s + "}"


def _kids_latex(el, names=None) -> str:
    out = _Out()
    for ch in el:
        t = _tag(ch)
        if not t or t.endswith("Pr"):
            continue
        if names is not None and t not in names:
            continue
        out.add(_latex(ch))
    return out.text()


def _sub(el, name: str) -> str:
    c = _child(el, name)
    return _kids_latex(c).strip() if c is not None else ""


def _latex(el) -> str:
    t = _tag(el)
    if not t:
        return ""
    if t == "r":
        return _run_latex(el)
    if t in ("oMathPara", "oMath", "e", "num", "den", "sub", "sup", "deg",
             "lim", "fName", "box", "phant"):
        return _kids_latex(el)
    if t == "borderBox":
        return r"\boxed{" + _kids_latex(el) + "}"
    if t == "f":
        typ = _prop(el, "fPr", "type", "bar") or "bar"
        num, den = _sub(el, "num"), _sub(el, "den")
        if typ == "lin":
            return f"{_group(num)}/{_group(den)}"
        return r"\frac{%s}{%s}" % (num, den)
    if t in ("sSup", "sSub", "sSubSup"):
        base = _group(_sub(el, "e")) or "{}"
        out = base
        if t in ("sSub", "sSubSup"):
            out += "_{" + _sub(el, "sub") + "}"
        if t in ("sSup", "sSubSup"):
            out += "^{" + _sub(el, "sup") + "}"
        return out
    if t == "sPre":
        return "{}_{%s}^{%s}%s" % (_sub(el, "sub"), _sub(el, "sup"), _group(_sub(el, "e")))
    if t == "rad":
        e = _sub(el, "e")
        deg = "" if _on(el, "radPr", "degHide") else _sub(el, "deg")
        return (r"\sqrt[%s]{%s}" % (deg, e)) if deg else (r"\sqrt{%s}" % e)
    if t == "nary":
        chr_ = _prop(el, "naryPr", "chr", "∫") or "∫"
        cmd = _NARY.get(chr_) or _symbol_map().get(chr_, chr_)
        sub = "" if _on(el, "naryPr", "subHide") else _sub(el, "sub")
        sup = "" if _on(el, "naryPr", "supHide") else _sub(el, "sup")
        out = cmd
        if sub:
            out += "_{" + sub + "}"
        if sup:
            out += "^{" + sup + "}"
        body = _sub(el, "e")
        return out + (" " + body if body else "")
    if t == "d":
        beg = _prop(el, "dPr", "begChr", "(")
        end = _prop(el, "dPr", "endChr", ")")
        sep = _prop(el, "dPr", "sepChr", "|")
        es = [c for c in el if _tag(c) == "e"]
        if len(es) == 1:
            inner = [c for c in es[0] if _tag(c) and not _tag(c).endswith("Pr")]
            if len(inner) == 1 and _tag(inner[0]) == "m":
                env = _MATRIX_ENV.get((beg or "", end or ""))
                if env is None and beg == "{" and not end:
                    env = "cases"
                if env:
                    return _matrix(inner[0], env)
        sep_l = _DELIM.get(sep or "", sep or "")
        body = (" " + (r"\middle" + sep_l if sep_l in ("|", r"\|") else sep_l) + " ").join(
            _kids_latex(e) for e in es)
        return r"\left%s %s \right%s" % (_DELIM.get(beg or "", beg or "."), body,
                                       _DELIM.get(end or "", end or "."))
    if t == "acc":
        chr_ = _prop(el, "accPr", "chr", "\u0302") or "\u0302"
        name = _ACCENTS.get(chr_)
        cmd = _ACC_CMD.get(name, r"\hat")
        return cmd + "{" + _sub(el, "e") + "}"
    if t == "bar":
        pos = _prop(el, "barPr", "pos", "bot") or "bot"
        return (r"\overline{%s}" if pos == "top" else r"\underline{%s}") % _sub(el, "e")
    if t == "groupChr":
        chr_ = _prop(el, "groupChrPr", "chr", "⏟") or "⏟"
        pos = _prop(el, "groupChrPr", "pos", "bot") or "bot"
        e = _sub(el, "e")
        if chr_ == "⏟":
            return r"\underbrace{%s}" % e
        if chr_ == "⏞":
            return r"\overbrace{%s}" % e
        sym = _symbol_map().get(chr_, chr_)
        return (r"\overset{%s}{%s}" if pos == "top" else r"\underset{%s}{%s}") % (sym, e)
    if t == "limLow":
        e, lim = _sub(el, "e"), _sub(el, "lim")
        if _run_chars(_child(el, "lim")) in _BAR_CHARS:
            return r"\underline{%s}" % e
        word = re.sub(r"^\\(?:mathrm\{)?([A-Za-z]+)\}?$", r"\1", e)
        if word in ("lim", "max", "min", "sup", "inf", "liminf", "limsup"):
            return "\\%s_{%s}" % (word, lim)
        return r"\underset{%s}{%s}" % (lim, e)
    if t == "limUpp":
        if _run_chars(_child(el, "lim")) in _BAR_CHARS:
            return r"\overline{%s}" % _sub(el, "e")
        return r"\overset{%s}{%s}" % (_sub(el, "lim"), _sub(el, "e"))
    if t == "func":
        name = _sub(el, "fName")
        body = _sub(el, "e")
        return name + " " + body
    if t == "m":
        return _matrix(el, "matrix")
    if t == "eqArr":
        rows = [_kids_latex(c) for c in el if _tag(c) == "e"]
        return r"\begin{aligned}" + r" \\ ".join(rows) + r"\end{aligned}"
    return _kids_latex(el)


def _run_chars(el) -> str:
    """Текст элемента, если он состоит из одних m:r (иначе пусто)."""
    if el is None:
        return ""
    kids = [c for c in el if _tag(c) and not _tag(c).endswith("Pr")]
    if not kids or any(_tag(c) != "r" for c in kids):
        return ""
    return "".join(_run_text(c) for c in kids).strip()


def _matrix(m, env: str) -> str:
    rows = []
    for mr in m:
        if _tag(mr) != "mr":
            continue
        rows.append(" & ".join(_kids_latex(c) for c in mr if _tag(c) == "e"))
    return r"\begin{%s}%s\end{%s}" % (env, r" \\ ".join(rows), env)


def omath_elements(paragraph) -> List:
    """Все верхнеуровневые m:oMath абзаца (m:oMathPara раскрывается)."""
    out = []
    for el in paragraph.iter(_M + "oMath"):
        anc = el.getparent()
        nested = False
        while anc is not None and anc is not paragraph:
            if anc.tag == _M + "oMath":
                nested = True
                break
            anc = anc.getparent()
        if not nested:
            out.append(el)
    return out


def latex_canonical(latex: str) -> Optional[str]:
    """Канонический ключ формулы, которую построит скилл из этого LaTeX."""
    try:
        from gost_report_math._omml import latex_to_omath
        return canonical([latex_to_omath(latex)])
    except Exception:
        return None
