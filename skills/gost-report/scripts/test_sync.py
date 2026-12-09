#!/usr/bin/env python3
"""Integration tests for the two-way gr (gost_report_sync): edits made in the
generated .docx travel back into the build script on the next `gr`.

Each scenario builds a small project in a temp dir through gr_sync.py (the
same entry point the `gr` launcher uses), edits report.docx the way Word would
(python-docx on the saved file), runs gr again and inspects the build script,
the course .gost-report.env and gr's report. Run through the skill venv:

    python3 scripts/ensure_env.py scripts/test_sync.py

What it covers:
  resave     — re-saved report with a filled TOC field is not an edit
  text       — paragraph across an implicit-concatenation literal, h1 rendered in
               capitals, task, list item, code line, table cell, captions
  title      — teacher from .gost-report.env, topic from TitleConfig, group from
               the global config lands in the course .gost-report.env
  delete     — whole chapter with its section comment, list item, references
  formula    — LaTeX edited in place, «where» description
  insert     — new heading + text + list + code, list item, pasted picture
  todo       — «todo: …» paragraph, inline [todo: …], Word comment → # TODO(gr)
  merge      — script and report both changed: clean diff3 merge; conflict →
               markers, no build, report kept, resolution consumed once
  guard      — running build.py directly over an edited report refuses
  markdown   — r.include(): paragraph with **bold**/[@cite]/@fig, heading, list
               item deletion, inserted paragraph, todo → <!-- TODO(gr) -->
  loop       — text from a data list edited via its literal; structure → disputed
  fstring    — text around {…} edited, the {…} output itself → disputed
  template   — МБИ title from title_blocks ({поле|заглушка}) edited back into
               TitleConfig; r.code edit keeps blank lines; a paragraph replaced
               by two new ones lands in place of its call

Exit codes: 0 all passed, 1 a test failed, 2 python-docx missing.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import traceback
import zlib
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

try:
    from docx import Document
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph
except ImportError as e:
    sys.stderr.write(f"SKIP-FATAL: python-docx not available ({e}).\n")
    raise SystemExit(2)

GR_SYNC = SCRIPTS_DIR / "gr_sync.py"
_TMP = Path(tempfile.mkdtemp(prefix="gost-sync-test-"))
_PASSED = 0
_FAILURES: list = []
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def check(name, fn):
    global _PASSED
    try:
        fn()
        _PASSED += 1
        print(f"ok    {name}")
    except Exception:
        _FAILURES.append(f"FAIL  {name}\n{traceback.format_exc()}")
        print(f"FAIL  {name}")


def _png(path: Path, w: int = 60, h: int = 30, rgb=(90, 90, 90)) -> Path:
    raw = b"".join(b"\x00" + bytes(list(rgb) * w) for _ in range(h))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return path


BUILD = '''from gost_report import Report, TitleConfig

r = Report(TitleConfig(
    work_type="Лабораторная работа",
    work_number="№2",
    topic="Исследование системы",
))

r.bib.add("ivanov2020", type="book", authors=["Иванов И.И."], title="Теория управления",
          city="М.", publisher="Наука", year=2020, pages=320)
r.toc()

r.h1("Введение")
r.text(
    "Цель работы: исследовать систему второго порядка "
    "и сравнить расчёт с моделированием в Linux."
)
r.text(f"Методика описана в учебнике {r.bib.cite('ivanov2020')}.")

r.h1("Выполнение работы")
r.task("Задание 1. Найти передаточную функцию.")
f1 = r.formula(r"W(s) = \\frac{k}{T s + 1}",
               where=[("k", "коэффициент усиления"), ("T", "постоянная времени, с")])
r.text(f"Передаточная функция задаётся {r.ref.by_formula(f1)}.")
r.code("import control\\nsys = control.tf([1], [1, 1])\\nprint(sys)")
r.figure("schema.png", "Структурная схема системы")
r.table(
    [["Параметр", "Значение"],
     ["k", "2,5"],
     ["T, с", "0,1"]],
    caption="Параметры модели",
)
r.bullet(["Задан ступенчатый сигнал.", "Получена переходная характеристика.",
          "Измерено время регулирования."])

# --- Заключение ---
r.h1("Заключение")
r.numbered([
    "Передаточная функция найдена.",
    "Переходный процесс исследован.",
])

r.bib.references()
r.save()
'''


class Proj:
    def __init__(self, name: str, build: str = BUILD, env: str = None, files=None,
                 global_cfg: str = None):
        self.dir = _TMP / name
        self.dir.mkdir(parents=True)
        (self.dir / "Makefile").write_text("all:\n", encoding="utf-8")
        self.build = self.dir / ".gost-report" / "build.py"
        self.build.parent.mkdir()
        self.build.write_text(build, encoding="utf-8")
        _png(self.dir / "docs" / "figures" / "schema.png")
        if env is None:
            env = ('GOST_REPORT_TEACHER_NAME="Сидоров С.С."\n'
                   'GOST_REPORT_TEACHER_DEGREE="к.т.н."\n'
                   'GOST_REPORT_TEACHER_POSITION="доцент"\n')
        if env:
            (self.dir / ".gost-report.env").write_text(env, encoding="utf-8")
        for rel, text in (files or {}).items():
            p = self.dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        self.cfg = self.dir.parent / f"{name}-global.env"
        self.cfg.write_text(global_cfg if global_cfg is not None else
                            'GOST_REPORT_STUDENT_NAME="Тестов Т.Т."\n'
                            'GOST_REPORT_STUDENT_GROUP="P3100"\n'
                            'GOST_REPORT_YEAR="2026"\n', encoding="utf-8")
        self.out = self.dir / "docs" / "report.docx"

    def env(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GOST_REPORT_")}
        env["GOST_REPORT_CONFIG"] = str(self.cfg)
        env["PYTHONPATH"] = str(SCRIPTS_DIR)
        return env

    def gr(self, *flags, expect=0):
        res = subprocess.run([sys.executable, str(GR_SYNC), *flags, str(self.build)],
                             capture_output=True, text=True, cwd=self.dir, env=self.env(),
                             timeout=300)
        out = res.stdout + res.stderr
        if expect is not None:
            assert res.returncode == expect, f"gr exit {res.returncode} (want {expect}):\n{out}"
        return out

    def direct(self):
        return subprocess.run([sys.executable, str(self.build)], capture_output=True, text=True,
                              cwd=self.dir, env=self.env(), timeout=300)

    @property
    def src(self) -> str:
        return self.build.read_text(encoding="utf-8")

    def edit(self, fn):
        d = Document(str(self.out))
        fn(d)
        d.save(str(self.out))


# ------------------------------------------------------- docx editing

def _paras(d):
    yield from d.paragraphs
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                yield from c.paragraphs


def para(d, start: str):
    for p in _paras(d):
        if p.text.strip().startswith(start):
            return p
    raise AssertionError(f"нет абзаца «{start}»")


def replace(d, old: str, new: str):
    """Правка внутри одного run'а (как при наборе в Word)."""
    for p in _paras(d):
        for r in p.runs:
            if old in r.text:
                r.text = r.text.replace(old, new, 1)
                return p
    raise AssertionError(f"нет текста «{old}»")


def image_para(d):
    for p in d.paragraphs:
        if p._p.xpath(".//w:drawing"):
            return p
    raise AssertionError("нет абзаца с картинкой")


def delete(p):
    p._p.getparent().remove(p._p)


def insert_after(anchor, text: str, like=None, *, font=None, size=None, bold=None):
    """Новый абзац после anchor, оформлением как like (по умолчанию anchor)."""
    src = (like or anchor)._p
    new = copy.deepcopy(src)
    for ch in list(new):
        if not ch.tag.endswith("}pPr"):
            new.remove(ch)
    anchor._p.addnext(new)
    p = Paragraph(new, anchor._parent)
    r = p.add_run(text)
    if font:
        r.font.name = font
    if size:
        r.font.size = Pt(size)
    if bold is not None:
        r.font.bold = bold
    return p


# ------------------------------------------------------------- tests

def test_resave():
    p = Proj("resave")
    p.gr()
    before = p.src

    def fill_toc(d):
        # то, что делает Word: результат поля TOC заполнен, закладки _Toc
        for t in d.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"):
            if "Оглавление будет сформировано" in (t.text or ""):
                t.text = "ВВЕДЕНИЕ\t3 ВЫПОЛНЕНИЕ РАБОТЫ\t4"
        para(d, "Цель работы").runs[0].text += " "     # пробел туда …
    p.edit(fill_toc)

    def undo_space(d):
        r = para(d, "Цель работы").runs[0]
        r.text = r.text.rstrip(" ")                      # … и обратно
    p.edit(undo_space)
    out = p.gr("--dry")
    assert "сохранён без правок" in out, out
    out = p.gr()
    assert p.src == before
    assert "правили в Word" not in out, out


def test_text_edits():
    p = Proj("text")
    p.gr()

    def ed(d):
        replace(d, "и сравнить расчёт с моделированием", "и сравнить расчёт с численным моделированием")
        replace(d, "ВВЕДЕНИЕ", "ВВЕДЕНИЕ В LINUX")
        replace(d, "Найти передаточную функцию", "Найти передаточную функцию и полюса")
        replace(d, "Получена переходная", "Получена и сохранена переходная")
        replace(d, "sys = control.tf([1], [1, 1])", "sys = control.tf([2], [1, 1])")
        replace(d, "2,5", "3,0")
        replace(d, "Структурная схема системы", "Общая структурная схема системы")
        replace(d, "Параметры модели", "Параметры исследуемой модели")
    p.edit(ed)
    out = p.gr()
    s = p.src
    assert '"и сравнить расчёт с численным моделированием в Linux."' in s, s
    assert 'r.h1("Введение в Linux")' in s, s
    assert "Найти передаточную функцию и полюса." in s
    assert '"Получена и сохранена переходная характеристика."' in s
    assert "control.tf([2], [1, 1])" in s
    assert '["k", "3,0"]' in s
    assert '"Общая структурная схема системы"' in s
    assert 'caption="Параметры исследуемой модели"' in s
    assert "совпадает с правками из Word" in out, out
    # повторный gr — правки уже в скрипте и отчёте
    out2 = p.gr()
    assert "не менялся" in out2, out2


def test_title():
    p = Proj("title")
    p.gr()

    def ed(d):
        replace(d, "Сидоров С.С.", "Петров П.П.")
        replace(d, "Исследование системы", "Исследование линейной системы")
        replace(d, "P3100", "P3101")
    p.edit(ed)
    out = p.gr()
    env = (p.dir / ".gost-report.env").read_text(encoding="utf-8")
    assert 'GOST_REPORT_TEACHER_NAME="Петров П.П."' in env, env
    assert 'GOST_REPORT_STUDENT_GROUP="P3101"' in env, env          # глобальный не тронут
    assert "P3100" in p.cfg.read_text(encoding="utf-8")
    assert 'topic="Исследование линейной системы"' in p.src, p.src
    assert "совпадает" in out, out


def test_delete():
    p = Proj("delete")
    p.gr()

    def ed(d):
        delete(para(d, "ЗАКЛЮЧЕНИЕ"))
        delete(para(d, "Передаточная функция найдена"))
        delete(para(d, "Переходный процесс исследован"))
        delete(para(d, "Измерено время"))
        delete(para(d, "СПИСОК ИСПОЛЬЗОВАННЫХ"))
        delete(para(d, "1. Иванов"))
    p.edit(ed)
    out = p.gr()
    s = p.src
    assert "Заключение" not in s and "# --- Заключение ---" not in s, s
    assert "r.numbered" not in s and "r.bib.references()" not in s, s
    assert "Измерено время" not in s
    assert '"Получена переходная характеристика."]' in s or \
        '"Получена переходная характеристика.",\n' in s, s
    assert "\n\n\n" not in s, s
    compile(s, "build.py", "exec")
    assert "совпадает" in out, out


def test_formula():
    p = Proj("formula")
    p.gr()

    def ed(d):
        # T → T₁: Word строит индекс объектом m:sSub
        from docx.oxml import parse_xml
        om = next(d.element.body.iter(M + "oMath"))
        run = next(r for r in om.iter(M + "r") if "".join(t.text or "" for t in r.iter(M + "t")) == "T")
        sub = parse_xml('<m:sSub xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
                        '<m:e><m:r><m:t>T</m:t></m:r></m:e><m:sub><m:r><m:t>1</m:t></m:r></m:sub>'
                        '</m:sSub>')
        run.addprevious(sub)
        run.getparent().remove(run)
        replace(d, "постоянная времени, с", "постоянная времени звена, с")
    p.edit(ed)
    out = p.gr()
    s = p.src
    assert r'r"W(s) = \frac{k}{T_{1} s + 1}"' in s, s
    assert '"постоянная времени звена, с"' in s, s
    assert "совпадает" in out, out


def test_insert():
    p = Proj("insert")
    p.gr()

    def ed(d):
        anchor = para(d, "Методика описана")
        h = insert_after(anchor, "Оборудование", like=para(d, "ВЫПОЛНЕНИЕ РАБОТЫ"))
        h.style = d.styles["Heading 2"]
        t = insert_after(h, "Использован стенд с осциллографом.", like=anchor,
                         font="Arial", size=11, bold=True)
        li = para(d, "Задан ступенчатый")
        li2 = insert_after(t, "осциллограф;", like=li)
        insert_after(li2, "генератор сигналов.", like=li)
        insert_after(para(d, "Получена переходная"), "Построена ЛАЧХ.", like=para(d, "Получена переходная"))
        # вставленная из буфера картинка + подпись
        img = _png(_TMP / "paste.png", 40, 20, (200, 10, 10))
        pic = insert_after(para(d, "Рисунок 1"), "", like=image_para(d))
        pic.runs[0].add_picture(str(img))
        insert_after(pic, "Рисунок 2 — Осциллограмма", like=para(d, "Рисунок 1"))
    p.edit(ed)
    out = p.gr()
    s = p.src
    assert 'r.h2("Оборудование")' in s, s
    assert 'r.text("Использован стенд с осциллографом.")' in s, s
    assert 'r.bullet([\n    "осциллограф;",\n    "генератор сигналов.",\n])' in s, s
    assert '"Построена ЛАЧХ."' in s, s
    m = re.search(r'r\.figure\("(report-word-[0-9a-f]{8}\.png)", "Осциллограмма"\)', s)
    assert m, s
    assert (p.dir / "docs" / "figures" / m.group(1)).exists()
    assert s.index("Оборудование") < s.index('r.h1("Выполнение работы")')
    assert "совпадает" in out, out


def test_todo():
    p = Proj("todo")
    p.gr()

    def ed(d):
        insert_after(para(d, "Методика описана"), "todo: добавить график переходного процесса",
                     like=para(d, "Методика описана"))
        replace(d, "Получена переходная характеристика.",
                "Получена переходная характеристика. [todo: подписать оси]")
        target = para(d, "Передаточная функция найдена")
        d.add_comment(target.runs, text="Добавь численное значение", author="Преподаватель",
                      initials="П")
    p.edit(ed)
    out = p.gr()
    s = p.src
    lines = s.splitlines()
    i = lines.index("# TODO(gr): добавить график переходного процесса")
    assert lines[i - 1].startswith("r.text(f\"Методика"), lines[i - 1]
    assert "# TODO(gr): подписать оси" in s, s
    assert "# TODO(gr): комментарий Word (Преподаватель): Добавь численное значение" in s, s
    assert '"Получена переходная характеристика.",' in s, s       # текст без todo
    assert "TODO от пользователя (3)" in out, out
    assert "открытые TODO(3)" in out, out


def test_merge():
    p = Proj("merge")
    p.gr()
    # чистое слияние: агент правит одно, пользователь другое
    p.build.write_text(p.src.replace('r.task("Задание 1. Найти передаточную функцию.")',
                                     'r.task("Задание 1. Найти передаточную функцию и полюса.")'),
                       encoding="utf-8")
    p.edit(lambda d: replace(d, "Получена переходная", "Получена и сохранена переходная"))
    out = p.gr()
    assert "слияние прошло" in out, out
    s = p.src
    assert "и полюса." in s and "Получена и сохранена" in s, s
    assert "расходится" not in out, out
    # конфликт: оба меняют один заголовок
    p.build.write_text(p.src.replace('r.h1("Заключение")', 'r.h1("Выводы")'), encoding="utf-8")
    p.edit(lambda d: replace(d, "ЗАКЛЮЧЕНИЕ", "ИТОГИ"))
    h_before = Path(p.out).read_bytes()
    out = p.gr(expect=3)
    assert "КОНФЛИКТ" in out, out
    s = p.src
    assert "<<<<<<< скрипт" in s and 'r.h1("Выводы")' in s and 'r.h1("Итоги")' in s, s
    assert Path(p.out).read_bytes() == h_before                   # отчёт не тронут
    out = p.gr(expect=3)                                          # пока маркеры — нет сборки
    assert "не разрешён" in out, out
    # агент разрешает в пользу Word
    s = re.sub(r"<<<<<<< .*?=======\n(.*?)>>>>>>> [^\n]*\n", r"\1", p.src, flags=re.S)
    p.build.write_text(s, encoding="utf-8")
    out = p.gr()
    assert 'r.h1("Итоги")' in p.src and "<<<<<<<" not in p.src
    assert "правки уже перенесены" in out, out


def test_guard():
    p = Proj("guard")
    p.gr()
    p.edit(lambda d: replace(d, "Получена переходная", "Получена и сохранена переходная"))
    before = Path(p.out).read_bytes()
    res = p.direct()
    assert res.returncode != 0 and "изменён в Word" in res.stderr, res.stderr
    assert Path(p.out).read_bytes() == before
    backups = list((p.build.parent / ".gr-sync" / "build.py" / "backups").glob("report-*-word.docx"))
    assert backups, "нет копии"
    out = p.gr()
    assert "Получена и сохранена" in p.src, out


MD_BUILD = '''from gost_report import Report, TitleConfig

r = Report(TitleConfig(work_type="Курсовая работа", topic="Учёт обращений"))
r.bib.add("ivanov2020", type="book", authors=["Иванов И.И."], title="Теория",
          city="М.", publisher="Наука", year=2020, pages=100)
r.include("text.md")
r.save()
'''

MD_TEXT = """# Введение

Учёт обращений ведётся вручную, это **главная проблема** процесса [@ivanov2020].
Схема процесса показана на рисунке @fig:scheme.

![Схема процесса](schema.png){#fig:scheme}

## Задачи

- изучить процесс;
- построить модель;
- оценить эффект.

# Заключение

Цель достигнута.
"""


def test_markdown():
    p = Proj("markdown", build=MD_BUILD, files={".gost-report/text.md": MD_TEXT})
    p.gr()

    def ed(d):
        replace(d, "ведётся вручную", "ведётся вручную в журнале")
        replace(d, "главная проблема", "главная и давняя проблема")
        replace(d, "ЗАКЛЮЧЕНИЕ", "ЗАКЛЮЧЕНИЕ И ВЫВОДЫ")
        delete(para(d, "построить модель"))
        insert_after(para(d, "Цель достигнута"), "Результаты внедрены в отделе.",
                     like=para(d, "Цель достигнута"))
        insert_after(para(d, "Учёт обращений ведётся"), "todo: добавить таблицу сроков",
                     like=para(d, "Учёт обращений ведётся"))
    p.edit(ed)
    out = p.gr()
    md = (p.build.parent / "text.md").read_text(encoding="utf-8")
    assert "Учёт обращений ведётся вручную в журнале, это **главная и давняя проблема** " \
           "процесса [@ivanov2020]." in md, md
    assert "# Заключение и выводы" in md, md
    assert "построить модель" not in md and "- оценить эффект." in md, md
    assert "Цель достигнута.\n\nРезультаты внедрены в отделе.\n" in md, md
    assert "<!-- TODO(gr): добавить таблицу сроков -->" in md, md
    assert "совпадает" in out, out
    out2 = p.gr()                    # комментарий в .md не выводится в отчёт
    assert "не менялся" in out2, out2


LOOP_BUILD = '''from gost_report import Report

STEPS = [
    ("Шаг 1", "Собрать стенд."),
    ("Шаг 2", "Снять характеристику."),
]
r = Report(title_page=False)
r.h1("Ход работы")
for title, body in STEPS:
    r.h2(title)
    r.text(body)
r.text(f"Шагов всего {len(STEPS)}, все выполнены.")
r.save()
'''


def test_loop_and_fstring():
    p = Proj("loop", build=LOOP_BUILD, env="")
    p.gr()

    def ed(d):
        replace(d, "Снять характеристику.", "Снять частотную характеристику.")
        delete(para(d, "Собрать стенд."))
        replace(d, "все выполнены", "все успешно выполнены")
    p.edit(ed)
    out = p.gr()
    s = p.src
    assert '("Шаг 2", "Снять частотную характеристику.")' in s, s
    assert '"Собрать стенд."' in s                    # цикл: удаление не переносится
    assert "спорные места" in out and "несколько раз" in out, out
    assert 'f"Шагов всего {len(STEPS)}, все успешно выполнены."' in s, s
    # правка вывода подстановки {…} — спорное место
    p.edit(lambda d: replace(d, "Шагов всего 2", "Шагов всего 3"))
    out = p.gr()
    assert "подстановки" in out, out
    assert "{len(STEPS)}" in p.src


MBI_BUILD = '''from gost_report import Report, TitleConfig

r = Report(TitleConfig(
    work_type="Выпускная квалификационная работа",
    topic="Учёт обращений граждан",
    student_name="Быстров Денис Максимович",
    student_group="324-ИТвБ",
    year="2027",
    course="4",
    study_form="очной",
    department="прикладной информатики",
    teacher_name="Барабанова Марина Ивановна",
    teacher_degree="канд. экон. наук",
    teacher_position="доцент",
), profile="mbi", use_env=False)
r.h1("Введение")
r.text("Работа посвящена учёту обращений.")
r.code("a = 1\\n\\nb = 2")
r.text(f"Методика описана в книге {1 + 1}.")
r.text("Последний абзац.")
r.save()
'''


def test_template_title_code_replace():
    p = Proj("mbi", build=MBI_BUILD, env="")
    p.gr()

    def ed(d):
        replace(d, "Барабанова Марина Ивановна", "Барабанова Мария Ивановна")
        replace(d, "прикладной информатики", "бизнес-информатики")
        replace(d, "b = 2", "b = 3")
        old = para(d, "Методика описана")
        a = insert_after(old, "Первый новый абзац.", like=old)
        insert_after(a, "Второй новый абзац.", like=old)
        delete(old)
    p.edit(ed)
    out = p.gr()
    s = p.src
    assert 'teacher_name="Барабанова Мария Ивановна"' in s, s
    assert 'department="бизнес-информатики"' in s, s
    assert r'r.code("a = 1\n\nb = 3")' in s, s
    assert "Методика" not in s, s
    assert 'r.text("Первый новый абзац.")\nr.text("Второй новый абзац.")\n' \
           'r.text("Последний абзац.")' in s, s
    assert "совпадает" in out, out


def main() -> int:
    for key in [k for k in os.environ if k.startswith("GOST_REPORT_")]:
        os.environ.pop(key)
    check("resave: filled TOC + empty edit is not a change", test_resave)
    check("text: paragraph, h1 caps, task, item, code, cell, captions", test_text_edits)
    check("title: env teacher, TitleConfig topic, global → course env", test_title)
    check("delete: chapter with section comment, item, references", test_delete)
    check("formula: LaTeX in place, where description", test_formula)
    check("insert: heading/text/list, item, pasted picture", test_insert)
    check("todo: paragraph, inline, Word comment", test_todo)
    check("merge: clean diff3, conflict blocks build, resolution", test_merge)
    check("guard: direct build over edited report refuses", test_guard)
    check("markdown: include edits, item delete, insert, todo comment", test_markdown)
    check("loop/f-string: data literal, disputed structure and {…}", test_loop_and_fstring)
    check("template title (МБИ), blank code lines, paragraph replaced by two",
          test_template_title_code_replace)
    total = _PASSED + len(_FAILURES)
    if _FAILURES:
        sys.stderr.write("\n" + "\n".join(_FAILURES))
        sys.stderr.write(f"\n{len(_FAILURES)}/{total} test(s) FAILED. Temp: {_TMP}\n")
        return 1
    shutil.rmtree(_TMP, ignore_errors=True)
    print(f"\nOK  all {total} sync tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
