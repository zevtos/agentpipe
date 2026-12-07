---
name: gost-report
description: Generate Russian academic reports (.docx) formatted to GOST 7.32 — лабораторные, отчёты по практике, курсовые, ВКР, домашние задания для любого российского вуза (ИТМО, МГУ, СПбГУ, МФТИ, Бауманка, и т.д.). Use whenever the user asks for a report по ГОСТ 7.32, лабораторную, отчёт по практике, курсовой, ВКР, реферат, РГР, пояснительную записку, домашку, или любую Russian-language student paper needing proper title page, headings, page numbers, figure/table captions. Also школьный индивидуальный проект. Triggers even when only "лабораторная" or "отчёт" is mentioned — Russian-language context (ИТМО / МГУ / СПбГУ / университет / ГОСТ) is enough. ITMO is the default; МБИ and other universities via style files (.toml).
---

# GOST report generator

## ⛔ Правило №1 — приоритет выше всего остального

**Никогда не пиши длинное (`—`) или среднее (`–`) тире в тексте отчёта.** Ни в одном тексте, который ты передаёшь в `r.text(...)`, `r.task(...)`, `r.h1/h2/h3(...)`, `r.numbered([...])`, `r.bullet([...])`, в `caption` у `r.figure/r.table`, и в ячейках таблиц. Это правило важнее любых стилистических соображений — даже если ИИ-«хороший вкус» подсказывает, что тире здесь к месту, не ставь его.

Вместо тире: между словами — запятая или точка с запятой («Москва, столица России»); в диапазонах — дефис (1-5); прямую речь и тире-связку переписывай. Санитайзер дублирует замену (` — `→`, `, `—`→`-`), но пиши сразу без тире. Авто-санитайз покрывает прозу, ячейки таблиц **и** текст графиков `r.plot.*` (легенда `labels=`, `xlabel`/`ylabel`, `label` опорных линий, `text` аннотаций) — он запекается в PNG, поэтому чистится у источника. Валидатор `_check_dashes` дополнительно сканирует ячейки таблиц и жёстко падает на тире в них (см. `references/api.md`).

**Без «ИИ-тона».** Живой русский, без канцеляризмов, лишних кавычек и шаблонов. Не пиши: «В ходе выполнения работы…», «В результате проведённого исследования…», «Данный / вышеуказанный…», «является / представляет собой…», «Стоит отметить…», «Таким образом, можно сделать вывод…». Коротко по делу: «Команда `ls -la` показывает все файлы» вместо «Для решения данной задачи была применена команда…».

**Исключения** (тут тире и формулировки ставит сама библиотека — не трогай): авто-подписи «Рисунок N — …» / «Таблица N — …» (твой `caption` уже очищен), канонические заголовки («Введение», «Заключение», «Список использованных источников»), прямые цитаты.

**Стиль вуза может требовать тире.** Правило №1 действует для стилей, которые убирают тире из прозы (`prose_dashes="strip"`: ИТМО и ГОСТ, по умолчанию). Если положение вуза само требует тире, его стиль ставит `prose_dashes="normalize"` (МБИ, `profile="mbi"`): формальные конструкции жанра пиши с коротким тире («Объект исследования – …», «Цель работы – …»), библиотека сама приведёт « - » и « — » к знаку профиля и сохранит диапазоны «45–60». Остальные тире в прозе всё равно убирай перестройкой фразы. Режим стиля: `python3 <skill_dir>/scripts/styles.py show <стиль>`.

**Отмена правила №1 без стиля:** задание прямо требует тире (лабораторная по типографике). Тогда `Report(allow_dashes=True)`, см. раздел «Типографика и PDF». Монкипатч санитайзера не нужен.

## When to use

Любая русскоязычная академическая работа по ГОСТ: лабораторная, отчёт по практике, курсовая/курсовой проект, ВКР, домашнее задание/РГР. Не используй для презентаций, не-ГОСТ-документов, нерусских работ.

## Quickstart

**Запускай билд командой `gr`** (ставится на PATH установщиком вместе со скиллом):

```bash
gr твой_скрипт.py     # запустить конкретный билд
gr                    # без аргумента: найти .gost-report/build.py и запустить
```

`gr` сам поднимает venv скилла (бутстрап + изоляция зависимостей) и выполняет билд. Без аргумента ищет дефолтный билд `.gost-report/build.py` (обходя дерево вверх от текущей папки) — именно туда рекомендуется класть build-скрипт. Легаси-путь `.claude/gost-report/build.py` ещё резолвится (с предупреждением об устаревании) — перенеси скрипт в `.gost-report/`.

Если `gr` не на PATH (установщик пропустил из-за конфликта имён, либо ручная установка) — fallback на длинную форму:

```bash
python3 <skill_dir>/scripts/ensure_env.py твой_скрипт.py
```

(Скилл управляет своим venv в глобальном state-dir вне кода: ADR-008 — `$GOST_REPORT_HOME` или `${XDG_DATA_HOME:-~/.local/share}/agentpipe/gost-report/venv`. Не запускай `pip install` глобально. Тёплые запуски ~30 мс.)

## Стиль вуза: как класс документа в LaTeX

Оформление (поля, кегли, заголовки, подписи, таблицы, списки, тире, переносы, неразрывные пробелы, титул, список источников, правила проверки) задаёт **стиль**, а не код в build.py. Встроенные: `itmo` (по умолчанию), `gost` (чистый ГОСТ 7.32), `mbi` (Положение о ВКР МБИ 2022, с титулом по его прил. 11).

```python
from gost_report import Report, TitleConfig, load_profile

r = Report(TitleConfig(...), profile="mbi")                 # встроенный стиль
r = Report(TitleConfig(...), profile="vkr")                 # .gost-report/styles/vkr.toml
r = Report(TitleConfig(...), profile=load_profile("mbi", numbering="chapter"))
```

Другой вуз или отличия от встроенного стиля — файл стиля, без правки `r.doc` и без подкласса `Report`:

```toml
# <project>/.gost-report/styles/vkr.toml
extends = "mbi"
numbering = "chapter"       # «Рисунок 1.1», «Таблица 2.3», «(1.2)»
[headings]
numbering = true            # «1 НАЗВАНИЕ», «1.1 Подраздел» автоматически
[table]
font_size = 12
```

- `python3 <skill_dir>/scripts/styles.py fields [секция]`: все поля с дефолтами и описанием. `show <стиль>`: итоговые значения. `check <файл>`: проверка файла. `list`: какие стили где лежат.
- Поиск по имени: `.gost-report/styles/` проекта, `~/.config/gost-report/styles/`, встроенные `<skill_dir>/styles/`. `GOST_REPORT_PROFILE=mbi` в env или `<курс>/.gost-report.env` выбирает стиль, когда в build.py нет `profile=`.
- Методичка вуза → стиль, все секции, титул из блоков или готового бланка .docx, проверки: `references/profiles.md`. Заготовка: `references/templates/style.toml`.
- Нужного поля нет — добавь его в `UniversityProfile` (дефолт = прежнее поведение) и в `styles.FIELD_DOCS`, а не правь XML.

## Персональный конфиг (ФИО, группа, преподаватель, год)

Не хардкодь личные данные без необходимости — скилл берёт их из `~/.config/gost-report/config` (env-формат), который `install.sh` кладёт шаблоном при первой установке:

```
GOST_REPORT_STUDENT_NAME="Иванов И.И."
GOST_REPORT_STUDENT_GROUP="P3XXX"
GOST_REPORT_TEACHER_NAME="Сидоров С.С."
GOST_REPORT_TEACHER_DEGREE="к.т.н."
GOST_REPORT_TEACHER_POSITION="доцент"
GOST_REPORT_YEAR="2026"
```

- Значение с токеном `ЗАПОЛНИ` = незаполнено → первый `r.save()` падает с `ValueError` (в тексте — путь конфига). Так юзер не отправит отчёт с плейсхолдером на титуле.
- Под предмет — свой `.gost-report.env` рядом с проектом курса (ищется вверх от build.py): обычно только преподаватель/кафедра.
- Приоритет (первый непустой): env-переменные → `<курс>/.gost-report.env` → глобальный конфиг → `TitleConfig(...)` в build.py. Env побеждает build.py.
- Путь глобального конфига можно перенести: `GOST_REPORT_CONFIG=/path/to/config` (когда `~/.config` недоступен на запись).
- Работа за другого человека: `GOST_REPORT_IGNORE_GLOBAL_CONFIG=1` в `<проект>/.gost-report.env` — глобальный конфиг (твои ФИО/группа) не применяется.

## Командная работа

Несколько участников — `student_names` (список):

```python
r = Report(TitleConfig(
    work_type="Лабораторная работа",
    work_number="№3",
    topic="Командный проект",
    student_names=["Иванов И.И.", "Петров П.П.", "Сидоров С.С."],
    student_group="P3XXX",   # общая для всех; из env, если не задано тут
))
```

На титульной странице автоматически пишется «Выполнили: …» вместо «Выполнил», все имена выровнены под первое. То же через env: `GOST_REPORT_STUDENT_NAMES="Иванов И.И., Петров П.П., Сидоров С.С."` (CSV).

Если у участников разные группы — указывай это прямо в строке имени: `"Иванов И.И. (P3XXX)"`. Кастомный label (например, «Выполнила» для женщины-одиночки) — через `student_label="Выполнила"` или `GOST_REPORT_STUDENT_LABEL`.

## Project layout (рекомендуемая конвенция)

Скрипт-генератор кладётся в `<project>/.gost-report/build.py`. Артефакты идут в `<project>/docs/`:

```
<project>/
├── .gost-report/
│   └── build.py                      # скрипт (инструмент, не артефакт)
├── docs/
│   ├── figures/*.png                 # картинки
│   ├── tables/*.tex                  # таблицы (если есть)
│   └── report.docx                   # сгенерированный отчёт
├── Makefile или .git/                # маркер project root
└── ...
```

Project root определяется автоматически (обход вверх до первого маркера: `.git/` → `Makefile` → `pyproject.toml` → `.gost-report/` → `.claude/`). Из этого выводятся:
- `r.figure("name.png", ...)` — резолвится от `<project>/docs/figures/`
- `r.save()` без аргумента — кладёт в `<project>/docs/report.docx`
- `p = paths()` — явный доступ к путям через атрибуты: `p.root`, `p.docs`, `p.figures`, `p.tables`, `p.out`, `p.tex` (frozen dataclass, НЕ кортеж — распаковка `root, docs, ... = paths()` упадёт). Импортируется оттуда же: `from gost_report import Report, TitleConfig, paths`

Готовый скелет: `references/templates/build.py`.

**Минимальный пример** (ИТМО, дефолт):

```python
from gost_report import Report, TitleConfig

# ФИО, группа, преподаватель и год — из ~/.config/gost-report/config (env-формат).
# install.sh кладёт туда шаблон при первой установке скилла. Если предпочитаешь
# хардкод — передай аргументы явно в TitleConfig(...).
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
r.text(f"Сумма вычисляется {r.ref.by_formula(f1)}.")   # «… по формуле (1).», не голой цифрой
r.h1("Заключение")
r.numbered(["Команда ls освоена.", "Опции -a и -l изучены."])
r.figure("schema.png", "Архитектура")  # относительный путь → <project>/docs/figures/

r.save()  # без аргумента → <project>/docs/report.docx; mkdir parents автоматический
```

## Без титульного листа

Когда титульник не нужен (черновик, вставка-фрагмент, свой титул отдельным файлом) — `title_page=False`. Документ начинается сразу с основного текста, поля основного текста, нумерация страниц с первой страницы. `TitleConfig` в этом режиме необязателен, обязательные поля (`work_type`/`topic`/ФИО/группа/год) не проверяются:

```python
from gost_report import Report

r = Report(title_page=False)        # TitleConfig можно не передавать
r.h1("Введение")
r.text("Текст без титульного листа.")
r.save("draft.docx")
```

То же через env (полезно для автоматизации — гасит титул, не трогая `build.py`): `GOST_REPORT_NO_TITLE_PAGE=1`. Env только **отключает** титул; чтобы включить обратно, убери переменную (параметр `title_page=True` её не перебивает). `r.toc()` работает и без титульника.

## Типографика и PDF (opt-in)

Для работ, где оценивают саму вёрстку, и когда нужен готовый PDF. По умолчанию выключено: обычный отчёт собирается как раньше.

```python
r = Report(title_page=False, typography=True, allow_dashes=True)
r.h1("Название")
r.subtitle("Подзаголовок: первая строка\nи вторая, разбитая по смыслу")
r.h2("Раздел")
r.text("Главное, что здесь есть, — **важная мысль** и *термин*: 400-430 л. с.")
r.save("работа.docx")
r.export_pdf()   # работа.pdf рядом с .docx, дефекты вёрстки печатаются в stderr
```

- `typography=True`: неразрывные пробелы, «ёлочки», разметка `**жирный**` и `*курсив*` в `r.text`, русский язык документа, автоперенос (кроме заголовков), воздух вокруг заголовков. Текст руками не размечай неразрывными пробелами.
- `allow_dashes=True`: только если тире требует задание. Без него правило №1 действует и в режиме типографики.
- `r.subtitle(text)`: курсив по центру под h1. Работает и без флагов.
- `r.export_pdf(path=None, check=True)`: LibreOffice со своим профилем, русскими переносами и настоящим Times New Roman. Предупреждения `gost-report pdf warn: …` (висячие предлоги, дыры, подмена шрифта) чини до сдачи.

Правила, коды предупреждений и источники: `references/typography.md`.

## API

**Палитра для build.py — что можно вставлять в отчёт:**
- **Структура:** `r.toc()`, `r.h1/h2/h3`, `r.text`, `r.task`, `r.numbered/bullet/lettered`, `r.note/example`, `r.code`, `r.blank`, `r.page_break`
- **ВКР:** `r.keywords`, `r.volume_line` (реферат), `r.appendix` («ПРИЛОЖЕНИЕ А», нумерация «А.1»)
- **Формулы:** `r.formula(latex, where=)` (блочные, с номером) + инлайн `$...$` в любом тексте
- **Графики** (тир `[viz]`): `r.plot.line/scatter/bar/grouped_bar/stacked_bar/area/histogram` → ГОСТ-стиль, Ч/Б-safe
- **Диаграммы** (Graphviz): `r.diagram(dot)` → структурные схемы, блок-схемы алгоритмов, деревья, ER
- **Картинки/таблицы:** `r.figure(path|fig, caption)`, `r.table(rows, caption, widths=)`
- **Литература/ссылки:** `r.bib.add/load/cite/references` (ГОСТ 7.1 или Р 7.0.100 по стилю), `r.ref.on_figure/in_table/by_formula`, метки `label=` для ссылок вперёд
- **Текст целиком из Markdown:** `r.include("vkr.md")` / `r.markdown(text)` — см. ниже

Графики, диаграммы и картинки делят единый счётчик «Рисунок N». Детали каждого — в таблице ниже и секциях после неё.

| Method | What it does |
|---|---|
| `r.toc()` | Поле Word TOC + флаг `updateFields=true` в settings.xml. Word/Pages при первом открытии файла спросит «Update fields?» — нажми «Yes», и оглавление с нумерацией обновится автоматически. |
| `r.h1(text)`, `r.h2(text)`, `r.h3(text)` | Заголовки. h1 авто-капс и с новой страницы (профиль). `numbered=False` — без автономера (`heading_numbering`), `toc=False` — вне оглавления (реферат). |
| `r.text(text, bold=False, italic=False, markup=None, lead=None, indent=True, align=None, keep_with_next=False)` | Абзац основного текста (justify, отступ из профиля). `lead="Тема."` — жирное начало абзаца; `markup=True` — `**жирный**`/`*курсив*` внутри; `keep_with_next=True` — строка-заголовок не остаётся последней на странице, уходит со следующим блоком (таблицей). |
| `r.task(text)` | Жирный «Задание N. ...». |
| `r.code(code)` | Блок моноширинного кода (Courier New 11). |
| `r.figure(image, caption, width_cm=None, explication=None, label=None) → номер` | Картинка + «Рисунок N — caption». Возвращает номер (для `r.ref.on_figure`): `int`, а при нумерации по главам и в приложениях — строку «1.2» / «А.1». `image` — путь ИЛИ Figure из модуля (`r.plot.*`, `r.diagram`). `explication` — пояснения между рисунком и подписью. Ширина клампится по печатной области. Относительный путь → `<project>/docs/figures/`. |
| `r.plot.line/scatter/bar/grouped_bar/stacked_bar/area/histogram(...)` | График matplotlib в ГОСТ-стиле (opt-in тир `[viz]`). С `caption=...` → встраивает и возвращает номер рисунка; без — возвращает Figure для `r.figure(fig, caption)`. Общие kw: `hlines`/`vlines` (опорные линии), `ylim`/`xlim`, `yscale='log'`, `annotations`. Bar/grouped/stacked: `value_labels`, `value_fmt`, `colors`, `horizontal`. См. ниже. |
| `r.diagram(dot, caption=None)` | Диаграмма Graphviz (DOT) → PNG. Нужен системный `dot` (brew/apt install graphviz). С `caption` → номер рисунка; без — Figure. |
| `r.formula(latex, where=None, label=None) → номер` | LaTeX-формула как нативное Word-уравнение, авто-номер «(N)» справа. Длинная формула сама переносится по ГОСТ: после `=`, `+`, `−`, `×` с повтором знака, номер на последней строке. `where` — строка или список пар `[("m", "масса, кг"), ("V", "объём, м³")]`: тогда каждый символ с новой строки. Реализация — модуль `gost_report_math` (`r.math.formula`). |
| `r.table(rows, caption, has_header=True, widths=None, align=None, ...) → номер` | Таблица + «Таблица N — caption». `widths` — см по столбцам; `align="center"` или `["l","c","r"]`; `header_align`, `font_size`, `note=` (примечание в последней строке), `repeat_header`, `cant_split`, `keep_together`, `continuation` (по умолчанию из профиля `table_*`). В заголовках столбцов указывай единицы измерения. |
| `r.bib.add(key, type=, ...)` / `r.bib.cite(key)→"[N]"` / `r.bib.references()` | Список литературы по ГОСТ Р 7.0.5: регистрация источника, ссылка `[N]` (номер по порядку цитирования), структурный элемент «Список использованных источников». |
| `r.ref.on_figure(n)` / `r.ref.in_table(n)` / `r.ref.by_formula(n)` / `r.ref.figure(n)` … | ГОСТ-фразы для ссылок: «на рисунке 3», «в таблице 2», «по формуле (4)». `cap=True` для начала предложения. |
| `r.numbered(items)`, `r.bullet(items)`, `r.lettered(items)` | Списки. Каждый вызов стартует с 1 заново. Маркер, формат («1)», «–»), раскладка — профиль. `lettered` — «а)», «б)» без ё, з, й, о, ч, ъ, ы, ь. Пункт `("текст", ["вложенный", …])` — вложенный список (`nested="numbered"`). |
| `r.note(text\|list)`, `r.example(...)` | «Примечание – Текст»; список → «Примечания:» и «1. Текст». Тире и метки — профиль. |
| `r.keywords(words)`, `r.volume_line()` | Реферат: ключевые слова прописными через запятую без отступа и переносов (5–15, иначе WARN); строка объёма «… содержит N с., N рис., N табл., N источников, N прил.» — числа считает `r.save()`. |
| `r.appendix(title, status="обязательное", label=None) → буква` | С новой страницы «ПРИЛОЖЕНИЕ А», «(обязательное)», заголовок; дальше рисунки, таблицы, формулы «А.1», кегль `appendix_font_size`. |
| `r.blank(n=1)`, `r.subtitle(text, italic=, bold=, line_spacing=, space_after=)` | Пустые строки; строка под h1 (шапка набросков без титула). |
| `label="tbl:x"` у `figure/table/formula/appendix` | Метка: `r.ref.in_table("tbl:x")` работает и до самой таблицы, номер подставит `r.save()`. |
| `r.page_break()` | Принудительный разрыв (редко нужен — h1 сам ставит). |
| `r.save(path=None, layout=None)` | Сохранить .docx. Без аргумента → `<project>/docs/report.docx`. Относительный путь → от `<project>/docs/`. Возвращает абсолютный `Path`. Если в документе есть `continuation`-таблицы или `r.volume_line()`, делает проход вёрстки LibreOffice («Продолжение таблицы N», число страниц); `layout=False` — без него. |
| `Report(title, profile=None, *, title_page=True, typography=False, allow_dashes=False, use_env=True)` | `profile` — объект, имя стиля или путь к .toml/.json. `use_env=False` — титул только из `TitleConfig`, без env и `~/.config` (работа за другого человека). |
| `paths(start=None) → ProjectPaths` | Frozen dataclass с полями `root/docs/figures/tables/out/tex` — атрибутный доступ (`p.figures`), не распаковка. По умолчанию резолвит от __file__ caller'а. Импорт: `from gost_report import paths`. |

### `TitleConfig` — часто переопределяемые поля

| Поле | Дефолт | Когда менять |
|---|---|---|
| `teacher_label` | `"Проверил"` | Женщина-преподаватель: `"Проверила"`. ВКР/курсовая: `"Руководитель"` / `"Руководительница"`. |
| `work_number` | `""` | Лабы с номерами: `"№1"`, `"№3"`. |
| `discipline` | `""` | Название предмета: `"Системное администрирование"` → на титуле строка «по дисциплине «…»». Удобно задавать в `<курс>/.gost-report.env` через `GOST_REPORT_DISCIPLINE`. |
| `variant` | `""` | Лабы с вариантами: `"3"`. |
| `teacher_degree` | `""` | `"к.т.н."`, `"д.ф.-м.н."`. |
| `teacher_position` | `""` | `"доцент"`, `"профессор"`, `"ст. преподаватель"`. |

Обязательные: `work_type`, `topic`, `student_name`, `student_group`, `year`. Полный список (включая `city`, `ministry`, `university_*`, `faculty` для override профиля) — в `references/api.md`.

## Графики и диаграммы (подключаемые модули, opt-in)

Сверх готовых PNG скилл умеет строить графики и диаграммы прямо в сборке. Это
**подключаемые модули** с тяжёлыми зависимостями — они не входят в lightweight-
дефолт и активируются тиром через `GOST_REPORT_EXTRAS`:

```bash
GOST_REPORT_EXTRAS=viz gr build.py   # тир viz (numpy+matplotlib) ставится и билд запускается
brew install graphviz                # или: sudo apt install graphviz — для диаграмм (бинарь dot)
```

Графики (`r.plot`) — opt-in тир `[viz]`; без него падают с внятной инструкцией
(обычный отчёт matplotlib не тянет). Диаграммы (`r.diagram`) — нужен только
системный `dot`; pip-зависимостей нет.

**Ключевая гарантия ГОСТ:** график, диаграмма и готовый PNG делят ОДИН сквозной
счётчик «Рисунок N — …» (§6.5). Заголовок внутри графика не ставится — подпись
делает `r.figure`/`embed_figure`.

```python
# Графики (тир [viz]) — Okabe-Ito + второй канал (linestyle/hatch) для Ч/Б печати.
r.plot.line([0,1,2,3], [[0,1,4,9],[0,2,4,6]], labels=["y=x²","y=2x"],
            xlabel="x", ylabel="y", caption="Сравнение зависимостей")
r.plot.bar(["A","B","C"], [3,7,5], ylabel="Значение", caption="Распределение")
r.plot.histogram(data, bins=20, xlabel="x", caption="Гистограмма выборки")

# Опорные линии + подписи значений (1-2 строки на «публикационный» график):
r.plot.grouped_bar(["Q1","Q2","Q3"], [[95,97,99],[88,91,94]], labels=["A","B"],
    value_labels=True, value_fmt="{:.0f}", ylabel="%",
    hlines=[{"value":98,"label":"SLA"}], caption="Доступность по кварталам")
r.plot.line(t, v, xlabel="t, с", ylabel="U, В",
    hlines=[{"value":3.3,"label":"номинал"}], vlines=[{"value":2.0,"label":"сбой"}],
    caption="Переходный процесс")

# Лог-ось, лимиты, аннотации, escape hatch цветов/линий (детерминизм сохранён):
r.plot.line(x, y, yscale="log", ylim=(1,1e3), caption="Сходимость")
r.plot.line(x, y, colors=["#111","#999"], linestyles=["-",":"], markers=False)
r.plot.line(x, y, annotations=[{"x":10,"y":42,"text":"экстремум","arrow":True}])

# Новые формы: горизонтальный/накопительный бар, область:
r.plot.bar(["a","b","c"], [3,7,5], horizontal=True, value_labels=True)
r.plot.stacked_bar(["A","B"], [[1,2],[3,4]], labels=["низ","верх"])
r.plot.area(x, [y1, y2], labels=["band","mean"], stacked=False)

# Вернуть Figure и встроить вручную (один call-site с готовым PNG):
fig = r.plot.scatter(xs, ys, xlabel="x", ylabel="y")
r.figure(fig, "Корреляция величин")

# Диаграммы (Graphviz/DOT) — ГОСТ-стиль инжектится из коробки.
r.diagram("digraph { Пользователь -> Сервис -> БД }",
          caption="Структурная схема системы")
# Блок-схема алгоритма (ГОСТ 19.701 — фигуры через DOT):
r.diagram('''digraph { rankdir=TB
  s [shape=ellipse label="Начало"]; d [shape=diamond label="x > 0?"]
  a [label="y = x"]; b [label="y = -x"]; e [shape=ellipse label="Конец"]
  s -> d; d -> a [label="да"]; d -> b [label="нет"]; a -> e; b -> e }''',
          caption="Блок-схема алгоритма")
```

Диаграммы рендерит системный Graphviz (`dot`) — PNG напрямую, без Node и без
растеризатора; покрывает структурные схемы, блок-схемы алгоритмов, деревья, ER,
графы зависимостей. Из коробки инжектится ГОСТ-оформление: светло-серые
скруглённые блоки, тёмная рамка, чёрный текст, serif-шрифт под Times New Roman
(читается в Ч/Б). Пользовательские атрибуты в DOT (shape, rankdir, …)
переопределяют дефолты. Опции: `engine=` (dot/neato/fdp/circo/twopi), `font=`,
`rankdir=`. Детерминизм — best-effort (зависит от версии dot).

Новые модули штампуются скриптом `scripts/new_module.py <namespace> [--visual] [--extra NAME]`
(`--extra` создаёт `requirements.d/<NAME>.txt` для тира; скрипт печатает строку
для `registry._BUILTIN`, которую нужно добавить руками). Эталонный пример модуля —
`gost_report_math/` (формулы вынесены из ядра без изменения поведения).
Архитектура подробно — `research/19_gost_report_module_architecture.md`.

## Список литературы и ссылки (модули bib, ref)

Pure-python, в default-тире (без доп. зависимостей). Источники нумеруются по
порядку первого цитирования (vancouver-стиль), номера в `[N]` совпадают со
списком.

```python
r.bib.add("vasiliev2020", type="book", authors=["Васильев А.А."],
          title="Машинное обучение", city="М.", publisher="ДМК Пресс",
          year=2020, pages=420)
r.bib.add("smith2021", type="article", authors=["Smith J."], title="Deep nets",
          journal="Nature", year=2021, volume=5, issue=3, pages="12-18",
          doi="10.1000/xyz")
r.bib.add("docs", type="web", authors=["Иванов И.И."], title="Руководство",
          url="https://example.org", accessed="01.06.2026")

r.text(f"Метод описан в источнике {r.bib.cite('vasiliev2020')}.")   # «… [1].»
r.text(f"Сравнение приведено в работах {r.bib.cite('smith2021','docs')}.")  # «[2, 3]»
...
r.bib.references()   # структурный элемент в конце (заголовок + нумерованный список)
```

Типы: `book` / `article` / `web` / `conference` / `standard` / `thesis`. Поля:
`authors` (список или строка), `title`, `city`, `publisher`, `year`, `pages`,
`journal`, `volume`, `issue`, `url`, `accessed`, `doi`, `edition`, `subtitle` (сведения к заглавию, после « : »), `responsibility` («пер. с англ.», после « ; »). Запись строится по ГОСТ 7.1-2003: 1-3 автора, в заголовке первый, после « / » все; 4+, запись с заглавия, после « / » первый с «[и др.]»; `url` делает запись «[Электронный ресурс]». Тире « — » в
описаниях — обязательный разделитель ГОСТ Р 7.0.5 (валидатор его не трогает в
секции списка литературы).

Стиль с `bib_style = "7.0.100-2018"` (МБИ) пишет записи по ГОСТ Р 7.0.100–2018,
как в образцах положений: «Алексеев П. В. Философия : учебник / П. В. Алексеев,
А. В. Панин. – 4-е изд. – Москва : Проспект, 2010. – 592 с. – ISBN … – Текст :
непосредственный.», у статьи «– Текст : непосредственный // Журнал. – 2017. –
№ 4. – С. 136–144.». Дополнительные поля: `isbn`, `series`, `notes` (список),
`access_mode`, `content`, `heading` («Российская Федерация. Законы.»), `number`
(обозначение стандарта), `date`, `site`/`host`, `host_subtitle`, `editors`; типы
`law`, `disk`. `r.bib.load("sources.toml")` — источники отдельным файлом.

**Ссылки в тексте — словом, не цифрой** (ГОСТ 7.32: сокращения «рис.»/«табл.»
запрещены):

```python
n = r.figure(img, "Схема системы")
t = r.table(rows, caption="Параметры модели")
f = r.formula(r"y = kx + b", where=r"$k$ — наклон, $b$ — сдвиг")
r.text(f"{r.ref.on_figure(n, cap=True)} показана схема.")   # «На рисунке 3 …»
r.text(f"Параметры сведены {r.ref.in_table(t)}.")            # «… в таблице 2.»
r.text(f"Значение считается {r.ref.by_formula(f)}.")         # «… по формуле (4).»
```

Методы `ref`: `figure/table/formula` (именительный), `on_figure/in_table/by_formula`
(предложные обороты), `per_figure/per_table` («в соответствии с …»), `see_figure/
see_table` (скобочные). Все принимают номер или зарегистрированную метку
(`r.ref.set("arch", n)`); `cap=True` — заглавная для начала предложения.

## Инлайн-математика ($...$)

Внутри любой прозы — `r.text`, `r.task`, `where=` у формул, подписи рисунков/
таблиц, пункты списков, ячейки таблиц — математику пишут в долларах, как в LaTeX:
`$...$`. Она рендерится в нативное Word-уравнение (настоящие индексы, дроби,
греческие буквы), а не в голый текст.

```python
r.text(r"Среднее $\bar{x}$ при дисперсии $\sigma^2$ устойчиво.")
r.formula(r"\sigma = \sqrt{D}", where=r"$D$ — дисперсия, $\sigma$ — СКО")
r.table([["Параметр", r"$\sigma$, ед."], ["Значение", "0,5"]], caption="Сводка")
r.numbered([r"Коэффициент $k$ найден", "Второй пункт"])
```

- LaTeX внутри `$...$` **не санируется** (синтаксис не искажается); прозовые
  сегменты вокруг — проходят обычные правила (без длинных тире).
- Литеральный знак доллара — экранируй: `\$` (например, `"5\\$ за штуку"`).
- Текст без `$` работает ровно как раньше (тот же результат, байт-в-байт).
- Те же LaTeX-конструкции, что и в `r.formula` — см. `references/formulas.md`.

## Текст работы в Markdown

Длинную работу (ВКР, курсовую) удобнее писать текстом, а не вызовами: build.py выбирает стиль и титул, текст лежит в `.md`, оформление — из стиля.

```python
r = Report(TitleConfig(...), profile="mbi")
r.bib.load("sources.toml")    # [ключ] type = "book" … — те же поля, что у r.bib.add
r.include("vkr.md")           # путь от build.py, корня проекта или docs/
r.save()
```

```markdown
# Реферат {.notoc}
\volume
\keywords{учёт обращений, документооборот, BPMN, автоматизация, администрация}

Объект исследования – процессы учёта, сроки в таблице @tbl:stages [@ivanov2020].

\toc
# Введение
**Актуальность.** Абзац с жирным началом, *курсивом* и $x^2$.

1) изучить процесс;
2) построить модель:
   а) AS-IS;
   б) TO-BE.

Таблица: Этапы и сроки {#tbl:stages widths=6,3,7 note="Сроки по закону № 59-ФЗ"}
| Этап | Срок, дн. |
|:-----|:---------:|
| Регистрация | 3 |

![Схема процесса](fig/scheme.png){#fig:scheme width=14}

$$ \rho = \frac{m}{V} $$ {#eq:rho}
где $m$ – масса, кг; $V$ – объём, м³

> Примечание к тексту.

\references
\appendix[справочное]{Форма журнала {#app:form}}
```

`#`/`##`/`###` — h1–h3 (`{-}` без номера, `{.notoc}` вне оглавления); абзац с `{.keep}` в конце не отрывается от следующего блока (`{.noindent}`, `{align=center}` — тоже); `-`/`–`, `1.`/`1)`, `а)` — списки, вложенность отступом; `>` — примечания; ```` ``` ```` — код; `[@ключ; @ключ]` — ссылка на источник; `@fig:…`, `@tbl:…`, `@eq:…`, `@app:…` — номер по метке, в том числе вперёд; команды с новой строки: `\toc`, `\newpage`, `\blank{2}`, `\subtitle{…}`, `\keywords{…}`, `\volume`, `\appendix[статус]{Название}`, `\references`. Python и Markdown смешиваются свободно: `r.markdown(...)` можно вызывать между любыми методами.

## Правила оформления (по замечаниям нормоконтроля)

- **Запятая перед «где»** после формулы ставится автоматически, если задан
  `where=`. Просто передавай расшифровку: `r.formula(expr, where="…")`.
- **Единицы измерения в заголовках таблиц.** Не «Образцов», а «Количество
  образцов»; не «Доля», а «Доля, %». Если величина имеет единицу — указывай её
  в заголовке столбца: «Масса, г», «Время, с», «Точность, %».
- **Ссылки — словом + номер** через `r.ref.*` (см. выше), не голой цифрой `(N)`.

## Когда что-то падает

**`r.save()` бросил `GostValidationError` / Stop-хук заблокировал ход** (`{"decision":"block"}`) — валидатор нашёл FAIL-нарушения. Контракт восстановления: исправь именно названную причину и снова `r.save()`; не подавляй исключение и не обходи валидатор. Коды FAIL:

| Код | Причина | Починка |
|---|---|---|
| `dashes` | тире не по стилю: ИТМО/ГОСТ — любое тире в прозе или ячейках; МБИ (`normalize`) — «—» или « - » вместо « – » | перепиши без тире (правило №1) или поставь знак стиля |
| `bare-latex` | LaTeX-команды голым текстом вне `$...$` | оберни в `$...$` или передай в `r.formula` |
| `figure-no-caption` / `figure-numbering` | картинка без «Рисунок N — …» или дырка в нумерации | вставляй картинки только через `r.figure(..., caption)` |
| `table-no-caption` / `table-numbering` | таблица без «Таблица N — …» или дырка в нумерации | только через `r.table(rows, caption)` |
| `missing-deps` / `read-failed` | python-docx недоступен / битый .docx | прогони `gr` (бутстрапит venv); пересобери файл |

WARN-коды (`placeholder-name`, `ai-tone`, `caption-short`) не блокируют, но чини и их. Стиль может включить ещё (`checks`, у МБИ все): `double-space`, `heading-period`, `paragraph-spacing`, `table-mention` (нет «таблица N» до таблицы), `figure-mention`, `keywords-count`, `bib-count`. Чужой .docx проверяется по стилю: `python3 <skill_dir>/scripts/validate.py --check file.docx --profile mbi`.

- **Первый `r.save()` в свежей среде** ставит зависимости в venv — это минуты, не зависание. Тёплые запуски ~30 мс.
- **`gr` без аргумента не нашёл build.py** — печатает короткую инструкцию; создай `<project>/.gost-report/build.py` (скелет: `references/templates/build.py`).
- **`r.diagram` упал «dot not found»** — поставь системный Graphviz: `brew install graphviz` / `sudo apt install graphviz`.

## Подробности — see references/

Загружай по необходимости (агент не должен держать это в контексте каждый раз):

- **`references/profiles.md`** — другие вузы и школы: стилевые файлы (`extends`, секции, поиск по имени), встроенные `itmo`/`gost`/`mbi`, все группы полей (тире, переносы, заголовки, подписи, таблицы, списки, формулы, примечания, реферат, список источников, приложения, проверки), титул из блоков или бланка .docx, методичка → стиль, работа за другого человека (`use_env=False`, `GOST_REPORT_IGNORE_GLOBAL_CONFIG`).
- **`references/formulas.md`** — полный список поддерживаемых LaTeX-конструкций, edge cases, санитайзер vs LaTeX, отладка.
- **`references/patterns.md`** — структура для лаб, ВКР, курсовых, отчёта по практике, ДЗ.
- **`references/typography.md`** — режим типографики и экспорт в PDF: какие правила применяются, как устроен профиль LibreOffice, коды проверки готового PDF, источники.
- **`references/api.md`** — TitleConfig полный, поведенческие заметки (TOC поле, рестарт списков, нет кавычек у `topic`, картинки клампятся, санитайзер семантика).

## Dependencies

Управляются автоматически через `scripts/ensure_env.py`. Lightweight-дефолт (см. `scripts/requirements.txt`):
- `python-docx>=1.1.0`
- `latex2mathml>=3.77.0`

Opt-in тир (`requirements.d/<extra>.txt`, активируется `GOST_REPORT_EXTRAS=...`):
- `[viz]` — `numpy`, `matplotlib` (~66 МБ). Графики `r.plot.*`. scipy/pandas НЕ тянем.

Диаграммы `r.diagram` (Graphviz) — это не pip-тир, а системный бинарь `dot`
(`brew install graphviz` / `sudo apt install graphviz`). Pip-зависимостей нет.

Переключение тира меняет хэш окружения → доустановка в тот же venv; тёплый запуск без тиров остаётся ~30 мс.

При первом запуске bootstrap пишет `gost_report.pth` в site-packages venv'а — поэтому в твоём скрипте достаточно `from gost_report import Report, TitleConfig`. **Никаких `sys.path.insert(...)` не нужно.** Если IDE настроен на venv скилла — импорт тоже работает напрямую.

## License

MIT — see `LICENSE`.
