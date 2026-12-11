# Search Engine, MCP Server, `dkb` CLI, Live KB & Scripts Inventory

Подробная документация поискового движка (`query_kb.py`), MCP-сервера (`kb_mcp.py`), автономного CLI (`dkb.py`), инкрементального режима (`update_kb.py`) и полный инвентарь скриптов, вынесенные из `SKILL.md`.

## Querying the knowledge base (retrieval layer)

The whole point of doc2kb is that a **second** agent ingests the KB. The search is built for that agent: one call returns the best passages **in full**, each headed by the file and line range it sits in — so the lookup is usually over after one call, and when it is not, opening that range with your file-reading tool (`Read` / `read_file`) is the next step (no second grep to find the place):

```
$ ./query.sh "NAT guest address 10.0.2.15 gateway" "адрес гостя в режиме NAT"
### NAT guest address 10.0.2.15 gateway
[1] docs/doc-007-virtualbox.md:13062-13074 · 9.8 Fine Tuning the NAT Engine › 9.8.1 Configuring the Address of a NAT Network Interface · p.266
In NAT mode, the guest network interface is assigned to the IPv4 range `10.0.x.0/24` by default …
[2] docs/doc-009-lab-1.md:88-97 · Настройка сетевых интерфейсов — … «NAT» … snippet of a weaker hit …
sources: doc-007 = VirtualBox.pdf; doc-009 = Lab-1.docx
```

Three ways in, one engine (`query_kb.py`):

```bash
# 1. from inside a KB — pure stdlib, no venv, works anywhere with python3
./query.sh "<keywords>" "<another wording>"   # each quoted argument is its own query
./query.sh "<keywords>" --brief               # pointers + snippets only: where is it covered?
./query.sh "<keywords>" --full -k 3           # full text of every hit (alias: --show)
./query.sh "<keywords>" --budget 600          # less passage text per query (default 1500 tokens)
./query.sh "<keywords>" --type pdf --doc doc-002 --page 12   # filters
./query.sh "<keywords>" --and                 # every term must be present (default: any, ranked)
./query.sh '"нейронные сети" AND обучени*' --raw   # FTS5 syntax; its terms are stemmed too
./query.sh "<keywords>" --json                # machine-readable (path, lines, text, score, fit)
./query.sh --info                             # index stats, backend, searcher revision

# 2. from anywhere — one KB, or every KB under a folder (default: the current directory)
dkb q "<keywords>"                            # all KBs under .
dkb q ~/study "<keywords>" --kb kb-course     # only KBs whose path contains "kb-course"
dkb q ~/study --list                          # which KBs are there and what is in them

# 3. as a native tool of the agent (MCP) — see "MCP server" below
```

What makes it agent-oriented:

- **The answer, not a pointer to it.** The strongest passages are printed in full until `--budget` tokens per query are used; weaker hits follow as one-line pointers with a snippet; hits far below the best one are dropped. Neighbouring chunks of one file come out as one passage with one line range.
- **`file:first-last` on every hit** — the passage's lines in the `.md`, ready for `Read` / `read_file` or `sed -n`.
- **Several queries per call.** Different wordings, the document's own terms, each language of the corpus — in one call, and a passage is never printed twice. This is how an agent covers what lexical search cannot guess.
- **Exact tokens as typed.** `10.0.2.15`, `--mac-address`, `hold.setBlocked`, `3.243` become a phrase of their parts (the tokenizer splits on that punctuation on both sides, so adjacency is what identifies them). A query that starts with a dash needs no escaping.
- **Russian word families.** Snowball strips inflection, not derivation, so a long Russian stem also searches as its family prefix: «блокировка» finds «блокирует», «эпидемический» finds «эпидемия».
- **Ranking: BM25 × coverage.** BM25 alone lets a passage that repeats one rare word outrank one that has four of the five things asked about; the score is scaled by the IDF-weighted share of the query's concepts the passage has. Tables of contents, reference lists and indexes — which match almost any query and answer none — are pushed down.
- **It says what it could not do**: `not in this KB: <word>` (the word occurs nowhere), `no exact match, searched as a prefix: …`, and — when a Russian query meets a corpus that is partly English, or the reverse — a reminder to send the query in the other language too (matching is by words, not meaning).
- **Several KBs at once.** Hits from different KBs are ranked by `fit` — the score as a share of the best a passage could get for that query in that KB — which is comparable where raw BM25 is not (its IDF depends on the corpus).

**Never stale.** Two things used to age: the searcher copied into each KB and the index. Now `_query.py` first looks for an installed doc2kb with a higher `ENGINE_REV` (`$DOC2KB_SKILL`, `~/.claude/skills/doc2kb`, `~/.gemini/config/skills/doc2kb`, `~/.gemini/antigravity-cli/skills/doc2kb`, `~/.gemini/skills/doc2kb`, `~/.codex/skills/doc2kb`, `~/.agents/skills/doc2kb`) and hands the call over, and the engine re-indexes before answering when the docs or the index format changed — it also refreshes the KB's bundled searcher and `AGENTS.md`. Upgrading the skill reaches every KB on its next query. A KB built **before** this (its `_query.py` cannot delegate) needs one `dkb upgrade <folder>` — it re-indexes and re-catalogs every KB under the folder. Opt out of the self-refresh with `DOC2KB_NO_AUTOINDEX=1` / `--no-refresh`.

Measured on three course KBs (0.36M / 2.3M / 6.3M tokens), 60 known-item queries + 40 exact tokens each, against the previous searcher: passage with the answer inside the default output 0 % → 84–98 % (it used to print 14-word snippets); exact tokens found 16–25 of 40 → 38–40; hit@1 0.85/0.64/0.97 → 0.88/0.72/0.90 (the old 0.97 is an unstemmed index on exact-form queries); default output 500–940 → 940–1460 tokens, against 3500–3800 for the old `--show`.

Why lexical (validated against 2025-2026 evidence — Amazon "Keyword search is all you need" AAAI 2026, Anthropic dropping RAG from Claude Code, Contextual Retrieval):

- **No embeddings, no vector DB, no API key, no torch.** Agentic BM25 reaches ~90 %+ of vector-RAG answer quality for a search+Read agent, at a fraction of the infra — and stays inside doc2kb's lightweight-tier invariant. The index is one SQLite file built by stdlib `sqlite3`.
- **Structure-aware + contextual headers.** Chunks respect `[page N]` anchors and headings; each is indexed with a deterministic `Doc title › heading › page N` header weighted 2× in BM25 (the no-LLM, no-hallucination slice of Anthropic's Contextual Retrieval).
- **Verbatim & deterministic.** Chunks are the source bytes — no summary, no rewrite — so the `source_sha256` provenance guarantee is untouched.
- **Russian + English morphology.** Every passage and every query goes through one pure-Python analyzer in `query_kb.py`: fold (lowercase, Latin diacritics, Russian stress marks) → tokenize → Snowball Russian / Snowball English stem.

When grep is the right tool: every occurrence of an exact string, or a regular expression. `AGENTS.md` (generated into every KB) tells the second agent both.

When to skip the index: `--no-index` on `dkb` — INDEX.md then degrades to heading + grep navigation. For a tiny corpus the heading catalog alone is fine.

### MCP server — KB search as a native tool (`kb_mcp.py`)

An agent uses what is in its tool list. Registered as an MCP server, the same engine needs no `cd`, no shell quoting and no hint in `CLAUDE.md`/`AGENTS.md`:

```bash
dkb mcp install                         # auto-detects Claude Code & Antigravity
dkb mcp install --client antigravity    # Antigravity (~/.gemini/config/mcp_config.json)
dkb mcp install --client claude         # Claude Code (user scope)
dkb mcp install --kb ~/notes-kb         # + a KB that is searched from every session
dkb mcp status | uninstall | print      # print = the JSON for any MCP client
```

- `search(queries[], kb?, top_k?, detail?, doc?, all_terms?)` — every KB under the session's working directory, or the KB / folder / path fragment in `kb`.
- `list(path?)` — the KBs there: path, size, languages, source documents.
- The server's `instructions` list the KBs under the working directory at session start, so the agent knows they exist before it is told. When started from a global directory (`$HOME` or `~/.gemini/...`, as in Antigravity global MCP hosts), auto-discovery is skipped so nothing unrelated is scanned — pass the workspace or KB path via `kb` / `path` or register permanent KBs via `DOC2KB_KBS` (`--kb`).

Pure stdlib, stdio, both MCP styles (the `initialize` handshake and the stateless 2026-07-28 one). Opt-in: nothing registers it but `dkb mcp install`, and `dkb mcp uninstall` removes it.

## Standalone CLI (`dkb`) — one-shot, no-agent

For the **basic flow without custom scout editing** there is a single-command runner, `dkb.py`, that automates the decision step so a human can build a knowledge base without an LLM in the loop:

```bash
# canonical (works today, no install):
python3 <skill_dir>/scripts/dkb.py <input_dir> <output_kb_dir> [options]

# or install a launcher once, then just `dkb …`:
python3 <skill_dir>/scripts/dkb.py install        # drops ~/.local/bin/dkb
dkb <input_dir> <output_kb_dir>
```

`dkb <in> <out>` runs **scout → auto-decide → extract → index → manifest** end to end and prints a final report (counts + any `needs_attention[]`). It is a thin orchestrator: every phase is the existing script run through `ensure_env.py`, and decisions are resolved deterministically via `apply_overrides.py`.

**Subcommands:**

| command | does |
|---|---|
| `dkb <in> <out>` / `dkb run <in> <out>` | full pipeline scout→extract→**index**→manifest |
| `dkb scout <in> <out>` | Phase 2 only — classify, write `_scout.json` |
| `dkb extract <out>` | Phase 4 only — auto-decide + extract from an existing `_scout.json` |
| `dkb index <out> [--force]` | Phase 4.5 only — (re)build the BM25 search index (`_index.db` + `query.sh`) |
| `dkb query [kb\|folder] "<q>" ["<q>" ...] [flags]` (alias `dkb q`) | search a KB, or every KB under a folder (default: the current directory) with the skill's `query_kb.py` — no venv; `--list` shows the KBs |
| `dkb upgrade [folder ...] [--dry-run]` | re-index and re-catalog every KB under the folders with this doc2kb — the one-time step for KBs built before the searcher updated itself |
| `dkb mcp install\|uninstall\|status\|print [--client auto\|claude\|antigravity\|all] [--kb PATH]` | register `kb_mcp.py` with Claude Code and/or Antigravity — KB search as a native tool |
| `dkb manifest <out>` | Phase 5 only — (re)assemble manifest/INDEX/llms.txt/AGENTS.md |
| `dkb install [--bin-dir D] [--force]` | install a `dkb` launcher on PATH (default `~/.local/bin`) |

**Options** (on `run` / `extract`):

- `--decide skip` (default) — every file scout flagged for a decision (scanned/encrypted/corrupt/unsupported/huge) is **skipped**. `--decide proceed` extracts huge files anyway with their normal extractor; everything else still skips.
- `--enable-mineru` — route image-only PDFs through MinerU (needs `--tier mineru`; without the tier they surface as `needs_install` in the report).
- `--tier mineru` / `--tier transcribe` — install that opt-in heavy tier before running (`transcribe` = speech-to-text for audio/video).
- `--always-popo` — run the MinerU→Popo stage 2 on every mineru doc (opt-in, heavy).
- `--normalize` — run `normalize_md` after each extraction.
- `--shard` — split oversized docs (>24k tok) into per-chapter folders (the Phase-4 shard sub-pass).
- `--patch-warnings` — mineru page-patch every `dropped_pictures_residual` PDF (needs `--tier mineru`; surfaces `tier_missing` instead of installing).
- `--no-index` — skip the Phase 4.5 BM25 search index (default: build it; pure stdlib + tiktoken).
- `--timeout N` — per-file extractor timeout. `-q/--quiet` — terse progress.
- `--workers N` — parallel lightweight extractions (default 4; 1 = serial; mineru always runs serially).
- `--embed-depth N` — how deep to follow documents embedded in documents (default 4; 0 = off).

Exit codes: `0` clean, `2` setup/usage failure, `3` at least one file errored (see `<kb_dir>/_logs/errors.json`).

When the corpus has files needing a real decision an agent should make (a password, an OCR strategy choice, partial-page mineru patching, manual visual transcription), use the 5-phase agent workflow instead — `dkb`'s automation only covers skip/proceed.

## Live / self-growing KB (agent-authored notes, incremental)

For a KB an agent **grows over time** (its own notes, site maps, capability docs — not extracted source files), use `update_kb.py`:

```bash
python3 <skill_dir>/scripts/ensure_env.py update_kb.py <kb_dir>
```

- Stamps minimal frontmatter onto any `<kb_dir>/docs/*.md` lacking it (`collect_docs` silently skips docs with no frontmatter). Auto-assigns the next `doc-NNN` id, derives `headings` from the markdown, defaults `source` / `source_type=note` / `extraction_method`, refreshes `tokens_estimated`. Existing frontmatter is preserved — only missing keys are filled.
- Regenerates `manifest.json` / `INDEX.md` / `llms.txt` / `AGENTS.md`.
- **Keeps the search index current** — if `<kb_dir>/_index.db` already exists (you opted in once with `dkb index` / `index_kb.py`), every refresh rebuilds it. The searcher does the same on its own before a query when `docs/` changed. A note-KB without an index stays lean; search is never forced on it.
- On first run drops a self-contained `update_kb.sh` into `<kb_dir>`. The agent's loop is then: **edit `docs/*.md` → run `./update_kb.sh`**. Never hand-edit `INDEX.md` — it is generated.

Idempotent: re-running on an unchanged KB stamps nothing and only rewrites the generated index files.

## Scripts inventory

| script | purpose |
|---|---|
| `ensure_env.py` | idempotent venv bootstrap (run once or on requirements change); shared venv runs on Python 3.11–3.14 and is rebuilt when on another interpreter. Accepts `--tier mineru` (isolated venv `<state>/mineru/venv`) and `--tier transcribe` (isolated venv `<state>/transcribe/venv` + pinned-model setup) for opt-in heavy installs. |
| `scout_corpus.py` | Phase 2 — classify corpus, emit `_scout.json`. `--enable-mineru` opt-in routes `image_only` PDFs through the mineru extractor. |
| `apply_overrides.py` | Phase 3.5 — deterministically patch `_scout.json` from `<kb_dir>/_overrides.json` (per-file `strategy`, structured `mineru` block, `popo` flag; nulls `action_required`). Validates config + post-apply scout, writes atomically. `--dry-run` / `--allow-unmatched`. |
| `extract_corpus.py` | Phase 4 batch dispatcher — runs the whole mechanical extract loop from `_scout.json` (strategy→extractor via `ensure_env.py`, writes `docs/*.md` + `_logs/errors.json`), idempotent by `source_sha256`, and prints one JSON summary with `needs_attention[]` (`needs_install` / `visual_transcription` / `dropped_pictures_residual`). With `DOC2KB_ALWAYS_POPO` (or per-file `popo:true`) routes each mineru doc through Popo as a non-fatal stage 2 (`popo[]`). Refuses to start (exit 2) on unresolved `action_required`. |
| `extract_pdf_pymupdf4llm.py` | text-layer PDF → Markdown; auto-extracts embedded images to `<kb_dir>/assets/` and rewires `picture intentionally omitted` placeholders. Page ranges parsed by a process pool (`DOC2KB_PDF_WORKERS`). pymupdf4llm OCR skips scans whose text layer lies under the page image; languages `DOC2KB_OCR_LANG` (default `rus+eng`), off with `DOC2KB_PDF_OCR=0`. |
| `extract_pdf_mineru.py` | **opt-in** VLM-grade PDF → Markdown via MinerU 4 (`standard` tier, run by `_mineru_driver.py` in tier venv); copies linked images to `<kb_dir>/assets/`, optionally caches raw mineru output under `<kb_dir>/_mineru/<doc_id>/vlm/` + source PDF for Popo. Supports `--pages 2,18-19,35` and `--patch-into <target.md>`. Requires `ensure_env.py --tier mineru`. |
| `extract_docx.py` | DOCX → Markdown via mammoth + markdownify; switches to pandoc when source contains OOXML math so formulas survive as LaTeX. |
| `extract_doc.py` | legacy binary `.doc` → Markdown via system-converter cascade (`soffice`/`libreoffice` or macOS `textutil` → `.docx` → full DOCX pipeline; `antiword` → plain text). Exits 2 with install hint when no converter is on PATH. |
| `extract_rtf.py` | RTF → Markdown via pandoc when available (tables/images/structure), else pure-Python `striprtf` fallback (plain text). Rewrites codepage escapes (`\ansicpg1251`, `\fcharset204`, DBCS…) as `\uN` before pandoc. |
| `extract_epub.py` | EPUB → Markdown via pandoc when available (OPF spine order, images, EPUB3 MathML → `$...$` LaTeX), else pure-Python `zip`+`markdownify` fallback. Records `book_title`/`book_authors` in frontmatter. |
| `extract_pptx.py` | PPTX → Markdown, preserves speaker notes; pictures at any group depth, charts as category × series tables (cached values), SmartArt node texts, OLE objects (preview image + link to embedded doc), equations as `$…$` LaTeX (shapes in `mc:AlternateContent`). |
| `_omml.py` | Office Math (OMML) → LaTeX for `extract_pptx.py`: fractions, scripts, radicals, delimiters, n-ary operators, functions, accents, matrices. |
| `extract_media.py` | audio/video → timed Markdown (`[mm:ss]` paragraphs in chapter / 5-min sections). Text from transcript subtitles, else speech-to-text via opt-in `transcribe` tier (`_asr.py`). Exit 2 → `needs_install` when ffmpeg or tier is missing. |
| `extract_subtitles.py` | standalone `.srt`/`.vtt`/`.ass`/`.ssa`/`.sbv`/`.lrc` → timed Markdown; cue numbers, timing, styling tags and auto-caption rolling duplicates dropped; cp1251/koi8-r detected. |
| `_media.py` | stdlib helpers shared by scout and both media extractors: extension sets, `ffprobe` summary, subtitle parsers, transcript-vs-translation choice, timed-body renderer. |
| `_mineru_driver.py` | **opt-in tier worker** (`<state>/mineru/venv`): sole caller of MinerU 4 SDK (`parse`, `setup`). |
| `_asr.py` | **opt-in tier worker** (`<state>/transcribe/venv`): whisper.cpp large-v3 `-mc 0` + silero VAD (fallbacks mlx-whisper → faster-whisper), GigaAM v3 Russian filler, Parakeet v3 fast profile, deterministic merge + `review.md`; `setup`, `check`. |
| `extract_ipynb.py` | Jupyter notebook (`.ipynb`) → Markdown; per-cell anchors, text outputs preserved, base64 images dropped. |
| `extract_md_txt.py` | normalize Markdown/text, encoding-aware. |
| `extract_html.py` | HTML → Markdown via trafilatura (boilerplate removal). |
| `extract_xml.py` | XML → Markdown/text via lxml; XHTML reuses HTML route, generic XML flattens to text blocks, malformed XML → raw-text passthrough. |
| `extract_xlsx.py` | XLSX → Markdown via openpyxl (read-only, `data_only`) through defusedxml in a resource-bounded child process (`DOC2KB_XLSX_TIMEOUT` 20s / `DOC2KB_XLSX_MAX_RSS_MB` 1024 MiB) with zip-bomb/XXE pre-checks, sparse rendering >64 cols, explicit `> **[truncated]**` markers. |
| `shard_doc.py` | Phase 4 shard sub-pass (`extract_corpus --shard`) — splits oversized docs (>24k tok) into `docs/<id>-<slug>/` folders (`_index.md` TOC + balanced per-chapter `NNN-*.md` parts) with verbatim self-check. |
| `normalize_md.py` | structural cleanup pass (idempotent, never summarizes). |
| `postprocess_popo.py` | **opt-in stage 2** — runs upstream opendatalab/MinerU-Popo over cached `_mineru/` outputs to rebuild document trees. |
| `bootstrap_popo.py` | **opt-in** auto-setup of Popo stage-2 env + ~16 GB model download (gated by `DOC2KB_POPO_AUTO`). |
| `token_count.py` | count tokens in an extracted `.md` file. |
| `index_kb.py` | Phase 4.5 — builds `_index.db` (SQLite FTS5/BM25, Snowball RU/EN), drops portable `_query.py` + `query.sh`/`query.cmd`, refreshes `AGENTS.md`. Pure stdlib + tiktoken. |
| `query_kb.py` | search engine: full ranked passages with `file:first-last`, exact-token phrases, RU word families, BM25 × coverage, multi-KB `fit`, auto-reindex, `_delegate` to newer installed copy, FTS5 + identical pure-Python BM25 fallback. Pure stdlib. |
| `kb_mcp.py` | MCP server (stdio, pure stdlib) exposing `search` and `list`. Registered via `dkb mcp install`. |
| `build_manifest.py` | Phase 5 — assemble `manifest.json`, `INDEX.md`, `llms.txt`, `AGENTS.md`. |
| `dkb.py` | **standalone CLI** — one-shot orchestrator chaining Phase 2→5, `query`, `upgrade`, `mcp`, `install`. Pure stdlib. |
| `update_kb.py` | **live KB** — incrementally stamp frontmatter on agent-authored `docs/*.md`, rebuild index & catalog, drop `update_kb.sh`. |
| `_common.py` | shared helpers imported by all extract scripts. |
| `_raster.py` | vector image → PNG for `save_image_safe()`: EMF/WMF (LibreOffice), SVG/PDF (PyMuPDF), EPS (Ghostscript). |
| `_embedded.py` | recursive embedded documents (OOXML `*/embeddings/*`, PDF attachments, OLE2 unwrap) with depth/size/count/time/cycle limits. |
