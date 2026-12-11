"""Запись при сборке: какой вызов build-скрипта создал какой блок отчёта.

Report оборачивает публичные методы (h1, text, table, …) и API модулей
(r.plot.*, r.bib.*, r.diagram); вызов из кода пользователя становится записью
(метод, аргументы, место вызова: файл, строка, колонки), а все абзацы и
таблицы, добавленные за время вызова, — её блоками. Вложенные вызовы (bib →
h1 + список) относятся к внешнему. Markdown (r.include) пишет запись на
каждый свой блок с номерами строк .md-файла.

На r.save() строится снимок: блоки документа (units.extract) с номером записи
и порядковым номером внутри неё, плюс сами записи. По нему gr потом находит,
что в скрипте поправить, когда отчёт правили в Word.
"""
from __future__ import annotations

import inspect
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import state as _state
from . import units as _units

SNAPSHOT_FORMAT = 1
TITLE_REC = -2

_SIG_CACHE: Dict[Any, Any] = {}


def _inside(p: Path, root: Path) -> bool:
    return p == root or root in p.parents


def _ser(v: Any, depth: int = 0) -> Any:
    if isinstance(v, str):
        return v
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, Path):
        return {"path": str(v)}
    if depth > 6:
        return {"obj": type(v).__name__}
    if isinstance(v, (list, tuple)):
        if len(v) > 5000:
            return {"obj": type(v).__name__}
        return [_ser(x, depth + 1) for x in v]
    if isinstance(v, dict) and all(isinstance(k, str) for k in v):
        return {"dict": {k: _ser(x, depth + 1) for k, x in v.items()}}
    if callable(getattr(v, "render", None)):
        return {"obj": "figure"}
    return {"obj": type(v).__name__}


def _bind(fn, args, kwargs) -> Dict[str, Any]:
    try:
        sig = _SIG_CACHE.get(fn)
        if sig is None:
            sig = inspect.signature(fn)
            _SIG_CACHE[fn] = sig
        bound = sig.bind_partial(*args, **kwargs)
    except (TypeError, ValueError):
        return {"*": [_ser(a) for a in args], "**": {k: _ser(v) for k, v in kwargs.items()}}
    out = {}
    for name, value in bound.arguments.items():
        if name == "self":
            continue
        out[name] = _ser(value)
    # Порядок позиционных параметров: по нему обратный проход находит
    # аргумент в вызове r.text("…") без имени.
    out["__pos__"] = [p.name for p in sig.parameters.values()
                      if p.name != "self" and p.kind in (p.POSITIONAL_ONLY,
                                                         p.POSITIONAL_OR_KEYWORD)]
    return out


class Recorder:
    def __init__(self, report):
        self.report = report
        self.records: List[Dict[str, Any]] = []
        self.el_rec: Dict[Any, int] = {}
        self.title_lines: Dict[Any, Dict[str, Any]] = {}
        self.title_origins: Dict[str, Any] = {}
        self._scopes: List[Tuple[int, Any]] = []
        self._depth = 0
        self._md: Optional[Dict[str, Any]] = None
        self._pos: Dict[Any, list] = {}
        self._paths: Dict[str, Optional[Path]] = {}
        self._sources: Dict[str, None] = {}

    # ------------------------------------------------------------ call site
    def _positions(self, frame):
        code = frame.f_code
        pos = self._pos.get(code)
        if pos is None:
            try:
                pos = list(code.co_positions())
            except AttributeError:          # Python < 3.11
                pos = []
            self._pos[code] = pos
        i = frame.f_lasti // 2
        if 0 <= i < len(pos):
            return pos[i]
        return None

    def _site(self) -> Optional[Dict[str, Any]]:
        f = sys._getframe(1)
        while f is not None:
            fn = f.f_code.co_filename
            if fn and not fn.startswith("<"):
                if fn in self._paths:
                    p = self._paths[fn]
                else:
                    try:
                        p = Path(fn).resolve()
                        if _inside(p, _state.SKILL_SCRIPTS):
                            p = None
                    except OSError:
                        p = None
                    self._paths[fn] = p
                if p is not None:
                    site: Dict[str, Any] = {"file": str(p), "line": f.f_lineno}
                    pos = self._positions(f)
                    if pos and pos[0] is not None and pos[2] is not None:
                        site.update(line=pos[0], end_line=pos[1], col=pos[2],
                                    end_col=pos[3])
                    self._sources[str(p)] = None
                    return site
            f = f.f_back
        return None

    # --------------------------------------------------------------- scopes
    def enter(self, method: str, fn, args, kwargs):
        if self._depth > 0:
            self._depth += 1
            return None
        rid = self._new(method, fn, args, kwargs, site=self._site())
        return self._push(rid)

    def exit(self, token) -> None:
        self._depth -= 1
        if token is None:
            return
        rid, anchor = self._scopes.pop()
        self._attribute(rid, anchor)

    def _new(self, method, fn, args, kwargs, *, site=None, md=None) -> int:
        rec: Dict[str, Any] = {"m": method}
        if fn is not None:
            rec["a"] = _bind(fn, args, kwargs)
        if site:
            rec["site"] = site
        if md:
            rec["md"] = md
            if md.get("file"):
                self._sources[md["file"]] = None
        if self._scopes:
            rec["parent"] = self._scopes[-1][0]
        self.records.append(rec)
        return len(self.records) - 1

    def _push(self, rid: int):
        self._depth += 1
        self._scopes.append((rid, self._last()))
        return rid

    def _body(self):
        return self.report.doc.element.body

    def _last(self):
        body = self._body()
        last = body[-1] if len(body) else None
        if last is not None and last.tag.endswith("}sectPr"):
            return last.getprevious()
        return last

    def _attribute(self, rid: int, anchor) -> None:
        body = self._body()
        if anchor is not None and anchor.getparent() is body:
            el = anchor.getnext()
        else:
            el = body[0] if len(body) else None
        while el is not None:
            if not el.tag.endswith("}sectPr") and el not in self.el_rec:
                self.el_rec[el] = rid
            el = el.getnext()

    @contextmanager
    def md_block(self, path, start: int, end: int, kind: str, **extra):
        """Блок Markdown со строками start..end (с 1): следующий вызов API
        записывается с этим источником вместо места вызова r.include()."""
        info = {"file": str(Path(path).resolve()) if path else None,
                "start": start, "end": end, "kind": kind, **extra}
        rid = self._new("md." + kind, None, (), {}, md=info)
        self._push(rid)
        try:
            yield info
        finally:
            self._depth -= 1
            rid, anchor = self._scopes.pop()
            self._attribute(rid, anchor)

    def title_line(self, paragraph, template: str, caps: bool = False) -> None:
        el = getattr(paragraph, "_p", paragraph)
        self.title_lines[el] = {"t": template, "caps": bool(caps)}

    def add_source(self, path) -> None:
        if path:
            self._sources[str(Path(path).resolve())] = None

    # ------------------------------------------------------------- snapshot
    def snapshot(self) -> Dict[str, Any]:
        r = self.report
        prof = r.profile
        ext = _units.extract(r.doc, title_page=r._has_title_page,
                             continuation=getattr(prof, "table_continuation_text", None))
        body = self._body()
        counters: Dict[int, int] = {}
        title: Dict[str, Any] = {}
        for i, (u, el) in enumerate(zip(ext.units, ext.elements)):
            if el in self.title_lines:
                u.rec = TITLE_REC
                title[str(i)] = self.title_lines[el]
            else:
                top = el
                while top is not None and top.getparent() is not body:
                    top = top.getparent()
                u.rec = self.el_rec.get(top, -1)
            u.idx = counters.get(u.rec, 0)
            counters[u.rec] = u.idx + 1
        values = {}
        if r._has_title_page:
            for name in _title_fields(self):
                try:
                    values[name] = r.title_value(name)
                except Exception:
                    pass
        # Записи без блоков (r.bib.add, r.bib.cite, …) не нужны: выкидываем,
        # оставляя родителей (r.include над блоками Markdown).
        used = {u.rec for u in ext.units if u.rec >= 0}
        for rid in list(used):
            parent = self.records[rid].get("parent")
            while parent is not None and parent not in used:
                used.add(parent)
                parent = self.records[parent].get("parent")
        remap = {old: new for new, old in enumerate(sorted(used))}
        records = []
        for old in sorted(used):
            rec = dict(self.records[old])
            if rec.get("parent") is not None:
                rec["parent"] = remap.get(rec["parent"])
            records.append(rec)
        for u in ext.units:
            if u.rec >= 0:
                u.rec = remap[u.rec]
        return {
            "format": SNAPSHOT_FORMAT,
            "extractor": _units.EXTRACTOR_VERSION,
            "settings": _settings(r),
            "records": records,
            "units": [u.to_json() for u in ext.units],
            "title": {"lines": title, "values": values, "origins": self.title_origins},
        }

    def sources(self) -> List[str]:
        return list(self._sources)


def _title_fields(rec: Recorder) -> List[str]:
    import re
    names = set()
    for line in rec.title_lines.values():
        names.update(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)", line["t"]))
    return sorted(names)


def _settings(r) -> Dict[str, Any]:
    p = r.profile
    keys = ("h1_uppercase", "heading_number_sep", "figure_label", "table_label",
            "dash", "note_label", "notes_label", "toc_title", "prose_dashes",
            "table_continuation_text", "appendix_label", "heading_numbering",
            "lettered_format", "numbered_format", "bullet_char", "markup")
    out = {k: getattr(p, k, None) for k in keys}
    out["title_page"] = r._has_title_page
    out["use_env"] = bool(getattr(r, "_use_env", True))
    try:
        from gost_report import TitleConfig
        out["title_fields"] = sorted(TitleConfig.__dataclass_fields__)
    except Exception:
        pass
    try:
        out["root"] = str(r.paths.root)
        out["figures"] = str(r.paths.figures)
    except Exception:
        pass
    out["typography"] = bool(getattr(r, "_typography", False))
    out["prose_mode"] = getattr(r, "_prose_mode", None)
    return out


# ------------------------------------------------------------------ wiring

def recorded(method: str):
    """Декоратор метода Report: вызов из кода пользователя → запись."""
    def deco(fn):
        def wrapper(self, *args, **kwargs):
            rec = self.__dict__.get("_prov")
            if rec is None:
                return fn(self, *args, **kwargs)
            tok = rec.enter(method, fn, (self,) + args, kwargs)
            try:
                return fn(self, *args, **kwargs)
            finally:
                rec.exit(tok)
        wrapper.__name__ = fn.__name__
        wrapper.__qualname__ = getattr(fn, "__qualname__", fn.__name__)
        wrapper.__doc__ = fn.__doc__
        wrapper.__wrapped__ = fn
        return wrapper
    return deco


class ModuleProxy:
    """r.<модуль> с записью вызовов: r.plot.line(...), r.bib.references()."""

    __slots__ = ("_api", "_rec", "_ns")

    def __init__(self, api, rec: Recorder, ns: str):
        object.__setattr__(self, "_api", api)
        object.__setattr__(self, "_rec", rec)
        object.__setattr__(self, "_ns", ns)

    def _wrap(self, name: str, fn):
        rec, label = self._rec, f"{self._ns}.{name}" if name != "__call__" else self._ns

        def call(*args, **kwargs):
            tok = rec.enter(label, fn, args, kwargs)
            try:
                return fn(*args, **kwargs)
            finally:
                rec.exit(tok)
        call.__name__ = getattr(fn, "__name__", name)
        call.__doc__ = getattr(fn, "__doc__", None)
        return call

    def __getattr__(self, name: str):
        value = getattr(self._api, name)
        if name.startswith("_") or not callable(value) or inspect.isclass(value):
            return value
        return self._wrap(name, value)

    def __setattr__(self, name, value):
        setattr(self._api, name, value)

    def __call__(self, *args, **kwargs):
        return self._wrap("__call__", self._api.__call__)(*args, **kwargs)

    def __dir__(self):
        return dir(self._api)

    def __repr__(self):
        return repr(self._api)


# ------------------------------------------------------------- after save

def after_save(report, target: Path) -> None:
    """Снимок + state.json. Ошибки синхронизации не роняют сборку."""
    rec: Optional[Recorder] = report.__dict__.get("_prov")
    script = _state.main_script()
    if rec is None or script is None or not _state.enabled():
        return
    snap = rec.snapshot()
    st = _state.load_state(script) or {"script": str(script), "sources": {}, "outputs": {}}
    st["script"] = str(script)
    st["skill_version"] = skill_version()
    sources = set(rec.sources()) | {str(script)}
    env = _subject_env_path(report)
    if env is not None:
        sources.add(str(env))
    srcs = st.setdefault("sources", {})
    for s in sorted(sources):
        p = Path(s)
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            srcs[s] = {"sha256": None}
            continue
        srcs[s] = {"sha256": _state.sha256_text(text),
                   "base": _state.store_base(script, p, text)}
    key = str(target)
    rel = f"snap/{_safe(target)}.json"
    _state.write_json(script, rel, snap)
    st.setdefault("outputs", {})[key] = {
        "sha256": _state.sha256_file(target),
        "snapshot": rel,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sources": sorted(sources),
    }
    pend = st.get("pending")
    if pend and key in (pend.get("docx") or {}):
        pend["docx"][key]["built"] = True
    _state.save_state(script, st)


def skill_version() -> str:
    try:
        return (_state.SKILL_SCRIPTS.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _safe(target: Path) -> str:
    import hashlib
    return f"{target.stem}-{hashlib.sha1(str(target).encode()).hexdigest()[:8]}"


def _subject_env_path(report) -> Optional[Path]:
    try:
        from gost_report import _find_subject_config, _SUBJECT_CONFIG_NAME
    except Exception:
        return None
    found = _find_subject_config()
    if found is not None:
        return found.resolve()
    try:
        return (report.paths.root / _SUBJECT_CONFIG_NAME).resolve()
    except Exception:
        return None


# ------------------------------------------------------------ save guard

class SyncGuardError(RuntimeError):
    """Отчёт правили в Word, а правки ещё не перенесены в скрипт."""


def guard_overwrite(report, target: Path) -> None:
    """Перед перезаписью отчёта: правки из Word не теряются молча.

    Совпадает с последней сборкой или правки уже перенесены (gr) — пишем.
    Отчёт без истории — тихая копия в backups. Правки не перенесены — копия
    и ошибка: запускать нужно gr (он перенесёт правки в скрипт)."""
    script = _state.main_script()
    if script is None or not _state.enabled() or not target.exists():
        return
    st = _state.load_state(script)
    out = (st or {}).get("outputs", {}).get(str(target))
    h = _state.sha256_file(target)
    pend = (st or {}).get("pending") or {}
    consumed = set((pend.get("docx") or {}).get(str(target), {}).get("consumed", []))
    if out is not None and (h == out.get("sha256") or h in consumed):
        return
    if out is None:
        _state.backup_docx(script, target, "unknown")
        return
    snap = _state.read_json(script, out.get("snapshot", ""))
    if snap is not None:
        try:
            doc = _units.open_docx(target)
            cur = _units.extract(doc, title_page=snap["settings"].get("title_page", True),
                                 continuation=snap["settings"].get("table_continuation_text"))
            base = [_units.Unit.from_json(u) for u in snap["units"]]
            if _units.same_content(base, cur.units):
                return
        except Exception:
            pass
    backup = _state.backup_docx(script, target, "word")
    if os.environ.get("GOST_REPORT_SYNC_FORCE", "").strip() in ("1", "true", "yes"):
        sys.stderr.write(f"gost-report: правки в {target.name} не перенесены, отчёт "
                         f"перезаписан; копия с правками: {backup}\n")
        return
    raise SyncGuardError(
        f"{target.name} изменён в Word после сборки, правки ещё не в скрипте.\n"
        f"  Запусти gr (перенесёт правки в {script.name} и пересоберёт).\n"
        f"  Перезаписать без переноса: gr --no-sync (копия с правками: {backup}).")
