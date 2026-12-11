#!/usr/bin/env python3
"""
agentpipe: translate repo agents, commands, and baseline rules into Antigravity's
native customization formats at install time (leaving repo sources untouched).

Usage:
    python3 scripts/antigravity-translate.py agent <src.md> [--model-profile mixed|opus|sonnet]
    python3 scripts/antigravity-translate.py command <src.md>
    python3 scripts/antigravity-translate.py command-name <src.md>
    python3 scripts/antigravity-translate.py baseline-rule <src.md>

Translates:
    - agents/*.md       -> ~/.gemini/config/agents/<name>.md
                           (Antigravity native tool names, model tiers, subagent/mainAgent)
    - commands/*.md     -> ~/.gemini/config/skills/<cmd>/SKILL.md
                           (disable-model-invocation: true so /<cmd> works like a slash command;
                            plan -> arch-plan to avoid shadowing Antigravity's built-in /plan)
    - CLAUDE.md.example -> ~/.gemini/config/rules/agentpipe-baseline.md
                           (trigger: always_on global rule)

Pure stdlib, deterministic output (idempotent for --dry / --diff).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", re.DOTALL)

# Antigravity official Claude-to-Antigravity tool mapping.
# Only verified Antigravity built-in tool names are emitted (unmapped names can
# hang custom subagents in Antigravity).
CLAUDE_TO_AGY_TOOLS: dict[str, list[str]] = {
    "Read": ["read_file"],
    "Glob": ["read_file"],
    "Grep": ["read_file"],
    "Write": ["write_file"],
    "Edit": ["edit_file"],
    "MultiEdit": ["edit_file"],
    "Bash": ["run_command", "manage_task"],
    "WebSearch": ["search_web"],
    "WebFetch": ["search_web"],
}

TOOL_ORDER = [
    "read_file",
    "write_file",
    "edit_file",
    "run_command",
    "manage_task",
    "search_web",
    "send_message",
]

# Built-in Antigravity slash commands that our command names must not shadow.
COMMAND_RENAMES: dict[str, str] = {
    "plan": "arch-plan",
}


def _split_frontmatter(text: str) -> tuple[str, str]:
    m = FRONTMATTER_RE.match(text)
    if not m:
        raise ValueError("missing YAML frontmatter")
    return m.group(1), text[m.end():]


def _field(block: str, name: str) -> str | None:
    m = re.search(rf"^{re.escape(name)}:\s*(.*)$", block, re.MULTILINE)
    if not m:
        return None
    return m.group(1).strip()


def _unquote(val: str) -> str:
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        inner = val[1:-1]
        if val[0] == "'":
            return inner.replace("''", "'")
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    return val


def _yaml_single_quote(val: str) -> str:
    return "'" + val.replace("'", "''") + "'"


def _canonical_model_for(agent_name: str, src_model: str) -> str:
    if agent_name in ("architect", "security") or src_model == "opus":
        return "opus"
    return "sonnet"


def _agy_model_for(profile: str, agent_name: str, src_model: str) -> str:
    if profile == "opus":
        return "pro"
    if profile == "sonnet":
        return "flash"
    # mixed (default): high-reasoning roles on pro, others inherit active model
    return "pro" if _canonical_model_for(agent_name, src_model) == "opus" else "inherit"


def _map_tools(tools_csv: str) -> list[str]:
    found: set[str] = {"send_message"}
    for raw in tools_csv.split(","):
        tok = raw.strip()
        if not tok:
            continue
        for mapped in CLAUDE_TO_AGY_TOOLS.get(tok, ()):
            found.add(mapped)
    return [t for t in TOOL_ORDER if t in found]


def translate_agent(src: Path, model_profile: str = "mixed") -> str:
    text = src.read_text(encoding="utf-8")
    fm, body = _split_frontmatter(text)

    name = _unquote(_field(fm, "name") or src.stem)
    desc = _unquote(_field(fm, "description") or "")
    tools_csv = _field(fm, "tools") or ""
    src_model = _unquote(_field(fm, "model") or "sonnet")

    agy_tools = _map_tools(tools_csv)
    agy_model = _agy_model_for(model_profile, name, src_model)
    exec_policy = "sandbox" if "run_command" in agy_tools else "off"

    lines = [
        "---",
        f"name: {name}",
        f"description: {_yaml_single_quote(desc)}",
        "tools:",
        *[f"  - {t}" for t in agy_tools],
        f"model: {agy_model}",
        "mainAgent: true",
        "subagent: true",
        f"commandExecutionPolicy: {exec_policy}",
        "---",
    ]
    body_clean = body.lstrip("\n")
    return "\n".join(lines) + "\n\n" + body_clean


def command_skill_name(src: Path) -> str:
    return COMMAND_RENAMES.get(src.stem, src.stem)


def _rewrite_inline_shell(line: str) -> str:
    # Convert Claude Code inline-exec `- Label: !`cmd`` into explicit run_command step.
    return re.sub(
        r"!\`([^`]+)\`",
        lambda m: f"Run via `run_command`: `{m.group(1)}`",
        line,
    )


def translate_command(src: Path) -> str:
    text = src.read_text(encoding="utf-8")
    fm, body = _split_frontmatter(text)

    orig_name = src.stem
    skill_name = command_skill_name(src)
    desc = _unquote(_field(fm, "description") or "")
    arg_hint = _field(fm, "argument-hint")

    if orig_name != skill_name:
        desc = f"{desc} (Antigravity slash command /{skill_name}; renamed from /{orig_name} to avoid shadowing built-in /{orig_name}.)"

    # Keep description within the 1024-byte cross-client limit.
    while len(_yaml_single_quote(desc).encode("utf-8")) > 1024:
        desc = desc[: -10].rstrip() + "..."

    # Rewrite Claude-specific command constructs in the body.
    lines = [_rewrite_inline_shell(ln) for ln in body.splitlines()]
    rewritten = "\n".join(lines) + ("\n" if body.endswith("\n") else "")

    rewritten = rewritten.replace(
        "@CLAUDE.md",
        "Read `AGENTS.md`, `GEMINI.md`, or `CLAUDE.md` in the project root if present.",
    )
    rewritten = re.sub(
        r'You MUST use the Agent tool with `subagent_type: "Explore"`(?:\s+with thoroughness level "[^"]*")?',
        'You MUST call `invoke_subagent` with `TypeName: "research"`',
        rewritten,
    )
    rewritten = re.sub(
        r'You MUST use the Agent tool with `subagent_type: "([^"]+)"`',
        r'You MUST call `invoke_subagent` with `TypeName: "\1"`',
        rewritten,
    )
    rewritten = rewritten.replace("Prompt for the Explore agent:", "Prompt for the `research` subagent:")
    rewritten = rewritten.replace("Wait for the Explore agent to complete", "Wait for the `research` subagent to complete")
    rewritten = rewritten.replace("substitute it with an Explore agent", "substitute it with the `research` subagent")

    note_lines = [
        "## Antigravity Execution Notes",
        "- Invoke named specialist agents (`architect`, `pm`, `dba`, `devops`, `reviewer`, `security`, `tester`, `refactorer`, `docs`) via `invoke_subagent` with `TypeName` set to the agent name (run parallel steps in one `invoke_subagent` call with multiple entries).",
    ]
    if arg_hint:
        note_lines.append(
            f"- `$ARGUMENTS` below refers to the arguments passed by the user after `/{skill_name}` (expected: `{_unquote(arg_hint)}`)."
        )
    if orig_name != skill_name:
        note_lines.append(
            f"- Installed as `/{skill_name}` in Antigravity so it does not shadow Antigravity's built-in `/{orig_name}`."
        )
    notes_block = "\n".join(note_lines) + "\n\n"

    # Insert notes right before `## Context` if present, otherwise at the top of the body.
    ctx_match = re.search(r"^## Context\s*$", rewritten, re.MULTILINE)
    if ctx_match:
        rewritten = rewritten[: ctx_match.start()] + notes_block + rewritten[ctx_match.start():]
    else:
        rewritten = notes_block + rewritten.lstrip("\n")

    front = [
        "---",
        f"name: {skill_name}",
        f"description: {_yaml_single_quote(desc)}",
        "disable-model-invocation: true",
        "---",
    ]
    return "\n".join(front) + "\n\n" + rewritten.lstrip("\n")


def translate_baseline_rule(src: Path) -> str:
    text = src.read_text(encoding="utf-8")
    text = text.replace(
        "This is a neutral baseline of rules I want Claude to follow across all projects.",
        "This is a neutral baseline of rules to follow across all projects.",
    )
    text = text.replace(
        "Installed by agentpipe to `~/.claude/CLAUDE.md` ONLY if no file exists there",
        "Installed by agentpipe to `~/.gemini/config/rules/agentpipe-baseline.md` ONLY if no global rule file exists",
    )
    text = text.replace(
        "`./.claude/CLAUDE.md` or in a project's own conventions doc.",
        "project-level `AGENTS.md`, `GEMINI.md`, or `.agents/rules/`.",
    )
    front = [
        "---",
        "trigger: always_on",
        "description: 'Neutral baseline rules for communication, honesty, scope, code, and workflow.'",
        "---",
    ]
    return "\n".join(front) + "\n\n" + text.lstrip("\n")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Translate agentpipe files for Antigravity.")
    sub = ap.add_subparsers(dest="kind", required=True)

    p_agent = sub.add_parser("agent")
    p_agent.add_argument("src")
    p_agent.add_argument("--model-profile", choices=("mixed", "opus", "sonnet"), default="mixed")

    p_cmd = sub.add_parser("command")
    p_cmd.add_argument("src")

    p_cname = sub.add_parser("command-name")
    p_cname.add_argument("src")

    p_rule = sub.add_parser("baseline-rule")
    p_rule.add_argument("src")

    args = ap.parse_args(argv)
    src = Path(args.src)
    if not src.is_file():
        print(f"antigravity-translate: file not found: {src}", file=sys.stderr)
        return 2

    if args.kind == "agent":
        sys.stdout.write(translate_agent(src, args.model_profile))
    elif args.kind == "command":
        sys.stdout.write(translate_command(src))
    elif args.kind == "command-name":
        sys.stdout.write(command_skill_name(src) + "\n")
    elif args.kind == "baseline-rule":
        sys.stdout.write(translate_baseline_rule(src))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
