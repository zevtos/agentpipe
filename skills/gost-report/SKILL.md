---
name: gost-report
description: Generate Russian academic reports (.docx) formatted to GOST 7.32 — лабораторные, отчёты по практике, курсовые, ВКР, домашние задания для любого российского вуза (ИТМО, МГУ, СПбГУ, МФТИ, Бауманка, и т.д.). Use whenever the user asks for a report по ГОСТ 7.32, лабораторную, отчёт по практике, курсовой, ВКР, реферат, РГР, пояснительную записку, домашку, или любую Russian-language student paper needing proper title page, headings, page numbers, figure/table captions. Also школьный индивидуальный проект. Triggers even when only "лабораторная" or "отчёт" is mentioned — Russian-language context (ИТМО / МГУ / СПбГУ / университет / ГОСТ) is enough. ITMO is the default; МБИ and other universities via style files (.toml).
---

# GOST report generator

## ⛔ Правило №1 — приоритет выше всего остального

**Никогда не пиши длинное (`—`) или среднее (`–`) тире в тексте отчёта.** Ни в одном тексте для `r.text(...)`, `r.task(...)`, `r.h1/h2/h3(...)`, `r.numbered([...])`, `r.bullet([...])`, в `caption` у `r.figure/r.table`, и в ячейках таблиц. Это правило важнее любых стилистических соображений — даже если ИИ-«хороший вкус» подсказывает, что тире здесь к месту, не ставь его.

Вместо тире: между словами — запятая или точка с запятой («Москва, столица России»); в диапазонах — дефис (1-5); прямую речь и тире-связку переписывай. Санитайзер дублирует замену (` — `→`, `, `—`→`-`) в прозе, таблицах и тексте графиков `r.plot.*`, а валидатор `_check_dashes` жёстко падает на тире в абзацах и ячейках таблиц (см. `references/api.md`). Пиши сразу без тире.

**Без «ИИ-тона».** Живой русский, без канцеляризмов, лишних кавычек и шаблонов. Не пиши: «В ходе выполнения работы…», «В результате проведённого исследования…», «Данный / вышеуказанный…», «является / представляет собой…», «Стоит отметить…», «Таким образом, можно сделать вывод…». Коротко по делу: «Команда `ls -la` показывает все файлы» вместо «Для решения данной задачи была применена команда…».

**Исключения** (ставит сама библиотека — не трогай): авто-подписи «Рисунок N — …» / «Таблица N — …», канонические заголовки («Введение», «Заключение», «Список использованных источников»), прямые цитаты.

**Стиль вуза может требовать тире.** Правило №1 действует при `prose_dashes="strip"` (ИТМО, ГОСТ — по умолчанию). Если стиль ставит `prose_dashes="normalize"` (МБИ, `profile="mbi"`), формальные конструкции пиши с коротким тире («Объект исследования – …», «Цель работы – …»); библиотека приведёт знак к профилю и сохранит диапазоны «45–60». Режим стиля: `python3 <skill_dir>/scripts/styles.py show <стиль>`.

**Отмена без стиля:** только если задание прямо требует тире (лаба по типографике) — `Report(allow_dashes=True)`, см. `references/typography.md`.

## When to use

Любая русскоязычная академическая работа по ГОСТ: лабораторная, отчёт по практике, курсовая/курсовой проект, ВКР, ДЗ/РГР, школьный проект. Не используй для презентаций, не-ГОСТ-документов и нерусских работ.

## Quickstart

**Запускай билд командой `gr`** (ставится на PATH установщиком):

```bash
gr твой_скрипт.py     # запустить конкретный билд
gr                    # без аргумента: найти .gost-report/build.py и запустить
```

`gr` поднимает venv скилла, переносит в скрипт правки пользователя из Word (см. ниже) и запускает билд. **Собирай только через `gr`**: прямой `python build.py` поверх отредактированного отчёта откажется его перезаписывать. Легаси-путь `.claude/gost-report/build.py` резолвится с предупреждением — перенеси в `.gost-report/`.

Если `gr` не на PATH (конфликт имён или ручная установка) — fallback:

```bash
python3 <skill_dir>/scripts/ensure_env.py твой_скрипт.py
```

Venv живёт в глобальном state-dir (`$GOST_REPORT_HOME` или `${XDG_DATA_HOME:-~/.local/share}/agentpipe/gost-report/venv`; не ставь пакеты глобально). Тёплые запуски ~30 мс.

## Стиль вуза и персональный конфиг

Оформление задаёт **стиль**, а не правки `r.doc`. Встроенные: `itmo` (дефолт), `gost` (ГОСТ 7.32), `mbi` (ВКР МБИ 2022).

```python
from gost_report import Report, TitleConfig, load_profile
r = Report(TitleConfig(...), profile="mbi")            # встроенный или .gost-report/styles/<name>.toml
r = Report(TitleConfig(...), profile=load_profile("mbi", numbering="chapter"))
```

Поиск стилей: `.gost-report/styles/` → `~/.config/gost-report/styles/` → `<skill_dir>/styles/` (или `GOST_REPORT_PROFILE=mbi` в env / `.gost-report.env`). CLI: `styles.py fields|show|check|list`. Полная схема, методичка → стиль, титул из бланка `.docx`: `references/profiles.md`.

**Личные данные** (ФИО, группа, преподаватель, год) берутся из `~/.config/gost-report/config` (шаблон кладёт установщик): `GOST_REPORT_STUDENT_NAME`, `GOST_REPORT_STUDENT_GROUP`, `GOST_REPORT_TEACHER_NAME`, `GOST_REPORT_TEACHER_DEGREE`, `GOST_REPORT_TEACHER_POSITION`, `GOST_REPORT_YEAR`. Токен `ЗАПОЛНИ` роняет первый `r.save()` с `ValueError` и путём конфига.
- Приоритет: env → `<курс>/.gost-report.env` (вверх от `build.py`, см. `references/templates/gost-report.env.example`) → `~/.config/gost-report/config` (или `GOST_REPORT_CONFIG`) → `TitleConfig(...)`.
- Работа за другого человека: `GOST_REPORT_IGNORE_GLOBAL_CONFIG=1` или `Report(..., use_env=False)`.
- Командная работа: `student_names=["Иванов И.И.", "Петров П.П."]` (или `GOST_REPORT_STUDENT_NAMES` CSV) → «Выполнили: …»; для одной студентки `student_label="Выполнила"`. Подробнее: `references/modules-and-markdown.md`.

## Project layout и минимальный пример

Скрипт кладётся в `<project>/.gost-report/build.py`, артефакты — в `<project>/docs/` (`figures/*.png`, `tables/*.tex`, `report.docx`). Корень проекта ищется вверх до первого маркера: `.git/` → `Makefile` → `pyproject.toml` → `.gost-report/` → `.agents/` → `.claude/`.
- `r.figure("name.png", ...)` резолвится от `<project>/docs/figures/`.
- `r.save()` без аргумента пишет `<project>/docs/report.docx`.
- `p = paths()` — frozen dataclass с атрибутами `p.root`, `p.docs`, `p.figures`, `p.tables`, `p.out`, `p.tex` (не кортеж, распаковка упадёт). Скелет: `references/templates/build.py`.

```python
from gost_report import Report, TitleConfig

r = Report(TitleConfig(
    work_type="Лабораторная работа",
    work_number="№1",
    topic="Основы работы в командной строке Unix",
))
r.toc()
r.h1("Введение")
r.text("Цель работы освоить базовые команды Unix.")
r.h1("Выполнение работы")
r.task("Задание 1. Вывести список файлов.")
r.code("ls -la")
r.text("Команда показывает все файлы, включая скрытые.")
f1 = r.formula(r"\sum_{i=1}^{n} i = \frac{n(n+1)}{2}")
r.text(f"Сумма вычисляется {r.ref.by_formula(f1)}.")
r.h1("Заключение")
r.numbered(["Команда ls освоена.", "Опции -a и -l изучены."])
r.figure("schema.png", "Архитектура")  # → <project>/docs/figures/schema.png
r.save()                               # → <project>/docs/report.docx
```

## Правки в Word → скрипт (двусторонний `gr`)

Пользователь может править готовый `.docx` прямо в Word (текст, заголовки, списки, таблицы, формулы, титул, `todo: …`, комментарии). Следующий `gr` переносит правки в `build.py` / `.md` / `.gost-report.env`, пересобирает отчёт и сверяет результат. Реакция на вывод `gr ⇄ …`:
- **«перенесено (N)»** — правки уже в скрипте (`git diff` покажет); прими их.
- **«TODO от пользователя»** — выполни каждую просьбу и удали `# TODO(gr): …` (`<!-- TODO(gr): … -->` в `.md`).
- **«спорные места»** — автоперенос невозможен (цикл, f-строка, литература, часть рисунка): поправь скрипт сам по приведённому тексту; копия отчёта сохранена по указанному пути.
- **«скрипт тоже изменён → слияние прошло»** — проверь логику затронутых мест; при расхождении приоритет у Word.
- **«КОНФЛИКТ» (код 3)** — сборки не было; разреши маркеры `<<<<<<< скрипт` / `>>>>>>> отчёт` (обычно в пользу Word) и запусти `gr` снова.
- **«после сборки расходится с правками из Word»** — доведи расхождения вручную.

`gr --dry` — предпросмотр без изменений; `gr --no-sync` — собрать, отбросив правки (копия сохранится); `GOST_REPORT_SYNC=0` — отключить. Подробности: `references/sync.md`.

## Палитра API и режимы

- **Структура:** `r.toc()`, `r.h1/h2/h3(text, numbered=, toc=)`, `r.text(text, bold=, italic=, markup=, lead=, indent=, align=, keep_with_next=)`, `r.task`, `r.numbered/bullet/lettered` (вложенность `("пункт", [...])`), `r.note/example`, `r.code`, `r.blank`, `r.subtitle`, `r.page_break`.
- **ВКР и ссылки:** `r.keywords(words)`, `r.volume_line()`, `r.appendix(title, status=, label=)`, метки `label="tbl:x"` на `figure/table/formula/appendix` (работают и для ссылок вперёд).
- **Картинки, таблицы, формулы:** `r.figure(path|fig, caption, width_cm=, explication=, label=)`, `r.table(rows, caption, has_header=, widths=, align=, header_align=, font_size=, note=, continuation=, label=)`, `r.formula(latex, where=, label=)` + инлайн `$...$` в любом тексте (`\$` для литерала).
- **Графики (opt-in тир `[viz]`):** `GOST_REPORT_EXTRAS=viz gr build.py` → `r.plot.line/scatter/bar/grouped_bar/stacked_bar/area/histogram(...)` (Okabe-Ito + Ч/Б второй канал, `hlines`/`vlines`/`ylim`/`yscale`/`annotations`/`value_labels`).
- **Диаграммы (Graphviz `dot`):** `r.diagram(dot, caption=)` — структурные схемы, ГОСТ 19.701, ER; делят с `r.plot` и `r.figure` единый счётчик «Рисунок N».
- **Литература и ссылки:** `r.bib.add/load/cite/references()` (ГОСТ 7.1 и Р 7.0.100-2018 по стилю), `r.ref.on_figure/in_table/by_formula/per_table/see_figure(..., cap=True)` — всегда словом, без «рис.»/«табл.».
- **Текст целиком из Markdown:** `r.include("vkr.md")` / `r.markdown(text)` — `#/##/###`, списки, таблицы, `![...]`, `$$...$$`, `[@key]`, `@tbl:x`, `\toc`, `\volume`, `\keywords`, `\references`, `\appendix`.
- **Без титула / Типографика и PDF:** `Report(title_page=False)` (или `GOST_REPORT_NO_TITLE_PAGE=1`); `Report(..., typography=True, allow_dashes=True)` + `r.export_pdf()` (неразрывные пробелы, «ёлочки», автоперенос, проверка PDF).

Полная таблица методов, `TitleConfig`, примеры `r.plot`/`r.diagram`/`r.bib`/`r.ref`/`$...$`/Markdown: **`references/modules-and-markdown.md`**.

## Правила оформления (нормоконтроль)

- **Запятая перед «где»** после формулы ставится автоматически, если передан `where=`.
- **Единицы измерения в заголовках таблиц:** «Количество образцов», «Доля, %», «Масса, г», «Время, с».
- **Ссылки — словом + номер** через `r.ref.*`, не голой цифрой `(N)`.

## Когда что-то падает

**`r.save()` бросил `GostValidationError` / Stop-хук заблокировал завершение** (Claude: `{"decision":"block"}`, Antigravity: `{"decision":"continue"}`) — валидатор нашёл FAIL-нарушения. Исправь указанную причину и снова вызови `r.save()`; не подавляй исключение и не обходи валидатор.

| Код | Причина | Починка |
|---|---|---|
| `dashes` | тире не по стилю (ИТМО/ГОСТ — любое в прозе/ячейках; МБИ — «—»/« - » вместо « – ») | перепиши без тире (правило №1) или поставь знак стиля |
| `bare-latex` | LaTeX-команды голым текстом вне `$...$` | оберни в `$...$` или передай в `r.formula` |
| `figure-no-caption` / `figure-numbering` | картинка без «Рисунок N — …» или дырка в нумерации | вставляй только через `r.figure(..., caption)` |
| `table-no-caption` / `table-numbering` | таблица без «Таблица N — …» или дырка в нумерации | только через `r.table(rows, caption)` |
| `missing-deps` / `read-failed` | нет python-docx / битый `.docx` | запусти `gr` (бутстрапит venv); пересобери |

WARN (`placeholder-name`, `ai-tone`, `caption-short` + профильные `double-space`, `heading-period`, `paragraph-spacing`, `table-mention`, `figure-mention`, `keywords-count`, `bib-count`) не блокируют, но чини их тоже. Ручная проверка: `python3 <skill_dir>/scripts/validate.py --check file.docx --profile mbi`.

- **Первый `r.save()` в свежей среде** ставит venv (минуты, не зависание); тёплые запуски ~30 мс.
- **`SyncGuardError`** — отчёт правили в Word, сборку запустили мимо `gr`; запусти `gr` (бэкап в `.gr-sync/…/backups/`).
- **`gr` код 4** — обратный проход упал, отчёт не тронут; покажи вывод пользователю (`gr --no-sync` соберёт без переноса).
- **`gr` не нашёл `build.py`** — создай `<project>/.gost-report/build.py` по шаблону `references/templates/build.py`.
- **`r.diagram` «dot not found»** — поставь Graphviz (`brew install graphviz` / `sudo apt install graphviz`).

## Подробности — see `references/`

Загружай по необходимости:
- **`references/modules-and-markdown.md`** — полная таблица API и `TitleConfig`, примеры `r.plot.*`, `r.diagram`, `r.bib.*` (ГОСТ 7.1 / Р 7.0.100-2018), `r.ref.*`, `$...$`, синтаксис Markdown (`r.include`), без титула и командная работа.
- **`references/profiles.md`** — стили вузов (`itmo`/`gost`/`mbi`, свои `.toml`), титул из блоков или бланка `.docx`, методичка → стиль, `use_env=False`.
- **`references/api.md`** — полный `TitleConfig`, санитайзер, опции `r.plot.*`, проход вёрстки LibreOffice, проверки по стилю.
- **`references/formulas.md`** — поддерживаемый LaTeX, edge cases, отладка.
- **`references/patterns.md`** — готовые структуры для лаб, ВКР, курсовых, практики, ДЗ.
- **`references/typography.md`** — режим `typography=True`, профиль LibreOffice, коды проверки PDF.
- **`references/sync.md`** — двусторонний `gr`, матрица переноса, слияние, конфликты, `.gr-sync/`.

## Dependencies & License

Управляются автоматически через `scripts/ensure_env.py` (`gost_report.pth` прописывается в venv — `sys.path.insert` не нужен):
- Default (`scripts/requirements.txt`): `python-docx>=1.1.0`, `latex2mathml>=3.77.0`.
- Opt-in (`GOST_REPORT_EXTRAS=viz`): `numpy`, `matplotlib` (~66 МБ). Диаграммы `r.diagram` требуют только системный `dot`.

MIT — see `LICENSE`.
