"""Состояние синхронизации build-скрипта и его отчётов.

Рядом со скриптом: <папка скрипта>/.gr-sync/<имя скрипта>/
    state.json        хэши источников и отчётов на момент последней сборки
    base/             копии источников (база для трёхстороннего слияния)
    snap/             снимки отчётов: блоки + к какому вызову скрипта относятся
    backups/          копии отчётов с правками из Word перед перезаписью
    last-sync.json    итог последнего обратного прохода (для агента)
Папка .gr-sync сама себя исключает из git (.gitignore со «*»).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

SYNC_DIRNAME = ".gr-sync"
STATE_FORMAT = 1
KEEP_BACKUPS = 20

SKILL_SCRIPTS = Path(__file__).resolve().parent.parent


def enabled() -> bool:
    return os.environ.get("GOST_REPORT_SYNC", "1").strip().lower() not in (
        "0", "off", "false", "no", "нет")


def main_script() -> Optional[Path]:
    """Скрипт, запущенный как __main__ (его папка хранит состояние). None —
    интерактивный запуск или скрипт внутри самого скилла (тесты, примеры)."""
    main = sys.modules.get("__main__")
    f = getattr(main, "__file__", None)
    if not f:
        return None
    p = Path(f).resolve()
    if SKILL_SCRIPTS == p.parent or SKILL_SCRIPTS in p.parents:
        return None
    return p


def sync_dir(script: Path) -> Path:
    return script.parent / SYNC_DIRNAME / script.name


def sha256_file(path: Path) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _ensure_root(script: Path) -> Path:
    d = sync_dir(script)
    d.mkdir(parents=True, exist_ok=True)
    root = d.parent
    ign = root / ".gitignore"
    if not ign.exists():
        try:
            ign.write_text("# gost-report: состояние обратного прохода gr, не для git\n*\n",
                           encoding="utf-8")
        except OSError:
            pass
    return d


def load_state(script: Path) -> Optional[Dict[str, Any]]:
    p = sync_dir(script) / "state.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("format") != STATE_FORMAT:
        return None
    return data


def save_state(script: Path, state: Dict[str, Any]) -> None:
    d = _ensure_root(script)
    state["format"] = STATE_FORMAT
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, d / "state.json")
    _prune_base(d, state)


def write_json(script: Path, rel: str, data: Any) -> str:
    d = _ensure_root(script)
    p = d / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    return rel


def read_json(script: Path, rel: str) -> Optional[Any]:
    try:
        return json.loads((sync_dir(script) / rel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def store_base(script: Path, src: Path, text: str) -> str:
    """Копия источника на момент сборки; одинаковое содержимое не дублируется."""
    d = _ensure_root(script)
    rel = f"base/{sha256_text(text)[:16]}-{src.name}"
    p = d / rel
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return rel


def read_base(script: Path, rel: str) -> Optional[str]:
    try:
        return (sync_dir(script) / rel).read_text(encoding="utf-8")
    except OSError:
        return None


def _prune_base(d: Path, state: Dict[str, Any]) -> None:
    keep = {v.get("base") for v in state.get("sources", {}).values() if v.get("base")}
    for extra in (state.get("pending") or {}).get("keep", []):
        keep.add(extra)
    base = d / "base"
    if not base.is_dir():
        return
    for p in base.iterdir():
        if f"base/{p.name}" not in keep:
            try:
                p.unlink()
            except OSError:
                pass
    snap = d / "snap"
    keep_snap = {o.get("snapshot") for o in state.get("outputs", {}).values()}
    if snap.is_dir():
        for p in snap.iterdir():
            if f"snap/{p.name}" not in keep_snap:
                try:
                    p.unlink()
                except OSError:
                    pass


def backup_docx(script: Path, docx: Path, reason: str = "") -> Optional[Path]:
    """Копия отчёта перед перезаписью. Хранится KEEP_BACKUPS последних."""
    if not docx.exists():
        return None
    d = _ensure_root(script) / "backups"
    d.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = d / f"{docx.stem}-{stamp}{('-' + reason) if reason else ''}{docx.suffix}"
    n = 1
    while dst.exists():
        dst = d / f"{docx.stem}-{stamp}-{n}{docx.suffix}"
        n += 1
    shutil.copy2(docx, dst)
    olds = sorted(d.glob(f"{docx.stem}-*{docx.suffix}"), key=lambda p: p.stat().st_mtime)
    for p in olds[:-KEEP_BACKUPS]:
        try:
            p.unlink()
        except OSError:
            pass
    return dst


def word_lock(docx: Path) -> Optional[Path]:
    """Файл-блокировка Word «~$report.docx»: отчёт сейчас открыт."""
    name = docx.name
    for cand in (docx.with_name("~$" + name[2:]), docx.with_name("~$" + name),
                 docx.with_name("~$" + name[1:])):
        if cand.exists():
            return cand
    return None
