# Installation

## Prerequisites

- [Claude Code](https://claude.ai/code), [Google Antigravity](https://antigravity.google), or [Codex CLI](https://github.com/openai/codex) installed and configured
- Git (for cloning the repository)
- Python 3 (used for JSON hook/settings merges and Antigravity copy-time translation)

## Quick Install

### macOS / Linux / WSL

```bash
git clone https://github.com/zevtos/agentpipe.git
cd agentpipe
bash install.sh                       # Claude Code (default)
bash install.sh --target antigravity  # Google Antigravity
bash install.sh --target codex        # Codex CLI
```

### Windows (PowerShell)

```powershell
git clone https://github.com/zevtos/agentpipe.git
cd agentpipe
.\install.ps1                         # Claude Code (default)
.\install.ps1 -Target antigravity     # Google Antigravity
.\install.ps1 -Target codex           # Codex CLI
```

### What Gets Installed

The installer supports three targets via `--target`:

**`--target claude`** (default) — copies agents, commands, and skills to your Claude Code config directory:

```
~/.claude/
  agents/                 <- 9 specialist agents (.md files)
  commands/               <- 17 orchestration commands (.md files)
  skills/                 <- skill folders (each contains SKILL.md + optional scripts/references)
    gost-report/
    doc2kb/
    ultrasearch/
```

**`--target antigravity`** — translates and installs the full agentpipe workflow into Antigravity's global config directory (`~/.gemini/config/`, overridable via `GEMINI_CONFIG_DIR`):

```
~/.gemini/config/
  agents/                 <- 9 specialist agents (translated to native Antigravity tools/models)
  skills/                 <- domain skills + 17 commands as /<name> skills (disable-model-invocation: true)
    gost-report/
    doc2kb/
    ultrasearch/
    feature/SKILL.md      <- (and the other commands; plan -> arch-plan to avoid shadowing built-in /plan)
  rules/
    agentpipe-baseline.md <- neutral always-on baseline rule (install-if-missing; skipped if AGENTS.md/GEMINI.md exists)
  hooks.json              <- agentpipe-gost-validation (+ optional agentpipe-stop-sound)
```

Repo sources in `agents/*.md` and `commands/*.md` are never mutated — `scripts/antigravity-translate.py` performs the translation at copy time. `--diff` and `--dry` compare against the translated output, and `--pull` syncs domain skills while skipping translated agents/commands. To expose `doc2kb` search as an MCP tool in Antigravity, run `dkb mcp install --client antigravity` (or `dkb mcp install`, which auto-detects installed clients).

**`--target codex`** — copies skills to Codex's native skills directory:

```
~/.codex/
  skills/                 <- skill folders (same format as Claude)
    gost-report/
    doc2kb/
    ultrasearch/
```

For Codex, agents and commands are intentionally skipped: Codex agents use a different TOML format (live in `~/.codex/agents/`), and Codex CLI has no custom slash commands. Both will be revisited in future releases.

If an older agentpipe install left repo-owned skills under `~/.agents/skills/`, the Codex target removes only those legacy copies and leaves unrelated user content alone.

If you use multiple clients, run the installer once per target. The install paths don't conflict, and skills share their global venv/corpus state under `${XDG_DATA_HOME:-~/.local/share}/agentpipe/`.

On WSL, the Claude target still prefers an existing Windows-side `~/.claude` directory. The Antigravity and Codex targets use the current shell's `$HOME` (`~/.gemini/config` / `~/.codex`); run `install.ps1` from Windows if you want a Windows-side install.

### Installing a Skill from a Release Zip

Every release attaches each skill as `<skill>.zip` to the GitHub release page. Extract into your client's global skills directory:

- **Claude Code (CLI):** `unzip ~/Downloads/gost-report.zip -d ~/.claude/skills/`
- **Antigravity:** `unzip ~/Downloads/gost-report.zip -d ~/.gemini/config/skills/`
- **Codex CLI:** `unzip ~/Downloads/gost-report.zip -d ~/.codex/skills/`

The zip already contains the `<skill>/` folder at the top level, so it lands at `<skills_dir>/<skill>/`. The full installer (`bash install.sh`) does the same thing for every skill in this repo.

**Claude Chat (claude.ai)** — the CLI path doesn't apply; skills must be uploaded through the web UI:

1. Open any conversation on claude.ai
2. **Customize → Skills → Add → Create skill → Upload a skill**
3. Select the `<skill>.zip` you downloaded from the release page

The skill becomes globally available across all your conversations on that account.

## Installer Options

| Flag | Bash | PowerShell | Description |
|------|------|------------|-------------|
| Preset | `--preset <name>` | `-Preset <name>` | Apply a bundle: `minimum`, `default`, `senior`, `god`, `codex-full`, `antigravity-full` (see [Install Presets](#install-presets)) |
| Target | `--target <name>` | `-Target <name>` | Install for `claude` (default), `antigravity`, or `codex` |
| Dry run | `--dry` | `-Dry` | Show what would be copied without copying |
| Diff | `--diff` | `-Diff` | Show differences between repo and installed files |
| Pull | `--pull` | `-Pull` | Copy installed files back to repo (reverse sync) |
| Update | `--update` | `-Update` | `git pull --ff-only` then install (one-shot upgrade) |
| Uninstall | `--uninstall` | `-Uninstall` | Remove installed files (respects `--target`) |
| No attribution-fix | `--no-attribution-fix` | `-NoAttributionFix` | Skip Co-Authored-By suppression layer (see below) |
| No config-defaults | `--no-config-defaults` | `-NoConfigDefaults` | Skip $schema + autoUpdatesChannel + cleanupPeriodDays + spinnerTipsEnabled + permissions.deny |
| No CLAUDE.md | `--no-claude-md` | `-NoClaudeMd` | Skip neutral baseline rules (`~/.claude/CLAUDE.md` or `~/.gemini/config/rules/agentpipe-baseline.md`; default: install-if-missing) |
| No gost-validation | `--no-gost-validation` | `-NoGostValidation` | Skip gost-report Stop-hook validator (default-on for claude and antigravity targets) |
| Skills only | `--skills-only` | `-SkillsOnly` | Copy only `skills/*` — skip agents, commands, baseline rules, and every `settings.json`/hook layer. Composes with all targets and with `--dry`/`--diff`/`--pull`/`--uninstall` |
| No launchers | `--no-launchers` | `-NoLaunchers` | Skip the `gr`/`us`/`dkb` CLI launchers (installed with the skills onto `~/.local/bin`, `$AGENTPIPE_BIN_DIR` to override; skipped, never clobbered, if a same-named command already exists on PATH) |
| With sound hooks | `--with-sound-hooks` | `-WithSoundHooks` | Opt-in: Stop sound hook only (one beep when Claude, Antigravity, or Codex finishes) |
| With notification sound | `--with-notification-sound` | `-WithNotificationSound` | Opt-in: Claude-only Notification sound hook (permission/wait-for-input) |
| Clean sound hooks | `--clean-sound-hooks` | `-CleanSoundHooks` | Strip every sound hook (Stop+Notification) from the target hook config |
| With thinking summaries | `--with-thinking-summaries` | `-WithThinkingSummaries` | Opt-in: `showThinkingSummaries=true` |
| With env defaults | `--with-env-defaults` | `-WithEnvDefaults` | Merge maxed perf/privacy env into `settings.json` `"env"` (xhigh effort + disable adaptive thinking + non-essential traffic). No secrets. `--no-env-defaults` to skip |
| With ccstatusline | `--with-ccstatusline` | `-WithCcstatusline` | Add a ccstatusline `statusLine` (install-if-missing; runs `npx -y ccstatusline@<pinned>`). `--no-ccstatusline` to skip |
| With caveman | `--with-caveman` | `-WithCaveman` | Install caveman (third-party `curl\|bash`, gated by interactive y/N, needs node≥18). `--no-caveman` to skip |
| With MinerU | `--with-mineru` | `-WithMineru` | Pre-warm doc2kb's MinerU tier (~3 GB, gated by interactive y/N, skipped non-interactively). `--no-mineru` to skip |
| With gh | `--with-gh` | `-WithGh` | Install GitHub CLI (`gh`) via the system package manager IF missing (gated; never intrudes when present). `--no-gh` to skip |
| With claude-skip | `--with-claude-skip` | `-WithClaudeSkip` | Add a `claude-skip` shell alias for `claude --dangerously-skip-permissions` (DANGEROUS — gated by y/N + security warning, never named `claude`). `--no-claude-skip` to skip |
| With playwright | `--with-playwright` | `-WithPlaywright` | Install Microsoft's `@playwright/cli` (pinned) + its bundled agent skill (`npm i -g @playwright/cli@<pinned> && playwright-cli install --skills`) IF no playwright cli/mcp present (gated). `--no-playwright` to skip |
| Model profile | `--model-profile <preset>` | `-ModelProfile <preset>` | Per-agent model assignment: `opus`, `sonnet`, `mixed` (default) |
| Help | `--help` | `-Help` | Show usage information |

All actions respect `--target`. Examples:

```bash
bash install.sh --preset antigravity-full --dry  # preview full Antigravity install
bash install.sh --target antigravity --uninstall # remove only Antigravity files & hooks
bash install.sh --target codex --dry             # preview Codex install
bash install.sh --target codex --uninstall       # remove only Codex skills
bash install.sh --diff                           # diff Claude install (default target)
bash install.sh --skills-only                    # update only skills/* under ~/.claude/
bash install.sh --target antigravity --skills-only  # update only skills/* under ~/.gemini/config/
bash install.sh --target codex --skills-only     # update only skills/* under ~/.codex/
```

## Install Presets

A preset is a named bundle of layers, so you pick one name instead of stacking a dozen flags. It's an escalating ladder — `minimum < default < senior < god` — plus `antigravity-full` and `codex-full` combos for the Antigravity and Codex targets.

A preset sets per-layer **defaults**. Any explicit flag overrides the preset for that one layer, and `--skills-only` still wins over everything. Precedence, low to high:

```
target rules  <  preset  <  explicit flags  <  --skills-only
```

So `--preset god --no-caveman --no-mineru` gives you the full god bundle minus the two gated external installs, and `--preset minimum --with-sound-hooks` is minimum plus a Stop beep. Pass `--preset <name> --dry` to print the exact resolved manifest (every layer on/off, the model profile, the sound choice, MinerU/caveman) before anything is written — this is also the quickest way to remember what the no-flag `default` actually does.

| Layer | minimum | default | senior | god | antigravity-full | codex-full |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| agents · commands · skills · launchers | ✅ | ✅ | ✅ | ✅ | ✅ | skills + launchers |
| config-defaults (security deny-list) | ✅ | ✅ | ✅ | ✅ | — | — |
| gost-report persona config | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| baseline rules (`CLAUDE.md` / `rules/agentpipe-baseline.md`) | — | ✅ | ✅ | ✅ | ✅ | — |
| attribution-fix (git commit-msg hook + settings) | — | ✅ | ✅ | ✅ | — | — |
| gost-validation Stop hook | — | ✅ | ✅ | ✅ | ✅ | — |
| Stop sound hook | — | — | ✅ | ✅ | ✅ | ✅ |
| thinking summaries | — | — | ✅ | ✅ | — | — |
| settings defaults (`effortLevel=xhigh` + disable non-essential traffic env) | — | — | ✅ | ✅ | — | — |
| ccstatusline (`statusLine`, install-if-missing) | — | — | — | ✅ | — | — |
| caveman (third-party `curl\|bash`, gated) | — | — | — | ✅ | — | — |
| MinerU pre-warm (~3 GB, gated) | — | — | — | ✅ | — | — |
| GitHub CLI `gh` (install if missing, gated) | — | — | — | ✅ | — | — |
| `claude-skip` shell alias (dangerous, gated) | — | — | — | ✅ | — | — |
| `@playwright/cli` + its skill (if missing, gated) | — | — | — | ✅ | — | — |
| model-profile | mixed | mixed | mixed | **opus** | mixed | mixed |

- **`minimum`** — tools + safety only. Installs the agents/commands/skills, the launchers, the security deny-list, and the gost-report persona template, and nothing that mutates your global git config or installs a session hook. Good first install if you want to keep your environment untouched.
- **`default`** — exactly the no-flag `bash install.sh` behavior, named so `--preset default --dry` documents the baseline.
- **`senior`** — `default` plus Stop sound, thinking summaries, and maxed non-secret defaults merged into `settings.json`: top-level `effortLevel: "xhigh"` (the key `/effort` writes — raises per-turn reasoning **and** quota use) plus `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` in `"env"`. No API keys are ever shipped — ultrasearch's OpenAlex/Unpaywall/S2 keys stay manual (see [Optional: Shell Environment Variables](#optional-shell-environment-variables)).
- **`god`** — everything, on the opus model profile (~5× the per-session cost). Notification sound is deliberately left **off** (it duplicates the Stop beep). The external/dangerous steps are each **gated** — interactive `y/N` (default **N**), skipped in non-interactive shells (CI, piped installs) with a pointer to run them later:
  - **caveman** is third-party code. agentpipe fetches a **pinned commit SHA** (never the moving `main`), **verifies its sha256 before running it**, and refuses on mismatch — so an `y` authorizes the exact bytes the maintainer reviewed, not whatever upstream HEAD is at install time. Needs node≥18.
  - **MinerU** pre-warms doc2kb's ~3 GB tier. Heavy/third-party code is never auto-installed.
  - **gh** is installed via the system package manager (brew/apt/dnf/pacman/zypper/winget) **only if it's missing** — never intrudes when `gh` is already on PATH.
  - **claude-skip** adds a `claude-skip` shell alias for `claude --dangerously-skip-permissions` to your shell rc (zsh/bash) or PowerShell `$PROFILE`, behind a loud security warning. It's named `claude-skip` (not `claude`) on purpose, and is **removed by `--uninstall`** (marker-scoped).
  - **playwright** installs Microsoft's official `@playwright/cli` (pinned version) and its bundled agent skill (`npm i -g @playwright/cli@<pinned> && playwright-cli install --skills`) **only if no playwright cli/mcp is already set up**. agentpipe installs the tool; the skill ships with it (never vendored here).
  - **ccstatusline** only writes a `statusLine` block if you don't already have one (never clobbers) and renders via `npx` at runtime, so it's a no-op until Node.js is on PATH.
- **`antigravity-full`** — the Antigravity-native bundle (implies `--target antigravity`): translated agents + commands as `/<name>` skills (`plan` → `arch-plan`) + domain skills + `rules/agentpipe-baseline.md` + gost-report persona config + `gost-report` Stop validation hook + Stop sound + launchers. Use this instead of `--preset god --target antigravity`, which would drop Claude-only layers.
- **`codex-full`** — the Codex-native bundle: skills + gost-report persona config + Stop sound + launchers. It implies `--target codex` (unless you pass `--target` yourself). Use this instead of `--preset god --target codex`, which would silently drop every Claude-only layer; the installer warns and recommends `codex-full` if you do that.

Per-layer override flags pair a `--with-*` and a `--no-*` for each gated/opt-in layer: `--with-mineru`/`--no-mineru`, `--with-env-defaults`/`--no-env-defaults`, `--with-ccstatusline`/`--no-ccstatusline`, `--with-caveman`/`--no-caveman`, `--with-gh`/`--no-gh`, `--with-claude-skip`/`--no-claude-skip`, `--with-playwright`/`--no-playwright`. All are mirrored as PowerShell switches.

The preset is **not** persisted (re-running without `--preset` falls back to per-layer defaults). On `--target claude`, the model profile persists in `settings.json` (`god` sets it to opus, remembered the same way `--model-profile opus` is).

### Reversibility

`--uninstall` removes agents/commands/skills, launchers, the commit-msg hook, `init.templateDir`, the `claude-skip` alias (marker-scoped), and the agentpipe `ccstatusline` `statusLine` (only if you haven't replaced it). It then **prints a "left in place" list** for things it can't safely auto-reverse: externally installed tools (caveman, `gh`, `@playwright/cli` — in your own package managers) and `settings.json` env/hook keys that may have been merged with your own. Nothing dangerous is left silently: the permission-bypass alias and the recurring `ccstatusline` command are both removed.

### External-Inclusion Bar (what `god` is allowed to install)

`god` is a *curated config bundle*, not an open-ended software installer. New external layers must clear this bar:

- **Tier A — agentpipe's own content** (agents, commands, skills, launchers, settings keys it owns). Always allowed; versioned and uninstalled by agentpipe.
- **Tier B — register/install an *official, vendor-backed* tool** (`gh`, `@playwright/cli`, ccstatusline). Allowed in `god` only if: installed through a channel the user already trusts (their OS package manager / npm), **pinned to an exact version**, gated, install-if-missing/don't-intrude, and reversible (or `--uninstall` prints the reversal command).
- **Tier C — third-party code agentpipe doesn't maintain, or anything that weakens the user's safety model.** Banned by default. The only accepted entries are **caveman** (pinned commit + sha256-verified) and **claude-skip** (reversible by `--uninstall`, named so it's never the default `claude`), each behind an explicit `--with-*` flag and an interactive confirm. No unpinned `curl|bash`, no `@latest`, ever — enforced by `validate-repo.py` Check F.

## CLI Launchers (`gr` / `us` / `dkb`)

Installed onto PATH **with the skills** (no opt-in) so you call a skill with a short
command instead of the long `python3 …/ensure_env.py …` form:

| Command | Skill | Usage |
|---------|-------|-------|
| `gr`  | gost-report | `gr build.py` — run a build; `gr` (no arg) — find & run `.gost-report/build.py` walking up from the cwd (legacy `.claude/gost-report/build.py` still resolves with a deprecation notice). Before building, carries edits made to the report in Word back into the script (`gr --dry` previews, `gr --no-sync` skips; see `skills/gost-report/references/sync.md`) |
| `us`  | ultrasearch | `us "query" --max-papers 30 --out review.md` |
| `dkb` | doc2kb | `dkb input_dir/ output_kb/` (plus `dkb index`/`dkb query` subcommands) |

- **Location:** `~/.local/bin` by default; override with `$AGENTPIPE_BIN_DIR`. On Windows the installer writes `.cmd` shims. Add the dir to PATH if it isn't already (the installer warns when it isn't).
- **Conflict-safe:** if a same-named command already exists on PATH and isn't agentpipe's (marker-detected), the launcher is skipped with a warning — never clobbered. Reinstall updates agentpipe's own shim in place.
- **Relocation:** each shim honors a per-skill env override (`GOST_REPORT_SKILL` / `ULTRASEARCH_SKILL` / `DOC2KB_SKILL`) if you move the install.
- **Opt out:** `--no-launchers` (Bash) / `-NoLaunchers` (PowerShell). Removed on `--uninstall`, previewed in `--dry`.

## Safe Defaults Layer

By default, on `--target claude`, the installer adds these defaults to `~/.claude/settings.json`:

1. **`$schema`** — points at [`json.schemastore.org/claude-code-settings.json`](https://json.schemastore.org/claude-code-settings.json) so VS Code, Cursor, etc. give autocomplete and inline validation.
2. **`autoUpdatesChannel: "stable"`** — official default is `"latest"` (beta channel). The Feb–Mar 2026 adaptive-thinking regression shipped via `latest`. Stable lags ~1 week and skips versions with major regressions.
3. **`cleanupPeriodDays: 180`** — official default is `30` days, so old session files are deleted at startup. 180 keeps history for users who return to projects after a month or two.
4. **`spinnerTipsEnabled: false`** — the in-spinner tips are noisy after the first session.
5. **`permissions.deny`** — set-union (preserves your existing entries) of universally-unsafe patterns:
   - **Secret files**: `Read(./.env)`, `Read(./.env.*)`, `Read(./**/secrets/**)`, `Read(./**/*.pem)`, `Read(./**/*.key)`
   - **Destructive Bash**: `Bash(rm -rf /*)`, `Bash(rm -rf ~/*)`, `Bash(rm -rf $HOME/*)`, `Bash(mkfs *)`, `Bash(dd * of=/dev/*)`

The deny list is intentional: these are paths nobody wants Claude reading and commands nobody wants Claude executing, regardless of stack. We deliberately do **not** ship a `permissions.allow` list — that's stack-specific. Use Claude Code's built-in `fewer-permission-prompts` skill to build an allow-list dynamically from your actual usage.

Pass `--no-config-defaults` (Bash) or `-NoConfigDefaults` (PowerShell) to skip this layer. `--uninstall` does **not** auto-remove these keys (preserves user state); edit `settings.json` manually to revert.

## Per-Agent Model Profile (`--model-profile`)

Each agent in `agents/*.md` declares the model it uses (`opus` or `sonnet`) in YAML frontmatter. The repo ships a **mixed** default: `architect` and `security` on opus (deep reasoning roles), the other seven on sonnet. The `--model-profile` flag lets you override that at install time:

| Preset | Claude Code | Antigravity | Cost |
|---|---|---|---|
| `mixed` (default) | Byte-identical to source — `architect`+`security` on opus, the rest on sonnet | `architect`+`security` on `pro`, the rest on `inherit` | baseline |
| `opus` | Every agent rewritten to `opus` | Every agent rewritten to `pro` | higher |
| `sonnet` | Every agent rewritten to `sonnet` | Every agent rewritten to `flash` | lower |

Source files in `agents/` are **never modified** — the rewrite happens at copy time. On `--target claude`, your choice is persisted to `~/.claude/settings.json` under the key `agentpipeModelProfile`, so subsequent installs (including `update.sh`) reuse it without you having to repeat the flag. Pass the flag again to switch.

```bash
bash install.sh --model-profile opus     # one-time switch — remembered on Claude
bash update.sh                           # re-uses opus from settings.json
bash install.sh --model-profile mixed    # reset to default
bash install.sh --target antigravity --model-profile opus  # all Antigravity agents on pro
```

`--diff` and `--dry` compare against the rewritten/translated output (so a profile switch shows real drift, not phantom). On Claude, `--pull` always strips back to canonical mixed defaults — the repo is never contaminated by your installed profile.

The flag has no effect on `--target codex` (Codex doesn't install agents). Persistence is also skipped on Codex and Antigravity.

**Escape hatch.** If you want to override every subagent's model from outside the installer, set `CLAUDE_CODE_SUBAGENT_MODEL=opus` in your shell rc. This wins over the agent's frontmatter — but it overrides **all** subagents, including Claude Code's built-in `Plan` and `Explore`. The installer's `--model-profile` is more granular: it only touches agentpipe's nine agents, not the built-ins.

## CLAUDE.md Baseline (install-if-missing)

By default, the installer installs a **neutral**, stack-agnostic baseline from `scripts/CLAUDE.md.example` (communication, honesty, scope, and workflow rules — no language-specific style opinions):

- **`--target claude`**: copies to `~/.claude/CLAUDE.md` only if it does not already exist.
- **`--target antigravity`**: translates to an always-on global rule at `~/.gemini/config/rules/agentpipe-baseline.md` (`trigger: always_on`) only if neither that file nor an existing global `AGENTS.md` / `GEMINI.md` exists under `~/.gemini/config/` or `~/.gemini/`.

Existing files are **never overwritten**. Pass `--no-claude-md` (Bash) or `-NoClaudeMd` (PowerShell) to skip the baseline copy. Once created, agentpipe treats the file as user-owned and never modifies or deletes it on reinstall or `--uninstall`.

## gost-report Validation Hook (`--no-gost-validation` to opt out)

By default, on `--target claude` and `--target antigravity`, the installer adds a `Stop` hook (`~/.claude/settings.json` for Claude; `~/.gemini/config/hooks.json` named hook `agentpipe-gost-validation` for Antigravity) that runs the `gost-report` skill's `validate.py` after every model turn. The validator reads `cwd`/`workspacePaths` from stdin JSON when provided, scans for `*.gost-meta.json` sentinel files (written by `gost_report.Report.save()` next to each generated `.docx`), then validates each described `.docx` against ГОСТ 7.32 deterministic rules — em-dash leakage in body text, missing or non-monotonic figure/table captions, bare LaTeX in prose, placeholder name leaks, and a small bank of AI-tone phrases.

If any hard-fail rule trips, the hook returns `{"decision": "block", "reason": "..."}` for Claude Code or `{"decision": "continue", "reason": "..."}` for Antigravity (auto-detected from stdin JSON or forced via `--hook-format`), which the host feeds back to the model as a continuation reason. The model then sees the violation list and self-corrects on the next turn — without `SKILL.md` containing any prose about "remember to validate."

**Sentinel scoping** — the hook only validates `.docx` files that have a sibling `.gost-meta.json`. In projects that don't use `gost-report`, the hook is a ~5ms no-op (no sentinels found).

**Crash safety** — the hook always exits 0 (and prints `{}` for Antigravity), even on its own internal error or when Antigravity reports `fullyIdle: false` / `continuationActive: true`. It cannot break the `Stop` pipeline.

Pass `--no-gost-validation` (Bash) or `-NoGostValidation` (PowerShell) to skip the hook. The validator script itself still ships with the skill regardless of the flag — `r.save()` always runs L1 validation in-library and raises `GostValidationError` on failures. The hook is the deterministic L2 backup that catches cases where the model bypassed `r.save()` (e.g. used `python-docx` directly, or edited the file via `Bash sed`).

Codex target intentionally skips this validation layer. The validator script still ships in the codex skill `.zip` and remains usable for manual debugging via `python validate.py --check <docx>`.

## Optional: Sound Hooks (`--with-sound-hooks` / `--with-notification-sound`)

Two **independent** opt-in flags, both off by default:

- `--with-sound-hooks` (`-WithSoundHooks`) — installs only the `Stop` sound hook. Fires one beep when Claude, Antigravity, or Codex finishes a turn. This is the typical "agent is done" cue most people want.
- `--with-notification-sound` (`-WithNotificationSound`) — installs only the Claude `Notification` sound hook. Fires when Claude is waiting for input or requests a permission.

The OS-appropriate command is auto-detected:

- **macOS**: `afplay /System/Library/Sounds/Hero.aiff` (Stop) + `Glass.aiff` (Notification)
- **Linux**: `paplay /usr/share/sounds/freedesktop/stereo/complete.oga`
- **WSL**: `powershell.exe -c '[console]::beep(800,200)'`
- **Windows (PowerShell installer)**: `[console]::beep(880,150)` (Stop) / `[console]::beep(660,250)` (Notification)

The merge is set-union — your existing hook entries are preserved. Claude writes to `~/.claude/settings.json`; Codex writes to `~/.codex/hooks.json`; Antigravity writes a named hook `agentpipe-stop-sound` to `~/.gemini/config/hooks.json` (silencing audio stdout before printing `{}` so Antigravity's strict JSON parser succeeds cleanly).

Codex will show its normal hook review prompt after a new or changed hook is installed. The installer does not pre-trust hooks in `config.toml`.

On Claude, **both flags together** are allowed but warned. `Notification` often fires immediately after `Stop` (Claude finishes → "waiting for input" notification), so you'd hear two beeps in sequence at the end of each chat. Pass only one flag if that's not what you want.

### Resetting Sound Hooks (`--clean-sound-hooks`)

`--clean-sound-hooks` (`-CleanSoundHooks`) is an **action** (like `--uninstall`) that strips every sound-hook entry from the target hook config: `~/.claude/settings.json` for Claude, `~/.codex/hooks.json` for Codex, or `~/.gemini/config/hooks.json` for Antigravity. Useful if:

- You earlier installed both hooks (the previous default, before this flag split) and want to keep only one.
- You want a clean slate before re-adding with the new single-purpose flags.

The command recognises and removes: `afplay` (macOS), `paplay` (Linux), `[console]::beep` (Windows native), `powershell.exe ... beep` (WSL). **Non-sound hooks are preserved** — gost-validation, user customs, anything else under `hooks.Stop` or `hooks.Notification` stays put.

```bash
bash install.sh --clean-sound-hooks      # strip all sound hooks
bash install.sh --with-sound-hooks       # re-add Stop only
```

## Optional: Thinking Summaries (`--with-thinking-summaries`)

Opt-in (off by default). Sets `showThinkingSummaries: true` in `~/.claude/settings.json`. Useful for debugging agent quality — without it, thinking blocks render as collapsed stubs in the interactive UI. Some users find the verbose thinking output noisy; that's why it's opt-in rather than default.

## Removing Claude Attribution from Commits

By default, on `--target claude`, the installer suppresses the `Co-Authored-By: Claude <noreply@anthropic.com>` and `🤖 Generated with [Claude Code]` trailers Claude Code adds to commit messages. Two layers, both idempotent:

1. **Settings keys.** Writes the modern `attribution: { commit: "", pr: "" }` (the official, current way to hide attribution) **and** the legacy `includeCoAuthoredBy: false` (kept for backward compat with older Claude Code that doesn't read `attribution`). Both keys are deep-merged into `~/.claude/settings.json` — existing user keys are preserved.
2. **Global git `commit-msg` hook.** Copies `scripts/git-hooks/commit-msg` to `~/.git-templates/hooks/commit-msg` and points `git config --global init.templateDir` at `~/.git-templates`. The hook strips both trailers (including model-named variants like `Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>`) and any resulting blank lines from every commit message, so anything that slips past the settings keys still gets cleaned up.

**Opt out:** pass `--no-attribution-fix` (Bash) or `-NoAttributionFix` (PowerShell). The flag has no effect on `--target codex` or `--target antigravity`.

**Existing repos.** New repos created via `git init` after the installer runs inherit the hook automatically. **Existing repos are not modified** — `git init` inside an already-initialized repo does not refresh hooks. To apply the hook to an existing repo, either run `git init` inside it (a no-op for everything except hooks; safe), or copy `~/.git-templates/hooks/commit-msg` into `.git/hooks/` manually.

**Existing template dir.** If `git config --global init.templateDir` is already set to a non-default path, the installer refuses to override it and prints a notice. Copy the hook into your existing template dir's `hooks/` folder manually.

**Existing `commit-msg` hook.** If `~/.git-templates/hooks/commit-msg` already exists with different content, it's backed up to `commit-msg.agentpipe.bak.<epoch>` before being replaced. The installer warns loudly when this happens.

**Uninstall behavior.** `--uninstall` removes the hook file and unsets `init.templateDir` (only if it points to our path). It does **not** auto-remove `includeCoAuthoredBy` from `settings.json` — that key remains until you edit the file manually. The installer prints a reminder.

### Cleaning already-committed trailers

The installer only prevents future trailers; it does not rewrite commits already in your history. If you have local or pushed commits with the trailers and want to scrub them, use [`git-filter-repo`](https://github.com/newren/git-filter-repo):

```bash
# Inside the repo. Requires git-filter-repo (pip install git-filter-repo).
git filter-repo --message-callback '
  return re.sub(rb"\n*🤖 Generated with \[Claude Code\][^\n]*\nCo-Authored-By: Claude <noreply@anthropic\.com>\n?", b"", message)
'
git push --force-with-lease
```

> **Warning:** this rewrites commit history. Force-pushing breaks collaborators' clones — coordinate with everyone who has pulled the affected branches before running it. Don't use this on shared `main` without explicit consensus.

## Updating

One-shot upgrade — preferred entry point:

```bash
cd agentpipe
bash update.sh                        # Claude Code on macOS/Linux/WSL/Git Bash
bash update.sh --target antigravity   # Antigravity on macOS/Linux/WSL/Git Bash
.\update.ps1                          # Claude Code on Windows PowerShell
.\update.ps1 -Target antigravity      # Antigravity on Windows PowerShell
```

`update.sh` / `update.ps1` are thin wrappers around `install.sh --update` / `install.ps1 -Update` (both still work for backward compat). They forward extra args, so `bash update.sh --target antigravity --no-claude-md` and `bash update.sh --target codex` are valid.

`--update` runs `git pull --ff-only` first; if your working tree has uncommitted changes or the remote has diverged, it stops with a clear error so nothing is clobbered. Equivalent to `git pull && bash install.sh` when both succeed.

If you prefer the manual flow:

```bash
cd agentpipe
git pull
bash install.sh
```

The installer overwrites existing files — your installed agents and commands will match the repo.

## Verify Installation

After installing, open Claude Code or Antigravity in any project and try:

```
/onboard
```

If you see the onboarding pipeline start, installation was successful. (In Antigravity, architecture planning is invoked as `/arch-plan` instead of `/plan` so it doesn't shadow Antigravity's built-in `/plan`.)

## After Install: Terminal & Keybindings

If your terminal emulator needs Shift+Enter to insert a newline (most do — VS Code, Cursor, Windsurf, Alacritty, Zed), run **`/terminal-setup`** once inside a Claude Code session in that terminal. Native-supported terminals (iTerm2, WezTerm, Ghostty, Kitty, Warp, Apple Terminal) don't need it. Run it in the host terminal — not inside `tmux` / `screen`.

Newline fallbacks that work in any terminal: **`Ctrl+J`** or **`\` + Enter`**.

Useful keybindings:

| Key | Action |
|---|---|
| `Ctrl+C` | Cancel the current generation/input |
| `Ctrl+D` | Exit the session |
| `Esc` | Interrupt mid-response (community-known; `Ctrl+C` is the documented stop) |
| `Esc` `Esc` | Open the rewind menu — three modes: conversation, code, both |
| `Ctrl+V` | Paste an image from clipboard (`Cmd+V` in iTerm2, `Alt+V` on Windows) |
| `Shift+Tab` | Cycle permission modes: default → acceptEdits → plan |
| `Ctrl+T` | Show task list |
| `Ctrl+O` | Toggle verbose/transcript view (helps debug agent quality) |

Reference: [Interactive mode docs](https://code.claude.com/docs/en/interactive-mode), [terminal config docs](https://code.claude.com/docs/en/terminal-config).

## Optional: Shell Environment Variables

agentpipe ships `scripts/agentpipe.env.example` with a curated set of Claude Code env vars (reasoning effort, adaptive-thinking override, telemetry bundle) and explanations of trade-offs. **Not auto-installed and not auto-sourced** — shell rc is the user's territory; pick what fits.

To use: copy what you want into `~/.zshrc` / `~/.bashrc`, or copy the whole file to `~/.claude/agentpipe.env` and add this line to your rc:

```bash
[ -f ~/.claude/agentpipe.env ] && source ~/.claude/agentpipe.env
```

Caveat: `CLAUDE_CODE_DISABLE_ADAPTIVE_THINKING` is a no-op on Opus 4.7 (always adaptive at the API level). `CLAUDE_CODE_EFFORT_LEVEL=max` removes the per-turn token cap — quality up, paid-plan quota burns faster.

## Customization

After installation, you can customize agents, commands, and skills for your specific project:

- **Project-level overrides**:
  - Claude Code: create `.claude/agents/`, `.claude/commands/`, or `.claude/skills/` in your project directory.
  - Antigravity: create `.agents/agents/`, `.agents/skills/`, `.agents/rules/`, or `.agents/hooks.json` in your project directory.
  - Codex CLI: create `.codex/skills/` in your project directory.
  Project-level files take precedence over global ones.
- **Edit installed files**: Modify files in `~/.claude/`, `~/.gemini/config/`, or `~/.codex/` directly. Note: re-running the installer will overwrite repo-owned files.
- **Fork and modify**: Fork this repo, customize, and install from your fork.

## Building Release Archives

Maintainers / forks who want to publish skills as standalone downloads:

```bash
bash scripts/build-skills.sh             # build dist/<skill>.zip for every skill
bash scripts/build-skills.sh gost-report # build a single skill
```

Output lands in `dist/` (gitignored). On `git push --tags vX.Y.Z`, the `release.yml` workflow runs the same script and attaches the resulting zips to the GitHub release. The workflow refuses to publish if the tag does not match `VERSION`.
