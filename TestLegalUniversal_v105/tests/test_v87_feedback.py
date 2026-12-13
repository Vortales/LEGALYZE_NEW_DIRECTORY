# -*- coding: utf-8 -*-
"""Пины выпуска v87 (2.43.0, `universal-embedded-v87`).

Основание — архив пользователя `Запрос/Постановление_86.7z`: «Обратная
связь.docx» (7 пунктов) и выгрузка обоих режимов, а также устные уточнения
прокурора в чате (четыре раунда, 11 решений):

* пункт 1 — `per_page`: раунд «Дело-Уточнение» со списком СТРАНИЦ .png,
  раздел «VI. МАТЕРИАЛЫ ДЕЛА» гиперссылками по страницам, блок «Адреса
  материалов по сноскам текста:» удалён полностью;
* пункт 2 — `yes_missing`, `no_date_no_turn`, `drop_marker_inline`: раунд
  «Этап 1-Уточнение» перед первым постановлением;
* пункт 3 — `ai_only_documents`: рукописные строки полей в документ не
  попадают, раздел «УСТАНОВИЛ» — только из ответа ИИ;
* пункт 4 — `supervision_preamble`, `title_without_appeal`,
  `first_doc_index_one`, `request_name_mode_number`, `against_row`,
  `plain_close`;
* пункт 5 — вопросы вместо недопустимых правок: §24 аудита;
* пункт 6 — `gmodes_unbound_fix` (`main.py:9597`);
* пункт 7 — папки и архивы выпуска.

Проверки источников — текстовые (`ast.parse` + поиск по тексту), поведенческие
— по чистым функциям `gov_case`, `dossier`, `ogp_stages`, `postanovlenie_data`
и `postanovlenie_prokuror_data`.
"""
import ast
import pathlib
import re
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"
ANSWER = REPO / "Ответ"

import config  # noqa: E402
import dossier  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as gmodes  # noqa: E402
import ogp_stages  # noqa: E402
import postanovlenie_data as pdata  # noqa: E402
import postanovlenie_prokuror_data as gdata  # noqa: E402

MAIN = "main.py"
UI = "postanovlenie_prokuror_ui.py"
DIALOG = "PostanovlenieProkuroraDialog"

PROGRAM_ARCHIVE = "TestLegalUniversal_v92_полная_версия.tar.gz"
MATERIAL_ARCHIVE = "Документы_выпуска_v87.tar.gz"
BOUNDARY = "Далее правила проекта и нормативная база:"

#: Страницы дела «0001» из выгрузки пользователя: этап 1 (2 страницы),
#: цепочка Z/этап 2.1 (2 страницы), этап 3 (3 страницы) — 3 постановления.
PAGE_TREE = {
    "Обращение/0001/Этап 1 — принятие": [
        ("0001-1 — Этап 1 — стр. 1.png",
         "ПОСТАНОВЛЕНИЕ № 0001-1\nО принятии обращения к собственному "
         "производству\n\nЛос-Сантос, 08.12.2026\n"),
        ("0001-1 — Этап 1 — стр. 2.png", ""),
    ],
    "Обращение/0001/Цепочка Z/Этап 2.1 — возбуждение УД": [
        ("0001-2 — Этап 2.1 — стр. 1.png",
         "ПОСТАНОВЛЕНИЕ № 0001-2\nО возбуждении уголовного дела по обращению\n"
         "\nЛос-Сантос, 08.12.2026\n"),
        ("0001-2 — Этап 2.1 — стр. 2.png", ""),
    ],
    "Обращение/0001/Этап 3 — итог": [
        ("0001-4 — Этап 3 — стр. 1.png",
         "ПОСТАНОВЛЕНИЕ № 0001-4\nОб утверждении обвинительного заключения\n"
         "\nЛос-Сантос, 08.12.2026\n"),
        ("0001-4 — Этап 3 — стр. 2.png", ""),
        ("0001-4 — Этап 3 — стр. 3.png", ""),
    ],
    "Постановление прокурора/0001/Цепочка Z/Этап 1.1 — возбуждение УД": [
        ("0001-2 — Этап 1.1 — стр. 1.png",
         "ПОСТАНОВЛЕНИЕ № 0001-2\nО возбуждении уголовного дела\n\n"
         "Лос-Сантос, 08.12.2026\n"),
        ("0001-2 — Этап 1.1 — стр. 2.png", ""),
    ],
}


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


def _func(filename: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена в {filename}")


def _code(source: str) -> str:
    """Текст без строк-комментариев (пин смотрит на код, а не на заметки)."""
    return "\n".join(line for line in source.splitlines()
                     if not line.strip().startswith("#"))


def _flat(text: str) -> str:
    """Текст с одним пробелом вместо переводов строк (промт переносит строки)."""
    return re.sub(r"\s+", " ", text)


def _prompt(name: str) -> str:
    path = PROMPTS / name
    if not path.exists():
        raise AssertionError(f"нет файла {path}")
    return path.read_text(encoding="utf-8")


def _tree(root: pathlib.Path) -> None:
    """Раскладывает страницы .png и «ИИ-документ.txt» по папкам узлов."""
    for folder, pages in PAGE_TREE.items():
        target = root / folder
        target.mkdir(parents=True, exist_ok=True)
        for name, document in pages:
            (target / name).write_bytes(b"")
            if document:
                (target / "ИИ-документ.txt").write_text(document,
                                                        encoding="utf-8")
    # Страницы итогового дела в список раунда не попадают.
    finale = root / "Обращение/0001/Дело — итог по обращению"
    finale.mkdir(parents=True, exist_ok=True)
    (finale / "DJA-08122026JR-01.png").write_bytes(b"")


def _review_case() -> gcase.GovCase:
    case = gcase.GovCase(number="1", mode="review", adaptive=True)
    case.doc_base = "0001"
    return case


def _decree_case() -> gcase.GovCase:
    case = gcase.GovCase(number="1", mode="decree", adaptive=True)
    case.doc_base = "0001"
    return case


# --------------------------------------------------------------------------- #
#  Отметки выпуска
# --------------------------------------------------------------------------- #

class ReleaseMarksTests(unittest.TestCase):
    """2.43.0 / `universal-embedded-v87` — во всех местах."""

    def test_version_and_dates_in_config(self):
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)

    def test_release_revision(self):
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        self.assertNotIn("universal-embedded-v86", _src("diagnostics.py"))
        self.assertNotIn("universal-embedded-v86", _src("native_browser.py"))

    def test_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)
        # Пин переписан в v92: отметка выпуска в записке сборки
        # поднимается вместе с папкой — теперь это v92.
        self.assertIn("(v92)", build)
        self.assertNotIn("(v86)", build)

    def test_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v86" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        self.assertIn('CURRENT_VERSION = "2.42.0"',
                      old.read_text(encoding="utf-8"))
        self.assertIn("universal-embedded-v86",
                      (REPO / "TestLegalUniversal_v86" / "diagnostics.py")
                      .read_text(encoding="utf-8"))

    def test_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v87.md"
        self.assertTrue(path.exists(), "нет ИСПРАВЛЕНИЯ_v87.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("Пункт 1", "Пункт 2", "Пункт 3", "Пункт 4", "Пункт 5",
                     "Пункт 6", "Пункт 7", "per_page", "yes_missing",
                     "no_date_no_turn", "drop_marker_inline",
                     "ai_only_documents", "supervision_preamble",
                     "title_without_appeal", "first_doc_index_one",
                     "request_name_mode_number", "against_row", "plain_close",
                     "gmodes_unbound_fix", "Постановление_86.7z",
                     "promt 1.52.txt", "Этап 1-Уточнение", "Дело-Уточнение",
                     "Адреса материалов по сноскам текста:",
                     "SPACE_HARD_LIMIT", "(рекомендую)"):
            self.assertIn(mark, text)

    def test_readme_carries_the_v87_block_first(self):
        text = _src("README.md")
        self.assertIn("**v87**", text)
        self.assertIn("2.48.0", text)
        for mark in ("per_page", "yes_missing", "ai_only_documents",
                     "supervision_preamble", "plain_close", "against_row",
                     "gmodes_unbound_fix", "promt 1.52.txt", PROGRAM_ARCHIVE,
                     MATERIAL_ARCHIVE, "Этап 1-Уточнение",
                     "png_page_rows", "АУДИТ_отвергнутые_решения.md"):
            self.assertIn(mark, text)
        # блок нового выпуска — первый, блоки прежних сохранены
        self.assertLess(text.index("**v87**"), text.index("**v86**"))
        self.assertLess(text.index("**v86**"), text.index("**v85**"))
        self.assertRegex(text, r"Ran \d{4} — OK")


class PromptReleaseTests(unittest.TestCase):
    """Выпущен `promt 1.52.txt`; прежние промты не тронуты."""

    def test_the_new_prompt_is_a_copy_with_the_v87_block(self):
        old, new = _prompt("promt 1.51.txt"), _prompt("promt 1.52.txt")
        self.assertIn("Версия промта: 1.52.", new.splitlines()[0])
        cut_old = old.rindex(BOUNDARY)
        cut_new = new.rindex(BOUNDARY)
        # тело до блока v87 — дословно 1.51 (кроме строки версии промта)
        body_old = old[:cut_old].replace("Версия промта: 1.51.",
                                         "Версия промта: 1.52.", 1)
        self.assertEqual(new[:cut_new][:len(body_old.rstrip("\n"))],
                         body_old.rstrip("\n"))
        self.assertIn("ИСПРАВЛЕНИЯ v87", new)
        self.assertLess(new.index("ИСПРАВЛЕНИЯ v87"), cut_new)
        self.assertLess(new.index("ИСПРАВЛЕНИЯ v86"),
                        new.index("ИСПРАВЛЕНИЯ v87"))
        self.assertEqual(new.count(BOUNDARY), old.count(BOUNDARY))

    def test_the_v87_block_names_the_new_request_heads(self):
        new = _flat(_prompt("promt 1.52.txt"))
        for mark in ("ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ЭТАП 1.1)",
                     "ЗАЯВКА НА ЭТАП 1-УТОЧНЕНИЕ — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД "
                     "ПЕРВЫМ ПОСТАНОВЛЕНИЕМ",
                     "ЗАЯВКА НА УТОЧНЕНИЕ ПОСТАНОВЛЕНИЯ ПРОКУРОРА",
                     "VI. МАТЕРИАЛЫ ДЕЛА", "– 1 страница",
                     "Адреса материалов по сноскам текста:",
                     "Обстоятельства:", "УСТАНОВИЛ:", "ЗАКРЫТЬ",
                     "ЧЕГО НЕ ХВАТАЕТ", "осуществляя надзорную деятельность"):
            self.assertIn(mark, new)

    def test_previous_prompts_are_untouched(self):
        for name in ("promt 1.50.txt", "promt 1.51.txt"):
            text = _prompt(name)
            self.assertNotIn("ИСПРАВЛЕНИЯ v87", text)
            self.assertNotIn("Версия промта: 1.52.", text)


# --------------------------------------------------------------------------- #
#  Пункт 1: раунд «Дело-Уточнение» ПО СТРАНИЦАМ постановлений
# --------------------------------------------------------------------------- #

class PageRowTests(unittest.TestCase):
    """`gov_case.png_page_rows`: строки окна — страницы .png этого дела."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name)
        _tree(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_pages_are_listed_in_order_with_the_full_title(self):
        rows = gcase.png_page_rows(self.root, _review_case(), "0001")
        # Пин переписан в v91 (решение пользователя `link_and_fix`): метка
        # страницы несёт НОМЕР постановления. В выгрузке «Постановление_91.7z»
        # окно показало четыре одинаковые строки «О возбуждении уголовного дела
        # — 1/2 страница» (у постановлений 0001-2 и 0001-3 было одно название),
        # и `document_page_rows` сложил их в ОДИН материал о четырёх страницах,
        # а раздел «VI. МАТЕРИАЛЫ ДЕЛА» напечатал два разных названия одного
        # материала. С номером строки раунда не дублируются.
        self.assertEqual([row["label"] for row in rows], [
            "О принятии обращения к собственному производству № 0001-1 — "
            "1 страница",
            "О принятии обращения к собственному производству № 0001-1 — "
            "2 страница",
            "О возбуждении уголовного дела по обращению № 0001-2 — 1 страница",
            "О возбуждении уголовного дела по обращению № 0001-2 — 2 страница",
            "Об утверждении обвинительного заключения № 0001-4 — 1 страница",
            "Об утверждении обвинительного заключения № 0001-4 — 2 страница",
            "Об утверждении обвинительного заключения № 0001-4 — 3 страница",
        ])
        self.assertEqual([row["pages"] for row in rows],
                         [2, 2, 2, 2, 3, 3, 3])
        self.assertEqual(rows[0]["file"], "0001-1 — Этап 1 — стр. 1")

    def test_the_dossier_pages_and_other_modes_are_not_listed(self):
        rows = gcase.png_page_rows(self.root, _review_case(), "0001")
        self.assertFalse(any("DJA" in row["file"] for row in rows))
        # страницы надзорного режима в окно рассмотрения обращения не попадают
        self.assertFalse(any("1.1" in row["file"] for row in rows))

    def test_the_decree_mode_sees_its_own_pages(self):
        rows = gcase.png_page_rows(self.root, _decree_case(), "0001")
        # Пин переписан в v91 (`link_and_fix`): метка страницы с номером
        # постановления — «№ 0001-2».
        self.assertEqual([row["label"] for row in rows], [
            "О возбуждении уголовного дела № 0001-2 — 1 страница",
            "О возбуждении уголовного дела № 0001-2 — 2 страница",
        ])

    def test_the_decree_title_loses_the_appeal_wording(self):
        # `title_without_appeal`: в надзорном режиме «по обращению» не
        # печатается — в том числе в названиях материалов дела.
        rows = gcase.png_page_rows(self.root, _decree_case(), "0001")
        self.assertNotIn("по обращению", rows[0]["title"])

    def test_the_title_comes_from_the_printed_document(self):
        folder = self.root / "Обращение/0001/Этап 1 — принятие"
        self.assertEqual(
            gcase.folder_document_title(folder),
            "О принятии обращения к собственному производству")
        self.assertEqual(
            gcase.document_title_from_text(
                "ПОСТАНОВЛЕНИЕ № 0001-9\nО вызове на допрос\n\n"
                "Лос-Сантос, 08.12.2026\n"),
            "О вызове на допрос")
        self.assertEqual(gcase.document_title_from_text("без заголовка"), "")

    def test_the_plan_title_is_the_fallback(self):
        case = _review_case()
        case.work_plan = [{"n": 1, "kind": "case",
                           "title": "О возбуждении уголовного дела",
                           "doc_number": "0001-2"}]
        self.assertEqual(gcase.plan_title_by_number(case, "0001-2"),
                         "О возбуждении уголовного дела")
        self.assertEqual(gcase.plan_title_by_number(case, "0001-7"), "")

    def test_another_case_number_is_not_listed(self):
        rows = gcase.png_page_rows(self.root, _review_case(), "0002")
        self.assertEqual(rows, [])


class PageAnswerTests(unittest.TestCase):
    """Ответ раунда складывается в документы и в строки раздела VI."""

    def setUp(self):
        self.lines = [
            "О принятии обращения к собственному производству — 1 страница: "
            "https://forum.ls/t/2188",
            "О принятии обращения к собственному производству — 2 страница: "
            "https://forum.ls/t/2188",
            "О возбуждении уголовного дела — 1 страница: https://forum.ls/t/9",
            "Об утверждении обвинительного заключения — 1 страница: "
            "https://docossum.com/x",
        ]

    def test_pages_fold_into_documents(self):
        docs = dossier.document_page_rows(self.lines)
        self.assertEqual([doc["title"] for doc in docs], [
            "О принятии обращения к собственному производству",
            "О возбуждении уголовного дела",
            "Об утверждении обвинительного заключения"])
        self.assertEqual([doc["pages"] for doc in docs], [2, 1, 1])
        self.assertEqual(docs[0]["url"], "https://forum.ls/t/2188")

    def test_a_page_without_an_address_stays_a_page(self):
        docs = dossier.document_page_rows(
            ["О вызове на допрос — 1 страница",
             "О вызове на допрос — 2 страница: https://forum.ls/t/5"])
        self.assertEqual(docs[0]["title"], "О вызове на допрос")
        self.assertEqual(docs[0]["pages"], 2)
        self.assertEqual(docs[0]["url"], "https://forum.ls/t/5")

    def test_material_lines_carry_the_link_and_the_subitems(self):
        case = gcase.GovCase(number="1", mode="review")
        case.set_dossier_links(lines=self.lines)
        rows = dossier.per_page_material_lines(case)
        # Пин переписан в v91 (решение `link_and_fix`): строка подпункта несёт
        # адрес документа — по нему `materials_line_html` печатает гиперссылку,
        # а `is_page_subitem` по-прежнему отличает подпункт от строки документа.
        self.assertEqual(rows, [
            "О принятии обращения к собственному производству: "
            "https://forum.ls/t/2188",
            "О принятии обращения к собственному производству – 1 страница: "
            "https://forum.ls/t/2188",
            "О принятии обращения к собственному производству – 2 страница: "
            "https://forum.ls/t/2188",
            "О возбуждении уголовного дела: https://forum.ls/t/9",
            "Об утверждении обвинительного заключения: https://docossum.com/x",
        ])
        self.assertTrue(dossier.is_page_subitem(rows[1]))
        self.assertFalse(dossier.is_page_subitem(rows[0]))

    def test_the_section_is_prefilled_before_the_ai_rows(self):
        case = gcase.GovCase(number="1", mode="review")
        case.set_dossier_links(lines=self.lines)
        fields = {"materials": "Копия паспорта: https://ibb.co/x\n"
                               "О возбуждении уголовного дела: https://old/1"}
        added = dossier.apply_per_page_materials(fields, case)
        # постановление целиком + две его страницы + ещё два постановления
        self.assertEqual(added, 5)
        lines = fields["materials"].split("\n")
        self.assertTrue(lines[0].startswith(
            "О принятии обращения к собственному производству: https://"))
        # строка ИИ о том же постановлении не дублируется
        self.assertNotIn("О возбуждении уголовного дела: https://old/1", lines)
        self.assertIn("Копия паспорта: https://ibb.co/x", lines)
        self.assertIn("https://forum.ls/t/2188", fields["materials_links"])

    def test_the_answer_row_is_parsed_back(self):
        name, url = gcase.parse_page_answer_row(
            "О возбуждении уголовного дела — 1 страница: https://forum.ls/t/9")
        self.assertEqual(name, "О возбуждении уголовного дела — 1 страница")
        self.assertEqual(url, "https://forum.ls/t/9")
        self.assertEqual(gcase.parse_page_answer_row("строка без адреса"),
                         ("", ""))


class DossierPageTests(unittest.TestCase):
    """Раздел «VI. МАТЕРИАЛЫ ДЕЛА» в HTML: ссылки, подпункты, без адресов."""

    def setUp(self):
        case = gcase.GovCase(number="1", mode="review")
        case.set_dossier_links(lines=[
            "О принятии обращения к собственному производству — 1 страница: "
            "https://forum.ls/t/2188",
            "О принятии обращения к собственному производству — 2 страница: "
            "https://forum.ls/t/2188",
        ])
        self.fields = {"number": "DJA-08122026JR-01", "materials": ""}
        dossier.apply_per_page_materials(self.fields, case)
        self.page = dossier.dossier_html(self.fields, "1")

    def test_the_document_is_a_hyperlink_with_its_full_title(self):
        self.assertIn('<a href="https://forum.ls/t/2188" target="_blank" '
                      'rel="noopener">О принятии обращения к собственному '
                      "производству</a>", self.page)

    def test_the_pages_are_subitems(self):
        # Пин переписан в v91 (решение пользователя `link_and_fix`, выгрузка
        # «Постановление_91.7z»: «присутствуют записи „О возбуждении уголовного
        # дела – 1/2/3/4 страница“ … БЕЗ гиперссылок»): подпункт страницы —
        # ГИПЕРССЫЛКА на адрес документа, а не текст. Класс `sub` и нумерация
        # подпунктов сохранены.
        for page in (1, 2):
            with self.subTest(page=page):
                self.assertIn(
                    '<li class="sub"><a href="https://forum.ls/t/2188" '
                    'target="_blank" rel="noopener">О принятии обращения к '
                    "собственному производству – " + str(page)
                    + ' страница</a><sup class="note">[1]</sup></li>',
                    self.page)
        self.assertIn("counter-reset: subpage", self.page)
        self.assertIn("ul.materials li.sub::before", self.page)

    def test_the_address_list_at_the_end_is_gone(self):
        # пункт 1 обратной связи: часть «Адреса материалов по сноскам текста:»
        # удалить полностью.
        self.assertNotIn("Адреса материалов по сноскам текста:", self.page)
        self.assertNotIn('<div class="notes">', self.page)
        self.assertNotIn("[1] https://forum.ls/t/2188", self.page)

    def test_the_dossier_html_source_has_no_notes_block(self):
        body = _func("dossier.py", "dossier_html")
        self.assertNotIn("Адреса материалов по сноскам текста:", body)
        self.assertIn("is_page_subitem(piece)", body)


class RoundGateTests(unittest.TestCase):
    """Раунд поднимается до ОТВЕТА прокурора, а не до вопроса."""

    def test_the_round_is_due_until_the_answer(self):
        case = _decree_case()
        self.assertTrue(case.dossier_links_due())
        self.assertTrue(case.dossier_links_per_page_due())
        case.set_dossier_links(asked="08.12.2026 12:20")
        self.assertTrue(case.dossier_links_due())
        case.set_dossier_links(answered="08.12.2026 12:21",
                               lines=["О принятии дела к собственному "
                                      "производству — 1 страница: https://x"],
                               links=["https://x"])
        self.assertFalse(case.dossier_links_due())
        self.assertFalse(case.dossier_links_per_page_due())
        self.assertTrue(case.dossier_links_answered())

    def test_the_page_rows_answer_closes_the_round(self):
        case = _review_case()
        self.assertTrue(case.dossier_links_per_page_due())
        case.set_dossier_links(lines=[
            "О принятии обращения к собственному производству — 1 страница: "
            "https://forum.ls/t/2188"])
        self.assertFalse(case.dossier_links_per_page_due())
        self.assertEqual(len(case.dossier_page_rows()), 1)

    def test_the_gate_asks_for_pages_even_when_links_are_known(self):
        gate = _func(MAIN, "_gov_dossier_links_gate")
        self.assertIn("case.dossier_links_per_page_due()", gate)
        self.assertIn("case.dossier_links_due()", gate)

    def test_the_dossier_is_prefilled_from_the_answer(self):
        apply = _func(MAIN, "_apply_gov_dossier")
        self.assertIn("dossier.apply_per_page_materials(fields, case)", apply)

    def test_the_window_lists_pages_with_their_own_address_field(self):
        window = _method(UI, DIALOG, "_build_dossier_links_window")
        self.assertIn("QScrollArea", window)
        self.assertIn("_dossier_links_rows_layout", window)
        self.assertIn("страница", window)
        self.assertIn("https://", window)
        rows = _method(UI, DIALOG, "_rebuild_dossier_links_rows")
        self.assertIn("QLineEdit()", rows)
        self.assertIn("self._dossier_links_inputs.append((label, field))", rows)
        pages = _method(UI, DIALOG, "_dossier_links_pages")
        self.assertIn("cases.png_page_rows(", pages)
        self.assertIn('getattr(self.case, "doc_base"', pages)
        text = _method(UI, DIALOG, "_dossier_links_rows_text")
        self.assertIn('f"{label}: {url}"', text)


# --------------------------------------------------------------------------- #
#  Пункт 2: раунд «Этап 1-Уточнение» перед первым постановлением
# --------------------------------------------------------------------------- #

class IntakeClarifyTests(unittest.TestCase):
    """`yes_missing`: ИИ спрашивает недостающее ДО первого постановления."""

    def _case(self, mode="review", appeal_date="не указана", applicant="Levi Killas"):
        case = gcase.GovCase(number="1", mode=mode, adaptive=True)
        case.appeal_raw = "ОБРАЩЕНИЕ … текст целиком"
        case.intake_answer = "===ПРОВЕРКА ОБРАЩЕНИЯ===\nСостояние: Принято"
        case.intake_fields = {"applicant_name": applicant,
                              "subject_name": "Donald Mythic",
                              "appeal_date": appeal_date}
        return case

    def test_the_missing_date_is_named_in_plain_words(self):
        missing = gcase.missing_requisites(self._case(), "review")
        self.assertEqual(missing, ["дата обращения — когда обращение подано в "
                                   "Офис (день, месяц, год)"])

    def test_the_missing_applicant_is_named(self):
        missing = gcase.missing_requisites(
            self._case(applicant="", appeal_date="06.12.2026"), "review")
        self.assertEqual(missing, ["заявитель — фамилия и имя подавшего "
                                   "обращение"])

    def test_nothing_is_missing_when_the_date_is_known(self):
        self.assertEqual(
            gcase.missing_requisites(self._case(appeal_date="06.12.2026"),
                                     "review"), [])

    def test_the_decree_mode_names_the_situation_gaps(self):
        case = self._case(mode="decree")
        case.intake_fields = {}
        missing = gcase.missing_requisites(case, "decree")
        self.assertEqual(len(missing), 2)
        self.assertTrue(any("дата и время события" in row for row in missing))
        self.assertTrue(any("в отношении кого" in row for row in missing))

    def test_the_round_is_due_before_the_first_document(self):
        case = self._case()
        self.assertTrue(gcase.intake_clarify_due(case, "review"))

    def test_the_round_is_not_due_after_a_document_or_an_answer(self):
        case = self._case()
        case.stages = [{"kind": "intake", "done": True, "doc_number": "0001-1"}]
        self.assertFalse(gcase.intake_clarify_due(case, "review"))

        case = self._case()
        case.set_clarify_round("1", [{"n": 1, "question": "Когда подано "
                                      "обращение?", "answers": []}]) \
            if hasattr(case, "set_clarify_round") else None
        case.intake_answer = ""
        self.assertFalse(gcase.intake_clarify_due(case, "review"))

        self.assertFalse(gcase.intake_clarify_due(
            self._case(appeal_date="06.12.2026"), "review"))

    def test_the_label_and_the_file_name(self):
        # Пин переписан в v88 (решения `flat_chain` и
        # `ai_names_first_step_decree`): раунд перед первым постановлением
        # зовётся «Шаг 1-Уточнение», а в постановлении прокурора шага принятия
        # обращения нет — там «Описание ситуации-Уточнение».
        case = self._case()
        self.assertEqual(gcase.intake_clarify_label(case, "review"),
                         "Шаг 1-Уточнение")
        self.assertEqual(gcase.intake_clarify_request_name(case, "review"),
                         "Шаг 1-Уточнение.txt")
        self.assertEqual(gcase.intake_clarify_label(
            self._case(mode="decree"), "decree"), "Описание ситуации-Уточнение")

    def test_the_request_names_the_gaps_and_forbids_the_document(self):
        text = gcase.intake_clarify_request(self._case(), "review",
                                            "Jonathan Raine")
        first = text.splitlines()[0]
        # Пин переписан в v88 (пункт 4 блока промта 1.53): шапка раунда —
        # «ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 1 — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД ПЕРВЫМ
        # ПОСТАНОВЛЕНИЕМ» (в постановлении прокурора — «…УТОЧНЕНИЕ ОПИСАНИЯ
        # СИТУАЦИИ…»).
        self.assertEqual(first, "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 1 — ВОПРОСЫ "
                                "ПРОКУРОРУ ПЕРЕД ПЕРВЫМ ПОСТАНОВЛЕНИЕМ")
        decree = gcase.intake_clarify_request(self._case(mode="decree"),
                                              "decree", "Jonathan Raine")
        self.assertEqual(decree.splitlines()[0],
                         "ЗАЯВКА НА УТОЧНЕНИЕ ОПИСАНИЯ СИТУАЦИИ — ВОПРОСЫ "
                         "ПРОКУРОРУ ПЕРЕД ПЕРВЫМ ПОСТАНОВЛЕНИЕМ")
        self.assertIn("Прокурор: Jonathan Raine", text)
        self.assertIn("ЧЕГО НЕ ХВАТАЕТ (нашёл клиент — спроси об этом):", text)
        self.assertIn("дата обращения", text)
        self.assertIn("Документ в этом ответе НЕ нужен", text)
        self.assertIn("===УТОЧНЕНИЕ ЭТАПА===", text)
        self.assertIn("===КОНЕЦ УТОЧНЕНИЯ===", text)
        self.assertIn("Сведений достаточно: уточнение не требуется", text)

    def test_the_main_button_offers_the_round(self):
        case = self._case()
        self.assertTrue(ogp_stages.clarify_ready(case, "1"))
        self.assertEqual(ogp_stages.clarify_target(case), "1")
        # Пин переписан в v88 (`flat_chain`): подпись раунда — «Шаг 1».
        self.assertEqual(ogp_stages.clarify_caption(case), "Шаг 1-Уточнение")

    def test_the_auto_document_request_waits_for_the_answer(self):
        body = _func(MAIN, "_auto_document_request")
        self.assertIn("pcases.intake_clarify_due(case, gov_mode)", body)
        self.assertIn("Этап 1-Уточнение", body)
        self.assertIn("return False", body)

    def test_the_form_sends_its_own_request_and_file_name(self):
        body = _method(UI, DIALOG, "_send_clarify_request")
        self.assertIn("cases.intake_clarify_request(", body)
        self.assertIn("cases.intake_clarify_request_name(", body)
        self.assertIn("intake_round", body)
        self.assertIn("cases.clarify_request(", body)

    def test_the_date_turn_is_not_printed_without_a_date(self):
        doc = gdata.PostanovlenieProkurora()
        doc.gov_mode = "review"
        doc.appeal_date = "не указана"
        doc.applicant_name = "Levi Killas"
        intro = doc.preamble()
        self.assertNotIn("от не указана", intro)
        self.assertNotIn("от не указана", doc.to_document_txt())


# --------------------------------------------------------------------------- #
#  Пункт 3: все данные через ИИ
# --------------------------------------------------------------------------- #

class AiOnlyDocumentsTests(unittest.TestCase):
    """`ai_only_documents`: рукописные строки полей в документ не идут."""

    def _doc(self, **values):
        return pdata.Postanovlenie(
            doc_number="LSCSD-IAD-1", doc_date="06.11.2026",
            author_name="Marcus Nomad", author_rank="Куратор отдела IAD",
            subject_name="Aliya Nomad", subject_id="131485",
            violation_clause="пункта 8.5", penalty="строгий выговор",
            **values)

    def test_iad_keeps_legacy_order_but_uses_only_ai_established_facts(self):
        doc = self._doc(situation="Рукописное поле обстоятельств.",
                        established="Обстоятельства установлены проверкой.")
        self.assertEqual(doc.facts_text(), "Обстоятельства установлены проверкой.")
        text = doc.to_document_txt()
        self.assertIn("Обстоятельства:", text)
        self.assertIn("Обстоятельства установлены проверкой.", text)
        self.assertNotIn("УСТАНОВИЛ:", text)
        self.assertNotIn("Рукописное поле обстоятельств", text)
        self.assertLess(text.index("ПОСТАНОВИЛ:"), text.index("Обстоятельства:"))

    def test_the_handwritten_labels_never_reach_the_document(self):
        text = self._doc(situation="Город: Лос-Сантос").to_document_txt()
        for label in ("Обстоятельства:", "Город:", "Основание вводной части:",
                      "Дополнительно:"):
            self.assertNotIn(label, text)

    def test_the_service_lines_are_dropped_while_parsing(self):
        doc = pdata.parse_ai_answer(
            "===ПОСТАНОВЛЕНИЕ===\n"
            "Номер: LSCSD-IAD-1\n"
            "Город: Лос-Сантос\n"
            "Основание вводной части: устав ведомства\n"
            "УСТАНОВИЛ:\n"
            "Проверкой установлено нарушение пункта 8.5 устава.\n"
            "ПОСТАНОВИЛ:\n"
            "1. Назначить строгий выговор.\n"
            "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n"
            "ИТОГОВОЕ ДЕЛО: нужно\n")
        self.assertIsNotNone(doc)
        self.assertEqual(doc.established,
                         "Проверкой установлено нарушение пункта 8.5 устава.")
        text = doc.to_document_txt()
        self.assertNotIn("Город:", text)
        self.assertNotIn("Основание вводной части:", text)
        self.assertNotIn("ИТОГОВОЕ ДЕЛО", text)

    def test_the_need_marker_is_not_a_point_of_the_decision(self):
        doc = pdata.parse_ai_answer(
            "===ПОСТАНОВЛЕНИЕ===\n"
            "ПОСТАНОВИЛ:\n"
            "1. Возбудить уголовное дело.\n"
            "2. ИТОГОВОЕ ДЕЛО: нужно\n"
            "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n")
        points = doc.decision_points()
        # пункт из одного маркера не остаётся пустым пунктом решения
        self.assertEqual(points, ["Возбудить уголовное дело."])
        self.assertNotIn("ИТОГОВОЕ ДЕЛО", doc.to_document_txt())

    def test_renderer_places_ai_facts_after_iad_resolution(self):
        body = _code(_func("doc_render.py", "render_document"))
        self.assertIn('if government and (facts or hasattr(doc, "prosecutor_facts")):', body)
        self.assertIn('section("УСТАНОВИЛ:")', body)  # Government only
        self.assertIn('para("Обстоятельства: " + facts', body)
        self.assertNotIn("doc.situation", body)
        for label in ("Город:", "Основание вводной части:", "Дополнительно:"):
            self.assertNotIn(label, body)


# --------------------------------------------------------------------------- #
#  Пункт 4: «Постановление Прокурора» — не обращение
# --------------------------------------------------------------------------- #

class SupervisionTests(unittest.TestCase):
    """`supervision_preamble`, `title_without_appeal`, нумерация окна."""

    def _decree(self):
        case = _decree_case()
        case.work_plan = [{"n": 1, "kind": "case",
                           "title": "О возбуждении уголовного дела",
                           "doc_number": "0001-1"}]
        return case

    def test_the_document_request_head_speaks_the_mode(self):
        # Пин переписан в v88 (`flat_chain`): слово режима в шапке осталось
        # («ПОСТАНОВЛЕНИЕ ПРОКУРОРА»), а номер — сквозной номер шага.
        first = gcase.node_document_request(
            self._decree(), "2.1", "Jonathan Raine").splitlines()[0]
        # Пин переписан в v89 (`row_numbered`): первое постановление прокурора
        # — «(ШАГ 2)»: шаг 1 режима — описание ситуации, постановления по нему
        # нет.
        self.assertEqual(first, "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА "
                                "(ШАГ 2) — ДОКУМЕНТ")
        self.assertNotIn("ПО ОБРАЩЕНИЮ", first)

    def test_the_review_head_is_untouched(self):
        first = gcase.node_document_request(
            _review_case(), "2.1", "Jonathan Raine").splitlines()[0]
        self.assertIn("ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ", first)

    def test_the_request_head_synonym_is_recognised(self):
        # Пин переписан в v88 (`flat_chain`): шапка говорит «(шаг», а шапки
        # прежних выпусков («(этап») остались синонимами — `_LEGACY`.
        self.assertEqual(
            pdata._NODE_REQUEST_HEAD_DECREE,
            "заявка на постановление прокурора (шаг")
        self.assertEqual(
            pdata._NODE_REQUEST_HEAD_DECREE_LEGACY,
            "заявка на постановление прокурора (этап")
        self.assertTrue(pdata.is_own_request(
            "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ШАГ 1) — ДОКУМЕНТ\n"
            "Данные дела: …"))
        self.assertTrue(pdata.is_own_request(
            "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ (ШАГ 3) — ДОКУМЕНТ\n"
            "Данные дела: …"))
        self.assertTrue(pdata.is_own_request(
            "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (этап 1.1) — ДОКУМЕНТ\n"
            "Данные дела: …"))

    def test_the_clarify_request_head_is_one_for_both_modes(self):
        # Пин переписан в v88 (пункт 4 блока промта 1.53, `flat_chain`): шапка
        # раунда одна на оба режима — «ЗАЯВКА НА УТОЧНЕНИЕ ШАГА N — ВОПРОСЫ
        # ПРОКУРОРУ (раунд N-2)», а метка раунда плоская.
        # Пин переписан в v89 (`row_numbered`): шапка раунда одинакова в обоих
        # режимах — узел «2.1» везде «Шаг 2».
        first = gcase.clarify_request(self._decree(), "2.1").splitlines()[0]
        self.assertEqual(first, "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 2 — ВОПРОСЫ "
                                "ПРОКУРОРУ (раунд 2-2)")
        review = gcase.clarify_request(_review_case(), "2.1").splitlines()[0]
        self.assertEqual(review, "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 2 — ВОПРОСЫ "
                                 "ПРОКУРОРУ (раунд 2-2)")

    def test_the_first_decree_document_is_numbered_one(self):
        case = self._decree()
        numbers = [(kind, case.doc_number_for(kind))
                   for kind in ("1", "2.1", "2.2", "3")]
        # Пин переписан в v89 (`row_numbered`): номер документа и номер шага —
        # одно число, а шаг 1 режима прокурора (описание ситуации) постановления
        # не печатает, поэтому номер «0001-1» в этом режиме не используется:
        # цепочка идёт с «0001-2», итоговое дело — «0001-4» (план из 1 шага).
        # Пин переписан в v91 (решение пользователя `doc_ordinal`, выгрузка
        # «Постановление_91.7z»: «документ ПЕРВЫЙ по очереди, а номер 0001-2 —
        # тут номер „-2“ вместо „-1“»): суффикс номера — ПОРЯДКОВЫЙ НОМЕР
        # ДОКУМЕНТА, а не номер шага. Шаг 1 (описание ситуации) постановления не
        # печатает, поэтому первый документ цепочки — «0001-1», второй —
        # «0001-2», итоговое постановление — «0001-3». Номера ШАГОВ в окне, в
        # заявках и в именах папок остались сквозными («Шаг 2», «Шаг 3», «Шаг 4»).
        self.assertEqual(numbers, [("1", ""), ("2.1", "0001-1"),
                                   ("2.2", "0001-2"), ("3", "0001-3")])

    def test_the_review_numbering_is_untouched(self):
        case = _review_case()
        case.work_plan = [{"n": 1, "kind": "case", "title": "О возбуждении"},
                          {"n": 2, "kind": "audp", "title": "О завершении"}]
        numbers = [(kind, case.doc_number_for(kind))
                   for kind in ("1", "2.1", "2.2", "3")]
        self.assertEqual(numbers, [("1", "0001-1"), ("2.1", "0001-2"),
                                   ("2.2", "0001-3"), ("3", "0001-4")])

    def test_a_started_case_keeps_its_frozen_numbers(self):
        # решение `freeze`: напечатанные постановления не переименовываются
        case = self._decree()
        case.doc_index = {"1": 1, "2.1": 2, "2.2": 3}
        self.assertEqual(case.doc_number_for("2.1"), "0001-2")
        self.assertEqual(case.doc_number_for("2.2"), "0001-3")
        self.assertEqual(case.doc_number_for("1"), "")

    def test_the_title_loses_the_appeal_wording(self):
        self.assertEqual(gmodes.decree_clean_title(
            "О возбуждении уголовного дела по обращению"),
            "О возбуждении уголовного дела")

    def test_the_preamble_speaks_of_the_supervision(self):
        doc = gdata.PostanovlenieProkurora()
        doc.gov_mode = "decree"
        doc.doc_date = "08.12.2026"
        doc.author_name = "Jonathan Raine"
        intro = doc.preamble()
        self.assertIn("надзорн", intro.lower())
        self.assertNotIn("обращение", intro.lower())
        self.assertNotIn("гражданин", intro.lower())

    def test_the_list_row_says_against_whom(self):
        case = self._decree()
        case.ai_facts = {"facts_against": "Major Donald Mythic (LSPD, "
                                          "ОПЗ № 1000)"}
        case.facts_against = "Major Donald Mythic (LSPD, ОПЗ № 1000)"
        row = gcase.case_row(case)
        text = str(row.get("title") or row.get("caption") or row)
        self.assertIn("в отношении", text.lower())
        for key in ("appeal_raw", "applicant", "subject", "requisites"):
            self.assertIn(key, row)

    def test_the_close_caption_is_one_word(self):
        self.assertEqual(ogp_stages.CLOSE_CAPTION, "Закрыть")
        self.assertEqual(ogp_stages.CLOSE_CAPTION_DECREE, "Закрыть")
        self.assertEqual(ogp_stages.close_caption(_review_case()), "Закрыть")
        self.assertEqual(ogp_stages.close_caption(_decree_case()), "Закрыть")

    def test_the_request_file_name_uses_the_window_numbering(self):
        # Пин переписан в v88 (`flat_chain`): имя файла заявки — «Заявка (Шаг
        # N).txt», а номер шага считает `gov_steps`, а не `modes.node_display`.
        body = _method(UI, DIALOG, "_run_main_action")
        self.assertIn("shown = steps.caption_by_case(self.case, kind)", body)
        self.assertIn('request_name=f"Заявка ({shown}).txt"', body)
        self.assertNotIn("modes.node_display(self.mode, kind)", body)


class GmodesReferenceTests(unittest.TestCase):
    """Пункт 6: `gmodes` в `main.py` больше не используется до импорта."""

    def test_no_local_import_shadows_the_module(self):
        source = _src(MAIN)
        tree = ast.parse(source)
        module_level = {
            alias.asname or alias.name.split(".")[0]
            for node in tree.body if isinstance(node, ast.Import)
            for alias in node.names}
        self.assertIn("gmodes", module_level,
                      "gov_modes as gmodes не импортирован на уровне модуля")
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                locals_ = {
                    alias.asname or alias.name.split(".")[0]
                    for sub in ast.walk(node) if isinstance(sub, ast.Import)
                    for alias in sub.names}
                self.assertNotIn("gmodes", locals_,
                                 f"локальный импорт gmodes в {node.name}")

    def test_the_folder_name_call_survives(self):
        self.assertIn("gmodes.folder_name(", _src(MAIN))


# --------------------------------------------------------------------------- #
#  Пункт 5 и 7: документы, папки и архивы выпуска
# --------------------------------------------------------------------------- #

class NavigationTests(unittest.TestCase):
    """«НАВИГАЦИЯ.md» и «АУДИТ_отвергнутые_решения.md» обновлены (§24)."""

    def test_navigation_carries_the_v87_release(self):
        path = REPO / "НАВИГАЦИЯ.md"
        if not path.is_file():
            self.skipTest("нет НАВИГАЦИЯ.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("v87", "2.43.0", "per_page", "yes_missing",
                     "ai_only_documents", "supervision_preamble",
                     "plain_close", "against_row", "gmodes_unbound_fix",
                     "promt 1.52.txt", "Постановление_86.7z",
                     "Этап 1-Уточнение", "Дело-Уточнение", MATERIAL_ARCHIVE,
                     "схожа", "не идентична"):
            self.assertIn(mark, text)

    def test_navigation_states_the_modes_are_similar_but_not_identical(self):
        path = REPO / "НАВИГАЦИЯ.md"
        if not path.is_file():
            self.skipTest("нет НАВИГАЦИЯ.md")
        text = path.read_text(encoding="utf-8")
        # надзорный режим идёт той же цепочкой этапов (падеж не важен)
        self.assertRegex(text, r"Цепочк\w+ этапов")
        self.assertRegex(text, r"схожа,?\s+(но\s+)?не\s+идентична")
        # фраза переносится строками — сверяем по тексту с одним пробелом
        self.assertIn("без решения о приёме обращения", _flat(text))

    def test_audit_records_the_v87_section(self):
        path = REPO / "АУДИТ_отвергнутые_решения.md"
        if not path.is_file():
            self.skipTest("нет АУДИТ_отвергнутые_решения.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("## 24. Решения выпуска v87 (2.43.0)", text)
        for mark in ("v87", "per_page", "yes_missing", "ai_only_documents",
                     "supervision_preamble", "request_name_mode_number",
                     "against_row", "plain_close", "gmodes_unbound_fix",
                     "SPACE_HARD_LIMIT"):
            self.assertIn(mark, text)

    def test_the_supervision_logic_document_is_updated(self):
        path = ROOT / "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        for mark in ("v87", "Этап 1-Уточнение", "Дело-Уточнение",
                     "не обращение", "Закрыть"):
            self.assertIn(mark, text)


class AnswerFolderTests(unittest.TestCase):
    """Правило 12: в «Ответ» — ровно два архива выпуска v87."""

    def test_programme_archive_lies_in_the_answer_folder(self):
        archive = ANSWER / PROGRAM_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        for required in ("ИСПРАВЛЕНИЯ_v87.md", "README.md", "config.py",
                         "main.py", "gov_case.py", "dossier.py", "ogp_stages.py",
                         "tests/test_v87_feedback.py",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md", "АНАЛИЗ_IB.md"):
            self.assertIn(prefix + required, names)
        self.assertFalse(any("data/law_base" in name for name in names))
        self.assertFalse(any(name.endswith("__pycache__") for name in names))

    def test_material_archive_carries_the_prompt_and_the_documents(self):
        archive = ANSWER / MATERIAL_ARCHIVE
        if not archive.is_file():
            self.skipTest("общий архив материала ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        for required in ("promt 1.52.txt", "ИСПРАВЛЕНИЯ_v87.md",
                         "НАВИГАЦИЯ.md", "АУДИТ_отвергнутые_решения.md",
                         "ВОПРОСЫ_актуальность_законодательной_базы.md",
                         "ИССЛЕДОВАНИЕ_скрытие_GUI_от_записи_NVIDIA_App.md",
                         "Рекомендация.txt"):
            self.assertIn(required, names)
        self.assertFalse(any(name.endswith("main.py") for name in names))

    def test_exactly_two_archives_of_the_release(self):
        # Пин переписан в v88 (правило 12): в «Ответ» лежат ровно два архива
        # ТЕКУЩЕГО выпуска, архивы прежних выпусков удалены.
        if not ANSWER.is_dir():
            self.skipTest("папки «Ответ» нет")
        archives = sorted(path.name for path in ANSWER.iterdir()
                          if path.suffix == ".gz")
        current = sorted(["TestLegalUniversal_v92_полная_версия.tar.gz",
                          "Документы_выпуска_v92.tar.gz"])
        if archives == []:
            self.skipTest("архивы выпуска ещё не собраны")
        self.assertEqual(archives, current)

    def test_previous_release_archives_are_removed(self):
        for old in (ANSWER / "TestLegalUniversal_v86_полная_версия.tar.gz",
                    ANSWER / "Документы_выпуска_v86.tar.gz",
                    ANSWER / "TestLegalUniversal_v85_полная_версия.tar.gz"):
            self.assertFalse(old.exists(),
                             f"папка «Ответ» не очищена: {old.name}")

    def test_request_folder_is_cleaned_after_the_release(self):
        folder = REPO / "Запрос"
        if not folder.is_dir():
            self.skipTest("папки «Запрос» нет")
        names = sorted(path.name for path in folder.iterdir())
        self.assertEqual(names, ["README.md"])

    def test_answer_readme_states_the_rule(self):
        path = ANSWER / "README.md"
        if not path.is_file():
            self.skipTest("нет Ответ/README.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("Документы_выпуска_vNN.tar.gz",
                     "TestLegalUniversal_vNN_полная_версия.tar.gz",
                     "promt 1.NN.txt", "docs_plus_promt", "ровно ДВА архива",
                     "request_answer_folders"):
            self.assertIn(mark, text)


if __name__ == "__main__":
    unittest.main()
