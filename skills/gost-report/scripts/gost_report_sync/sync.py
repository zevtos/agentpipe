"""gr ⇄ отчёт: обратный проход до сборки и проверка после.

Матрица по каждому отчёту (сравнение с последней сборкой):

    скрипт \\ отчёт   не менялся            правили в Word
    не менялся       сборка                правки → скрипт, сборка
    изменён          сборка                правки → скрипт со слиянием (diff3), сборка

«Не менялся» — по содержимому: заполненное Word оглавление, номера страниц,
сохранение после пустой правки — не правки. Слияние — по строкам источника;
одинаковые изменения сливаются молча, пересекающиеся разные — конфликт с
маркерами, сборка не запускается (отчёт с правками остаётся как есть).
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import state as _state
from .engine import TODO_TAG, Engine, Item, Plan, SyncError, align, short
from .merge import has_markers, merge3
from .pysrc import Edit, PySource, apply_edits
from .transfer import fold
from .units import IMG_CHAR, MATH_CHAR, Unit, norm

EXIT_CONFLICT = 3
EXIT_SYNC_ERROR = 4


@dataclass
class DocResult:
    docx: str
    status: str                     # missing | same | resaved | consumed | edited | error
    plan: Optional[Plan] = None
    backup: Optional[str] = None
    error: str = ""
    lock: bool = False


@dataclass
class PreResult:
    script: Path
    first: bool = False
    docs: List[DocResult] = field(default_factory=list)
    sources_changed: List[str] = field(default_factory=list)
    files: Dict[str, str] = field(default_factory=dict)       # файл → applied/merged/conflict
    conflicts: int = 0
    disputed: List[Item] = field(default_factory=list)
    marker_files: List[str] = field(default_factory=list)


# ------------------------------------------------------------ pre-pass

def prepass(script: Path, *, dry: bool = False) -> PreResult:
    res = PreResult(script=script)
    for f in _source_files(script, None):
        if f.endswith(".py") or f.endswith(".md"):
            try:
                if has_markers(Path(f).read_text(encoding="utf-8")):
                    res.marker_files.append(f)
            except OSError:
                pass
    st = _state.load_state(script)
    if st is None or not st.get("outputs"):
        res.first = True
        return res
    for f, info in st.get("sources", {}).items():
        cur = _read(f)
        cur_h = _state.sha256_text(cur) if cur is not None else None
        if cur_h != info.get("sha256"):
            res.sources_changed.append(f)
    pend = st.get("pending") or {}
    plans: List[Plan] = []
    for docx, out in st.get("outputs", {}).items():
        p = Path(docx)
        if not p.exists():
            res.docs.append(DocResult(docx, "missing"))
            continue
        lock = _state.word_lock(p) is not None
        h = _state.sha256_file(p)
        if h == out.get("sha256") or h in out.get("benign", []):
            res.docs.append(DocResult(docx, "same", lock=lock))
            continue
        if h in (pend.get("docx", {}).get(docx, {}).get("consumed") or []):
            res.docs.append(DocResult(docx, "consumed", lock=lock))
            continue
        try:
            plan = Engine(script, st, docx).run(p)
        except SyncError as e:
            res.docs.append(DocResult(docx, "error", error=str(e), lock=lock))
            continue
        except Exception as e:                       # ошибка разбора — не теряем правки
            res.docs.append(DocResult(docx, "error", error=f"{type(e).__name__}: {e}", lock=lock))
            continue
        if not plan.changed:
            res.docs.append(DocResult(docx, "resaved", lock=lock))
            if not dry:
                out.setdefault("benign", []).append(h)
            continue
        plans.append(plan)
        res.docs.append(DocResult(docx, "edited", plan=plan, lock=lock))

    if not plans:
        if not dry and any(d.status == "resaved" for d in res.docs):
            _state.save_state(script, st)
        return res

    # Правки всех отчётов → новые версии источников (на базе) → слияние.
    edits: Dict[str, List[Edit]] = {}
    py_dels: Dict[str, list] = {}
    md_dels: Dict[str, list] = {}
    new_files: Dict[str, bytes] = {}
    eng_sources = dict(st.get("sources", {}))
    for plan in plans:
        for f, eds in plan.edits.items():
            edits.setdefault(f, []).extend(eds)
        for f, ds in plan.py_dels.items():
            py_dels.setdefault(f, []).extend(ds)
        for f, ds in plan.md_dels.items():
            md_dels.setdefault(f, []).extend(ds)
        new_files.update(plan.new_files)
    files = set(edits) | set(py_dels) | set(md_dels)
    for f in sorted(files):
        base = _base_text(script, st, f)
        if base is None:
            base = "" if not Path(f).exists() else None
        if base is None:
            res.disputed.append(Item(_rel(f, script), "нет базовой копии источника — правки не перенесены"))
            continue
        eds = list(edits.get(f, []))
        if f in py_dels:
            try:
                eds.extend(_py_deletions(PySource(f, base), py_dels[f],
                                         {e.start for e in eds}))
            except SyntaxError:
                res.disputed.append(Item(_rel(f, script), "базовая копия не разбирается"))
                continue
        if f in md_dels:
            eds.extend(_md_deletions(base, md_dels[f]))
        theirs, clashed = apply_edits(base, eds)
        for ed in clashed:
            res.disputed.append(Item(_rel(f, script), f"правка пересеклась с другой и не перенесена: «{short(ed.text, 50)}»"))
        if f.endswith(".py"):
            try:
                ast.parse(theirs)
            except SyntaxError as e:
                res.disputed.append(Item(_rel(f, script), f"правки дали синтаксическую ошибку ({e.msg}, "
                                                          f"строка {e.lineno}) — не перенесены"))
                continue
        ours = _read(f)
        if ours is None:
            ours = base
        merged, n = merge3(base, ours, theirs)
        status = "conflict" if n else ("merged" if ours != base else "applied")
        res.conflicts += n
        res.files[f] = status
        if not dry and merged != ours:
            Path(f).parent.mkdir(parents=True, exist_ok=True)
            Path(f).write_text(merged, encoding="utf-8")
    if dry:
        return res
    for path, blob in new_files.items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        if not Path(path).exists():
            Path(path).write_bytes(blob)
    pend = st.setdefault("pending", {})
    pd = pend.setdefault("docx", {})
    for d in res.docs:
        if d.status != "edited":
            continue
        p = Path(d.docx)
        b = _state.backup_docx(script, p, "word")
        d.backup = str(b) if b else None
        h = _state.sha256_file(p)
        import hashlib
        tag = hashlib.sha1(d.docx.encode("utf-8")).hexdigest()[:8]
        snap = _state.read_json(script, st["outputs"][d.docx].get("snapshot", "")) or {}
        rel = _state.write_json(script, f"pending/{p.stem}-{tag}.json",
                                {"units": d.plan.cur_units, "base": snap.get("units", []),
                                 "settings": snap.get("settings", {})})
        entry = pd.setdefault(d.docx, {"consumed": []})
        entry["consumed"] = sorted(set(entry.get("consumed", [])) | {h})
        entry["cur"] = rel
        entry["backup"] = d.backup
        entry["built"] = False
        entry["report"] = {
            "done": [i.__dict__ for i in d.plan.done],
            "todos": [i.__dict__ for i in d.plan.todos],
            "disputed": [i.__dict__ for i in d.plan.disputed + res.disputed],
            "info": d.plan.info,
        }
    _state.save_state(script, st)
    _state.write_json(script, "last-sync.json", _summary_json(res))
    return res


def _read(f: str) -> Optional[str]:
    try:
        return Path(f).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _base_text(script: Path, st, f: str) -> Optional[str]:
    info = st.get("sources", {}).get(f)
    if info is None:
        return None
    if info.get("base"):
        return _state.read_base(script, info["base"])
    return ""


def _source_files(script: Path, st) -> List[str]:
    st = st or _state.load_state(script) or {}
    files = list(st.get("sources", {}))
    if str(script) not in files:
        files.append(str(script))
    return files


def _rel(f: str, script: Path) -> str:
    p = Path(f)
    for base in (script.parent, script.parent.parent):
        try:
            return str(p.relative_to(base))
        except ValueError:
            continue
    return str(p)


# ------------------------------------------------- deletion assembly

def _py_deletions(src: PySource, dels, busy=frozenset()) -> List[Edit]:
    """Удаления операторов: соседние (через пустые строки и комментарии)
    склеиваются, комментарий-шапка над удалённым разделом уходит с ним,
    пустой блок получает pass."""
    out: List[Edit] = []
    ranges: List[List[int]] = []
    heading_start = set()
    by_body: Dict[int, List[Any]] = {}
    for stmt, method in dels:
        if not src.alone(stmt):
            ed = src.delete_stmt(stmt, "delete")
            if ed is not None:
                out.append(ed)
            continue
        body = src.scope_body(stmt)
        if body is not None:
            by_body.setdefault(id(body), []).append((stmt, body))
        ranges.append([stmt.lineno, stmt.end_lineno])
        if method in ("h1", "h2", "h3", "appendix", "bib.references", "toc"):
            heading_start.add(stmt.lineno)
    keep_pass = set()
    for items in by_body.values():
        body = items[0][1]
        if len(items) == len(body):
            last = max(items, key=lambda x: x[0].lineno)[0]
            keep_pass.add(last.lineno)
    ranges.sort()
    lines = src.lines

    def blank_or_comment(i: int) -> bool:
        t = lines[i - 1].strip() if 0 < i <= len(lines) else ""
        return not t or t.startswith("#")

    merged: List[List[int]] = []
    for r in ranges:
        if merged and all(blank_or_comment(i) for i in range(merged[-1][1] + 1, r[0])):
            merged[-1][1] = max(merged[-1][1], r[1])
            continue
        merged.append(list(r))
    for r in merged:
        start, end = r
        if start in heading_start:
            while start > 1 and lines[start - 2].strip().startswith("#"):
                start -= 1
        if end < len(lines) and not lines[end].strip() and (start == 1 or not lines[start - 2].strip()) \
                and not any(src.line_starts[end] <= b <= src.line_starts[min(end + 1, len(src.line_starts) - 1)]
                            for b in busy):
            end += 1
        s = src.line_starts[start - 1]
        e = src.line_starts[end] if end < len(src.line_starts) else len(src.text)
        if any(s < b < e for b in busy):
            # внутри удаляемого есть другая правка (вставка на место) — удаляем
            # только сами операторы
            for stmt, _m in dels:
                if r[0] <= stmt.lineno <= r[1]:
                    a, z = src.stmt_line_span(stmt)
                    out.append(Edit(a, z, "", "delete"))
            continue
        repl = ""
        pass_lines = [ln for ln in keep_pass if r[0] <= ln <= r[1]]
        if pass_lines:
            line = lines[pass_lines[0] - 1]
            repl = line[: len(line) - len(line.lstrip())] + "pass\n"
        out.append(Edit(s, e, repl, "delete"))
    return out


def _md_deletions(text: str, dels) -> List[Edit]:
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    lines = text.split("\n")
    ranges = sorted([list(d[:2]) for d in dels])
    merged: List[List[int]] = []
    for r in ranges:
        if merged and all(not lines[i - 1].strip() for i in range(merged[-1][1] + 1, r[0])):
            merged[-1][1] = max(merged[-1][1], r[1])
            continue
        merged.append(r)
    out = []
    for start, end in merged:
        if end < len(lines) and not lines[end].strip() and (start == 1 or not lines[start - 2].strip()):
            end += 1
        s = starts[start - 1]
        e = starts[end] if end < len(starts) else len(text)
        out.append(Edit(s, e, "", "delete"))
    return out


# ----------------------------------------------------------- post-pass

@dataclass
class PostResult:
    checked: List[Tuple[str, List[str], Dict[str, Any]]] = field(default_factory=list)


def postpass(script: Path) -> PostResult:
    res = PostResult()
    st = _state.load_state(script)
    if st is None:
        return res
    pend = st.get("pending") or {}
    pd = pend.get("docx") or {}
    done = []
    for docx, entry in pd.items():
        if not entry.get("built"):
            continue
        cur = _state.read_json(script, entry.get("cur", "")) or {}
        out = st.get("outputs", {}).get(docx) or {}
        snap = _state.read_json(script, out.get("snapshot", "")) or {}
        new_units = [Unit.from_json(u) for u in snap.get("units", [])]
        cur_units = [Unit.from_json(u) for u in cur.get("units", [])]
        base_units = [Unit.from_json(u) for u in cur.get("base", [])]
        residuals = verify(new_units, cur_units, base_units)
        res.checked.append((docx, residuals, entry.get("report") or {}))
        done.append(docx)
    for d in done:
        pd.pop(d, None)
    if done:
        _state.save_state(script, st)
    return res


def _loose(u: Unit) -> str:
    maths = iter(m[0] for m in u.math)
    text = "".join(("\x10" + next(maths, "?") + "\x11") if ch == MATH_CHAR else ch for ch in u.text)
    text = re.sub(r"(?i)[\[({<]?\s*(?://+\s*)?\b(?:todo|туду)\s*[:\-–—].*$", "", text)
    t = fold(text)
    t = re.sub(r"\s+-\s+", ", ", t)
    t = re.sub(r"\s*,\s*", ", ", t)
    return re.sub(r"\s+", " ", t).strip(" ,")


def verify(new: List[Unit], cur: List[Unit], base: Optional[List[Unit]] = None) -> List[str]:
    """Что из правок пользователя не совпало со свежей сборкой (без учёта
    оформления, тире по стилю, регистра заголовков, просьб TODO). Места,
    которых пользователь не трогал, не сверяются: их мог поменять агент."""
    from .units import unit_key
    touched: Optional[set] = None
    deleted: set = set()
    if base:
        touched = set()
        for tag, bi, ci in align(base, cur):
            if tag in ("mod", "ins"):
                touched.add(ci)
            elif tag == "del":
                deleted.add(unit_key(base[bi]))
    out: List[str] = []
    for tag, ni, ci in align(new, cur):
        if tag == "eq":
            continue
        if touched is not None:
            if tag == "del" and unit_key(new[ni]) not in deleted:
                continue
            if tag in ("mod", "ins") and ci not in touched:
                continue
        if tag == "mod":
            a, b = new[ni], cur[ci]
            if a.kind == b.kind == "image":
                ad, bd = (a.dims or [[0, 0]])[0], (b.dims or [[0, 0]])[0]
                if ad[0] and bd[0] and abs(ad[0] / max(ad[1], 1) - bd[0] / max(bd[1], 1)) < 0.01:
                    continue
            if a.kind == b.kind == "math" and [m[0] for m in a.math] == [m[0] for m in b.math]:
                continue
            if a.kind == b.kind == "table":
                if [[fold(norm(x)) for x in r] for r in a.rows] == [[fold(norm(x)) for x in r] for r in b.rows]:
                    continue
            elif _loose(a) == _loose(b):
                continue
            out.append(f"в Word: «{short(b.text or b.kind, 80)}»; собрано: «{short(a.text or a.kind, 80)}»")
        elif tag == "del":
            out.append(f"в Word этого нет, а сборка вывела: «{short(new[ni].text or new[ni].kind, 80)}»")
        else:
            u = cur[ci]
            if u.kind == "p" and (not norm(u.text) or re.match(r"(?i)^\s*(?://+\s*|#\s*)?(?:todo|туду)\b", u.text)):
                continue
            out.append(f"в Word есть, в сборке нет: «{short(u.text or u.kind, 80)}»")
    return out


# --------------------------------------------------------------- output

def open_todos(script: Path) -> List[str]:
    out = []
    for f in _source_files(script, None):
        text = _read(f)
        if not text:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if TODO_TAG in line:
                body = line.split(TODO_TAG, 1)[1].lstrip(":").strip().rstrip("->").strip()
                out.append(f"{_rel(f, script)}:{i}  {body}")
    return out


_STATUS = {
    "missing": "отчёта нет (удалён?) — просто сборка",
    "same": "не менялся",
    "resaved": "открыт и сохранён без правок (оглавление/поля) — не правка",
    "consumed": "правки уже перенесены прошлым gr",
    "edited": "правили в Word",
    "error": "ошибка разбора",
}


def format_pre(res: PreResult) -> str:
    s = res.script
    lines: List[str] = []
    if res.marker_files:
        lines.append("gr ⇄ КОНФЛИКТ СЛИЯНИЯ не разрешён: " + ", ".join(_rel(f, s) for f in res.marker_files))
        lines.append("  Разреши маркеры <<<<<<< / ======= / >>>>>>> (приоритет у правок из Word) и запусти gr снова.")
        return "\n".join(lines)
    if res.first:
        return ""
    changed = [_rel(f, s) for f in res.sources_changed]
    for d in res.docs:
        name = Path(d.docx).name
        head = f"gr ⇄ {name}: {_STATUS.get(d.status, d.status)}"
        if d.status in ("same", "resaved", "consumed", "missing"):
            head += "; скрипт " + ("изменён → прямая сборка" if changed else "не менялся → сборка")
        if d.lock:
            head += "\n  ! отчёт открыт в Word: после сборки закрой окно БЕЗ сохранения и открой файл заново"
        if d.status == "error":
            lines.append(head + f"\n  {d.error}\n  Отчёт не перезаписан. gr --no-sync — собрать без переноса "
                                "(копия отчёта с правками сохранится).")
            continue
        if d.status != "edited":
            lines.append(head)
            continue
        plan = d.plan
        if not changed:
            head += ", скрипт не менялся → правки перенесены в скрипт"
        elif res.conflicts:
            head += f"; скрипт тоже изменён ({', '.join(changed)}) → слияние: КОНФЛИКТЫ ({res.conflicts})"
        else:
            head += (f"; скрипт тоже изменён ({', '.join(changed)}) → слияние прошло. "
                     "Перепроверь логику: при расхождении приоритет у правок пользователя в Word")
        lines.append(head)
        if plan.done:
            lines.append(f"  перенесено ({len(plan.done)}):")
            lines.extend(f"    {i.where:<28} {i.text}" for i in plan.done)
        if plan.todos:
            lines.append(f"  TODO от пользователя ({len(plan.todos)}) — это просьбы, а не правки: "
                         f"выполни их и удали комментарий # {TODO_TAG}:")
            lines.extend(f"    {i.where:<28} {i.text}" for i in plan.todos)
        disputed = plan.disputed + res.disputed
        if disputed:
            lines.append(f"  спорные места ({len(disputed)}) — автоматически не перенесено, поправь сам:")
            lines.extend(f"    {i.where:<28} {i.text}" for i in disputed)
        if plan.info:
            lines.extend(f"  · {x}" for x in plan.info[:8])
        if d.backup:
            lines.append(f"  копия отчёта с правками: {d.backup}")
    if res.conflicts:
        bad = [_rel(f, s) for f, st in res.files.items() if st == "conflict"]
        lines.append(f"gr ⇄ сборка НЕ запущена: конфликты слияния в {', '.join(bad)}. Разреши маркеры "
                     "<<<<<<< (скрипт) / ======= / >>>>>>> (Word, приоритет), затем gr.")
    return "\n".join(lines)


def format_post(post: PostResult) -> str:
    lines = []
    for docx, residuals, _rep in post.checked:
        name = Path(docx).name
        if not residuals:
            lines.append(f"gr ⇄ {name}: собранный отчёт совпадает с правками из Word (оформление — по стилю скрипта)")
        else:
            lines.append(f"gr ⇄ {name}: после сборки расходится с правками из Word ({len(residuals)}) — проверь:")
            lines.extend(f"    {r}" for r in residuals[:30])
    return "\n".join(lines)


def _summary_json(res: PreResult) -> Dict[str, Any]:
    out = {"script": str(res.script), "sources_changed": res.sources_changed,
           "files": res.files, "conflicts": res.conflicts, "docs": []}
    for d in res.docs:
        e: Dict[str, Any] = {"docx": d.docx, "status": d.status, "backup": d.backup}
        if d.plan:
            e.update(done=[i.__dict__ for i in d.plan.done],
                     todos=[i.__dict__ for i in d.plan.todos],
                     disputed=[i.__dict__ for i in d.plan.disputed + res.disputed],
                     info=d.plan.info)
        out["docs"].append(e)
    return out


# ---------------------------------------------------------------- driver

USAGE = """gr — сборка отчёта gost-report с обратным проходом (правки из Word → скрипт).

    gr [флаги] [build.py] [аргументы build.py]

  --dry        показать, что gr перенёс бы из отчёта в скрипт, ничего не меняя
  --no-sync    собрать без переноса правок (отчёт с правками уходит в копию)
"""


def main(argv: List[str]) -> int:
    flags = {"--dry": False, "--no-sync": False}
    rest: List[str] = []
    build: Optional[str] = None
    for a in argv:
        if build is None and a in flags:
            flags[a] = True
        elif build is None and a in ("-h", "--help"):
            sys.stderr.write(USAGE)
            return 0
        elif build is None:
            build = a
        else:
            rest.append(a)
    if build is None:
        sys.stderr.write(USAGE)
        return 2
    script = Path(build).resolve()
    env = dict(os.environ)
    if flags["--no-sync"]:
        env["GOST_REPORT_SYNC_FORCE"] = "1"
    elif _state.enabled():
        try:
            pre = prepass(script, dry=flags["--dry"])
        except Exception as e:
            sys.stderr.write(f"gr ⇄ обратный проход упал: {type(e).__name__}: {e}\n"
                             "  Отчёт не перезаписан. gr --no-sync — собрать без переноса.\n")
            return EXIT_SYNC_ERROR
        text = format_pre(pre)
        if text:
            sys.stderr.write(text + "\n")
        if pre.marker_files or pre.conflicts:
            return EXIT_CONFLICT
        if any(d.status == "error" for d in pre.docs):
            return EXIT_SYNC_ERROR
        if flags["--dry"]:
            return 0
    elif flags["--dry"]:
        return 0
    sys.stderr.flush()
    rc = subprocess.run([sys.executable, str(script), *rest], env=env).returncode
    if _state.enabled() and not flags["--no-sync"]:
        post = postpass(script)
        text = format_post(post)
        if text:
            sys.stderr.write(text + "\n")
        todos = open_todos(script)
        if todos:
            sys.stderr.write(f"gr ⇄ открытые TODO({len(todos)}) в скрипте — просьбы пользователя, выполни:\n")
            sys.stderr.write("".join(f"    {t}\n" for t in todos[:30]))
    return rc
