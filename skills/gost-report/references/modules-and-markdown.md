# Модули, полная таблица API и Markdown-ввод

Детальные примеры и справочник методов `gost-report`, вынесенные из `SKILL.md` для экономии контекста. Поведенческие заметки и расширенные опции для положений вузов см. также в `references/api.md`.

## Полная таблица методов API

| Method | What it does |
|---|---|
| `r.toc()` | Поле Word TOC + флаг `updateFields=true` в settings.xml. Word на ПК при первом открытии файла спросит «Update fields?» — нажми «Yes», и оглавление с нумерацией обновится автоматически. Телефон, Pages, LibreOffice поля не обновляют: для них стиль с `[toc] prefill = true` — оглавление готовым текстом, номера страниц из вёрстки LibreOffice. |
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
| `paths(start=None) → ProjectPaths` | Frozen dataclass с полями `root/docs/figures/tables/out/tex` — атрибутный доступ (`p.figures`), не распаковка. По умолчанию резолвит от `__file__` caller'а. Импорт: `from gost_report import paths`. |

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

## Без титульного листа и командная работа

### Без титульного листа

Когда титульник не нужен (черновик, вставка-фрагмент, свой титул отдельным файлом) — `title_page=False`. Документ начинается сразу с основного текста, поля основного текста, нумерация страниц с первой страницы. `TitleConfig` в этом режиме необязателен, обязательные поля (`work_type`/`topic`/ФИО/группа/год) не проверяются:

```python
from gost_report import Report

r = Report(title_page=False)        # TitleConfig можно не передавать
r.h1("Введение")
r.text("Текст без титульного листа.")
r.save("draft.docx")
```

То же через env (полезно для автоматизации — гасит титул, не трогая `build.py`): `GOST_REPORT_NO_TITLE_PAGE=1`. Env только **отключает** титул; чтобы включить обратно, убери переменную (параметр `title_page=True` её не перебивает). `r.toc()` работает и без титульника.

### Командная работа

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
