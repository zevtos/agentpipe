#!/usr/bin/env python3
"""
dkb.py — standalone one-shot CLI for the doc2kb pipeline.

This is the "no-Claude" entry point. It runs the same Phase 2→5 machinery an
agent would drive (scout → decide → extract → assemble), but with the decision
step automated by a fixed policy so a human can build a knowledge base from a
folder with one command:

    dkb <input_dir> <output_kb_dir> [options]

It is a *thin orchestrator*: it never re-implements extraction or scoring. It
shells out to the existing scripts through `ensure_env.py` (so the venv is
bootstrapped exactly as documented in SKILL.md) and reuses `apply_overrides.py`
to resolve scout decisions deterministically — it never hand-edits _scout.json.

Pure stdlib, runs under the *system* python3 (not the venv). Each pipeline phase
is a subprocess: `python3 ensure_env.py <phase_script> ...`. ensure_env handles
venv bootstrap on the first phase that touches it.

Heavy-deps stay opt-in (the project invariant): MinerU/Popo are only reached via
the explicit `--tier mineru` / `--enable-mineru` / `--always-popo` flags, speech-
to-text for audio/video via `--tier transcribe` (without it such files surface
as needs_install, unless their subtitles carry the text). Nothing heavy is ever
installed or routed silently.

Subcommands:
    run       (default) full pipeline: scout → auto-decide → extract → manifest
    scout     Phase 2 only — classify the corpus, write _scout.json
    extract   Phase 4 only — extract from an existing _scout.json
    manifest  Phase 5 only — (re)assemble manifest/INDEX/llms.txt/AGENTS.md
    index     Phase 4.5 only — (re)build the search index of one KB
    query     search a KB, or every KB under a folder (alias: q)
    upgrade   bring every KB under a folder up to this doc2kb (index + catalog)
    mcp       register / unregister the KB search as an MCP server (Claude / Antigravity)
    install   drop a `dkb` launcher onto your PATH (so you can type `dkb …`)

`dkb <in> <out>` with two positional paths is shorthand for `dkb run <in> <out>`.

Decision policy (run / extract auto-resolve):
    --decide skip      (default) every file scout flagged for a decision
                       (scanned/encrypted/corrupt/unsupported/huge) is skipped.
    --decide proceed   huge files extract anyway with their normal extractor;
                       everything else still skips (encrypted needs a password,
                       scanned needs OCR/VLM, etc. — out of scope for the basic
                       non-interactive flow).

Exit codes:
    0  pipeline finished, no extraction errors
    2  setup/usage failure (bad args, a phase refused to start)
    3  at least one file landed in the extractor's error bucket
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
ENSURE_ENV = SCRIPTS_DIR / "ensure_env.py"

# Auto-decide writes its own overrides file so it never clobbers a hand-authored
# <kb_dir>/_overrides.json (apply_overrides' default config path).
DKB_OVERRIDES_NAME = "_overrides.dkb.json"


def _info(msg: str) -> None:
    print(f"[dkb] {msg}", file=sys.stderr, flush=True)


def _fail(msg: str) -> int:
    print(f"[dkb] ERROR: {msg}", file=sys.stderr, flush=True)
    return 2


# Opt-in heavy tiers `--tier` accepts (ensure_env.py installs them).
TIERS = ["mineru", "transcribe"]


def _ensure_env_cmd(tier: Optional[str], script: str, *args: str) -> list[str]:
    """Build a `python3 ensure_env.py [--tier T] <script> args...` command.

    Uses the *system* interpreter to launch ensure_env (it is stdlib-only and
    must run before the venv exists); ensure_env then execs the venv python for
    the target script.
    """
    cmd = [sys.executable, str(ENSURE_ENV)]
    if tier:
        cmd += ["--tier", tier]
    cmd += [script, *args]
    return cmd


def _run_phase(cmd: list[str], *, capture: bool = False) -> tuple[int, str]:
    """Run a pipeline phase. stderr always streams to the terminal (progress).

    capture=True pipes stdout back (for phases whose machine output we parse:
    extract_corpus' summary, apply_overrides' JSON). capture=False lets stdout
    stream too (scout's human summary, build_manifest's report).
    """
    if capture:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, text=True)
        return proc.returncode, proc.stdout or ""
    proc = subprocess.run(cmd)
    return proc.returncode, ""


def _last_json_line(stdout: str) -> Optional[dict]:
    """Extract the last JSON object printed on stdout (the summary line)."""
    for line in reversed([ln for ln in stdout.splitlines() if ln.strip()]):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


# ---------- auto-decide (Phase 3, automated) ----------

def _auto_resolve(kb_root: Path, tier: Optional[str], decide: str) -> Optional[int]:
    """Clear every file's `action_required` per the `decide` policy.

    Reads _scout.json, builds a dkb-owned _overrides.dkb.json keyed by doc-id,
    and applies it via apply_overrides.py (validated + atomic). Returns an exit
    code on failure, or None on success / nothing to do.
    """
    scout_path = kb_root / "_scout.json"
    if not scout_path.is_file():
        return _fail(f"no _scout.json in {kb_root} — run `dkb scout` (or `dkb run`) first")
    try:
        scout = json.loads(scout_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return _fail(f"_scout.json unreadable: {e}")

    pending = [f for f in (scout.get("files") or []) if f.get("action_required")]
    if not pending:
        return None

    overrides = []
    skipped, proceeded = 0, 0
    for f in pending:
        doc_id = f.get("id")
        ar = f.get("action_required")
        strat = f.get("extraction_strategy")
        if not isinstance(doc_id, str):
            continue
        # "proceed" only has a safe automatic meaning for size-gated files that
        # already carry a runnable extractor. Everything else needs human input
        # (password / OCR backend), so the basic flow skips it.
        if decide == "proceed" and ar == "ask_user_proceed_huge" and strat:
            overrides.append({"match": doc_id, "strategy": strat,
                              "note": "dkb --decide proceed (huge file)"})
            proceeded += 1
        else:
            overrides.append({"match": doc_id, "strategy": "skip",
                              "note": f"dkb --decide {decide} (was {ar})"})
            skipped += 1

    cfg_path = kb_root / DKB_OVERRIDES_NAME
    cfg_path.write_text(
        json.dumps({"version": 1, "overrides": overrides},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    _info(f"auto-decide ({decide}): {len(pending)} flagged file(s) → "
          f"{proceeded} proceed, {skipped} skip")
    rc, out = _run_phase(
        _ensure_env_cmd(tier, "apply_overrides.py", str(kb_root),
                        "--config", str(cfg_path)),
        capture=True,
    )
    result = _last_json_line(out)
    if rc != 0 or not (result and result.get("ok")):
        reason = (result or {}).get("reason", f"exit {rc}")
        return _fail(f"auto-decide failed: {reason}")
    return None


# ---------- phases ----------

def _scout(kb_root: Path, input_dir: Path, tier: Optional[str],
           enable_mineru: bool) -> int:
    args = [str(input_dir), str(kb_root)]
    if enable_mineru:
        args.append("--enable-mineru")
    rc, _ = _run_phase(_ensure_env_cmd(tier, "scout_corpus.py", *args))
    return rc


def _extract(kb_root: Path, tier: Optional[str], *, timeout: Optional[int],
             normalize: bool, shard: bool, patch_warnings: bool,
             always_popo: bool, quiet: bool,
             workers: Optional[int] = None,
             embed_depth: Optional[int] = None) -> tuple[int, Optional[dict]]:
    args = [str(kb_root)]
    if timeout is not None:
        args += ["--timeout", str(timeout)]
    if embed_depth is not None:
        args += ["--embed-depth", str(embed_depth)]
    if workers is not None:
        args += ["--workers", str(workers)]
    if normalize:
        args.append("--normalize")
    if patch_warnings:
        args.append("--patch-warnings")
    if shard:
        args.append("--shard")
    if quiet:
        args.append("--quiet")
    env_note = ""
    if always_popo:
        os.environ["DOC2KB_ALWAYS_POPO"] = "1"
        env_note = " (DOC2KB_ALWAYS_POPO=1)"
    _info(f"extract{env_note}")
    rc, out = _run_phase(_ensure_env_cmd(tier, "extract_corpus.py", *args),
                         capture=True)
    summary = _last_json_line(out)
    return rc, summary


def _index(kb_root: Path, tier: Optional[str], *, force: bool = False,
           quiet: bool = False) -> tuple[int, Optional[dict]]:
    """Phase 4.5 — build the BM25 search index (_index.db + portable query.sh).
    Pure stdlib + tiktoken; never pulls a heavy tier."""
    args = [str(kb_root)]
    if force:
        args.append("--force")
    if quiet:
        args.append("--quiet")
    rc, out = _run_phase(_ensure_env_cmd(tier, "index_kb.py", *args), capture=True)
    return rc, _last_json_line(out)


def _query(query_args: list[str]) -> int:
    """Search with this skill's engine (pure stdlib — no venv). The first
    argument may be a KB or a folder holding KBs; without one, the current
    directory is searched (every KB under it)."""
    args = list(query_args)
    if args and args[0] == "--":
        args = args[1:]
    if not (args and not args[0].startswith("-") and Path(args[0]).expanduser().is_dir()):
        args = [".", *args]
    rc, _ = _run_phase([sys.executable, str(SCRIPTS_DIR / "query_kb.py"), *args])
    return rc


def _find_kbs(roots: list[str]) -> list[Path]:
    sys.path.insert(0, str(SCRIPTS_DIR))
    import query_kb  # pure stdlib
    found: list[Path] = []
    for r in roots or ["."]:
        root = Path(r).expanduser().resolve()
        if not root.is_dir():
            _info(f"skip {root}: not a folder")
            continue
        for kb in query_kb.discover_kbs(root, max_depth=8, limit=500, budget_s=20.0):
            if kb not in found:
                found.append(kb)
    return found


def _upgrade(roots: list[str], tier: Optional[str], dry_run: bool) -> int:
    """Rebuild the search index and the catalog (INDEX.md, AGENTS.md, bundled
    searcher) of every KB under `roots` with this doc2kb. Needed once for KBs
    built before the searcher learned to update itself; harmless to repeat —
    a KB that is already current is left as it is."""
    kbs = _find_kbs(roots)
    if not kbs:
        _info("no doc2kb knowledge base found")
        return 0
    failed = 0
    for kb in kbs:
        if dry_run:
            print(f"would upgrade {kb}")
            continue
        rc, summary = _index(kb, tier, quiet=True)
        if rc != 0 or not (summary and summary.get("ok")):
            failed += 1
            _info(f"FAILED index {kb}: {(summary or {}).get('reason', f'exit {rc}')}")
            continue
        mrc, _ = _run_phase(_ensure_env_cmd(tier, "build_manifest.py", str(kb), "--quiet"),
                            capture=True)
        print(f"{summary.get('status', '?'):9} {summary.get('chunks', 0):>6} passages  {kb}"
              + ("" if mrc == 0 else "   (catalog NOT rebuilt)"))
        failed += mrc != 0
    return 3 if failed else 0


MCP_NAME = "kb"


def _antigravity_mcp_config() -> Path:
    base = Path(os.environ.get("GEMINI_CONFIG_DIR") or "~/.gemini/config").expanduser()
    return base / "mcp_config.json"


def _antigravity_present() -> bool:
    import shutil
    if shutil.which("agy"):
        return True
    return _antigravity_mcp_config().parent.is_dir()


def _load_json_dict(path: Path) -> Optional[dict]:
    if not path.is_file():
        return {}
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _write_json_atomic(path: Path, data: dict) -> None:
    import tempfile
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".mcp_config-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _mcp_claude(action: str, py: str, server: str, env: dict[str, str],
                spec: dict) -> int:
    import shutil
    claude = shutil.which("claude")
    if not claude:
        return _fail("`claude` CLI not found on PATH — add the server by hand:\n"
                     + json.dumps({"mcpServers": {MCP_NAME: spec}}, ensure_ascii=False, indent=2))
    if action == "status":
        return subprocess.run([claude, "mcp", "get", MCP_NAME]).returncode
    subprocess.run([claude, "mcp", "remove", "--scope", "user", MCP_NAME],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if action == "uninstall":
        _info(f"removed MCP server `{MCP_NAME}` from Claude Code (user scope)")
        return 0
    cmd = [claude, "mcp", "add", "--scope", "user", MCP_NAME]
    for k, v in env.items():
        cmd += ["-e", f"{k}={v}"]
    cmd += ["--", py, server]
    rc = subprocess.run(cmd).returncode
    if rc == 0:
        _info(f"registered MCP server `{MCP_NAME}` in Claude Code (tools: search, list) — "
              "new sessions pick it up; undo with `dkb mcp uninstall --client claude`")
    return rc


def _resolve_python() -> str:
    """Return a real Python executable suitable for MCP/launcher invocations.
    On Windows, `python3` on PATH often resolves to the Microsoft Store alias
    under WindowsApps, which fails when spawned by an MCP host."""
    import shutil
    if os.name == "nt":
        for name in ("python", "python3"):
            cand = shutil.which(name)
            if cand and "windowsapps" not in cand.lower():
                return cand
        return sys.executable
    return shutil.which("python3") or sys.executable


def _mcp_antigravity(action: str, py: str, server: str, env: dict[str, str],
                     spec: dict) -> int:
    import shutil
    agy = shutil.which("agy")
    cfg_path = _antigravity_mcp_config()
    custom_dir = bool(os.environ.get("GEMINI_CONFIG_DIR"))

    if action == "status":
        data = _load_json_dict(cfg_path)
        if data is None:
            return _fail(f"invalid JSON in {cfg_path}")
        servers = data.get("mcpServers") if isinstance(data.get("mcpServers"), dict) else {}
        if MCP_NAME in servers:
            entry = servers[MCP_NAME]
            disabled = isinstance(entry, dict) and bool(entry.get("disabled"))
            state = "configured (disabled)" if disabled else "configured"
            _info(f"Antigravity ({cfg_path}): `{MCP_NAME}` {state}")
            print(json.dumps({MCP_NAME: entry}, ensure_ascii=False, indent=2))
            return 0
        _info(f"Antigravity ({cfg_path}): `{MCP_NAME}` not configured")
        return 1

    # Use `agy mcp` only when targeting the default ~/.gemini/config dir; when
    # GEMINI_CONFIG_DIR is overridden, update cfg_path directly so install/status/uninstall agree.
    if agy and not custom_dir:
        subprocess.run([agy, "mcp", "remove", MCP_NAME],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if action == "uninstall":
            _info(f"removed MCP server `{MCP_NAME}` from Antigravity")
            return 0
        # agy requires flags before <name> and `--` before the command + args.
        cmd = [agy, "mcp", "add"]
        for k, v in env.items():
            cmd += ["-e", f"{k}={v}"]
        cmd += [MCP_NAME, "--", py, server]
        rc = subprocess.run(cmd).returncode
        if rc == 0:
            _info(f"registered MCP server `{MCP_NAME}` in Antigravity (tools: search, list) — "
                  "new sessions pick it up; undo with `dkb mcp uninstall --client antigravity`")
        return rc

    # Antigravity App/IDE without `agy` CLI (or custom GEMINI_CONFIG_DIR):
    # update mcp_config.json directly.
    data = _load_json_dict(cfg_path)
    if data is None:
        return _fail(f"invalid JSON in {cfg_path} — edit manually:\n"
                     + json.dumps({"mcpServers": {MCP_NAME: spec}}, ensure_ascii=False, indent=2))
    servers = dict(data.get("mcpServers")) if isinstance(data.get("mcpServers"), dict) else {}
    if action == "uninstall":
        if MCP_NAME in servers:
            servers.pop(MCP_NAME, None)
            data["mcpServers"] = servers
            _write_json_atomic(cfg_path, data)
        _info(f"removed MCP server `{MCP_NAME}` from Antigravity ({cfg_path})")
        return 0
    servers[MCP_NAME] = spec
    data["mcpServers"] = servers
    _write_json_atomic(cfg_path, data)
    _info(f"registered MCP server `{MCP_NAME}` in Antigravity ({cfg_path}; tools: search, list) — "
          "undo with `dkb mcp uninstall --client antigravity`")
    return 0


def _mcp(action: str, extra_kbs: list[str], client: str = "auto") -> int:
    """Register kb_mcp.py with Claude Code and/or Antigravity (user scope),
    remove it, check status, or print the JSON config for any MCP client."""
    import shutil
    server = str(SCRIPTS_DIR / "kb_mcp.py")
    env = {}
    if extra_kbs:
        env["DOC2KB_KBS"] = os.pathsep.join(str(Path(k).expanduser().resolve())
                                            for k in extra_kbs)
    # `python3` (or `python` on Windows) from PATH survives interpreter upgrades;
    # a versioned path does not.
    py = _resolve_python()
    spec = {"command": py, "args": [server], **({"env": env} if env else {})}
    if action == "print":
        print(json.dumps({"mcpServers": {MCP_NAME: spec}}, ensure_ascii=False, indent=2))
        return 0

    if client == "claude":
        targets = ["claude"]
    elif client == "antigravity":
        targets = ["antigravity"]
    elif client == "all":
        targets = ["claude", "antigravity"]
    else:
        targets = []
        if shutil.which("claude"):
            targets.append("claude")
        if _antigravity_present():
            targets.append("antigravity")
        if not targets:
            return _fail("neither `claude` nor Antigravity (`agy` / ~/.gemini/config) found — "
                         "add the server by hand:\n"
                         + json.dumps({"mcpServers": {MCP_NAME: spec}}, ensure_ascii=False, indent=2))

    rcs = []
    for t in targets:
        if t == "claude":
            rcs.append(_mcp_claude(action, py, server, env, spec))
        else:
            rcs.append(_mcp_antigravity(action, py, server, env, spec))
    return 0 if all(rc == 0 for rc in rcs) else max(rcs)


def _manifest(kb_root: Path, tier: Optional[str]) -> int:
    rc, _ = _run_phase(_ensure_env_cmd(tier, "build_manifest.py", str(kb_root)))
    return rc


def _finish_extract(kb_root: Path, rc: int, summary: Optional[dict]) -> int:
    """Map an extract phase result to a dkb exit code + printed report.

    extract_corpus exits 2 only when it refuses to start (missing _scout.json
    or leftover action_required). In the dkb flow auto-decide clears the gate
    first, so this is defensive — but a refusal must surface as a failure, not
    a silent success.
    """
    if rc == 2:
        reason = (summary or {}).get("reason", "extract refused to start")
        return _fail(reason)
    _report(kb_root, summary)
    counts = (summary or {}).get("counts") or {}
    return 3 if counts.get("error", 0) > 0 else 0


def _report(kb_root: Path, summary: Optional[dict]) -> None:
    if not summary:
        _info("no extract summary to report (see output above)")
        return
    counts = summary.get("counts") or {}
    print()
    print(f"  dkb done → {kb_root}")
    print(f"    extracted={counts.get('extracted', 0)} "
          f"unchanged={counts.get('unchanged', 0)} "
          f"skipped={counts.get('skipped_by_decision', 0)} "
          f"errors={counts.get('error', 0)} "
          f"needs_attention={counts.get('needs_attention', 0)}")
    if summary.get("embedded_documents"):
        print(f"    + {summary['embedded_documents']} embedded document(s) extracted "
              "as their own docs (docs/<id>_eNN-*.md)")
    na = summary.get("needs_attention") or []
    for item in na:
        reason = item.get("reason", "?")
        path = item.get("source_path", item.get("id", "?"))
        hint = item.get("install_hint") or item.get("warning") or ""
        line = f"    ! {reason}: {path}"
        if hint:
            line += f" — {hint}"
        print(line)
    unclassified = summary.get("unclassified_warnings") or []
    if unclassified:
        n_warn = sum(len(u.get("warnings") or []) for u in unclassified)
        print(f"    ⚠ {n_warn} other warning(s) in {len(unclassified)} doc(s) — listed per doc "
              "in INDEX.md (e.g. images that could not be rendered, embedded objects not extracted)")
        for u in unclassified[:5]:
            first = (u.get("warnings") or [""])[0]
            print(f"      - {u.get('source_path', u.get('id', '?'))}: {first[:160]}")
        if len(unclassified) > 5:
            print(f"      … and {len(unclassified) - 5} more doc(s)")
    if summary.get("errors_log"):
        print(f"    errors logged → {summary['errors_log']}")
    print(f"    index → {kb_root / 'INDEX.md'}")


# ---------- launcher install ----------

def _shim_text() -> str:
    return (
        "#!/usr/bin/env bash\n"
        "# doc2kb standalone CLI launcher — generated by `dkb install`.\n"
        "# Override the skill location with DOC2KB_SKILL if you move the install.\n"
        "set -euo pipefail\n"
        f'SKILL="${{DOC2KB_SKILL:-{SKILL_DIR}}}"\n'
        'exec python3 "$SKILL/scripts/dkb.py" "$@"\n'
    )


def _cmd_text() -> str:
    return (
        "@echo off\r\n"
        "REM doc2kb standalone CLI launcher — generated by `dkb install`.\r\n"
        f'set "SKILL=%DOC2KB_SKILL%"\r\n'
        f'if "%SKILL%"=="" set "SKILL={SKILL_DIR}"\r\n'
        'python "%SKILL%\\scripts\\dkb.py" %*\r\n'
    )


def _on_path(bin_dir: Path) -> bool:
    parts = os.environ.get("PATH", "").split(os.pathsep)
    resolved = bin_dir.resolve()
    for p in parts:
        if p and Path(p).expanduser().resolve(strict=False) == resolved:
            return True
    return False


def _install(bin_dir: Optional[str], force: bool) -> int:
    is_win = os.name == "nt"
    default_bin = (Path.home() / "bin") if is_win else (Path.home() / ".local" / "bin")
    target_dir = Path(bin_dir).expanduser() if bin_dir else default_bin
    shim = target_dir / ("dkb.cmd" if is_win else "dkb")

    if shim.exists() and not force:
        return _fail(f"{shim} already exists (pass --force to overwrite)")

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        shim.write_text(_cmd_text() if is_win else _shim_text(), encoding="utf-8")
        if not is_win:
            shim.chmod(0o755)
    except OSError as e:
        return _fail(f"could not write launcher: {e}")

    _info(f"installed launcher → {shim}")
    py_cmd = "python" if is_win else "python3"
    _info(f"  it runs: {py_cmd} {SCRIPTS_DIR / 'dkb.py'}")
    if not _on_path(target_dir):
        _info(f"{target_dir} is not on your PATH. Add it, e.g.:")
        _info(f'  echo \'export PATH="{target_dir}:$PATH"\' >> ~/.zshrc && '
              "exec $SHELL")
    else:
        _info("you can now run `dkb <input_dir> <output_kb_dir>`")
    return 0


# ---------- run pipeline ----------

def _run_pipeline(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir).expanduser().resolve()
    kb_root = Path(args.output_dir).expanduser().resolve()
    if not input_dir.is_dir():
        return _fail(f"input_dir is not a directory: {input_dir}")
    tier = args.tier if args.tier in TIERS else None
    if args.enable_mineru and not tier:
        _info("--enable-mineru routes image-only PDFs to MinerU; without "
              "`--tier mineru` they will surface as needs_install in the report.")

    _info(f"scout {input_dir} → {kb_root}")
    if _scout(kb_root, input_dir, tier, args.enable_mineru) != 0:
        return _fail("scout failed (see output above)")

    resolved = _auto_resolve(kb_root, tier, args.decide)
    if resolved is not None:
        return resolved

    rc, summary = _extract(kb_root, tier, timeout=args.timeout,
                           normalize=args.normalize, shard=args.shard,
                           patch_warnings=args.patch_warnings,
                           always_popo=args.always_popo, quiet=args.quiet,
                           workers=args.workers, embed_depth=args.embed_depth)
    if rc == 2:
        return _fail((summary or {}).get("reason", "extract refused to start"))

    if not args.no_index:
        irc, isum = _index(kb_root, tier)
        if irc != 0:
            _info("WARNING: index_kb failed — KB is extracted but not searchable "
                  "(run `dkb index <out>` to retry)")
        elif isum:
            _info(f"index {isum.get('status')}: {isum.get('chunks')} passages "
                  f"({isum.get('backend', 'bm25')})")

    if _manifest(kb_root, tier) != 0:
        _info("WARNING: build_manifest failed — KB docs/ are extracted but the "
              "index may be stale")

    return _finish_extract(kb_root, rc, summary)


# ---------- argument parsing ----------

def _add_pipeline_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--decide", choices=["skip", "proceed"], default="skip",
                   help="how to auto-resolve scout decisions (default: skip)")
    p.add_argument("--enable-mineru", action="store_true",
                   help="route image-only PDFs through MinerU (needs --tier mineru)")
    p.add_argument("--tier", choices=TIERS, default=None,
                   help="install an opt-in heavy tier before running: mineru (VLM PDF) "
                        "or transcribe (speech-to-text for audio/video)")
    p.add_argument("--always-popo", action="store_true",
                   help="run MinerU→Popo stage 2 on every mineru doc (opt-in, heavy)")
    p.add_argument("--normalize", action="store_true",
                   help="run normalize_md after each extraction")
    p.add_argument("--shard", action="store_true",
                   help="split oversized docs (>24k tok) into per-chapter folders")
    p.add_argument("--patch-warnings", action="store_true",
                   help="mineru page-patch dropped_pictures PDFs (needs --tier mineru)")
    p.add_argument("--no-index", action="store_true",
                   help="skip the Phase 4.5 BM25 search index (default: build it)")
    p.add_argument("--timeout", type=int, default=None,
                   help="per-file extractor timeout in seconds")
    p.add_argument("--workers", type=int, default=None,
                   help="parallel lightweight extractions (default: 4; 1 = serial; "
                        "mineru always runs serially)")
    p.add_argument("--embed-depth", type=int, default=None,
                   help="follow documents embedded in documents this deep "
                        "(default 4; 0 = off)")
    p.add_argument("-q", "--quiet", action="store_true",
                   help="suppress per-file extract progress")


def main() -> int:
    ap = argparse.ArgumentParser(
        prog="dkb",
        description="Standalone doc2kb pipeline: a folder of mixed documents → "
                    "an LLM-ready knowledge base, in one command.",
    )
    sub = ap.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="full pipeline (scout→extract→manifest)")
    p_run.add_argument("input_dir", help="corpus root")
    p_run.add_argument("output_dir", help="kb output directory (created)")
    _add_pipeline_flags(p_run)

    p_scout = sub.add_parser("scout", help="Phase 2 only — classify the corpus")
    p_scout.add_argument("input_dir")
    p_scout.add_argument("output_dir")
    p_scout.add_argument("--enable-mineru", action="store_true")
    p_scout.add_argument("--tier", choices=TIERS, default=None)

    p_ext = sub.add_parser("extract", help="Phase 4 only — extract from _scout.json")
    p_ext.add_argument("output_dir", help="kb directory with _scout.json")
    p_ext.add_argument("--decide", choices=["skip", "proceed"], default="skip")
    p_ext.add_argument("--tier", choices=TIERS, default=None)
    p_ext.add_argument("--always-popo", action="store_true")
    p_ext.add_argument("--normalize", action="store_true")
    p_ext.add_argument("--shard", action="store_true")
    p_ext.add_argument("--patch-warnings", action="store_true")
    p_ext.add_argument("--timeout", type=int, default=None)
    p_ext.add_argument("--workers", type=int, default=None)
    p_ext.add_argument("--embed-depth", type=int, default=None)
    p_ext.add_argument("-q", "--quiet", action="store_true")

    p_man = sub.add_parser("manifest", help="Phase 5 only — (re)assemble the index")
    p_man.add_argument("output_dir", help="kb directory")
    p_man.add_argument("--tier", choices=TIERS, default=None)

    p_idx = sub.add_parser("index", help="Phase 4.5 only — (re)build the BM25 search index")
    p_idx.add_argument("output_dir", help="kb directory with docs/")
    p_idx.add_argument("--force", action="store_true",
                       help="rebuild even if the corpus signature is unchanged")
    p_idx.add_argument("--tier", choices=TIERS, default=None)

    for name in ("query", "q"):
        p_qry = sub.add_parser(name, help="search a KB or every KB under a folder "
                                          "(default: the current directory)")
        p_qry.add_argument("query_args", nargs=argparse.REMAINDER,
                           help='[kb or folder] "question" ["question" ...] [-k N --brief ...]')

    p_upg = sub.add_parser("upgrade", help="re-index and re-catalog every KB under a folder "
                                           "with this doc2kb")
    p_upg.add_argument("roots", nargs="*", help="folders to scan (default: current directory)")
    p_upg.add_argument("--dry-run", action="store_true", help="only list the KBs found")
    p_upg.add_argument("--tier", choices=TIERS, default=None)

    p_mcp = sub.add_parser("mcp", help="KB search as an MCP server (Claude Code / Antigravity)")
    p_mcp.add_argument("action", choices=["install", "uninstall", "status", "print"])
    p_mcp.add_argument("--client", choices=["auto", "claude", "antigravity", "all"],
                       default="auto",
                       help="target MCP client (default: auto-detect installed clients)")
    p_mcp.add_argument("--kb", action="append", default=[],
                       help="a KB to search from every session, besides the ones under "
                            "the session folder (repeatable)")

    p_inst = sub.add_parser("install", help="install a `dkb` launcher on your PATH")
    p_inst.add_argument("--bin-dir", default=None,
                        help="target directory (default ~/.local/bin)")
    p_inst.add_argument("--force", action="store_true",
                        help="overwrite an existing launcher")

    # Shorthand: `dkb <in> <out> [flags]` == `dkb run <in> <out> [flags]`.
    # Detected when the first token is neither a known subcommand nor a flag.
    argv = sys.argv[1:]
    known = {"run", "scout", "extract", "manifest", "index", "query", "q", "upgrade",
             "mcp", "install"}
    if argv and argv[0] in ("query", "q"):
        # everything after the subcommand is the searcher's business (a query may
        # start with a dash, which argparse would take for an option)
        return _query(argv[1:])
    if argv and argv[0] not in known and not argv[0].startswith("-"):
        argv = ["run", *argv]

    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help()
        return 2

    if args.command == "run":
        return _run_pipeline(args)
    if args.command == "install":
        return _install(args.bin_dir, args.force)

    tier = args.tier if getattr(args, "tier", None) in TIERS else None
    if args.command == "scout":
        input_dir = Path(args.input_dir).expanduser().resolve()
        kb_root = Path(args.output_dir).expanduser().resolve()
        if not input_dir.is_dir():
            return _fail(f"input_dir is not a directory: {input_dir}")
        return _scout(kb_root, input_dir, tier, args.enable_mineru)
    if args.command == "extract":
        kb_root = Path(args.output_dir).expanduser().resolve()
        resolved = _auto_resolve(kb_root, tier, args.decide)
        if resolved is not None:
            return resolved
        rc, summary = _extract(kb_root, tier, timeout=args.timeout,
                               normalize=args.normalize, shard=args.shard,
                               patch_warnings=args.patch_warnings,
                               always_popo=args.always_popo, quiet=args.quiet,
                               workers=args.workers, embed_depth=args.embed_depth)
        return _finish_extract(kb_root, rc, summary)
    if args.command == "manifest":
        kb_root = Path(args.output_dir).expanduser().resolve()
        return _manifest(kb_root, tier)
    if args.command == "index":
        kb_root = Path(args.output_dir).expanduser().resolve()
        rc, summary = _index(kb_root, tier, force=args.force)
        if summary:
            print(json.dumps(summary, ensure_ascii=False))
        return rc
    if args.command == "upgrade":
        return _upgrade(args.roots, tier, args.dry_run)
    if args.command == "mcp":
        return _mcp(args.action, args.kb, args.client)
    return 2


if __name__ == "__main__":
    sys.exit(main())
