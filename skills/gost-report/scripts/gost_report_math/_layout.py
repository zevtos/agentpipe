"""gost_report_math._layout — ширина формулы и перенос длинной формулы по ГОСТ.

Формула стоит в одном абзаце с номером «(N)», поэтому Word набирает её как
строчную. Длинную строчную формулу Word переносит как текст: знак на переносе
не повторяется, а номер уезжает на ближайшую табуляцию новой строки, то есть
в середину. Поэтому длинную формулу переносим сами, пока она в OMML:

* ширина оценивается по метрикам Cambria Math, шрифта формул Word (сверено
  с вёрсткой Word: расхождение до 5 %, дроби и пределы с запасом);
* строка рвётся только на верхнем уровне формулы, вне скобок: после «=», «+»,
  «−», «×» и других знаков операций, или между формулами «a = 1, b = 2»;
* знак повторяется в начале следующей строки, на умножении ставится «×»
  (ГОСТ 2.105, ГОСТ 7.32).

Знак в конце строки дополняется пробелом нулевой ширины: без операнда справа
LibreOffice рисует на его месте знак ошибки «¿», а Word без операнда слева
считает «+» в начале строки унарным и не ставит пробел после него.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"

# Ширины глифов Cambria Math, тысячные кегля.
def _table(chars: str, widths: str) -> dict:
    values = widths.split()
    assert len(values) == len(chars), chars
    return {c: int(w) / 1000 for c, w in zip(chars, values)}


_LAT_UP = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_LAT_LO = "abcdefghijklmnopqrstuvwxyz"
_UPRIGHT = {
    **_table(_LAT_UP, "623 611 562 662 575 537 611 687 324 307 629 537 815 "
                      "681 653 568 653 621 496 593 648 604 921 571 570 538"),
    **_table(_LAT_LO, "488 547 441 555 488 303 494 552 278 266 524 271 832 "
                      "558 531 556 547 414 430 338 552 504 774 483 504 455"),
    **_table("АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ",
             "623 599 611 534 655 575 575 923 543 692 692 650 678 815 687 653 674 "
             "568 562 593 600 779 571 672 626 927 927 732 850 597 573 921 631"),
    **_table("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
             "488 541 523 447 558 488 488 714 458 590 590 540 559 673 589 531 567 "
             "556 441 511 504 685 483 570 531 801 801 617 748 514 470 767 531"),
    **_table("αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ",
             "574 555 507 525 444 400 543 547 284 527 488 546 482 405 602 532 572 "
             "478 541 712 486 719 751 536 596 653 605 572 674 548 785 783 679"),
    **_table("()[]{}|,;.:/'′″!?%°…∞∂∇∈∉⊂∪∩∠  ​",
             "415 415 350 350 387 387 316 205 264 205 264 490 237 258 430 286 422 "
             "890 375 752 851 545 596 623 640 747 681 681 658 220 220 0"),
    # Пробелы из \quad, \;, \, … (см. _omml._handle_mspace).
    **_table("     ", "1000 500 278 222 167"),
}
_ITALIC = {
    **_table(_LAT_UP, "633 656 597 692 625 611 630 728 379 382 698 532 851 "
                      "732 676 620 676 637 529 595 689 625 950 645 603 592"),
    **_table(_LAT_LO, "557 539 460 580 496 550 612 555 317 359 552 316 838 "
                      "574 533 558 539 476 462 395 574 544 739 532 560 483"),
}
_DIGIT = 0.554
_UNKNOWN = 0.6

# Знаки, после которых ГОСТ разрешает перенос. Word ставит вокруг отношения
# толстую шпацию (5/18 кегля с каждой стороны), вокруг операции — среднюю (4/18).
_REL = frozenset("=≠≈≡<>≤≥≪≫∼≃≅∝→⇒⇔↔")
_BIN = frozenset("+−-±∓×÷·⋅")
_MUL = frozenset("·⋅")
_TIMES = "×"
_OPS_WIDTH = {**{c: 0.747 + 10 / 18 for c in _REL},
              **{c: 0.747 + 8 / 18 for c in _BIN},
              "→": 0.838 + 10 / 18, "⇒": 0.866 + 10 / 18,
              "·": 0.282 + 8 / 18, "⋅": 0.282 + 8 / 18, "×": 0.714 + 8 / 18}
_OPEN, _CLOSE = "([{⟨", ")]}⟩"
_SEPARATORS = (",", ";")
_ZWSP = "​"

_SCRIPT = 0.73    # индексы и пределы
_FRACTION = 0.75  # дробь в строчной формуле Word набирает мельче
_SLACK = 1.05     # запас на расхождение с Word


def _local(el) -> str:
    tag = el.tag if isinstance(el.tag, str) else ""
    return tag[len(_M):] if tag.startswith(_M) else ""


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(_M + "t"))


def _run_width(run) -> float:
    rpr = run.find(_M + "rPr")
    sty = rpr.find(_M + "sty") if rpr is not None else None
    normal = rpr is not None and rpr.find(_M + "nor") is not None
    italic = not normal and (sty is None or sty.get(qn("m:val")) == "i")
    total = 0.0
    for ch in _text(run):
        if ch in _OPS_WIDTH:
            total += _OPS_WIDTH[ch]
        elif ch.isdigit():
            total += _DIGIT
        elif italic and ch in _ITALIC:
            total += _ITALIC[ch]
        else:
            total += _UPRIGHT.get(ch, _UNKNOWN)
    return total


def _children_width(el, scale: float) -> float:
    return sum(width_em(c, scale) for c in el if not _local(c).endswith("Pr"))


def width_em(el, scale: float = 1.0) -> float:
    """Оценка ширины OMML-элемента в кеглях шрифта формулы."""
    tag = _local(el)
    if tag == "r":
        return scale * _run_width(el)
    part = {_local(c): c for c in el}
    if tag == "f":
        s = scale * _FRACTION
        return 0.15 * scale + max(_children_width(part.get("num", el), s),
                                  _children_width(part.get("den", el), s))
    if tag in ("sSub", "sSup", "sSubSup", "sPre"):
        scripts = [_children_width(part[k], scale * _SCRIPT) for k in ("sub", "sup") if k in part]
        return _children_width(part["e"], scale) + max(scripts, default=0) + 0.05 * scale
    if tag == "nary":
        limits = [_children_width(part[k], scale * _SCRIPT) for k in ("sub", "sup") if k in part]
        return (0.85 + 0.1) * scale + max(limits, default=0) + _children_width(part["e"], scale)
    if tag == "rad":
        deg = _children_width(part["deg"], scale * 0.6) if "deg" in part else 0
        return 0.7 * scale + deg + _children_width(part["e"], scale)
    if tag == "d":
        items = [c for c in el if _local(c) == "e"]
        return (0.83 + 0.3 * max(len(items) - 1, 0)) * scale + sum(
            _children_width(c, scale) for c in items)
    if tag in ("limLow", "limUpp"):
        return max(_children_width(part["e"], scale),
                   _children_width(part["lim"], scale * _SCRIPT))
    if tag == "func":
        return 0.17 * scale + _children_width(el, scale)
    if tag == "m":
        rows = [[_children_width(e, scale) for e in mr if _local(e) == "e"]
                for mr in el if _local(mr) == "mr"]
        cols = max((len(r) for r in rows), default=0)
        widths = [max((r[i] for r in rows if i < len(r)), default=0) for i in range(cols)]
        return sum(widths) + 1.0 * scale * max(cols - 1, 0)
    if tag == "eqArr":
        return max((_children_width(e, scale) for e in el if _local(e) == "e"), default=0)
    return _children_width(el, scale)


# ---- перенос ----------------------------------------------------------------

def _op(el) -> Optional[str]:
    """Знак операции или отношения, если элемент — отдельный такой знак."""
    if _local(el) != "r":
        return None
    text = _text(el).strip()
    return text if len(text) == 1 and text in _REL | _BIN else None


def _break_points(kids) -> List[Tuple[int, bool, int]]:
    """Где можно рвать строку: (индекс, это знак, глубина скобок). Знак
    остаётся в конце строки и повторяется в начале следующей. Не знак — пробел
    после запятой между формулами «a = 1, \\qquad b = 2»: он пропадает."""
    points: List[Tuple[int, bool, int]] = []
    depth = 0
    for i, el in enumerate(kids):
        text = _text(el) if _local(el) == "r" else ""
        if 0 < i < len(kids) - 1:
            prev = kids[i - 1]
            prev_text = _text(prev).strip() if _local(prev) == "r" else None
            # Знак после операнда, а не унарный минус «= −x», «(−x», «, −x».
            after_operand = prev_text is None or (
                prev_text != "" and not _op(prev)
                and prev_text[-1] not in _OPEN and prev_text not in _SEPARATORS)
            if _op(el) and after_operand:
                points.append((i, True, depth))
            elif depth == 0 and text and not text.strip() and prev_text in _SEPARATORS:
                points.append((i, False, depth))
        depth += sum(text.count(c) for c in _OPEN) - sum(text.count(c) for c in _CLOSE)
        depth = max(depth, 0)
    return points


def _choose(fitting, ahead, limit_em):
    """Место переноса: самое дальнее вне скобок; внутри скобок — если вне их
    перенести негде или строка вышла бы короче половины. Ни одно не влезает —
    ближайшее (лучше вне скобок): строка выйдет шире, но короче, чем без него."""
    top = [c for c in fitting if c[2] == 0]
    best = top[-1] if top else None
    if fitting and (best is None or best[3] < limit_em / 2):
        best = fitting[-1]
    if best is None and ahead:
        best = next((c for c in ahead if c[2] == 0), ahead[0])
    return best


def _run(text: str) -> OxmlElement:
    r = OxmlElement("m:r")
    rpr = OxmlElement("m:rPr")
    sty = OxmlElement("m:sty")
    sty.set(qn("m:val"), "p")
    rpr.append(sty)
    r.append(rpr)
    t = OxmlElement("m:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def _set_text(run, text: str) -> None:
    ts = list(run.iter(_M + "t"))
    ts[0].text = text
    for t in ts[1:]:
        t.text = ""


def split_lines(omath, limit_em: float) -> List[OxmlElement]:
    """Разбивает <m:oMath> на строки не шире limit_em (в кеглях). Возвращает
    список <m:oMath>, по одному на строку; короткая формула — [omath] как есть.
    Строка шире предела остаётся, если внутри неё рвать негде."""
    kids = [c for c in omath if _local(c) and not _local(c).endswith("Pr")]
    widths = [width_em(k) * _SLACK for k in kids]
    if sum(widths) <= limit_em:
        return [omath]
    points = _break_points(kids)
    if not points:
        return [omath]

    lines: List[OxmlElement] = []
    start, lead = 0, None
    while True:
        lead_w = _OPS_WIDTH.get(lead, 0) * _SLACK if lead else 0
        rest = lead_w + sum(widths[start:])
        ahead, fitting = [], []
        for i, is_op, depth in points:
            if i <= start:
                continue
            w = lead_w + sum(widths[start:i + 1 if is_op else i])
            if is_op and _op(kids[i]) in _MUL:
                w += (_OPS_WIDTH[_TIMES] - _OPS_WIDTH[_op(kids[i])]) * _SLACK
            ahead.append((i, is_op, depth, w))
            if w <= limit_em:
                fitting.append(ahead[-1])
        best = _choose(fitting, ahead, limit_em) if rest > limit_em else None
        line = OxmlElement("m:oMath")
        if lead:
            line.append(_run(_ZWSP))
            line.append(_run(lead))
        if best is None:
            for k in kids[start:]:
                line.append(k)
            lines.append(line)
            return lines
        i, is_op = best[0], best[1]
        for k in kids[start:i + 1 if is_op else i]:
            line.append(k)
        if is_op:
            sign = _TIMES if _op(kids[i]) in _MUL else _op(kids[i])
            _set_text(kids[i], sign)
            line.append(_run(_ZWSP))
            lead = sign
        else:
            lead = None
        lines.append(line)
        start = i + 1
        while start < len(kids) and _local(kids[start]) == "r" and not _text(kids[start]).strip():
            start += 1


def number_width_em(number: str) -> float:
    """Ширина номера «(N)» в Times New Roman, в кеглях."""
    narrow = {"(": 0.333, ")": 0.333, ".": 0.25, ",": 0.25}
    return sum(0.5 if ch.isdigit() else narrow.get(ch, 0.72) for ch in number)


__all__ = ["width_em", "split_lines", "number_width_em"]
