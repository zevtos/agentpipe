#!/usr/bin/env python3
"""Validate skills/*/SKILL.md frontmatter and size limits for Codex and Antigravity.

Failure modes enforced in CI and scripts/git-hooks/pre-commit:

  1. Description over Codex's 1024 UTF-8 byte limit (not characters). Codex CLI
     rejects oversized descriptions and skips the skill.
  2. YAML-hostile unquoted description. Codex parses frontmatter with a strict
     YAML loader (Ruby Psych); a plain (unquoted) scalar containing ": "
     (colon-space) or " #" (space-hash) is misparsed as a mapping/comment and
     the skill is dropped — while Claude Code's lenient parser accepts it.
     Fix: wrap the value in single quotes (double any inner ' as '').
  3. Antigravity file read ceiling: total SKILL.md size > 46,080 UTF-8 bytes
     (45 KiB) or > 800 lines causes Antigravity's file reader to truncate the
     tail of SKILL.md on first load. (FAIL)
  4. Antigravity preloaded body ceiling: Markdown body after frontmatter
     > 24,000 UTF-8 bytes is truncated when preloaded / triggers
     `agy plugin validate` warnings. Split deep reference material into
     `references/*.md` (progressive disclosure). (WARN)

Exit codes:
    0  every SKILL.md passes all hard checks (warnings do not fail)
    1  at least one SKILL.md fails a hard check (description or 46 KiB/800-line cap)
    2  a SKILL.md is malformed (missing frontmatter or description)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_BYTES = 1024
MAX_FILE_BYTES = 46080
MAX_FILE_LINES = 800
WARN_BODY_BYTES = 24000
ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", re.DOTALL)
DESCRIPTION_RE = re.compile(r"^description:\s*(.*)$", re.MULTILINE)

# Patterns that turn an *unquoted* YAML plain scalar into something Codex's strict
# loader misparses: ": " (mapping value indicator), a trailing ":", or " #"
# (comment start). Quoted scalars are exempt.
YAML_HOSTILE_RE = re.compile(r":\s|:$|\s#")


def yaml_unsafe_reason(value: str) -> str | None:
    """Return why an unquoted description breaks Codex's YAML loader, else None."""
    if value.startswith(("'", '"')):
        return None  # quoted scalar — Codex parses it correctly
    m = YAML_HOSTILE_RE.search(value)
    if not m:
        return None
    token = m.group(0).replace("\n", "\\n")
    return (
        f"unquoted description contains YAML-hostile {token!r} — Codex's strict "
        "loader will skip this skill. Wrap the value in single quotes (double any "
        "inner ' as '')."
    )


def parse_skill(path: Path) -> tuple[str | None, int, int, int]:
    """Return (description, total_bytes, body_bytes, line_count)."""
    text = path.read_text(encoding="utf-8")
    total_bytes = len(text.encode("utf-8"))
    line_count = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    fm = FRONTMATTER_RE.match(text)
    if not fm:
        return None, total_bytes, total_bytes, line_count
    body = text[fm.end():]
    body_bytes = len(body.encode("utf-8"))
    dm = DESCRIPTION_RE.search(fm.group(1))
    if not dm:
        return None, total_bytes, body_bytes, line_count
    value = dm.group(1).strip()
    if value.startswith(("|", ">")):
        sys.stderr.write(
            f"ERROR {path}: multi-line YAML description ({value[:1]}) "
            "is not supported by this validator.\n"
        )
        sys.exit(2)
    return value, total_bytes, body_bytes, line_count


def main(argv: list[str]) -> int:
    paths = [Path(p) for p in argv[1:]] if len(argv) > 1 else sorted(
        SKILLS_DIR.glob("*/SKILL.md")
    )
    if not paths:
        sys.stderr.write(f"no SKILL.md files found under {SKILLS_DIR}\n")
        return 0

    failed = 0
    for path in paths:
        desc, total_bytes, body_bytes, line_count = parse_skill(path)
        rel = path.relative_to(ROOT) if path.is_absolute() else path
        if desc is None:
            sys.stderr.write(f"ERROR {rel}: no YAML frontmatter or description\n")
            failed += 1
            continue
        size = len(desc.encode("utf-8"))
        unsafe = yaml_unsafe_reason(desc)
        over_file = total_bytes > MAX_FILE_BYTES or line_count > MAX_FILE_LINES
        over_body = body_bytes > WARN_BODY_BYTES
        hard_fail = size > MAX_BYTES or unsafe is not None or over_file
        status = "FAIL" if hard_fail else ("WARN" if over_body else "OK  ")
        print(
            f"{status} {rel}: desc {size}/{MAX_BYTES} B, "
            f"body {body_bytes}/{WARN_BODY_BYTES} B, "
            f"file {total_bytes}/{MAX_FILE_BYTES} B ({line_count} lines)"
        )
        if size > MAX_BYTES:
            failed += 1
        if unsafe is not None:
            sys.stderr.write(f"ERROR {rel}: {unsafe}\n")
            failed += 1
        if total_bytes > MAX_FILE_BYTES:
            sys.stderr.write(
                f"ERROR {rel}: total size {total_bytes} B exceeds Antigravity's "
                f"{MAX_FILE_BYTES}-byte per-read ceiling. Split deep sections into "
                "references/*.md.\n"
            )
            failed += 1
        if line_count > MAX_FILE_LINES:
            sys.stderr.write(
                f"ERROR {rel}: {line_count} lines exceeds Antigravity's "
                f"{MAX_FILE_LINES}-line per-read ceiling. Split deep sections into "
                "references/*.md.\n"
            )
            failed += 1
        if over_body and not over_file:
            sys.stderr.write(
                f"WARN {rel}: body {body_bytes} B exceeds Antigravity's "
                f"{WARN_BODY_BYTES}-byte preloaded ceiling; consider moving detail "
                "to references/*.md.\n"
            )

    if failed:
        sys.stderr.write(
            f"\n{failed} skill validation issue(s) detected. Fix the description "
            f"({MAX_BYTES} B / YAML-safe) and/or SKILL.md size ({MAX_FILE_BYTES} B / "
            f"{MAX_FILE_LINES} lines) violations flagged above.\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
