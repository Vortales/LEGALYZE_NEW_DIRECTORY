"""tests/test_v78_feedback.py — выпуск 2.34.0 (`universal-embedded-v78`).

Папка v79: отметки ТЕКУЩЕГО выпуска в проверках `config.py`, `diagnostics.py`,
`native_browser.py`, скрипта сборки и README подняты до 2.35.0 /
`universal-embedded-v79`, а `ИСПРАВЛЕНИЯ_v78.md`, архив v78 и
`TOTAL_TESTS = 2084` остались замороженными — их отметки не меняются.

Обратная связь пользователя по выгрузке «Постановление_78.7z» (сессия
`20261202-233231-15012-b1caac`, 02.12.2026, 23:32:31–23:43:58 у прокурора; в
журнале UTC — 20:32:31–20:43:58; `alive_seconds 686.3`, `end_reason exit`,
`browser.mode=external_chrome`, прогон на сборке v77 —
`release="universal-embedded-v77"`).

Отправка в v77 отработала: 16 заявок → 16 `pending_send.ready` → 16
`pending_send.sent`, ноль `send_blocked`, ноль `ui.gov.send_failed`, слово
«Удалить» в журнале не встретилось ни разу, антидребезг
`upload.names_flicker_debounced` сработал 36 раз. Пользователь: «Все отлично
работает, все постановления корректны». Остались два замечания и падение окна.

**Пункт 1 — итоговое «Дело».** «…но внутри Дело-DJA-02122026OGP-01.html нет
действующих ссылок на материалы в „МАТЕРИАЛЫ ДЕЛА“, которые должны быть
кликабельны. И обязаны предоставляться прокурором. Так же в составе названия
„Дело-“ не пишется, „DJA“ корректно, „дата корректна“, вместо „OGP“ пишутся
инициалы, например „Jonathan Raine“ → „JR“, а „-01“ — нумерация Дела, она
должна увеличиваться на единицу каждый раз».

* в HTML ноль тегов `<a>`: ИИ вернул в раздел VI голые домены — «Копия паспорта
  заявителя Marcus Nomad: skrinshoter.ru», «Видеозапись № 1 …: youtube.com»,
  «Видеозапись № 2 …: youtube.com», а `_html_with_links` печатает `<a href>`
  только для полного адреса. Полные ссылки прокурора лежат в обращении:
  `https://skrinshoter.ru/selSGMai9Gn?a`,
  `https://www.youtube.com/watch?v=DGFMUYgu6_g`,
  `https://www.youtube.com/watch?v=DuOUcd8pPyY`. Самопроверка это увидела
  («Ссылки из материалов дела не попали в раздел „VI. МАТЕРИАЛЫ ДЕЛА“»), но
  только записала замечание: `gov.dossier.applied … links=0 notes=1`;
* «OGP» — запасные инициалы `make_dossier_number`: имя прокурора бралось
  только из `case.keyword("author_name")` (реквизиты ответа этапа 1), а ИИ их не
  назвал. При этом имя известно из напечатанных постановлений дела: во всех
  четырёх ответах этапов стоит «Постановление вынес: Jonathan Raine»;
* нумерация «-01» считалась в пределах обращения (`len(case.dossier_history)`).

**Пункт 2 — «Документы → Постановления IAD крашатся».** Уточнение пользователя:
«При нажатии на Постановление IAD окно не открывается и выдает ошибку ссылаясь
на Лог». В `diagnostic.jsonl` единственное исключение сеанса:
`where="sys.excepthook" type="AttributeError" frames=[main.py:5835 <lambda>,
main.py:5957 _open_postanovlenie]`, сразу после `documents.assets` и
`documents.regulation loaded=true`. Причина: `main.py` подключал
`dlg.dossier_requested` без проверки `hasattr`, а у окна IAD
(`postanovlenie_ui.PostanovlenieDialog`) объявлены только сигналы `formed` и
`restart_requested` — `dossier_requested` есть лишь у окна Прокурора. Строка
появилась в v72, то есть окно IAD не открывалось с версии 2.28.0; исключение
уходило в `diagnostics.uncaught`, который показывает «Ошибка AttributeError.
Диагностика: <путь к журналу>».

Там же — постановления LSPD: «Нужно сделать переключатель ведомств внутри
постановление IAD, но учесть что номера у ведомств должны быть разные и
независимые», герб и печать `LSPD_Coat of arms.png` / `LSPD_Stamp.png` и «Удали
data/reestr, устав есть в .pdf файле как для LSPD так и для LSCSD».

**Побочно (взято в выпуск по решению `fix_now`).** Один раз в чате оказалось
восемь вложений вместо четырёх: в 20:41:21 опрос вернул пустые имена и
`present=0` при четырёх фактически прикреплённых файлах (через три секунды
журнал показал `upload.state present=8`), антидребезг v77 выдержал два круга и
пропустил догрузку. На отправку не повлияло (шлюз склеил дубли по именам), но
дубли остались в чате.

Решения пользователя:

* `restore_links` — строки ИИ остаются с его подписями, голый домен заменяется
  полной ссылкой прокурора из обращения, видеофиксации, доводов или решения;
  в HTML ссылка кликабельна, в PNG печатается полный адрес;
* `number_only_html` — страница дела называется только номером
  (`DJA-02122026JR-01.html`), страницы PNG остаются «Дело — стр. N.png»;
* `template_first` — инициалы прокурора: `Name` активного персонажа из
  «Шаблон» → имя из напечатанных постановлений дела → поле формы «Прокурор
  (И. Фамилия)» → запасной «OGP»;
* `global_seq` — сквозная нумерация дел: счётчик в общем журнале дел, не
  сбрасывается по новому обращению;
* `guard_and_dialog` — подключение сигналов закрыто проверкой `hasattr`, а при
  ошибке открытия прокурор видит понятное окно с причиной и путём к журналу;
* переключатель ведомств внутри окна IAD, `fully_separate` — у каждого
  ведомства своя история, свои папки и свой счётчик номеров;
* `separate_wrapper` — папки-обёртки раздельные: «Постановление LSCSD №N» и
  «Постановление LSPD №N»;
* `lspd_iad` — реквизиты LSPD: Los Santos Police Department, Internal Affairs
  Division (IAD), префикс `LSPD-IAD-N`, состав полей бланка тот же;
* `both_ways` — герб и печать LSPD встроены в `data/` И программа ищет исходные
  имена файлов пользователя (его файл приоритетнее);
* устав — из слоя 3 файла базы: название акта берётся оттуда, «да же если в
  инструкции в 1 слое по другому»; `data/reestr` удалён;
* `neutral_hint` — подсказка у поля пункта устава нейтральная, без «не найден»;
* `ai_only` — список взысканий в окне не предлагается, вид определяет ИИ;
* `name_in_request` — заявка IAD называет устав своего ведомства;
* `fix_now` — период успокоения после успешного прикрепления: дубли вложений
  не появляются.

Что проверяем:

1. подстановка ссылок прокурора в раздел VI (в том числе две ссылки одного
   домена — по подписи ИИ и строке обращения), пересчёт `materials_links`,
   исчезновение замечания самопроверки, кликабельность в HTML и полный адрес в
   строках PNG;
2. имя страницы дела — только номер; страницы PNG — прежние;
3. цепочка имени прокурора и инициалы «JR»;
4. сквозная нумерация дел по журналу и повтор номера только на новое дело;
5. окно IAD открывается: страж `hasattr`, понятное окно ошибки, у окна Прокурора
   та же страховка;
6. ведомства: реквизиты, устав из слоя 3, независимые номера, истории и папки;
7. герб и печать LSPD — встроенные и пользовательские, приоритет пользователя;
8. устава в `data/` нет: подсказки нейтральные, списка взысканий нет, заявка
   называет устав, проверки не ссылаются на чужие пункты;
9. период успокоения автодогрузки (порог, счётчик, повторный замер, порядок);
10. отметки выпуска 2.34.0, README, changelog, навигация, аудит, архив.
"""

from __future__ import annotations

import ast
import json
import re
import tarfile
import tempfile
import unittest
from pathlib import Path

import doc_render as render
import dossier
import upload_gate as ugate
from test_v68_adaptive import _method, _src

import gov_case as gcase
import postanovlenie_data as pdoc

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent

MAIN = "main.py"
UI = "postanovlenie_ui.py"
DATA = "postanovlenie_data.py"
RENDER = "doc_render.py"
DOSSIER = "dossier.py"
CASES = "gov_case.py"
GATE = "upload_gate.py"
CONFIG = "config.py"
DIAG = "diagnostics.py"
BROWSER = "native_browser.py"
BUILD_PS1 = "build_nuitka_standalone.ps1"
BUILD_NOTE = "СБОРКА_NUITKA.txt"
README = "README.md"
CHANGELOG = "ИСПРАВЛЕНИЯ_v78.md"
#: Навигационный файл заметок и аудит решений живут в КОРНЕ репозитория: они
#: общие для всех выпусков (просьба пользователя от 03.12.2026).
NAVIGATION = "НАВИГАЦИЯ.md"
AUDIT = "АУДИТ_отвергнутые_решения.md"
ARCHIVE = "TestLegalUniversal_v78_полная_версия.tar.gz"

#: Сколько тестов прогоняется по всей папке выпуска v78. Пинится в
#: `ИСПРАВЛЕНИЯ_v78.md` и в README строкой «Ran 2084» — меняем вместе с ними.
TOTAL_TESTS = 2084


# --------------------------------------------------------------------------- #
#  Заготовки: дословные данные выгрузки «Постановление_78.7z»
# --------------------------------------------------------------------------- #

#: Раздел «VI. МАТЕРИАЛЫ ДЕЛА» из ответа ИИ (дело `DJA-02122026OGP-01`):
#: подписи ИИ на месте, а вместо адресов — голые домены.
AI_MATERIALS = """Копия паспорта заявителя Marcus Nomad: skrinshoter.ru
Видеозапись № 1 применения специальных средств и огнестрельного оружия: youtube.com
Видеозапись № 2 задержания и посадки в служебный автомобиль: youtube.com"""

#: Строки обращения прокурора (`appeal_raw` дела № 1) — те же материалы, но с
#: полными адресами и своими подписями.
APPEAL_MATERIALS = """1. Данные заявителя
Копия документа, удостоверяющего личность: копия паспорта Marcus Nomad. https://skrinshoter.ru/selSGMai9Gn?a
2) Видеозапись № 1: открыть запись. https://www.youtube.com/watch?v=DGFMUYgu6_g
3) Видеозапись № 2: открыть запись. https://www.youtube.com/watch?v=DuOUcd8pPyY"""

#: Ссылки, которые прокурор дал в обращении.
APPEAL_LINKS = ("https://skrinshoter.ru/selSGMai9Gn?a",
                "https://www.youtube.com/watch?v=DGFMUYgu6_g",
                "https://www.youtube.com/watch?v=DuOUcd8pPyY")

#: Ответы этапов дела: в каждом стоит «Постановление вынес: Jonathan Raine».
STAGE_ANSWER = """===ПОСТАНОВЛЕНИЕ===
Номер документа: 0001-3
Вид документа: О возбуждении уголовного дела по обращению
Постановление вынес: Jonathan Raine
Должность: Прокурор штата Сан-Андреас
===КОНЕЦ ПОСТАНОВЛЕНИЯ==="""

#: Разделы дела, которые ИИ вернул (сокращено до проверяемого).
DOSSIER_FIELDS = {
    "number": "DJA-02122026JR-01",
    "directed": "Окружной Суд штата Сан-Андреас",
    "date": "02.12.2026",
    "defendants": "Saturn Killa (ID-карта № 4417)",
    "general": "Офис Генерального прокурора штата Сан-Андреас; Прокурор штата "
               "Сан-Андреас Jonathan Raine (удостоверение № 198632).",
    "preamble": "Я, Прокурор штата Сан-Андреас Jonathan Raine, рассмотрев "
                "обращение гражданина Marcus Nomad, установил признаки "
                "должностных преступлений.",
    "course": "02.12.2026 — поступление обращения; 02.12.2026 23:36 — "
              "постановление № 0001-3 о возбуждении уголовного дела.",
    "legal": "Статья 286 Уголовного кодекса — превышение должностных полномочий.",
    "indictment": "Первый эпизод — 02.12.2026 около 17:29, применение "
                  "огнестрельного оружия без оснований.",
    "materials": AI_MATERIALS,
    "author": "Прокурор штата Сан-Андреас Jonathan Raine; 02.12.2026; J. Raine",
}


class FakeCase:
    """Дело прокурора без PyQt: те же поля, что читает `dossier.py`."""

    def __init__(self, number="1", appeal_raw=APPEAL_MATERIALS, **kw):
        self.number = number
        self.appeal_raw = appeal_raw
        self.appeal_number = ""
        self.facts_video = str(kw.get("facts_video", ""))
        self.facts_against = str(kw.get("facts_against", ""))
        self.facts_for = str(kw.get("facts_for", ""))
        self.own_decision = str(kw.get("own_decision", ""))
        self.work_nodes = list(kw.get("work_nodes", []))
        self.work_chains = list(kw.get("work_chains", []))
        self.stages = list(kw.get("stages", []))
        self.work_plan = list(kw.get("work_plan", []))
        self.intake_fields = dict(kw.get("intake_fields", {}))
        self.dossier = dict(kw.get("dossier", {}))
        self.dossier_history = list(kw.get("dossier_history", []))

    def keyword(self, key: str) -> str:
        return str(self.intake_fields.get(key, "") or "")


def _fields(**kw) -> dict:
    fields = dict(DOSSIER_FIELDS)
    fields.update(kw)
    return fields


def _class_src(source: str, name: str) -> str:
    """Исходник класса целиком: `run` в `main.py` не один, `_method` не годится."""
    start = source.index(f"class {name}")
    rest = source[start:]
    tail = rest.find("\nclass ")
    return rest if tail < 0 else rest[:tail]


# --------------------------------------------------------------------------- #
#  1. Ссылки раздела «VI. МАТЕРИАЛЫ ДЕЛА» (решение `restore_links`)
# --------------------------------------------------------------------------- #

class MaterialsLinksRestoredTests(unittest.TestCase):
    """Голый домен ИИ заменяется полной ссылкой прокурора из памяти дела."""

    def setUp(self):
        self.case = FakeCase(work_nodes=[{"kind": "measure",
                                          "answer": STAGE_ANSWER}])
        self.fields = _fields(materials=AI_MATERIALS, materials_links=[])

    def test_bare_domains_are_replaced_by_the_prosecutor_links(self):
        restored = dossier.restore_material_links(self.fields, self.case)
        self.assertEqual(restored, 3)
        for link in APPEAL_LINKS:
            self.assertIn(link, self.fields["materials"])

    def test_ai_captions_are_kept(self):
        """Подписи ИИ остаются: заменяется только адрес (решение пользователя)."""
        dossier.restore_material_links(self.fields, self.case)
        for caption in ("Копия паспорта заявителя Marcus Nomad",
                        "Видеозапись № 1 применения специальных средств",
                        "Видеозапись № 2 задержания и посадки"):
            self.assertIn(caption, self.fields["materials"])

    def test_two_links_of_one_domain_are_told_apart(self):
        """Две строки «youtube.com» получают две РАЗНЫЕ записи видеоприложения."""
        dossier.restore_material_links(self.fields, self.case)
        lines = [line for line in self.fields["materials"].splitlines() if line.strip()]
        first = next(line for line in lines if "№ 1" in line)
        second = next(line for line in lines if "№ 2" in line)
        self.assertIn("DGFMUYgu6_g", first)
        self.assertIn("DuOUcd8pPyY", second)
        self.assertNotIn("DuOUcd8pPyY", first)

    def test_full_links_are_not_touched(self):
        """Строка, где ИИ уже дал полный адрес, остаётся как есть."""
        materials = "Постановление о возбуждении: " + APPEAL_LINKS[0]
        fields = _fields(materials=materials)
        self.assertEqual(dossier.restore_material_links(fields, self.case), 0)
        self.assertEqual(fields["materials"], materials)

    def test_materials_links_are_recounted(self):
        """`materials_links` пересчитывается — по нему пишут `links=N` в журнал."""
        dossier.restore_material_links(self.fields, self.case)
        self.assertEqual(sorted(self.fields["materials_links"]),
                         sorted(APPEAL_LINKS))

    def test_check_dossier_no_longer_reports_lost_links(self):
        """Замечание «Ссылки … не попали в раздел» исчезает вместе с дефектом."""
        before = dossier.check_dossier(_fields(materials=AI_MATERIALS,
                                               materials_links=[]), self.case)
        self.assertTrue(any("не попали в раздел" in note for note in before), before)
        fields = _fields(materials=AI_MATERIALS, materials_links=[])
        dossier.restore_material_links(fields, self.case)
        after = dossier.check_dossier(fields, self.case)
        self.assertFalse(any("не попали в раздел" in note for note in after), after)

    def test_links_are_taken_from_the_case_memory(self):
        """Источник ссылок — обращение, видеофиксация, доводы и решение."""
        case = FakeCase(appeal_raw="", facts_video=APPEAL_MATERIALS)
        fields = _fields(materials=AI_MATERIALS, materials_links=[])
        self.assertEqual(dossier.restore_material_links(fields, case), 3)

    def test_without_a_case_nothing_changes(self):
        fields = _fields(materials=AI_MATERIALS)
        self.assertEqual(dossier.restore_material_links(fields, None), 0)
        self.assertEqual(fields["materials"], AI_MATERIALS)

    def test_unknown_domain_is_left_alone(self):
        """Домена нет в памяти дела — в подписи не остаётся голого домена.

        Пин переписан в v91 (решение пользователя `link_and_fix`, выгрузка
        «Постановление_91.7z»: строка «Фотофиксация удостоверения и
        опознавательного знака сотрудника: imgur.com» печаталась в .html без
        ссылки). Правила v78 сохранены: подпись материала ИИ не переписывается,
        подставленных ссылок нет (возврат 0). Изменился хвост строки — если
        полного адреса в памяти дела нет, голый домен из подписи убирается:
        текст, похожий на адрес, который не открывается, в деле не печатается.
        """
        fields = _fields(materials="Скриншот: example.org")
        self.assertEqual(dossier.restore_material_links(fields, self.case), 0)
        self.assertEqual(fields["materials"], "Скриншот")


class MaterialsLinksInDocumentsTests(unittest.TestCase):
    """HTML — кликабельная ссылка, PNG — полный адрес текстом."""

    def setUp(self):
        self.case = FakeCase(work_nodes=[{"answer": STAGE_ANSWER}])
        self.fields = _fields(materials=AI_MATERIALS, materials_links=[])
        dossier.restore_material_links(self.fields, self.case)

    def test_html_page_has_clickable_links(self):
        page = dossier.dossier_html(self.fields, self.case.number)
        self.assertEqual(page.count("<a href=\"https://"), 3)
        for link in APPEAL_LINKS:
            self.assertIn(f'<a href="{link}"', page)
        self.assertNotIn(": youtube.com<", page)

    def test_bare_domains_alone_give_no_links(self):
        """До подстановки в странице не было ни одной ссылки — как в выгрузке."""
        page = dossier.dossier_html(_fields(materials=AI_MATERIALS), "1")
        self.assertNotIn("<a href=", page)

    def test_png_rows_carry_the_full_address(self):
        """В PNG ссылка печатается текстом: строка раздела VI — с адресом."""
        materials = self.fields["materials"]
        for link in APPEAL_LINKS:
            self.assertIn(link, materials)

    def test_long_address_fits_the_page_width(self):
        """Полный адрес не вылезает за поля бланка (иначе строка обрезалась бы)."""
        from PIL import ImageDraw
        assets = render.DocAssets(ROOT).for_gov()
        page = render._new_page(assets)
        draw = ImageDraw.Draw(page)
        font = assets.fonts.get(28, "body")
        limit = render.PAGE_W - 2 * render.MARGIN_X
        for line in self.fields["materials"].splitlines():
            for word in line.split():
                self.assertLessEqual(draw.textlength(word, font=font), limit, word)

    def test_png_pages_keep_their_names(self):
        """Страницы PNG остаются «Дело — стр. 1.png» (решение `number_only_html`)."""
        pages = dossier.render_dossier_png(self.fields, render.DocAssets(ROOT))
        self.assertTrue(pages)
        with tempfile.TemporaryDirectory() as tmp:
            paths = dossier.save_dossier_pages(pages, Path(tmp), "Дело")
            names = [path.name for path in paths]
        self.assertEqual(names[0], "Дело — стр. 1.png")
        self.assertEqual(names, [f"Дело — стр. {i}.png" for i in range(1, len(names) + 1)])


class DossierFileNameTests(unittest.TestCase):
    """Имя страницы дела — только номер делопроизводства."""

    def test_html_name_has_no_prefix(self):
        block = _method(_src(MAIN), "_apply_gov_dossier")
        self.assertIn(".html", block)
        self.assertNotIn('f"Дело-{', block)
        self.assertRegex(block, r"html_path = folder / \(\s*\n?\s*f\"\{fields\.get\('number'\)")

    def test_png_stem_is_still_delo(self):
        """v82 (`dossier_html_only`): в папке дела PNG больше не формируется.

        Прежнее правило «основа имени страниц PNG — „Дело“» проверяется на
        самой функции `dossier.save_dossier_pages` (она сохранена и работает
        так же), а обработчик дела её не вызывает: в папке «Дело — итог по
        обращению» остаются только HTML, заявка, ИИ-ответ и проверка.
        """
        block = _method(_src(MAIN), "_apply_gov_dossier")
        self.assertNotIn("save_dossier_pages", block)
        self.assertIn("png_paths = []", block)
        source = _src("dossier.py")
        self.assertIn('f"{stem} — стр. {index}.png"', source)

    def test_comment_explains_the_decision(self):
        block = _method(_src(MAIN), "_apply_gov_dossier")
        self.assertIn("number_only_html", block)


# --------------------------------------------------------------------------- #
#  2. Инициалы прокурора (решение `template_first`)
# --------------------------------------------------------------------------- #

class ProsecutorInitialsTests(unittest.TestCase):
    """«Jonathan Raine» → «JR» вместо запасного «OGP»."""

    def test_number_uses_the_initials(self):
        from datetime import datetime
        when = datetime(2026, 12, 2)
        self.assertEqual(dossier.make_dossier_number("Jonathan Raine", when=when, seq=1),
                         "DJA-02122026JR-01")

    def test_empty_name_falls_back_to_ogp(self):
        from datetime import datetime
        self.assertEqual(dossier.make_dossier_number("", when=datetime(2026, 12, 2)),
                         "DJA-02122026OGP-01")

    def test_name_is_taken_from_the_printed_decisions(self):
        case = FakeCase(work_nodes=[{"kind": "intake", "answer": STAGE_ANSWER}])
        self.assertEqual(dossier.prosecutor_from_case(case), "Jonathan Raine")

    def test_the_next_field_is_not_swallowed(self):
        """«…Jonathan Raine\nДолжность: Прокурор…» даёт имя, а не «Raine Должность»."""
        answer = "===ПОСТАНОВЛЕНИЕ===\nПостановление вынес: Marcus Nomad\n" \
                 "Должность: Куратор отдела IAD\n===КОНЕЦ ПОСТАНОВЛЕНИЯ==="
        case = FakeCase(work_nodes=[{"answer": answer}])
        self.assertEqual(dossier.prosecutor_from_case(case), "Marcus Nomad")

    def test_fields_on_one_line_are_cut_at_the_field_word(self):
        answer = "Постановление вынес: Jonathan Raine Должность: Прокурор штата"
        case = FakeCase(work_nodes=[{"answer": answer}])
        self.assertEqual(dossier.prosecutor_from_case(case), "Jonathan Raine")

    def test_initials_of_the_found_name_go_into_the_number(self):
        from datetime import datetime
        case = FakeCase(work_nodes=[{"answer": STAGE_ANSWER}])
        name = dossier.prosecutor_from_case(case)
        number = dossier.make_dossier_number(name, when=datetime(2026, 12, 2), seq=1)
        self.assertEqual(number, "DJA-02122026JR-01")

    def test_name_is_taken_from_the_chain_nodes(self):
        case = FakeCase(work_nodes=[],
                        work_chains=[{"nodes": {"2.2": {"answer": STAGE_ANSWER}}}])
        self.assertEqual(dossier.prosecutor_from_case(case), "Jonathan Raine")

    def test_rank_words_are_not_taken_for_a_name(self):
        """«Прокурор штата Сан-Андреас …» — должность, а не имя."""
        case = FakeCase(appeal_raw="", own_decision="Прокурор штата Сан-Андреас")
        self.assertEqual(dossier.prosecutor_from_case(case), "")

    def test_main_asks_the_template_first(self):
        """Цепочка: «Шаблон» → постановления дела → поле формы → реквизиты этапа 1."""
        block = _method(_src(MAIN), "_dossier_prosecutor")
        self.assertIn("template_first", block)
        # Порядок смотрим по КОДУ: в пояснении метода источники названы раньше.
        code = block[block.index('"""', block.index('"""') + 3) + 3:]
        positions = [code.index("document_defaults"),
                     code.index("prosecutor_from_case"),
                     code.index("_prosecutor_name"),
                     code.index('case.keyword("author_name")')]
        self.assertEqual(positions, sorted(positions), positions)

    def test_dossier_request_carries_the_prosecutor_and_the_applicant(self):
        case = FakeCase(intake_fields={}, work_nodes=[{"answer": STAGE_ANSWER}])
        request = dossier.dossier_request(case, "Jonathan Raine",
                                          number="DJA-02122026JR-01")
        self.assertIn("Прокурор: Jonathan Raine", request)
        self.assertIn("DJA-02122026JR-01", request)
        # Пустой строки «Заявитель: » в заявке больше нет (дефект v72–v77).
        self.assertNotIn("Заявитель: \n", request)

    def test_unknown_applicant_is_said_out_loud(self):
        request = dossier.dossier_request(FakeCase(appeal_raw=""), "Jonathan Raine")
        self.assertIn("Заявитель: не указан", request)

    def test_applicant_is_found_without_a_get_method(self):
        """У дела прокурора нет метода `get` — прежняя строка давала пустое имя."""
        case = FakeCase(appeal_raw="ОБРАЩЕНИЕ\nОт: Marcus Nomad.\n"
                                   "Данные о заявителе: Marcus Nomad")
        self.assertFalse(hasattr(case, "get"))
        self.assertEqual(dossier.case_applicant(case), "Marcus Nomad")

    def test_applicant_is_taken_from_the_intake_fields(self):
        case = FakeCase(intake_fields={"applicant_name": "Saturn Killa"})
        self.assertEqual(dossier.case_applicant(case), "Saturn Killa")


# --------------------------------------------------------------------------- #
#  3. Сквозная нумерация дел (решение `global_seq`)
# --------------------------------------------------------------------------- #

class GlobalDossierSeqTests(unittest.TestCase):
    """Счётчик дел живёт в общем журнале и не сбрасывается по новому обращению."""

    def _store(self, tmp) -> gcase.GovCaseStore:
        return gcase.GovCaseStore(Path(tmp) / "postanovleniya")

    def test_first_case_starts_with_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._store(tmp)
            self.assertEqual(store.next_dossier_seq(), 1)

    def test_second_appeal_does_not_reset_the_number(self):
        """Главное замечание: новое обращение не начинает нумерацию заново."""
        with tempfile.TemporaryDirectory() as tmp:
            store = self._store(tmp)
            first = gcase.GovCase(number="1", appeal_raw="Обращение первое")
            first.add_dossier_history({"number": "DJA-02122026JR-01"})
            store.save(first, force=True)
            second = gcase.GovCase(number="2", appeal_raw="Обращение второе")
            store.save(second, force=True)
            self.assertEqual(store.next_dossier_seq(), 2)

    def test_number_grows_with_every_collected_dossier(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._store(tmp)
            case = gcase.GovCase(number="1", appeal_raw="Обращение")
            for index in (1, 2, 3):
                case.add_dossier_history(
                    {"number": f"DJA-0212202{index}JR-{index:02d}"})
                store.save(case, force=True)
                self.assertEqual(store.next_dossier_seq(), index + 1)

    def test_records_without_a_number_are_counted_too(self):
        # Пин переписан в v91 (решение пользователя `dja_number_registry`:
        # «Если в Документ -> Goverment нету дел, то с 1, если дела уже есть то
        # с первого свободного номера, этот свободный порядковый номер хранить
        # где-то и записывать в файлы»). Порядковый номер теперь берётся ИЗ
        # НОМЕРА дела (`dossier.seq_of`, хвост «DJA-…-NN») и из реестра
        # `postanovleniya/dossier_numbers.json`, а не счётчиком записей: у
        # записи журнала без номера порядкового номера нет, и первый свободный
        # остаётся единицей. Правило v78 `global_seq` сохранено — номер дела
        # ДРУГОГО обращения по-прежнему занимает свой порядковый номер.
        with tempfile.TemporaryDirectory() as tmp:
            store = self._store(tmp)
            case = gcase.GovCase(number="1", appeal_raw="Обращение")
            case.add_dossier_history({"when": "02.12.2026 23:41"})
            store.save(case, force=True)
            self.assertEqual(store.next_dossier_seq(), 1)
            other = gcase.GovCase(number="2", appeal_raw="Обращение второе")
            other.add_dossier_history({"number": "DJA-02122026JR-01"})
            store.save(other, force=True)
            self.assertEqual(store.next_dossier_seq(), 2)

    def test_main_uses_the_journal_counter(self):
        # Пин переписан в v91 (`dja_number_registry`): `_dossier_number` берёт
        # занятые порядковые номера ОБЩЕГО журнала раздела (`used_dossier_seqs`
        # по обоим режимам) и первый свободный (`dossier.free_seq`), а
        # назначенный номер сразу пишет в реестр (`reserve_dossier_seq`).
        # Решение v78 `global_seq` сохранено в докстринге метода.
        block = _method(_src(MAIN), "_dossier_number")
        self.assertIn("used_dossier_seqs", block)
        self.assertIn("free_seq", block)
        self.assertIn("reserve_dossier_seq", block)
        self.assertIn("global_seq", block)
        self.assertNotIn("len(case.dossier_history or []) + 1", _src(MAIN))

    def test_the_number_of_a_running_request_is_reused(self):
        """Автоповтор заявки дела не расходует следующий номер."""
        block = _method(_src(MAIN), "_dossier_number")
        self.assertIn("in_flight", block)
        self.assertIn("collected", block)

    def test_request_and_answer_share_one_number(self):
        request = _method(_src(MAIN), "_gov_dossier_request")
        answer = _method(_src(MAIN), "_apply_gov_dossier")
        self.assertIn("self._dossier_number(case, prosecutor)", request)
        self.assertIn("self._dossier_number(case, prosecutor)", answer)


# --------------------------------------------------------------------------- #
#  4. Окно «Постановление IAD» открывается (решение `guard_and_dialog`)
# --------------------------------------------------------------------------- #

class IadWindowOpensTests(unittest.TestCase):
    """Падение `AttributeError` убрано, а ошибка открытия объяснена."""

    def test_the_dialog_has_no_dossier_signal(self):
        """Причина падения: у окна IAD сигнала `dossier_requested` нет."""
        source = _src(UI)
        block = _class_src(source, "PostanovlenieDialog")
        self.assertNotIn("dossier_requested = pyqtSignal", block)
        self.assertIn("formed = pyqtSignal", block)
        self.assertIn("restart_requested = pyqtSignal", block)

    def test_every_signal_is_connected_behind_a_guard(self):
        block = _method(_src(MAIN), "_open_postanovlenie")
        connects = re.findall(r"dlg\.(\w+)\.connect", block)
        self.assertIn("dossier_requested", connects)
        guards = re.findall(r'if hasattr\(dlg, "(\w+)"\):', block)
        for name in connects:
            if name == "formed":
                continue                # сигнал объявлен в окне всегда
            self.assertIn(name, guards, f"нет стража для {name}")

    def test_opening_is_wrapped_and_explained(self):
        block = _method(_src(MAIN), "_open_postanovlenie")
        self.assertIn("except Exception as exc:", block)
        self.assertIn('_show_open_failed("Постановление IAD", exc)', block)
        self.assertIn("guard_and_dialog", block)

    def test_the_failure_dialog_names_the_window_the_reason_and_the_log(self):
        block = _method(_src(MAIN), "_show_open_failed")
        self.assertIn("Не удалось открыть", block)
        self.assertIn("reason", block)
        self.assertIn("LOG_DIR", block)
        self.assertIn("Журнал:", block)
        self.assertIn("QMessageBox.warning", block)

    def test_the_prosecutor_window_has_the_same_guard(self):
        block = _method(_src(MAIN), "_open_postanovlenie_prokurora")
        # v80: подпись окна в страховке берёт режим — «Рассмотреть Обращение»
        # или «Постановление Прокурора» (`gov_modes`).
        self.assertIn('gmodes.text(self._gov_mode, "document_label")', block)
        self.assertIn("_show_open_failed(", block)

    def test_failures_are_written_to_the_journal(self):
        source = _src(MAIN)
        self.assertIn('diag.exception("documents.open_failed")', source)
        self.assertIn('"documents.open_failed_dialog"', source)


# --------------------------------------------------------------------------- #
#  5. Переключатель ведомств (решения `lspd_iad`, `fully_separate`,
#     `separate_wrapper`)
# --------------------------------------------------------------------------- #

class DepartmentProfileTests(unittest.TestCase):
    """Реквизиты ведомств окна «Постановление IAD»."""

    def test_two_departments_are_known(self):
        # v81 (`fib_id_stamp`): к LSCSD и LSPD добавился FIB — аналог IAD.
        self.assertEqual(pdoc.department_keys(), ("LSCSD", "LSPD", "FIB"))

    def test_lspd_requisites(self):
        profile = pdoc.department("LSPD")
        self.assertEqual(profile.vedomstvo, "LOS SANTOS POLICE DEPARTMENT")
        self.assertEqual(profile.podrazdelenie, "INTERNAL AFFAIRS DIVISION (IAD)")
        self.assertEqual(profile.prefix, "LSPD-IAD")

    def test_charter_names_come_from_the_base_file(self):
        """Название акта — из слоя 3 базы, а не из инструкции (решение пользователя)."""
        self.assertEqual(pdoc.charter_title("LSCSD"),
                         "Устав Los Santos County Sheriff Department")
        self.assertEqual(pdoc.charter_title("LSPD"),
                         "Устав Департамента полиции Лос-Сантос")

    def test_unknown_department_falls_back_to_lscsd(self):
        self.assertEqual(pdoc.department("").key, "LSCSD")
        # v81 (`fib_id_stamp`): FIB стал своим ведомством, неизвестным
        # остался любой чужой ключ.
        self.assertEqual(pdoc.department("XYZ").key, "LSCSD")

    def test_department_of_the_fraction(self):
        self.assertEqual(pdoc.department_of_fraction("LSPD"), "LSPD")
        self.assertEqual(pdoc.department_of_fraction("Департамент полиции"), "LSPD")
        self.assertEqual(pdoc.department_of_fraction("LSCSD"), "LSCSD")
        self.assertEqual(pdoc.department_of_fraction(""), "LSCSD")

    def test_document_header_follows_the_department(self):
        doc = pdoc.Postanovlenie(department="LSPD")
        self.assertEqual(doc.vedomstvo, "LOS SANTOS POLICE DEPARTMENT")
        self.assertEqual(doc.podrazdelenie, "INTERNAL AFFAIRS DIVISION (IAD)")
        self.assertEqual(pdoc.Postanovlenie().vedomstvo, pdoc.DEFAULT_VEDOMSTVO)

    def test_department_survives_the_history_snapshot(self):
        doc = pdoc.Postanovlenie(department="lspd")
        self.assertEqual(doc.department, "LSPD")
        again = pdoc.Postanovlenie.from_dict(doc.history_payload())
        self.assertEqual(again.department, "LSPD")

    def test_old_snapshot_counts_as_lscsd(self):
        payload = pdoc.Postanovlenie().history_payload()
        payload.pop("department", None)
        self.assertEqual(pdoc.Postanovlenie.from_dict(payload).department, "LSCSD")


class DepartmentNumbersTests(unittest.TestCase):
    """Номера ведомств независимы (решение `fully_separate`)."""

    def test_prefixes_are_different(self):
        self.assertEqual(pdoc.doc_prefix_for("LSCSD"), "LSCSD-IAD")
        self.assertEqual(pdoc.doc_prefix_for("LSPD"), "LSPD-IAD")

    def test_foreign_numbers_do_not_move_the_counter(self):
        doc = pdoc.Postanovlenie(department="LSCSD")
        self.assertEqual(doc.auto_number(["LSPD-IAD-40"], prefix="LSCSD-IAD"),
                         "LSCSD-IAD-1")
        lspd = pdoc.Postanovlenie(department="LSPD")
        self.assertEqual(lspd.auto_number(["LSCSD-IAD-40"], prefix="LSPD-IAD"),
                         "LSPD-IAD-1")

    def test_own_history_gives_the_next_number(self):
        doc = pdoc.Postanovlenie(department="LSPD")
        self.assertEqual(doc.auto_number(["LSPD-IAD-3", "LSPD-IAD-7"],
                                         prefix="LSPD-IAD"), "LSPD-IAD-8")

    def test_department_is_recognised_from_the_number(self):
        self.assertEqual(pdoc.department_of_number("LSPD-IAD-7"), "LSPD")
        self.assertEqual(pdoc.department_of_number("LSCSD-IAD-7"), "LSCSD")
        self.assertEqual(pdoc.department_of_number("IAD-7"), "LSCSD")

    def test_wrappers_are_separate(self):
        """Решение `separate_wrapper`: обёртки «Постановление LSCSD/LSPD».

        v84 (пункт 1 «Обратная свзяь.docx», решение `single_wrapper`): номер
        документа из имени обёртки убран — у ведомства одна папка, а выдачи
        различают папки «LSCSD-IAD-1», «LSPD-IAD-1» внутри неё.
        """
        self.assertEqual(pdoc.iad_folder_name("LSCSD-IAD-1"),
                         "Постановление LSCSD")
        self.assertEqual(pdoc.iad_folder_name("LSPD-IAD-1"),
                         "Постановление LSPD")
        with tempfile.TemporaryDirectory() as tmp:
            first = pdoc.doc_folder(tmp, "LSCSD-IAD-1")
            second = pdoc.doc_folder(tmp, "LSPD-IAD-1")
            self.assertNotEqual(first.parent, second.parent)
            self.assertTrue(first.parent.is_dir() and second.parent.is_dir())


class DepartmentHistoryTests(unittest.TestCase):
    """У каждого ведомства своя история и свой список в окне."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "postanovleniya"

    def tearDown(self):
        self._tmp.cleanup()

    def _history(self, key):
        return pdoc.DocumentHistory(self.root, department=key)

    def test_folders_are_separate(self):
        self.assertEqual(self._history("LSCSD").folder.name, "iad")
        self.assertEqual(self._history("LSPD").folder.name, "iad_lspd")

    def test_records_do_not_mix(self):
        lscsd, lspd = self._history("LSCSD"), self._history("LSPD")
        lscsd.save(pdoc.Postanovlenie(doc_number="LSCSD-IAD-1"))
        lspd.save(pdoc.Postanovlenie(doc_number="LSPD-IAD-1", department="LSPD"))
        self.assertEqual([doc.get("doc_number") for _p, _d, doc in lscsd.items()],
                         ["LSCSD-IAD-1"])
        self.assertEqual([doc.get("doc_number") for _p, _d, doc in lspd.items()],
                         ["LSPD-IAD-1"])
        self.assertEqual(lscsd.used_numbers(), ["LSCSD-IAD-1"])
        self.assertEqual(lspd.used_numbers(), ["LSPD-IAD-1"])

    def test_old_records_stay_with_lscsd(self):
        """Снимки v41–v77 не имеют ведомства — они остаются у LSCSD."""
        history = self._history("LSCSD")
        payload = pdoc.Postanovlenie(doc_number="LSCSD-IAD-9").history_payload()
        payload.pop("department", None)
        path = history.folder / "20261202-204312.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(history.used_numbers(), ["LSCSD-IAD-9"])
        self.assertEqual(self._history("LSPD").used_numbers(), [])

    def test_clearing_one_department_keeps_the_other(self):
        lscsd, lspd = self._history("LSCSD"), self._history("LSPD")
        lscsd.save(pdoc.Postanovlenie(doc_number="LSCSD-IAD-1"))
        lspd.save(pdoc.Postanovlenie(doc_number="LSPD-IAD-1", department="LSPD"))
        lspd.delete_all()
        self.assertEqual(lspd.items(), [])
        self.assertEqual(len(lscsd.items()), 1)

    def test_main_keeps_a_history_per_department(self):
        block = _method(_src(MAIN), "_document_history")
        self.assertIn("_doc_history_by_department", block)
        self.assertIn("history_kind_for", block)
        self.assertIn("department=key", block)


class DepartmentSwitcherTests(unittest.TestCase):
    """Переключатель ведомств ВНУТРИ окна «Постановление IAD»."""

    def setUp(self):
        self.source = _src(UI)

    def test_switcher_is_removed_and_the_department_is_bound(self):
        # v80, пункт 4 обратной связи (`two_histories`): переключатель
        # «Постановление выносит» УБРАН — ведомство жёстко привязано к
        # разделу окна «Документы» (LSPD → LSPD, Sheriff Department →
        # LSCSD). Проверка v78 «комбобокс построен на форме» снята решением
        # пользователя; вместо неё — ведомство показывается строкой и
        # применяется тем же методом `_on_department_changed`.
        form = _method(self.source, "_build_form_tab")
        self.assertNotIn("cb_department", form)
        self.assertIn("self.department_bound", form)
        self.assertIn("Постановление выносит", form)
        self.assertIn("Ведомство", form)
        self.assertIn("_on_department_changed", _method(self.source,
                                                        "set_document"))

    def test_switching_updates_requisites_number_history_and_assets(self):
        block = _method(self.source, "_on_department_changed")
        for token in ("profile.vedomstvo", "profile.podrazdelenie",
                      "profile.charter", "_history_for", "_suggest_number",
                      "for_department", "_refresh_history",
                      "documents.department_switched"):
            self.assertIn(token, block)

    def test_history_is_taken_per_department(self):
        block = _method(self.source, "_history_for")
        self.assertIn("fully_separate", block)
        self.assertIn("profile.history_kind", block)
        self.assertIn("department=profile.key", block)

    def test_the_form_remembers_the_department_of_a_loaded_document(self):
        block = _method(self.source, "set_document")
        self.assertIn("pdata.department(", block)
        self.assertIn("_on_department_changed", block)

    def test_collected_document_carries_the_department(self):
        self.assertIn("doc.department = self.department",
                      _method(self.source, "_collect"))

    def test_default_department_follows_the_template(self):
        block = _method(self.source, "__init__")
        self.assertIn("department_of_fraction", block)

    def test_menu_button_mentions_both_departments(self):
        # v80 (`two_histories`): одной кнопки «Постановление IAD» с
        # подсказкой про «LSCSD и LSPD» больше нет — ведомства разнесены по
        # разделам окна «Документы», и оба по-прежнему доступны.
        block = _src(MAIN)
        menu = _src("documents_menu.py")
        self.assertIn('"LSPD"', menu)
        self.assertIn('"LSCSD"', menu)
        self.assertIn("department=department", block)

    def test_client_passes_the_department_history(self):
        # v80 (`two_histories`): историю окну передаёт раздел «Документы» —
        # ведомство приходит параметром, а не выбирается в окне.
        block = _method(_src(MAIN), "_open_postanovlenie")
        self.assertIn("history=self._document_history(department)", block)
        self.assertIn("department=department", block)
        self.assertIn("assets=self._document_assets()", block)


# --------------------------------------------------------------------------- #
#  6. Герб и печать LSPD (решение `both_ways`)
# --------------------------------------------------------------------------- #

class LspdAssetsTests(unittest.TestCase):
    """Встроенные копии в `data/` И поиск исходных имён пользователя."""

    def test_bundled_assets_are_in_the_release(self):
        for name in ("gerb_lspd.png", "stamp_lspd.png"):
            path = ROOT / "data" / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 100_000, name)

    def test_assets_are_found_by_the_renderer(self):
        assets = render.DocAssets(ROOT)
        described = assets.describe()
        self.assertTrue(described["gerb_lspd"].endswith("gerb_lspd.png"))
        self.assertTrue(described["pechat_lspd"].endswith("stamp_lspd.png"))

    def test_lspd_blank_gets_its_own_coat_and_stamp(self):
        assets = render.DocAssets(ROOT)
        lspd = assets.for_department("LSPD")
        self.assertTrue(str(lspd.coat).endswith("gerb_lspd.png"))
        self.assertTrue(str(lspd.stamp).endswith("stamp_lspd.png"))
        lscsd = assets.for_department("LSCSD")
        self.assertTrue(str(lscsd.coat).endswith("gerb_lscsd.png"))
        self.assertIs(lscsd, assets)

    def test_user_files_win_over_the_bundled_copies(self):
        """«LSPD_Coat of arms.png» в папке программы приоритетнее встроенного."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "data").mkdir()
            for name in ("gerb_lspd.png", "stamp_lspd.png",
                         "gerb_lscsd.png", "stamp_lscsd.png"):
                (base / "data" / name).write_bytes(
                    (ROOT / "data" / name).read_bytes())
            (base / "LSPD_Coat of arms.png").write_bytes(
                (ROOT / "data" / "gerb_gov.png").read_bytes())
            (base / "LSPD_Stamp.png").write_bytes(
                (ROOT / "data" / "stamp_gov.png").read_bytes())
            assets = render.DocAssets(base)
            self.assertEqual(Path(assets.coat_lspd).name, "LSPD_Coat of arms.png")
            self.assertEqual(Path(assets.stamp_lspd).name, "LSPD_Stamp.png")
            self.assertEqual(Path(assets.for_department("LSPD").coat).name,
                             "LSPD_Coat of arms.png")

    def test_rendering_uses_the_department_assets(self):
        # v79: ведомство берётся из префикса номера ответа (`folder_department`)
        # и оно же задаёт папку, герб, печать и историю — один источник.
        block = _method(_src(MAIN), "_apply_iad_answer")
        self.assertIn("for_department(answer_department)", block)
        self.assertIn("pdoc.folder_department(", block)

    def test_transparent_background_is_accepted(self):
        """Файлы пользователя — RGBA с прозрачным фоном: берутся как есть."""
        from PIL import Image
        with Image.open(ROOT / "data" / "gerb_lspd.png") as image:
            self.assertEqual(image.mode, "RGBA")


# --------------------------------------------------------------------------- #
#  7. Устав — в файле базы, а не в `data/` (решения `neutral_hint`, `ai_only`,
#     `name_in_request`)
# --------------------------------------------------------------------------- #

class CharterLivesInTheBaseTests(unittest.TestCase):
    """`data/reestr` удалён: уставы LSCSD и LSPD лежат в слое 3 файла базы."""

    def test_the_snapshot_is_gone(self):
        self.assertFalse((ROOT / "data" / "reestr").exists())
        self.assertIsNone(pdoc.default_regulation_path(ROOT / "data"))

    def test_the_client_reports_why_the_charter_is_not_loaded(self):
        block = _method(_src(MAIN), "_document_regulation")
        self.assertIn("charter_in_base_file", block)
        self.assertIn("pdoc.Regulation(path) if path else None", block)
        self.assertIn("return self._doc_regulation_cache", block)

    def test_the_request_names_the_charter_of_the_department(self):
        """Решение `name_in_request`: заявка называет устав своего ведомства."""
        lspd = pdoc.Postanovlenie(department="LSPD",
                                  situation="Нарушение порядка применения силы.",
                                  doc_number="LSPD-IAD-1")
        request = lspd.to_chat_txt()
        self.assertIn("Устав Департамента полиции Лос-Сантос", request)
        self.assertIn("из приложенной законодательной базы", request)
        lscsd = pdoc.Postanovlenie(situation="Нарушение субординации.",
                                   doc_number="LSCSD-IAD-1")
        self.assertIn("Устав Los Santos County Sheriff Department",
                      lscsd.to_chat_txt())

    def test_the_hint_is_neutral_without_a_local_charter(self):
        """Решение `neutral_hint`: никаких «не найден» при пустом уставе."""
        block = _method(_src(UI), "_check_clause")
        self.assertIn("neutral_hint", block)
        self.assertIn("profile.charter", block)
        # «не найден» — только в ветке, где устав есть: она идёт ПОСЛЕ
        # нейтральной (в пояснении метода прежняя формулировка процитирована).
        code = block[block.index('"""', block.index('"""') + 3) + 3:]
        neutral = code[:code.index("self.regulation.clause_text(clause)")]
        self.assertNotIn("не найден", neutral)
        self.assertIn("назовёт ИИ", neutral)
        self.assertIn("В загруженном уставе такой пункт не найден", code)

    def test_the_detailed_hint_survives_for_a_user_charter(self):
        block = _method(_src(UI), "_check_clause")
        self.assertIn("clause_text", block)
        self.assertIn("allowed_penalties_for", block)

    def test_the_penalty_list_is_not_offered(self):
        """Решение `ai_only`: вид взыскания определяет ИИ по уставу ведомства."""
        form = _method(_src(UI), "_build_form_tab")
        self.assertIn("ai_only", form)
        self.assertNotIn("addItems(list(penalties))", form)
        self.assertNotIn("pdata.PENALTIES", form)
        self.assertIn("self.cb_penalty.setEditable(True)", form)

    def test_the_penalty_hint_does_not_name_a_penalty(self):
        block = _method(_src(UI), "_update_penalty_hint")
        self.assertIn("ai_only", block)
        self.assertNotIn("suggest_penalty", block)
        self.assertNotIn("соразмерно взыскание", block)
        self.assertIn("profile.charter", block)

    def test_checks_do_not_quote_foreign_charter_clauses(self):
        """Для LSPD нет замечаний с пунктами 4.1, 4.4, 4.5 и 8.6 устава LSCSD."""
        doc = pdoc.Postanovlenie(
            department="LSPD", doc_number="LSPD-IAD-1",
            author_name="Jonathan Raine", author_rank="Куратор отдела IAD",
            subject_name="Saturn Killa", subject_id="4417",
            penalty="увольнение", violation_clause="пункт 5.2",
            legal_basis="Этический кодекс штата",
            situation="Нарушение порядка применения силы.")
        issues = pdoc.check_document(doc)
        joined = " ".join(issues)
        for clause in ("п. 4.4", "п. 4.5", "п. 4.1", "8.6"):
            self.assertNotIn(clause, joined)
        self.assertTrue(any("этик" in issue.lower() for issue in issues), issues)
        self.assertTrue(any("Устав Департамента полиции Лос-Сантос" in issue
                            for issue in issues), issues)

    def test_lscsd_checks_are_unchanged(self):
        doc = pdoc.Postanovlenie(
            doc_number="LSCSD-IAD-1", author_name="Marcus Nomad",
            author_rank="Куратор отдела IAD (Assistent sheriff)",
            subject_name="Aliya Nomad", subject_id="131485",
            penalty="понижение", legal_basis="п. 4.5 Устава LSCSD",
            situation="Нарушение субординации.")
        issues = pdoc.check_document(doc)
        self.assertTrue(any("п. 4.4" in issue for issue in issues), issues)

    def test_the_department_of_the_document_is_used_by_the_check(self):
        block = _method(_src(MAIN), "_apply_iad_answer")
        self.assertIn("department_key=doc.department", block)
        self.assertIn("_document_history(doc.department)", block)

    def test_the_dead_charter_reader_is_removed(self):
        self.assertNotIn("def _law_text", _src("postanovlenie_prokuror_data.py"))

    def test_the_loader_still_reads_a_charter_the_user_put_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "reestr"
            folder.mkdir()
            (folder / "Устав.json").write_text(json.dumps({
                "title": "Устав Los Santos County Sheriff Department",
                "sections": [{"n": 1, "text": "8.11 Запрещено нарушать "
                                              "субординацию. [ Строгий выговор ]"}],
            }, ensure_ascii=False), encoding="utf-8")
            path = pdoc.default_regulation_path(Path(tmp))
            self.assertIsNotNone(path)
            regulation = pdoc.Regulation(path)
            self.assertTrue(regulation.clause_text("8.11").startswith("8.11"))


# --------------------------------------------------------------------------- #
#  8. Дубли вложений (решение `fix_now`)
# --------------------------------------------------------------------------- #

class AttachmentCalmPeriodTests(unittest.TestCase):
    """Период успокоения после успешного прикрепления: дубли не появляются."""

    def test_thresholds_are_declared(self):
        self.assertGreater(float(ugate.ATTACH_CALM), 0.0)
        self.assertGreaterEqual(int(ugate.ATTACH_CONFIRM), 4)

    def test_the_calm_period_is_longer_than_the_debounce(self):
        """Догрузка ВСЕХ файлов требует больше подтверждений, чем v77."""
        self.assertGreater(int(ugate.ATTACH_CONFIRM), int(ugate.NAMES_CONFIRM))

    def test_success_is_remembered(self):
        block = _class_src(_src(MAIN), "UploadThread")
        self.assertIn("self._attach_ok_at = 0.0", block)
        self.assertIn("self._attach_ok_at = time.monotonic()", block)

    def test_the_guard_stands_before_the_reattach(self):
        """Страж раньше разрушающей ветки — как антидребезг v77."""
        block = _class_src(_src(MAIN), "UploadThread")
        guard = block.index("_reattach_allowed()")
        reattach = block.index("to_upload = self._all_files()", guard)
        self.assertLess(guard, reattach)
        self.assertIn("fix_now", block)

    def test_the_guard_checks_calm_streak_and_a_second_probe(self):
        block = _method(_src(MAIN), "_reattach_allowed")
        self.assertIn("ATTACH_CALM", block)
        self.assertIn("ATTACH_CONFIRM", block)
        self.assertIn("check_state(self.page)", block)
        self.assertIn('"files-back"', block)
        self.assertIn('"calm"', block)
        self.assertIn('"streak"', block)

    def test_holding_and_confirming_are_written_to_the_journal(self):
        block = _class_src(_src(MAIN), "UploadThread")
        self.assertIn('"upload.reattach_held"', block)
        self.assertIn('"upload.reattach_confirmed"', block)

    def test_the_dedup_guard_of_v44_is_still_in_place(self):
        """Прежняя дедупликация (чистка чата от лишних копий) не удалена."""
        block = _class_src(_src(MAIN), "UploadThread")
        self.assertIn("_dedup_done", block)
        self.assertIn("JS_REMOVE_ALL_FILES", block)


# --------------------------------------------------------------------------- #
#  9. Отметки выпуска
# --------------------------------------------------------------------------- #

class ReleaseV78Tests(unittest.TestCase):
    """Версия, документы и архив выпуска v78."""

    def test_version_is_bumped(self):
        # v80: отметки ТЕКУЩЕЙ папки подняты; артефакты v78 ниже — заморожены.
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src(CONFIG))
        self.assertIn("universal-embedded-v92", _src(DIAG))
        self.assertIn('release="universal-embedded-v92"', _src(BROWSER))
        script = _src(BUILD_PS1)
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src(BUILD_NOTE)
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_readme_documents_v78_first(self):
        readme = _src(README)
        self.assertIn("**v78**", readme)
        self.assertLess(readme.index("**v78**"), readme.index("**v77**"))
        self.assertIn(ARCHIVE, readme)
        self.assertIn(f"Ran {TOTAL_TESTS}", readme)

    def test_changelog_describes_the_release(self):
        text = _src(CHANGELOG)
        self.assertIn("2.34.0", text)
        self.assertIn(f"Ran {TOTAL_TESTS}", text)
        for decision in ("restore_links", "number_only_html", "template_first",
                         "global_seq", "guard_and_dialog", "fully_separate",
                         "separate_wrapper", "lspd_iad", "both_ways",
                         "neutral_hint", "ai_only", "name_in_request",
                         "fix_now"):
            self.assertIn(decision, text)
        self.assertIn("Постановление_78.7z", text)

    def test_navigation_file_is_kept(self):
        """Навигационный файл заметок — по просьбе пользователя от 03.12.2026."""
        text = (REPO / NAVIGATION).read_text(encoding="utf-8")
        self.assertIn("Текущий запрос", text)
        self.assertIn("Журнал запросов", text)
        self.assertIn("v78", text)
        self.assertIn(AUDIT, text)
        self.assertIn("Memphis.enc", text)

    def test_audit_of_rejected_solutions_is_expanded(self):
        text = _src(REPO / AUDIT)
        self.assertIn("v78", text)
        self.assertIn("data/reestr", text)

    def test_frozen_releases_are_not_touched(self):
        """Папки прежних выпусков заморожены: их отметки не переписаны."""
        for folder, marker in (("TestLegalUniversal_v77", "2.33.0"),
                               ("TestLegalUniversal_v76", "2.32.0")):
            config = (REPO / folder / "config.py").read_text(encoding="utf-8")
            self.assertIn(f'CURRENT_VERSION = "{marker}"', config)
        self.assertIn("Ran 1981", (REPO / "TestLegalUniversal_v77" /
                                   "ИСПРАВЛЕНИЯ_v77.md").read_text(encoding="utf-8"))

    def test_archive_is_complete_without_the_base_snapshot(self):
        archive = ROOT / ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        self.assertTrue(names)
        self.assertFalse(any("law_base" in name for name in names),
                         "снимок базы не должен попадать в архив")
        self.assertFalse(any("reestr" in name for name in names),
                         "сняток устава удалён из продукта")
        for needed in ("data/gerb_lspd.png", "data/stamp_lspd.png",
                       "dossier.py", "postanovlenie_data.py",
                       "ИСПРАВЛЕНИЯ_v78.md", "tests/test_v78_feedback.py"):
            self.assertTrue(any(name.endswith(needed) for name in names), needed)

    def test_russian_text_is_clean(self):
        """Ни латиницы внутри русских слов, ни иероглифов (правило проекта)."""
        latin = re.compile(r"\b[А-Яа-яЁё]+[A-Za-z]+[А-Яа-яЁё]*\b")
        cjk = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff66-\uff9f]")
        for name in (CHANGELOG, DOSSIER, DATA, UI, RENDER, GATE):
            text = _src(name)
            if name == CHANGELOG:
                text += (REPO / NAVIGATION).read_text(encoding="utf-8")
            if name == UI:
                text = "\n".join(line for line in text.splitlines()
                                 if "LSCSD" not in line and "LSPD" not in line)
            # Строки с классами знаков регулярных выражений («[А-Яа-яЁёA-Za-z]»)
            # не про русский текст — их проверка не касается.
            text = "\n".join(line for line in text.splitlines()
                              if "[А-Я" not in line)
            self.assertFalse(cjk.findall(text), name)
            found = [word for word in latin.findall(text)
                     if not re.search(r"(?:v\d|IAD|LSCSD|LSPD|OGP|PNG|HTML|JSON|"
                                      r"PDF|DJA|OGП|N\d|Qt|API|ID|III|II|IV|V|VI|"
                                      r"docx|enc|py|txt|exe|UI|AI|A4|FIB|EMS|WN|"
                                      r"Memphis|APPDATA|Nuitka|nuitka|"
                                      # Ник прокурора из выгрузки v59: процитирован
                                      # в пояснении `doc_render` как образец дефекта.
                                      r"LordikClaw)", word)]
            self.assertFalse(found, f"{name}: {found[:6]}")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
