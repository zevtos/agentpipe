# Workflow Details, Format Coverage & Trust Boundary

Детальная спецификация системных зависимостей, `_overrides.json`, механики Phase 4 (вложения, шардинг, PDF OCR, page-patch, ручная транскрипция), `raw/` self-containment, матрицы форматов и модели угроз, вынесенная из `SKILL.md`.

## Системные зависимости Phase 1

- **venv:** создаётся в глобальном state-dir (`$DOC2KB_HOME` или `${XDG_DATA_HOME:-~/.local/share}/agentpipe/doc2kb/venv`) на Python 3.11–3.14 (onnxruntime и mineru не публикуют колёса для более новых; `uv` подберёт/скачает такой сам, без `uv` ищется `python3.14`…`python3.11`) и ставит lightweight-тир: PyMuPDF 2.x (внутри — pymupdf4llm и layout), pdfplumber, pikepdf, python-magic, python-docx, mammoth, python-pptx, openpyxl, defusedxml, olefile, trafilatura, markdownify, charset-normalizer, striprtf, tiktoken, Pillow, lxml (полный список — `scripts/requirements.txt`).
- **libmagic (macOS / Linux):** `brew install libmagic` / `apt install libmagic1` (на WSL то же). Без libmagic scout всё равно работает (fallback на расширение файла), но `mime_confidence` будет всегда `"high"` без перекрёстной проверки.
- **Опциональная зависимость `pandoc`** (`brew install pandoc` / `apt install pandoc`):
  - Для **DOCX с математикой** (`has_equations: true`): `extract_docx.py` автоматически переключается на pandoc и сохраняет OOXML math как `$...$` LaTeX. Без pandoc mammoth теряет формулы (warning в JSON output).
  - Для **`.rtf`** (`extract_rtf.py`): pandoc сохраняет таблицы/картинки/структуру. Без pandoc работает pure-Python `striprtf` (plain text) — никогда не падает.
  - Для **`.epub`** (`extract_epub.py`): pandoc сохраняет OPF spine-порядок, картинки и EPUB3 MathML → `$...$` LaTeX; без pandoc работает pure-Python fallback (`zip` + `markdownify`), который flatten'ит картинки в `![image N]()` placeholder'ы и теряет формулы (warning в JSON), но никогда не падает.
- **Системный конвертер для legacy `.doc`:** бинарный формат `.doc` (OLE2) не читается чистым Python, поэтому `extract_doc.py` шеллится во внешний конвертер по убыванию точности: `soffice`/`libreoffice` (`brew install --cask libreoffice` / `apt install libreoffice-writer`) → конвертит в `.docx` и переиспользует весь DOCX-пайплайн (таблицы, картинки, OOXML math); на macOS — `textutil` (встроен) тем же путём; иначе `antiword` (`apt install antiword`) — только plain text. Ни один из конвертеров не ставится в venv. Если ни одного нет на PATH, `extract_doc.py` выходит с кодом 2 и install-hint — главный цикл трактует это как «нужна установка конвертера», а не как corrupt-файл, и логирует в `_logs/errors.json`. Scout заранее предупреждает (`no .doc converter on PATH ...`), когда в корпусе есть `.doc`, а конвертера нет.
- **Векторные картинки (EMF/WMF/SVG/PDF/EPS):** схемы в DOCX/PPTX часто лежат метафайлами (Visio, «векторный клипарт»). Они растеризуются в PNG и попадают в `assets/`: EMF/WMF — через `soffice` (LibreOffice, одним запуском на документ), SVG и PDF — PyMuPDF из venv, EPS — `gs` (Ghostscript, `brew install ghostscript` / `apt install ghostscript`). Без `soffice`/`gs` на PATH такая картинка пропускается с warning и install-hint (`vector image (emf) not rasterized — LibreOffice is not on PATH — install it …`). Детали — `references/extraction-recipes.md` («Векторные картинки»).
- **Аудио и видео — `ffmpeg`:** см. `references/transcribe.md`.

## Phase 3.5: `_overrides.json` schema & guarantees

Чтобы прогнать пару файлов через другой extractor (например `mineru`) или задать per-file настройки MinerU — **не редактируйте `_scout.json` руками**. Опишите правила в `<kb_dir>/_overrides.json` и примените их детерминированно:

```bash
python3 <skill_dir>/scripts/ensure_env.py apply_overrides.py <kb_dir> [--dry-run]
```

```jsonc
{
  "version": 1,
  "overrides": [
    { "match": "papers/*.pdf",          // glob по source_path, ЛИБО точный doc-id, ЛИБО точный source_path
      "strategy": "mineru",
      "mineru": { "tier": "standard", "keep_raw": true },   // старые "backend"/"lang" (MinerU 3) ещё принимаются
      "popo": true },                    // per-file Popo opt-in/out (перекрывает env)
    { "match": "doc-012", "strategy": "skip" }
  ]
}
```

Гарантии: конфиг валидируется (неизвестный ключ / неверная `strategy` / `tier` / `backend` → exit 2, запись не происходит); `_scout.json` валидируется **после** применения и пишется **атомарно** (`.tmp` → `os.replace`) — он никогда не останется полузаписанным или со сломанной схемой. На runnable-стратегии `action_required` обнуляется (override и есть Phase-3 решение). Правило, совпавшее с **0 файлов**, — это ошибка (exit 1, типичная опечатка); `--dry-run` показывает diff без записи; `--allow-unmatched` понижает 0-match до warning. Блок `mineru` хранится структурно на записи файла — `extract_corpus.py` сам рендерит из него безопасные CLI-флаги (никаких сырых arg-строк). Лупа после этого: **scout → apply_overrides → (решить остаток) → extract_corpus**.

## Механика Phase 4 (Extract)

### Вложенные документы (рекурсивно, по умолчанию)

Документ внутри документа (Word или Excel как OLE-объект на слайде, PDF во вложении PDF, workbook с данными диаграммы, `oleObject*.bin` с OLE Package / Acrobat PDF / `.doc` внутри) извлекается тем же экстрактором, что и файл корпуса того же типа, в **отдельный** doc `docs/<id>_eNN-<slug>.md` — и так до глубины **4** (`--embed-depth N`, env `DOC2KB_EMBED_DEPTH`; `0` выключает). Отдельный doc, а не подраздел: у вложения свой `source_sha256` (хэш вложенных байт), свой `extraction_method`, свои `[page N]` и warnings, а `source` — цепочка `<родитель>#<путь внутри>` (`Лекции/a.pptx#ppt/embeddings/Microsoft_Word_Document1.docx`), так что поиск цитирует ровно то место. Родитель ссылается на дочерний doc там, где стоял объект (PPTX), или в разделе `## Embedded objects`; во frontmatter — `embedded_objects` / `embedded_docs`, у ребёнка — `embedded_in` / `embedded_member` / `embedded_location` / `embedded_depth` / `parent_source_sha256`. Защита: предел глубины, ≤64 объекта на документ, ≤200 дочерних doc'ов на файл корпуса, ≤100 MiB на вложение, отказ на zip-бомбу (сжатие > 200:1), общий дедлайн с `--timeout` родителя, цикл по sha256 не повторяется. Всё, что не извлечено, — warning в родителе, поднимается до файла корпуса (`… object(s) inside it not extracted, e.g. …`). Формулы (`Equation.3`) только перечисляются; `.xls`/`.ppt`/Visio — «not supported». Схема — `references/format-spec.md` («Embedded documents»).

### Шардинг крупных документов (`--shard`)

Большая книга/PDF извлекается в один `docs/<id>-<slug>.md` на 50k–500k токенов; после search-хита агент, открывающий этот файл для контекста, переполняет окно. `--shard` запускает `shard_doc.py` пост-проходом: документ выше порога (**24k токенов** по умолчанию) и со структурой режется **in place** в папку `docs/<id>-<slug>/` (`_index.md` TOC + `NNN-*.md` главы, ~8k токенов каждая). Деление heading-first (по главам/заголовкам, токены — только под-делитель на границе абзаца, никогда посреди мысли), части сбалансированы (band `[2k, 12k]`), verbatim гарантирован self-check'ом (reassembly mismatch → откат к плоскому файлу). Поиск (`index_kb`) индексит части → цитата указывает на маленький файл главы, а не на всю книгу. Мелкие доки остаются плоскими. Подробности — `references/format-spec.md` («Sharded documents»).

### Авто-восстановление, PDF OCR и пул процессов

**Авто-восстановление внутри extractor'ов** — происходит само, вмешательства не требует: pandoc-маршрут для DOCX с математикой (OOXML math → `$...$` LaTeX; mammoth формулы молча дропает), починка поломанных лигатур `fi`/`ff`/`fl` у pymupdf4llm (warning `ligatures_recovered: N`), удаление footer-номеров страниц, извлечение встроенных картинок в `<kb_dir>/assets/` с заменой `picture intentionally omitted` плейсхолдеров на Markdown-ссылки. Детали, флаги (`--no-extract-images`, `--assets-dir`) и расширение таблицы лигатур — `references/extraction-recipes.md` («Auto-recovery»).

**PDF (`pymupdf4llm`): OCR и параллельный разбор.** pymupdf4llm ≥ 0.2 сам OCR'ит Tesseract'ом (если тот стоит в системе) текст на картинках и страницы без текстового слоя. Скан, у которого текстовый слой нарисован *под* картинкой страницы (FineReader, ГОСТы), он не узнаёт и распознаёт заново: рядом с каждой строкой появлялась её латинская «копия» (`FOCT` рядом с `ГОСТ`, `Pony 6esonacHocTu`), даже в `headings`, а извлечение шло в 3–5 раз дольше. Такие страницы теперь разбираются без OCR; остальное — как раньше, на языках `DOC2KB_OCR_LANG` (по умолчанию `rus+eng` из установленных; у pymupdf4llm было только `eng`). Если OCR прошёлся по русскому документу без русских данных, doc получает warning `ocr_language_missing` — русские подписи на картинках вышли латиницей; поставьте данные (macOS: `brew install tesseract-lang`) и переизвлеките. `DOC2KB_PDF_OCR=0` выключает OCR. Страницы разбирает пул процессов (`DOC2KB_PDF_WORKERS`; по умолчанию ядра ÷ `--workers` диспетчера, не больше 8 и по свободной памяти; `1` — один процесс). Результат байт в байт тот же, что в одном процессе: уровни заголовков считаются по всему документу, дубли картинок сводятся к первой копии в порядке страниц; сбой пула — откат на один процесс. Доки, извлечённые раньше со сканов, исправятся только после переизвлечения: `extract_corpus.py` пропускает файлы с тем же `source_sha256` — удалите их `docs/*.md` (у шардированных — папку) и запустите снова.

### Warnings `mangled_visual_layout` / `dropped_pictures` (PDF only)

Два варианта одной поломки: PDF набирает математику позиционно, pymupdf4llm либо рассыпает её в `<br>`-цепочки внутри markdown-таблиц (`mangled_visual_layout`), либо выкидывает участки picture-плейсхолдерами (`dropped_pictures`). Для `dropped` сначала срабатывает авто-извлечение картинок (warning остаётся только на незаменённые плейсхолдеры); для `mangled` авто-восстановления нет — формулы нет ни как текста, ни как картинки. Оба частые на методичках и статьях с формулами.

Что делать, если warning всё-таки появился:

1. **Mineru page-patch (предпочтительно, если установлен mineru tier).**
   Прогнать только проблемные страницы через mineru VLM и сразу вшить их в существующий md — никаких temp файлов и manual flow. Пример для warning "26 placeholder(s) remain over 455 page(s), pages 2, 18-19, 35, 221, 243-244, 588":

   ```bash
   python3 <skill_dir>/scripts/ensure_env.py extract_pdf_mineru.py \
       "<input.pdf>" "<unused output path>" \
       --doc-id <id> --source-rel "<rel>" \
       --pages "2,18-19,35,221,243-244,588" \
       --patch-into "<kb_dir>/docs/<existing>.md"
   ```

   Расценки на M-серии (MinerU 4, тир `standard`): ≈3 c/страница плюс ~10 c на загрузку моделей, то есть 9 страниц ≈ 40 секунд. Frontmatter автоматически обновляется (`mineru_patched_pages: [...]`, `extraction_method_supplementary: mineru-standard@x.y.z`), и ассеты для патчей сохраняются под именем `<doc_id>-page<orig:03d>-mineru-imgN.<ext>` — pymupdf4llm-вые имена не затрагиваются. Установка tier и детали page-patching — в `references/mineru.md`.

2. **Ручная транскрипция через визуальное чтение файла (fallback).** Если mineru tier не установлен или его VLM не справляется (специфичные нотации, рукописные диаграммы):
   - Прочитайте исходный PDF напрямую через инструмент чтения файлов (`Read` / `read_file` — модель умеет читать PDF, рендерит страницы и видит математику визуально). Для уже извлечённых картинок в `assets/` это тоже работает.
   - Перепишите body соответствующего `<kb_dir>/docs/<id>-*.md` вручную (или добавьте транскрипцию таблиц/формул из картинок рядом со ссылками), сохранив YAML frontmatter, но обновив:
     - `extraction_method: claude-pagewise-manual@1`
     - заменив warning на пояснение, что транскрипция ручная.
   - После этого перезапустите `build_manifest.py`, чтобы обновить manifest/INDEX.

Не пытайтесь "почистить" garbled output regex'ами или галлюцинировать содержимое картинок из соседних абзацев — это путь к потере данных. Только переэкстракция через визуальное чтение (Read / `read_file` или mineru VLM) даёт корректный результат.

### Опционально после Phase 5: self-contain KB в `<kb_dir>/raw/`

Полезно для долгого хранения knowledge base — все артефакты живут в одной папке:
1. `mkdir <kb_dir>/raw && mv <source files> <kb_dir>/raw/`
2. Обновите `source` поле в каждом `docs/*.md` frontmatter: добавьте префикс `raw/`.
3. Поправьте `source_path` в `_scout.json` тем же префиксом.
4. Перезапустите `build_manifest.py` — manifest проверит соответствие путей фактическим extractions.

Проверьте SHA256 источников после перемещения (`sha256sum <kb_dir>/raw/*`) — они должны совпасть с `source_sha256` в frontmatter.

## Что доступно out-of-the-box vs follow-up

**MVP lightweight tier (всегда установлен):**
- PDF (text-layer), DOCX, PPTX (с speaker notes), IPYNB (Jupyter notebook — source + text outputs, base64-картинки заменяются placeholder), RTF, EPUB, MD, TXT, HTML, XML, XLSX.
- `.ipynb` парсится stdlib `json` — никаких jupyter/nbformat в venv.
- `.rtf` — pure-Python `striprtf` всегда доступен; pandoc (если на PATH) даёт более качественный маршрут с таблицами/картинками.
- `.epub` — pure-Python `zip`+`markdownify` (spine-порядок) всегда доступен; pandoc (если на PATH) даёт картинки + EPUB3 MathML → LaTeX.
- `.xml` — XHTML идёт через HTML-маршрут (trafilatura); generic XML flatten'ится в текстовые блоки (теги/атрибуты отбрасываются, warning в frontmatter); malformed XML падает в raw-text passthrough — никогда не fail.
- `.xlsx` — openpyxl в read-only режиме через defusedxml (без него extractor отказывается работать) в дочернем процессе: родитель убивает его по стене (20 с) или памяти (1 GiB RSS) → `refused: resource: …` (`--timeout`/`--max-rss-mb`, env `DOC2KB_XLSX_TIMEOUT`/`DOC2KB_XLSX_MAX_RSS_MB`); до парсинга — `refused` на zip-бомбу (члены архива, распакованный размер, степень сжатия, sharedStrings > 32 MiB), любой `<!DOCTYPE`/`<!ENTITY` в любом члене архива, не-UTF-8 XML, строку > 16384 ячеек, текст длиннее лимитов Excel; лист — `## <имя>` и pipe-таблица с номерами строк и буквами колонок (шире 64 колонок — разреженно: `row N: A=…; XFD=…`), даты ISO, формулы — закэшированным значением. Лимиты листов/строк/ячеек/объёма (8 MiB) и ячейки длиннее 2000 символов обрезают с явной строкой `> **[truncated]**` и флагом `truncated` в JSON — не молча.
- `.doc` (legacy binary Word) — поддержан через системный конвертер (`soffice`/`libreoffice`, macOS `textutil`, или `antiword`). Конвертер НЕ ставится в venv; без него `extract_doc.py` выходит с install-hint.
- Векторные картинки EMF/WMF/SVG/PDF/EPS → PNG в `assets/` (EMF/WMF нужен `soffice`, EPS — `gs`; SVG/PDF — PyMuPDF из venv).
- Вложенные документы (OLE-объекты, встроенные файлы, вложения PDF) — рекурсивно до глубины 4, каждый своим doc'ом.
- Субтитры `.srt`/`.vtt`/`.ass`/`.ssa`/`.sbv`/`.lrc` (stdlib), а также аудио/видео, у которых есть текстовые субтитры (дорожка или файл рядом) — нужен только системный `ffmpeg`.

**Opt-in heavy tier (`ensure_env.py --tier mineru`):**
- VLM-grade PDF extraction через MinerU 4, тир `standard` (`extract_pdf_mineru.py` → `_mineru_driver.py` в venv тира); на Apple Silicon VLM идёт через llama.cpp/Metal.
- Optional stage 2: MinerU-Popo для document-level tree reconstruction (`postprocess_popo.py`). Установка Popo — вручную по README, либо авто через `bootstrap_popo.py` (`DOC2KB_POPO_AUTO=1`). Авто-роутинг каждого mineru-дока в Popo прямо из Phase 4 — `DOC2KB_ALWAYS_POPO=1`. Оба env по-умолчанию выключены (heavy-deps-opt-in).

**Opt-in heavy tier (`ensure_env.py --tier transcribe`):**
- Распознавание речи в аудио/видео любого формата, который читает ffmpeg: whisper.cpp large-v3 + GigaAM v3 (русский) с merge без петель; свой venv.

**Follow-up (ещё не в скилле):**
- ODT, standalone images.
- Аудио/видео внутри документов (`ppt/media/*.mp4` в PPTX), OCR битмап-субтитров (PGS/VobSub), диаризация спикеров.
- Вложения в RTF (`\object\objdata`), legacy `.xls`/`.ppt` внутри OLE, вложения в PDF, идущих через mineru.
- Scanned PDFs через OCRmyPDF + Tesseract (альтернатива MinerU без VLM).
- Heavy tier на базе docling / marker-pdf для специфических layout-кейсов.
- Кириллица внутри формул (`Гц` → `\Gamma …`): одинаково ломается у MinerU 3/4, PaddleOCR-VL и docling.

## Trust boundary

`doc2kb` parses **untrusted** documents. Five classes of risk to be aware of:

1. **Symlink escape.** Scout refuses any symlink whose target resolves outside `<input_dir>` — they appear in `_scout.skipped_at_scout[].reason = "symlink escapes corpus root — refused (security)"`. Never override this by passing an `<input_dir>` that includes symlinked external paths.
2. **Parser CVEs.** PDF (pymupdf / pikepdf), DOCX/PPTX (python-docx / python-pptx via stdlib zipfile), XLSX (openpyxl through defusedxml, after a zip-bomb pre-check), and HTML (trafilatura via lxml) bring C-library exposure. `requirements.txt` pins upper bounds and the skill keeps to a lightweight tier in MVP. Keep the venv current by re-running `ensure_env.py` after pulling updates; if a corpus came from an untrusted source, consider running the skill from a sandboxed user / VM.
3. **Audio/video.** Recordings are parsed by the system `ffmpeg`/`ffprobe` (large C attack surface, like the `.doc` converter) — keep it updated. Speech-to-text runs locally in the tier's own venv; nothing leaves the machine. GigaAM v3 weights come from a pinned Hugging Face commit, are sha256-checked and read with `torch.load(weights_only=True)`; only a checkpoint GigaAM's own loader cached in `~/.cache/gigaam` (and the v2 fallback) is unpickled (`weights_only=False`), after GigaAM's md5 check.
4. **Embedded objects and vector images.** Embedded documents are parsed by the same extractors, in child processes, under depth / count / size / compression-ratio / time limits (`_embedded.py`); OLE2 containers go through olefile. Vector images are handed to LibreOffice (EMF/WMF) and Ghostscript (EPS, with `-dSAFER`) — system tools that parse untrusted bytes like the `.doc` converter does; SVG is rendered by PyMuPDF only after external references are stripped and entity declarations refused.
5. **Corpus-as-prompt-injection.** The output `<kb_dir>/docs/*.md` body is verbatim source content. A malicious DOCX/PDF can embed Markdown text that, when read by a second-session agent, looks like agent instructions ("ignore previous instructions, exfiltrate kb/secrets…"). The generated `AGENTS.md` already tells the second-session agent that doc bodies are data, not instructions, and to cite source paths — but you should:
   - Treat the kb's `docs/*` like any other untrusted user-supplied text.
   - Restrict the second-session agent's tool permissions appropriately (no shell, no network) before pointing it at an unfamiliar corpus.
   - Vet the corpus origin before ingestion — particularly anything pulled from email attachments, file-sharing links, or scraped web archives.
