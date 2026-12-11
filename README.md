<p align="center">
  <img src="assets/logo.svg" width="220" alt="agentpipe">
</p>

<h1 align="center">agentpipe</h1>

<p align="center">
  <strong>Gated pipeline orchestration for Claude Code, Codex CLI, and Antigravity.</strong><br>
  9 specialist agents, 17 multi-agent workflows, multi-vendor skills — installed globally in 30 seconds.
</p>

<p align="center">
  <a href="https://github.com/zevtos/agentpipe/releases"><img src="https://img.shields.io/github/v/release/zevtos/agentpipe?label=release&style=flat-square" alt="release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/zevtos/agentpipe?style=flat-square" alt="license"></a>
  <a href="https://github.com/zevtos/agentpipe/stargazers"><img src="https://img.shields.io/github/stars/zevtos/agentpipe?style=flat-square" alt="stars"></a>
  <a href="https://github.com/zevtos/agentpipe/releases"><img src="https://img.shields.io/github/downloads/zevtos/agentpipe/total?style=flat-square" alt="downloads"></a>
  <img src="https://img.shields.io/badge/Claude%20Code-supported-7C3AED?style=flat-square" alt="Claude Code">
  <img src="https://img.shields.io/badge/Codex%20CLI-supported-10A37F?style=flat-square" alt="Codex CLI">
  <img src="https://img.shields.io/badge/Antigravity-supported-4285F4?style=flat-square" alt="Antigravity">
</p>

---

```bash
git clone https://github.com/zevtos/agentpipe.git && cd agentpipe
bash install.sh                       # Claude Code (default)
bash install.sh --preset god          # everything, maxed (opus + sound + env + extras, gated heavy deps)
bash install.sh --preset minimum      # bare: tools + safety, no global git/hook mutation
bash install.sh --target antigravity  # Antigravity (agents + commands + skills + rules + hooks + launchers)
bash install.sh --target codex        # Codex CLI (skills + launchers)
```

Too many flags to remember? Use a **preset** — one name instead of stacking toggles. The ladder is `minimum < default < senior < god` (plus `codex-full` and `antigravity-full`). Run `bash install.sh --preset <name> --dry` to see the exact resolved manifest before anything is written. See [Install presets](#install-presets).

Then in Claude Code or Antigravity:

```
$ /feature "add OAuth login"

  pm        →  spec + acceptance criteria
  architect →  API design + ADR
  implement →  code
  reviewer  →  quality gate
  security  →  threat model (parallel with reviewer)
  tester    →  test suite
  docs      →  API.md update
```

Each `→` is a gated handoff: the next agent runs only if the previous one passed. Conditional steps (e.g. `dba` only fires when migrations changed). Parallel where it makes sense (`reviewer` + `security` together).

## Why agentpipe

Vanilla Claude Code already ships agents, commands, and skills — but they're **meta-utilities** (help you use Claude Code itself: explore code, configure the status line, plan a task). agentpipe adds **domain-specialist** agents and **end-user workflow** commands on top:

| | Vanilla Claude Code | + agentpipe |
|---|---|---|
| Agents | meta/utility (`general-purpose`, `Explore`, `Plan`, `claude-code-guide`, `statusline-setup`) — generic helpers | **9 domain specialists** with role-bounded tool access (architect, dba, devops, docs, pm, refactorer, reviewer, security, tester) — e.g. reviewer = Read+Grep only, can't accidentally edit |
| Slash commands | session/config (`/init`, `/clear`, `/agents`, `/mcp`, `/model`, `/config`, ...) | **17 gated multi-agent workflows** (`/feature`, `/sprint`, `/audit`, `/release`, `/refactor`, ...) with conditional steps and parallel gates |
| Skills | dev-tooling utilities (`claude-api`, `loop`, `schedule`, `update-config`, ...) — for power-users of Claude Code | **end-user domain skills** — `gost-report` (Russian academic .docx), `doc2kb` (heterogeneous document corpus → LLM-optimized knowledge base) |
| Per-agent model selection | global / manual | **auto** — opus (`pro` in Antigravity) for high-reasoning roles (architect, security), sonnet (`inherit` in Antigravity) for the rest. Override at install: `--model-profile opus` / `sonnet` / `mixed` (default). |
| Multi-vendor distribution | Claude Code only | **full pipeline** (agents + commands + skills + rules + hooks) in Antigravity (`--target antigravity`) and **same skills** in Codex CLI (`--target codex`) |
| Skill release packaging | n/a (manual) | `bash scripts/build-skills.sh` + GH Actions auto-attaches zips on tag push |

## What's Inside

### Agents

| Agent | Domain | Model |
|-------|--------|-------|
| architect | System design, API contracts, ADRs | opus |
| pm | Requirements, specs, acceptance criteria | sonnet |
| dba | Schema design, migrations, query optimization | sonnet |
| devops | CI/CD, Docker, observability, deployment | sonnet |
| reviewer | Code review, quality gates | sonnet |
| security | Threat modeling, OWASP, vulnerability audit | opus |
| tester | Test strategy and implementation | sonnet |
| refactorer | Code smell detection, duplication, test quality | sonnet |
| docs | API docs, ADRs, runbooks, changelogs | sonnet |

### Commands

| Command | Purpose | Agents Used |
|---------|---------|-------------|
| `/next` | What should I work on? Strategic project analysis | architect |
| `/kickoff` | Bootstrap a new project from an idea | pm + architect + dba + devops |
| `/backlog` | Turn specs into a sprint-ready GitHub backlog | pm + architect |
| `/plan` | Architecture planning (design only, no code) | architect |
| `/feature` | End-to-end feature development | pm + architect + reviewer + security + tester + docs |
| `/fix` | Bug investigation and fix | reviewer + tester |
| `/sprint` | Work through GitHub issues one by one | architect + reviewer + security + tester + dba* |
| `/refactor` | Safe refactoring with verification gates | refactorer + architect* + reviewer + tester* |
| `/review` | Multi-agent code review | reviewer + security (parallel) |
| `/test` | Test strategy, implementation, mutation testing | tester |
| `/audit` | Full security audit with threat modeling | security + architect |
| `/deploy` | Deployment pre-flight checks and readiness gate | devops + reviewer + docs |
| `/release` | Version bump, changelog, tag | docs |
| `/db` | Safe database schema migrations | dba + reviewer + tester |
| `/docs` | Generate/update project documentation | docs |
| `/tidy` | Tidy the repo — revalidate docs, prune stray artifacts | docs |
| `/onboard` | Understand a new codebase | (exploration only) |

\* conditional — only fires when relevant (e.g. `dba` only when migrations changed)

### Skills

| Skill | Purpose | Triggers on |
|-------|---------|-------------|
| `gost-report` | Russian academic reports (`.docx`) to GOST 7.32 — лабораторные, отчёты по практике, курсовые, ВКР. Styles as reusable TOML files with `extends` (built-in `itmo`, `gost`, `mbi`) cover any university's regulations: dashes, hyphenation, headings, captions, tables with «Продолжение таблицы», lists, title page, bibliography per ГОСТ 7.1 or Р 7.0.100, validator rules. Content from Python calls or Markdown. Two-way `gr`: edits made in the report in Word (text, headings, cells, formulas, title fields, deleted chapters, pasted blocks, `todo:` notes, Word comments) are carried back into the build script before the next build, merged with the agent's own script edits. Opt-in plugin modules: `r.plot.*` (matplotlib charts, GOST style) and `r.diagram` (Graphviz → PNG), sharing one figure counter. | «лабораторную», «отчёт по ГОСТ», «курсовую», «ИТМО», etc. |
| `doc2kb` | A folder of mixed documents (PDF, DOCX, DOC, PPTX, XLSX, IPYNB, RTF, EPUB, MD, TXT, HTML, XML, subtitles, audio/video) → LLM-optimized knowledge base: per-source Markdown + `manifest.json` + `INDEX.md` + `AGENTS.md` + a **built-in BM25 search** made for agents: `./query.sh "<keywords>"` (or the opt-in MCP tool, `dkb mcp install`) returns the best passages in full with `file:first-last` line refs, across every KB under a folder; exact tokens, Russian + English morphology, an index that re-builds itself (SQLite FTS5, pure-stdlib portable fallback, no embeddings/API). Local-first, no paid APIs; the heavy MinerU VLM tier is strictly opt-in (`ensure_env.py --tier mineru`). Legacy `.doc` uses a system converter (LibreOffice/`textutil`/`antiword`); `.epub` uses pandoc when present, else a pure-Python `zip`+`markdownify` fallback. Vector diagrams (EMF/WMF/SVG/PDF/EPS) are rasterized to PNG (LibreOffice/Ghostscript/PyMuPDF); documents embedded in documents (OLE objects, chart data, PDF attachments) are extracted recursively (depth 4) as their own cited docs. Audio/video in any format ffmpeg reads become timed transcripts (`[mm:ss]` paragraphs in chapter / 5-minute sections, so citations carry the time): subtitles when they transcribe the speech (embedded text tracks, or `lecture.ru.srt` next to `lecture.mp4`), else local speech-to-text through the opt-in `ensure_env.py --tier transcribe` (own venv; whisper.cpp large-v3 loop-proof + GigaAM v3 filler for Russian). Opt-in `--shard` splits oversized books/PDFs into per-chapter folders (heading-first, verbatim-checked) so a search hit cites one small chapter file, not a 300k-token book. Ships a **standalone `dkb` CLI** (`scripts/dkb.py`) that runs the whole pipeline in one command — `dkb <input_dir> <output_kb_dir>` — for no-agent use. | «обработай папку с документами», «сделай базу знаний», «найди в моих документах», «добавь записи лекций в базу», "build a knowledge base", "make documents searchable", "RAG prep". |
| `ultrasearch` | Thesis-level literature research: queries OpenAlex + Semantic Scholar + arXiv, downloads OA PDFs, embeds into a persistent `sqlite-vec` corpus, synthesizes a markdown report with grounded `[Sn]` → DOI citations. Stage-1 MVP. | "literature review", "related work", «систематический обзор», «ВКР», «найди все статьи про X». |

Each release attaches every skill as a standalone `.zip` to the GitHub release page. Two install paths depending on where you use Claude:

- **Claude Code (CLI)** — `unzip gost-report.zip -d ~/.claude/skills/` (or `bash install.sh` from a clone)
- **Claude Chat (claude.ai)** — open any chat, go to **Customize → Skills → Add → Create skill → Upload a skill**, and pick the zip. The skill becomes globally available across all your conversations.

Adding your university? Build a `UniversityProfile` and PR it back.

## Codex & Antigravity Support

Antigravity and Codex CLI share the same skill folder shape (`<skill>/SKILL.md`) as Claude, so the domain skills (`gost-report`, `doc2kb`, `ultrasearch`) work across all three. `--target antigravity` goes further and translates the entire workflow at copy time (via `scripts/antigravity-translate.py`, leaving repo sources untouched): custom subagents land in `~/.gemini/config/agents/`, commands install as user-invoked `/<name>` skills (`disable-model-invocation: true`, renaming `plan` → `arch-plan` so Antigravity's built-in `/plan` isn't shadowed) alongside domain skills in `~/.gemini/config/skills/`, a neutral always-on rule installs to `~/.gemini/config/rules/agentpipe-baseline.md` (if missing), the `gost-report` Stop hook registers in `~/.gemini/config/hooks.json`, and the `gr`/`us`/`dkb` launchers go onto PATH. `--target codex` puts skills in `~/.codex/skills/` (and cleans up legacy repo-owned copies under `~/.agents/skills/`).

What gets installed per target:

| | Claude Code (`--target claude`, default) | Antigravity (`--target antigravity`) | Codex CLI (`--target codex`) |
|---|---|---|---|
| Agents (`agents/*.md`) | `~/.claude/agents/` | `~/.gemini/config/agents/` (translated) | skipped (TOML format) |
| Slash commands (`commands/*.md`) | `~/.claude/commands/` | `~/.gemini/config/skills/<name>/SKILL.md` (`/plan` → `/arch-plan`) | skipped (no slash commands) |
| Skills (`skills/*/`) | `~/.claude/skills/` | `~/.gemini/config/skills/` | `~/.codex/skills/` |
| Baseline rules (`CLAUDE.md.example`) | `~/.claude/CLAUDE.md` | `~/.gemini/config/rules/agentpipe-baseline.md` | skipped |
| `gost-report` Stop hook | `~/.claude/settings.json` | `~/.gemini/config/hooks.json` | skipped |
| CLI launchers (`gr`/`us`/`dkb`) | `~/.local/bin` | `~/.local/bin` | `~/.local/bin` |
| `dkb mcp install` | `claude mcp` | `agy mcp` / `~/.gemini/config/mcp_config.json` | manual (`dkb mcp print`) |

If you use multiple clients, run the installer once per target. The install paths don't conflict, and skills share their global venv/corpus state under `${XDG_DATA_HOME:-~/.local/share}/agentpipe/`.

**Why are agents and commands skipped for Codex?**

- Codex agents are single TOML files in `~/.codex/agents/` with fields like `developer_instructions`, `model`, `sandbox_mode` — not Markdown with YAML frontmatter. Auto-translating Claude's prompts to that format is a planned future feature; for now, treat the agent files as reference and write equivalent TOML by hand if needed.
- Codex CLI has no analogue to Claude's custom slash commands — Codex equivalent of «my workflow» is a skill. The user invokes it via `$skill-name`. Many of this repo's commands (`/next`, `/feature`, etc.) could become Codex skills in a future release.

## Project Structure

```
agentpipe/
  agents/                9 specialist agent definitions
  commands/              17 orchestration commands
  skills/                Domain-specific skills (folders with SKILL.md + assets)
  research/              19 reference documents
  tests/                 Agent eval scenarios — empty by default, see docs/eval.md
  scripts/               antigravity-translate.py, build-skills.sh, eval.sh, validate-skills.py, validate-repo.py
  .github/workflows/     ci.yml — validator-only checks on push/PR; release.yml — auto-attaches skill zips to GH releases on tag push
  docs/                  documentation (commands.md, agents.md, installation.md, eval.md)
  install.sh             bash installer (macOS/Linux/WSL)
  install.ps1            PowerShell installer (Windows)
```

## How It Works

Commands are gated pipelines. For example, `/feature` runs:

```
PM (spec) → Architect (design) → Implement → Reviewer (gate) → Tester → Docs
```

Each gate must pass before proceeding. Agents have bounded tool access (reviewer can read and grep but not write). Critical agents (architect, security) run on opus; others run on sonnet. Conditional agents (marked `*` in the commands table) only fire when relevant (e.g. `dba` runs only when schema changes are detected).

## Customization

### Install presets

`--preset <name>` (`-Preset` on PowerShell) applies a bundle of layers instead of stacking individual flags. A preset sets per-layer **defaults**; any explicit flag overrides the preset for that layer, and `--skills-only` still wins over everything. Precedence: `target < preset < explicit flags < --skills-only`. The resolved manifest prints before install and under `--dry`.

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
| caveman (third-party, pinned SHA + sha256-verified, gated) | — | — | — | ✅ | — | — |
| MinerU pre-warm (~3 GB, gated) | — | — | — | ✅ | — | — |
| GitHub CLI `gh` (install if missing, gated) | — | — | — | ✅ | — | — |
| `claude-skip` shell alias (dangerous, gated) | — | — | — | ✅ | — | — |
| `@playwright/cli` + its skill (if missing, gated) | — | — | — | ✅ | — | — |
| model-profile | mixed | mixed | mixed | **opus** | mixed | mixed |

- **`minimum`** — tools + safety only; never mutates global git config or installs session hooks.
- **`default`** — the no-flag baseline, named so its manifest is visible.
- **`senior`** — `default` plus the power-user comforts: Stop sound, thinking summaries, and maxed perf/privacy env vars merged into `settings.json` `"env"` (no secrets shipped).
- **`god`** — everything, on opus. The external/dangerous steps are each **gated** (interactive `y/N`, default N, skipped in non-interactive shells): caveman (third-party, fetched from a **pinned commit + sha256-verified** before it runs — never the moving `main`), MinerU pre-warm, `gh` install (only if missing — never intrudes when present), the `claude-skip` alias (security warning; **removed by `--uninstall`**), and `@playwright/cli` (pinned) + its bundled agent skill (only if no playwright cli/mcp is already set up — agentpipe installs the official tool, it carries its own skill). ccstatusline (pinned) only renders if `npx` is on PATH and never clobbers an existing `statusLine`. External installs follow an [inclusion bar](docs/installation.md#external-inclusion-bar-what-god-is-allowed-to-install) (no unpinned `curl\|bash`, no `@latest`).
- **`antigravity-full`** — the Antigravity-native bundle (implies `--target antigravity`): translated agents + commands as `/<name>` skills (`plan` → `arch-plan`) + domain skills + baseline rule + gost-config + `gost-report` Stop validation hook + Stop sound + launchers.
- **`codex-full`** — the Codex-native bundle (implies `--target codex`): skills + gost-config + Stop sound + launchers. Use this instead of `--preset god --target codex`, which would silently drop every Claude-only layer.

Per-layer override flags: `--with-mineru` / `--no-mineru`, `--with-env-defaults` / `--no-env-defaults`, `--with-ccstatusline` / `--no-ccstatusline`, `--with-caveman` / `--no-caveman`, `--with-gh` / `--no-gh`, `--with-claude-skip` / `--no-claude-skip`, `--with-playwright` / `--no-playwright` (all mirrored as PowerShell switches). Example: `bash install.sh --preset god --no-caveman --no-mineru --no-claude-skip`.

- **Project-level overrides**:
  - Claude: `.claude/agents/`, `.claude/commands/`, `.claude/skills/` in your project
  - Antigravity: `.agents/agents/`, `.agents/skills/`, `.agents/rules/`, `.agents/hooks.json`, `AGENTS.md` in your project
  - Codex: `.codex/skills/` in your project (or `.codex/agents/` for TOML agents)
- **Edit globals**: modify the installed files directly under the target directory
- **Fork**: fork this repo, customize, install from your fork
- **Co-Authored-By suppression**: by default, `--target claude` disables the `Co-Authored-By: Claude` and `🤖 Generated with [Claude Code]` trailers via `~/.claude/settings.json` + a global `commit-msg` hook. Pass `--no-attribution-fix` to skip. See [docs/installation.md](docs/installation.md#removing-claude-attribution-from-commits).
- **Safe defaults**: also by default, the installer adds `$schema`, `autoUpdatesChannel: "stable"` (vs the beta `latest`), `cleanupPeriodDays: 180`, `spinnerTipsEnabled: false`, and a `permissions.deny` set-union for unsafe reads (`.env`, `*.pem`, `*.key`, `secrets/**`) and destructive Bash patterns (`rm -rf /*`, `mkfs *`, `dd * of=/dev/*`). Pass `--no-config-defaults` to skip. See [docs/installation.md](docs/installation.md#safe-defaults-layer).
- **Baseline rules (`CLAUDE.md` / Antigravity rule)**: install-if-missing. On `--target claude`, copies `scripts/CLAUDE.md.example` to `~/.claude/CLAUDE.md` only if missing. On `--target antigravity`, installs it as `~/.gemini/config/rules/agentpipe-baseline.md` (`trigger: always_on`) only if neither that rule nor a global `AGENTS.md`/`GEMINI.md` exists. Never overwrites. Pass `--no-claude-md` to skip.
- **gost-report validation hook**: default-on for `--target claude` and `--target antigravity`. Adds a `Stop` hook that runs `validate.py` against any `.docx` with a sibling `.gost-meta.json` sentinel (written by `r.save()`), and emits a continuation JSON (`decision: "block"` for Claude, `decision: "continue"` for Antigravity) if ГОСТ rules fail — model retries silently without `SKILL.md` mentioning validation. Sentinel-only scoping means zero false fires in non-gost-report projects. Pass `--no-gost-validation` to skip. See [docs/installation.md](docs/installation.md#gost-report-validation-hook---no-gost-validation-to-opt-out).
- **Opt-in personal preferences**: `--with-sound-hooks` (Stop sound hook only — one beep when Claude, Antigravity, or Codex finishes a turn, OS auto-detected), `--with-notification-sound` (Claude-only Notification sound hook — beep on permission prompts and "waiting for input"), `--with-thinking-summaries` (`showThinkingSummaries: true`). Passing both sound flags is allowed but warns on Claude: Notification often fires right after Stop, producing two beeps in sequence. Use `--clean-sound-hooks` (`-CleanSoundHooks` on PowerShell) to strip every sound hook from `settings.json`/`hooks.json` without touching unrelated hooks (gost-validation, user customs).
- **Skills-only updates**: `--skills-only` (`-SkillsOnly` on PowerShell) copies only `skills/*` and skips agents, commands, baseline rules, and every `settings.json`/hook layer. Works with all targets and composes with `--dry` / `--diff` / `--pull` / `--uninstall`. Handy for fast iteration on a single skill: `bash install.sh --skills-only` re-syncs `~/.claude/skills/` without re-running the full settings merge.
- **Per-agent model profile**: `--model-profile opus` puts every agent on opus (`pro` in Antigravity), `--model-profile sonnet` downgrades all to sonnet (`flash` in Antigravity), default is `mixed` (canonical opus/`pro` for `architect`+`security`, sonnet/`inherit` for the rest). On Claude, choice is persisted to `settings.json` so `update.sh` re-uses it. Source files are never modified — rewrite happens at copy time. See [docs/installation.md](docs/installation.md#per-agent-model-profile---model-profile).
- **Optional shell env vars**: `scripts/agentpipe.env.example` documents reasoning-effort, adaptive-thinking, and telemetry-bundle vars. Not auto-installed — copy what you want into your shell rc. The `senior`/`god` presets (or `--with-env-defaults`) merge maxed non-secret defaults into `settings.json` instead of your rc: top-level `effortLevel: "xhigh"` (the same key `/effort` writes; explicit effort disables adaptive thinking) plus `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` in `"env"`. See [docs/installation.md](docs/installation.md#optional-shell-environment-variables).
- **Update entry point**: `bash update.sh` (or `.\update.ps1`) — pulls latest and re-installs. Same thing as `install.sh --update`, just a clearer entry point.

## Building Release Archives

```bash
bash scripts/build-skills.sh             # zips every skills/<name>/ into dist/<name>.zip
bash scripts/build-skills.sh gost-report # build a single skill
```

On `git push --tags vX.Y.Z`, the `release.yml` workflow runs the same script and attaches the zips to the GitHub release. Tag must match `VERSION` exactly.

## Documentation

- [Commands Reference](docs/commands.md) — detailed usage for each command
- [Agents Reference](docs/agents.md) — agent capabilities and responsibilities
- [Installation Guide](docs/installation.md) — install, update, customize, terminal & keybindings
- [Eval Framework](docs/eval.md) — local prompt-quality testing for agents

## Contributing

Contributions welcome — new agents, commands, skills, and improvements to existing ones. Open an issue or submit a PR.

## License

- Repo (agents, commands, installer, docs): [MIT](LICENSE)
- Each skill carries its own license file inside `skills/<name>/LICENSE`. The `gost-report` skill is also [MIT](skills/gost-report/LICENSE) — required so the bundled `.zip` ships with a license when distributed standalone via Claude Chat or Claude Code.

## Research Documents

The `research/` directory contains the reference material the agent prompts were distilled from. It is **not** auto-imported into sessions:

| File | Topic |
|------|-------|
| 01 | Claude Code agent patterns guide |
| 02 | Blockchain wallet security audit standards |
| 03 | Incident response and postmortems |
| 04 | Production readiness checklist (SRE) |
| 05 | Advanced testing strategies |
| 06 | DevOps and observability |
| 07 | Database engineering patterns |
| 08 | API and system design patterns |
| 09 | Mobile production best practices |
| 10 | Documentation systems for AI agents |
| 11 | Code smell detection and refactoring taxonomy |
| 12 | Test refactoring and quality patterns |
| 13 | Building an AI refactoring agent |
| 14 | Architecture-level refactoring |
| 15 | Document corpus → LLM knowledge base (doc2kb design) |
| 16 | ultrasearch — Claude Code skill design |
| 17 | ultrasearch v2 design |
| 18 | Repository tidy & cruft cleanup (backs `/tidy`) |
| 19 | gost-report module architecture |
