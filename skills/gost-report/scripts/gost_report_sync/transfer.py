"""Перенос правки отрендеренного текста на исходную строку.

Исходник (аргумент r.text, строка Markdown, поле титула) рендерится не 1:1:
санитайзер меняет тире, h1 — прописные, подпись получает «Рисунок 1 — »,
f-подстановка {…} превращается в «по формуле (1)», $x$ — в формулу,
**жирный** теряет звёздочки. Алгоритм:

1. выровнять исходник с тем, что было в отчёте (A): совпавшие символы
   отображаются 1:1, остальное — «сегменты преобразования»;
2. сравнить отчёт до и после правки в Word (B) по словам;
3. изменённые места расширить до целых сегментов преобразования и
   перенести на исходник: неизменённое остаётся байт-в-байт (тире, разметка,
   подстановки), изменённое берётся из Word.

Полей может быть несколько (титул: «{степень} {должность} {ФИО}»): правка
внутри одного поля меняет его; правка через границу полей — спорное место.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Callable, Dict, List, Optional, Sequence, Tuple

OPAQUE_BASE = 0xF0000            # подстановки f-строк, [@ключ], @fig:x — не править
_FOLD = {
    0x2014: "-", 0x2013: "-", 0x2212: "-", 0x2011: "-", 0x00AD: "-",
    0x00A0: " ", 0x202F: " ", 0x2009: " ", 0x2007: " ",
    0x00AB: '"', 0x00BB: '"', 0x201C: '"', 0x201D: '"', 0x201E: '"',
    0x2018: "'", 0x2019: "'", 0x0451: "е", 0x0401: "Е",
}


def is_opaque(ch: str) -> bool:
    return ord(ch) >= OPAQUE_BASE


def fold(s: str) -> str:
    """Посимвольная (длина не меняется) нормализация для выравнивания."""
    out = []
    for ch in s:
        m = _FOLD.get(ord(ch))
        if m is not None:
            ch = m
        lo = ch.lower()
        out.append(lo if len(lo) == 1 else ch)
    return "".join(out)


@dataclass
class Field:
    name: Optional[str]      # None — сгенерированный текст, править нельзя
    src: str


@dataclass
class Result:
    values: Dict[str, str] = field(default_factory=dict)
    changed: bool = False
    issues: List[str] = field(default_factory=list)
    ignored: List[str] = field(default_factory=list)   # правки сгенерированного текста


@dataclass
class _Seg:
    o1: int
    o2: int
    s1: int
    s2: int
    eq: bool


_TOKEN = re.compile(r"\w+|\s+|.", re.S)


def _tokens(s: str) -> List[str]:
    return _TOKEN.findall(s)


def _word_ops(a: str, b: str, chars: bool = False) -> List[Tuple[str, int, int, int, int]]:
    ta, tb = (list(a), list(b)) if chars else (_tokens(a), _tokens(b))
    pa, pb = [0], [0]
    for t in ta:
        pa.append(pa[-1] + len(t))
    for t in tb:
        pb.append(pb[-1] + len(t))
    out = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        out.append((tag, pa[i1], pa[i2], pb[j1], pb[j2]))
    return out


def transfer(fields: Sequence[Field], old_r: str, new_r: str, *,
             fix: Optional[Callable[[str, bool], str]] = None,
             chars: bool = False) -> Result:
    """chars=True — сравнение посимвольно (LaTeX: «Ts» → «T_{1}s»)."""
    res = Result()
    for f in fields:
        if f.name is not None:
            res.values[f.name] = f.src
    if old_r == new_r:
        return res
    src = "".join(f.src for f in fields)
    bounds: List[Tuple[int, int, Optional[str]]] = []
    pos = 0
    for f in fields:
        bounds.append((pos, pos + len(f.src), f.name))
        pos += len(f.src)

    # A: исходник ↔ старый отчёт
    segs: List[_Seg] = []
    for tag, s1, s2, o1, o2 in SequenceMatcher(None, fold(src), fold(old_r),
                                               autojunk=False).get_opcodes():
        segs.append(_Seg(o1, o2, s1, s2, tag == "equal"))

    # B: старый отчёт → новый
    bops = _word_ops(old_r, new_r, chars)

    def b_map(p: int, side: str) -> int:
        """Позиция в старом отчёте → в новом. side="end": конец изменённого
        места (у вставки — после вставленного)."""
        if side == "start":
            for tag, o1, o2, n1, n2 in bops:
                if tag != "equal" and o1 == p:
                    return n1
        else:
            for tag, o1, o2, n1, n2 in reversed(bops):
                if tag != "equal" and o2 == p:
                    return n2
        for tag, o1, o2, n1, n2 in bops:
            if tag == "equal" and o1 <= p <= o2:
                return n1 + (p - o1)
        return len(new_r) if p >= len(old_r) else 0

    regions: List[List[int]] = [[o1, o2] for tag, o1, o2, _n1, _n2 in bops if tag != "equal"]
    changed = True
    while changed:
        changed = False
        for r in regions:
            for sg in segs:
                if sg.eq or sg.o1 == sg.o2:
                    continue
                touches = (sg.o1 < r[1] and r[0] < sg.o2) or (r[0] == r[1] and sg.o1 < r[0] < sg.o2)
                if touches and (sg.o1 < r[0] or sg.o2 > r[1]):
                    r[0], r[1] = min(r[0], sg.o1), max(r[1], sg.o2)
                    changed = True
            for tag, o1, o2, _n1, _n2 in bops:
                if tag != "equal" and any(o1 < p < o2 for p in (r[0], r[1])) \
                        and (o1 < r[0] or o2 > r[1]):
                    r[0], r[1] = min(r[0], o1), max(r[1], o2)
                    changed = True
        regions.sort()
        merged: List[List[int]] = []
        for r in regions:
            if merged and (r[0] < merged[-1][1] or r == merged[-1]):
                merged[-1][1] = max(merged[-1][1], r[1])
                continue
            merged.append(r)
        if len(merged) != len(regions):
            changed = True
        regions = merged

    def s_map(p: int, side: str) -> int:
        """Позиция в старом отчёте → в исходнике. side="left": граница
        прилипает к левому сегменту (до нулевых сегментов-удалений: разметка
        ** остаётся снаружи вставки)."""
        cands = []
        for sg in segs:
            if sg.eq and sg.o1 < p < sg.o2:
                return sg.s1 + (p - sg.o1)
            if sg.o1 == p:
                cands.append(sg.s1)
            if sg.o2 == p:
                cands.append(sg.s2)
        if not cands:
            return len(src)
        return min(cands) if side == "left" else max(cands)

    edits: List[Tuple[int, int, str]] = []
    for r1, r2 in regions:
        n1, n2 = b_map(r1, "start"), b_map(r2, "end")
        new_text = new_r[n1:n2]
        # Сегменты-«генерация» (в исходнике пусто): правку в них не переносим.
        gen = [sg for sg in segs if not sg.eq and sg.s1 == sg.s2 and r1 <= sg.o1 and sg.o2 <= r2
               and sg.o1 < sg.o2]
        real = [sg for sg in segs if r1 < sg.o2 and sg.o1 < r2 and not (sg in gen)]
        if gen and not real and r1 < r2:
            res.ignored.append(old_r[r1:r2] + " → " + new_text)
            continue
        for sg in gen:
            g = old_r[sg.o1:sg.o2]
            if sg.o1 == r1 and new_text.startswith(g):
                new_text = new_text[len(g):]
                r1 = sg.o2
            elif sg.o2 == r2 and new_text.endswith(g):
                new_text = new_text[:len(new_text) - len(g)]
                r2 = sg.o1
            else:
                res.issues.append(f"правка задевает сгенерированный текст «{g.strip()}»")
        if r1 == r2:
            a = b = s_map(r1, "left")
        else:
            a, b = s_map(r1, "right"), s_map(r2, "left")
            if b < a:
                b = a
        # Подстановки внутри изменённого места сохраняем, если их текст на месте.
        old_part = src[a:b]
        for ch in [c for c in old_part if is_opaque(c)]:
            seg = next((sg for sg in segs if not sg.eq and sg.s1 <= src.index(ch) < sg.s2), None)
            rendered = old_r[seg.o1:seg.o2] if seg else ""
            if rendered and new_text.count(rendered) == 1:
                new_text = new_text.replace(rendered, ch)
            else:
                res.issues.append(f"изменён текст подстановки «{rendered.strip() or '?'}»")
                new_text = None
                break
        if new_text is None:
            continue
        if fix is not None:
            # в начале поля — заглавная, как в исходнике
            at_start = any(a == s0 for s0, _e0, nm in bounds if nm is not None)
            new_text = fix(new_text, at_start)
        edits.append((a, b, new_text))

    # Правки → поля
    out = {name: f.src for f, (_s, _e, name) in zip(fields, bounds) if name}
    applied: Dict[str, List[Tuple[int, int, str]]] = {}
    for a, b, text in edits:
        cands = [(s, e, name) for s, e, name in bounds if name is not None and s <= a and b <= e]
        if a == b:
            pick = ([c for c in cands if c[0] < a < c[1]] or [c for c in cands if c[1] == a]
                    or [c for c in cands if c[0] == a])
        else:
            pick = cands
        if not pick:
            gen_field = [(s, e) for s, e, name in bounds if name is None and s <= a and b <= e]
            if gen_field:
                res.ignored.append(src[a:b] + " → " + text)
            else:
                res.issues.append(f"правка «{text}» затрагивает несколько полей")
            continue
        s, _e, name = pick[0]
        applied.setdefault(name, []).append((a - s, b - s, text))
    for name, eds in applied.items():
        value = out[name]
        for a, b, text in sorted(eds, reverse=True):
            value = value[:a] + text + value[b:]
        if value != res.values[name]:
            res.values[name] = value
            res.changed = True
    return res

