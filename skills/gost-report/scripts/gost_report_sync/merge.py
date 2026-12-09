"""Трёхстороннее слияние по строкам (diff3): база — источник на момент
сборки, «скрипт» — его текущая версия (правки агента), «отчёт» — база плюс
правки, перенесённые из Word. Одинаковые правки с обеих сторон сливаются
молча; пересекающиеся разные — конфликт с маркерами в стиле git."""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import List, Tuple

MARK_OURS = "<<<<<<< скрипт: правки агента"
MARK_BASE = "||||||| база: скрипт на момент сборки"
MARK_SEP = "======="
MARK_THEIRS = ">>>>>>> отчёт: правки пользователя в Word (приоритет)"


def _hunks(base: List[str], other: List[str]) -> List[Tuple[int, int, List[str]]]:
    out = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, base, other, autojunk=False).get_opcodes():
        if tag != "equal":
            out.append((i1, i2, other[j1:j2]))
    return out


def merge3(base: str, ours: str, theirs: str) -> Tuple[str, int]:
    """(слитый текст, число конфликтов)."""
    if ours == base:
        return theirs, 0
    if theirs == base or ours == theirs:
        return ours, 0
    b = base.splitlines(keepends=True)
    o = ours.splitlines(keepends=True)
    t = theirs.splitlines(keepends=True)
    ho = [(i1, i2, lines, "o") for i1, i2, lines in _hunks(b, o)]
    ht = [(i1, i2, lines, "t") for i1, i2, lines in _hunks(b, t)]
    allh = sorted(ho + ht, key=lambda h: (h[0], h[1]))
    groups: List[List[Tuple[int, int, List[str], str]]] = []
    for h in allh:
        if groups:
            g = groups[-1]
            g_end = max(x[1] for x in g)
            g_start = min(x[0] for x in g)
            # пересечение диапазонов базы или две вставки в одну точку
            if h[0] < g_end or (h[0] == g_end and (h[0] == h[1] or any(x[0] == x[1] == h[0] for x in g))) \
                    or (h[0] == g_start and h[0] == h[1]):
                g.append(h)
                continue
        groups.append([h])
    out: List[str] = []
    pos = 0
    conflicts = 0
    for g in groups:
        g_start = min(x[0] for x in g)
        g_end = max(x[1] for x in g)
        out.extend(b[pos:g_start])
        sides = {x[3] for x in g}
        if sides == {"o"} or sides == {"t"}:
            k = pos = g_start
            for i1, i2, lines, _s in sorted(g):
                out.extend(b[k:i1])
                out.extend(lines)
                k = i2
            out.extend(b[k:g_end])
        else:
            ours_txt = _apply(b, g_start, g_end, [x for x in g if x[3] == "o"])
            theirs_txt = _apply(b, g_start, g_end, [x for x in g if x[3] == "t"])
            if ours_txt == theirs_txt:
                out.extend(ours_txt)
            else:
                conflicts += 1
                out.append(MARK_OURS + "\n")
                out.extend(_nl(ours_txt))
                out.append(MARK_BASE + "\n")
                out.extend(_nl(b[g_start:g_end]))
                out.append(MARK_SEP + "\n")
                out.extend(_nl(theirs_txt))
                out.append(MARK_THEIRS + "\n")
        pos = g_end
    out.extend(b[pos:])
    return "".join(out), conflicts


def _apply(b: List[str], start: int, end: int, hunks) -> List[str]:
    res: List[str] = []
    k = start
    for i1, i2, lines, _s in sorted(hunks, key=lambda h: (h[0], h[1])):
        res.extend(b[k:i1])
        res.extend(lines)
        k = i2
    res.extend(b[k:end])
    return res


def _nl(lines: List[str]) -> List[str]:
    if lines and not lines[-1].endswith("\n"):
        return lines[:-1] + [lines[-1] + "\n"]
    return lines


def has_markers(text: str) -> bool:
    return any(line.startswith((MARK_OURS, MARK_THEIRS)) for line in text.splitlines())
