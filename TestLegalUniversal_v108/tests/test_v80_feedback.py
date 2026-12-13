"""tests/test_v80_feedback.py — пины выпуска v80 («Обратная связь.docx»).

Шесть блоков ТЗ пользователя и десять принятых решений; каждый блок закреплён
проверками без GUI и без сети. Решения выпуска: `new_146`, `ai_gives`,
`hybrid`, `all_active_empty_note`, `line_with_captions`, `new_tab_only`,
`ai_decides`, `fixed_parts_by_size`, `auto_node_same_number`, `two_histories`.

Блоки:
1. избыточное ожидание после выгрузки файлов — точечная дедупликация;
2. «Шаблон» → «Сохранить» — файл открепляется и прикрепляется заново;
3. «Дело» — ссылки в тексте, статьи обвинения, подразделы, оформление;
4/4.1. разделы-организации и новая вкладка «Постановление Прокурора»;
5. чистка вывода — без разработческих подписей и программных этапов;
6. промт 1.46.
"""

import ast
import re
import unittest
from pathlib import Path

import ai_request
import dossier
import documents_menu as dmenu
import gov_case as gcases
import gov_modes as modes
import ogp_stages

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent

MAIN = "main.py"
UI = "postanovlenie_prokuror_ui.py"


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _method(source: str, name: str) -> str:
    """Тело метода класса по имени (для пинов структуры, без импорта Qt)."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(source, node) or ""
    return ""


def _class(source: str, name: str) -> str:
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == name:
            return ast.get_source_segment(source, node) or ""
    return ""


# --------------------------------------------------------------------------- #
#  1. Избыточное ожидание после выгрузки файлов
# --------------------------------------------------------------------------- #

class UploadDedupTargetedTests(unittest.TestCase):
    """Дедупликация v44 больше не сносит все вложения (пункт 1)."""

    @classmethod
    def setUpClass(cls):
        cls.thread = _class(_src(MAIN), "UploadThread")
        # Имя `run` занято методом TestCase — тело цикла зовём `run_src`.
        cls.run_src = _method(cls.thread, "run")

    def test_helpers_know_the_required_files(self):
        self.assertIn("def _wanted_names", self.thread)
        self.assertIn("def _extra_chip_names", self.thread)
        body = _method(self.thread, "_extra_chip_names")
        self.assertIn("_chat_has_file", body)
        self.assertIn("TEMPLATE_EXPORT_NAME", _method(self.thread,
                                                       "_wanted_names"))

    def test_dedup_removes_only_extra_chips(self):
        start = self.run_src.index("self._dedup_done = True")
        block = self.run_src[start:start + 1400]
        # Точечное удаление лишних чипов, а не очистка чата.
        self.assertIn("remove_chip(self.page, name)", block)
        self.assertIn("self._extra_chip_names(names)", block)
        self.assertIn("upload.dedup_targeted", block)
        # Прежнего сноса всех вложений в ветке дедупликации больше нет.
        self.assertNotIn("JS_REMOVE_ALL_FILES", block)
        self.assertNotIn("self.attached.emit(False)", block)

    def test_guard_of_v44_is_still_there(self):
        # Пин v77: условие и флаг остались, изменилось только действие.
        self.assertIn("present > required + 2", self.run_src)
        self.assertIn("self._dedup_done = True", self.run_src)


# --------------------------------------------------------------------------- #
#  2. «Шаблон» → «Сохранить»: открепить и прикрепить заново
# --------------------------------------------------------------------------- #

class TemplateReattachTests(unittest.TestCase):
    """Сохранённый шаблон доходит до чата (пункт 2)."""

    @classmethod
    def setUpClass(cls):
        cls.main = _src(MAIN)
        cls.reload = _method(cls.main, "_reload_prompt")

    def test_template_branch_removes_only_the_template_chip(self):
        self.assertIn("template_only", self.reload)
        self.assertIn("JS_REMOVE_CHIP", self.reload)
        self.assertIn("TEMPLATE_EXPORT_NAME", self.reload)
        start = self.reload.index("if template_only:")
        end = self.reload.index("self.pdf_attached", start)
        block = self.reload[start:end]
        self.assertNotIn("JS_REMOVE_ALL_FILES", block)
        self.assertIn("prompt.template_reattach", block)

    def test_save_button_asks_for_the_template_branch(self):
        body = _method(self.main, "_open_template")
        self.assertIn("self._reload_prompt(template_only=True)", body)

    def test_force_rebuild_is_queued_not_lost(self):
        load = _method(self.main, "_load_prompt")
        self.assertIn("self._pending_force_prompt = True", load)
        self.assertIn("prompt.force_queued", load)
        loaded = _method(self.main, "_on_prompt_loaded")
        self.assertIn("prompt.force_resumed", loaded)
        self.assertIn("self._load_prompt(force=True)", loaded)


# --------------------------------------------------------------------------- #
#  3. «Дело»: ссылки в тексте, статьи, подразделы, оформление
# --------------------------------------------------------------------------- #

class DossierLinksInTextTests(unittest.TestCase):
    """Пара «якорь + адрес» и ссылка в тексте (пункт 3, `ai_gives`)."""

    LINE = ("Видео: [[запись нагрудной камеры №4|https://youtu.be/abc]] и "
            "голый адрес https://forum.ls/t/9.")

    def test_pairs_are_parsed(self):
        self.assertEqual(dossier.link_pairs(self.LINE),
                         [("запись нагрудной камеры №4",
                           "https://youtu.be/abc")])

    def test_html_anchor_is_the_text_not_the_url(self):
        page = dossier.inline_html(self.LINE)
        self.assertIn('">запись нагрудной камеры №4</a>', page)
        self.assertIn('href="https://youtu.be/abc"', page)
        # Голый адрес прежних ответов остаётся кликабельным.
        self.assertIn('href="https://forum.ls/t/9"', page)

    def test_materials_caption_becomes_the_link_text(self):
        marks = {}
        row = dossier.materials_line_html(
            "Постановление о принятии: https://forum.ls/t/2188", marks)
        self.assertIn(">Постановление о принятии</a>", row)
        self.assertNotIn(">https://forum.ls/t/2188</a>", row)
        self.assertEqual(dossier.link_notes(marks),
                         ["[1] https://forum.ls/t/2188"])

    def test_png_keeps_the_anchor_and_a_footnote(self):
        marks = {}
        plain = dossier.inline_plain(
            "Смотрел [[запись №4|https://youtu.be/abc]].", marks)
        self.assertIn("запись №4 [1]", plain)
        self.assertNotIn("https://youtu.be/abc", plain)


class DossierSectionsTests(unittest.TestCase):
    """Каркас I–VI, статьи обвинения и подразделы (`hybrid`)."""

    def test_charges_section_stands_before_materials(self):
        order = [key for _label, key in dossier.SECTIONS]
        self.assertIn(dossier.CHARGES_KEY, order)
        self.assertLess(order.index(dossier.CHARGES_KEY),
                        order.index("materials"))
        self.assertEqual(dossier.SECTION_TITLES[dossier.CHARGES_KEY],
                         "СТАТЬИ ОБВИНЕНИЯ")
        # Каркас сохранён: «VI. МАТЕРИАЛЫ ДЕЛА» не перенумерован.
        self.assertEqual(dossier.SECTION_TITLES["materials"],
                         "VI. МАТЕРИАЛЫ ДЕЛА")

    def test_subsections_are_recognised(self):
        self.assertTrue(dossier.is_subsection("Объективная сторона:"))
        self.assertTrue(dossier.is_subsection("3.4. Проверка показаний:"))
        self.assertFalse(dossier.is_subsection(
            "Выражена в превышении полномочий."))
        self.assertFalse(dossier.is_subsection(
            "Прокурор установил, что действия лица образуют состав, итог:"))

    def test_parse_reads_the_charges_section(self):
        fields = dossier.parse_dossier(
            dossier.DOSSIER_START + "\n"
            "Номер делопроизводства: DJA-03112026JR-01\n"
            "СТАТЬИ ОБВИНЕНИЯ: Статья 16.10 часть 2 — превышение.\n"
            "VI. МАТЕРИАЛЫ ДЕЛА: Постановление: https://a.b/c\n"
            + dossier.DOSSIER_END)
        self.assertIn("16.10", fields[dossier.CHARGES_KEY])
        self.assertIn("https://a.b/c", fields["materials"])


class DossierPageStyleTests(unittest.TestCase):
    """Страница «Дела» оформлена как наши постановления (пункт 3)."""

    @classmethod
    def setUpClass(cls):
        cls.fields = {
            "number": "DJA-03112026JR-01", "date": "03.11.2026",
            "directed": "Офису Генерального прокурора",
            "defendants": "Yury Corruption (ID 14110)",
            "general": "Орган: LSPD, IAD.",
            "preamble": "Мною выявлены признаки нарушения.",
            "course": "3.4. Проверка показаний:\nДопрошен сотрудник.",
            "legal": "Действия:\nСостав по ст. 16.10 ч. 2.",
            "indictment": "Первый эпизод — 03.11.2026 09:40.",
            dossier.CHARGES_KEY: "Статья 16.10 часть 2 — превышение.",
            "materials": "Постановление о принятии: https://forum.ls/t/2188",
            "author": "Прокурор Офиса\nJonathan Raine\n03.11.2026",
        }
        cls.page = dossier.dossier_html(cls.fields, "1")

    def test_page_is_a_bordered_sheet_with_the_coat(self):
        self.assertIn('<div class="sheet">', self.page)
        self.assertIn("border-top: 6px solid var(--accent)", self.page)
        # Герб вшит data-URI: страница открывается из любой папки.
        self.assertIn("data:image/png;base64,", self.page)

    def test_page_has_subsections_charges_and_signature(self):
        self.assertIn("<h3>3.4. Проверка показаний</h3>", self.page)
        self.assertIn("<h3>Действия</h3>", self.page)
        self.assertIn("СТАТЬИ ОБВИНЕНИЯ", self.page)
        self.assertIn('<div class="sign">', self.page)
        self.assertIn("Электронная подпись документа", self.page)
        self.assertIn(dossier.signature_hash(self.fields)[:16], self.page)

    def test_page_has_no_bare_urls_and_no_program_stages(self):
        anchors = re.findall(r"<a href=\"[^\"]+\"[^>]*>([^<]*)</a>", self.page)
        for anchor in anchors:
            self.assertFalse(anchor.startswith("http"), anchor)
        self.assertNotIn("Этап 2", self.page)
        self.assertNotIn("уточнение этапа", self.page.lower())

    def test_materials_anchor_and_footnotes(self):
        self.assertIn(">Постановление о принятии</a>", self.page)
        # v87 (пункт 1 «Обратная связь.docx», решение `per_page`): часть
        # «Адреса материалов по сноскам текста:» удалена полностью — адрес
        # живёт в `href` строки материала, а список полных адресов в конце
        # страницы дела больше не печатается.
        self.assertNotIn("Адреса материалов по сноскам текста:", self.page)
        self.assertNotIn('[1] https://forum.ls/t/2188', self.page)


class DossierPartsAndClarifyTests(unittest.TestCase):
    """Части большого дела и «Дело-уточнение» (пункты 3 и 4.1)."""

    def test_volume_decides_the_number_of_parts(self):
        self.assertEqual(dossier.parts_for_volume(1000), 1)
        self.assertEqual(dossier.parts_for_volume(
            dossier.PART_THRESHOLD), 1)
        self.assertGreaterEqual(dossier.parts_for_volume(
            dossier.PART_THRESHOLD * 3), 3)

    def test_part_keys_cover_all_sections(self):
        covered = set()
        for part in (1, 2, 3):
            covered.update(dossier.part_keys(part, 3))
        self.assertTrue(set(dossier.SECTION_ORDER) <= covered)

    def test_merge_keeps_every_section_and_unique_materials(self):
        merged = dossier.merge_dossier_fields(
            {"number": "DJA-1", "general": "A",
             "materials": "x: https://a/b"},
            {"legal": "L", "materials": "y: https://c/d\nx: https://a/b"})
        self.assertEqual(merged["general"], "A")
        self.assertEqual(merged["legal"], "L")
        self.assertEqual(merged["materials"].count("https://a/b"), 1)
        self.assertEqual(len(merged["materials_links"]), 2)

    def test_clarify_keeps_the_number_and_asks_for_direct_links(self):
        case = gcases.GovCase(number=5, appeal_raw="ссылка https://a/b")
        notes = ["В деле не заполнены разделы: IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ",
                 "Ссылки из материалов дела не попали в раздел "
                 "«VI. МАТЕРИАЛЫ ДЕЛА»: https://a/b"]
        self.assertTrue(dossier.dossier_clarify_due(notes))
        self.assertFalse(dossier.dossier_clarify_due(
            ["Номер делопроизводства пуст: …"]))
        text = dossier.dossier_clarify_request(
            case, {}, notes, "DJA-03112026JR-01")
        self.assertIn("ДЕЛО-УТОЧНЕНИЕ", text)
        self.assertIn("DJA-03112026JR-01", text)
        self.assertIn("https://a/b", text)
        self.assertIn("ПОЛНЫМ адресом", text)

    def test_case_limits_clarify_to_one(self):
        case = gcases.GovCase(number=6, appeal_raw="текст")
        self.assertTrue(case.dossier_clarify_allowed())
        case.set_dossier(clarify=1)
        self.assertFalse(case.dossier_clarify_allowed())


class DossierNeedFromAiTests(unittest.TestCase):
    """Нужность «Дела» говорит ИИ (решение `ai_decides`)."""

    def test_marker_is_parsed(self):
        self.assertEqual(dossier.dossier_needed_from_answer(
            "Постановление…\nИТОГОВОЕ ДЕЛО: нужно — есть уголовная "
            "ответственность."), "yes")
        self.assertEqual(dossier.dossier_needed_from_answer(
            "ИТОГОВОЕ ДЕЛО: не требуется"), "no")
        self.assertEqual(dossier.dossier_needed_from_answer(
            "обычный ответ без признака"), "")

    def test_case_honours_the_marker(self):
        case = gcases.GovCase(number=7, appeal_raw="текст")
        case.set_work_node("3", input="ввод", answer="итог", done=True)
        self.assertTrue(case.dossier_due())
        case.set_dossier(need="no")
        self.assertFalse(case.dossier_due())

    def test_decree_last_node_is_the_last_chain_step(self):
        case = gcases.GovCase(number=8, appeal_raw="описание ситуации")
        case.mode = modes.MODE_DECREE
        case.work_chains = [{"letter": "A", "title": "цепочка", "why": "",
                             "steps": [{"n": 1, "kind": "истребование",
                                        "title": "истребование"}],
                             "nodes": {}}]
        case.work_plan = [{"n": 1, "title": "истребование"}]
        case.set_work_node("2.1", input="ввод", answer="ответ", done=True)
        self.assertEqual(case.dossier_last_node().get("answer"), "ответ")
        self.assertTrue(case.dossier_due())


# --------------------------------------------------------------------------- #
#  4 и 4.1. Разделы-организации и вкладка «Постановление Прокурора»
# --------------------------------------------------------------------------- #

class DocumentsMenuCatalogTests(unittest.TestCase):
    """Семь разделов, две истории IAD, черта в Government (пункт 4)."""

    def test_seven_organizations_in_order(self):
        keys = [org["key"] for org in dmenu.organizations()]
        self.assertEqual(keys, ["lspd", "ems", "sheriff", "government",
                                "weazel", "fib", "guard"])

    def test_iad_is_bound_to_its_department(self):
        self.assertEqual(dmenu.department_for_action("lspd", dmenu.ACTION_IAD),
                         "LSPD")
        self.assertEqual(
            dmenu.department_for_action("sheriff", dmenu.ACTION_IAD),
            "LSCSD")

    def test_government_has_both_prosecutor_documents_and_a_divider(self):
        group = dmenu.organization("government")
        actions = [doc["action"] for doc in dmenu.documents_of("government")]
        self.assertIn(dmenu.ACTION_REVIEW_APPEAL, actions)
        self.assertIn(dmenu.ACTION_PROSECUTOR_DECREE, actions)
        self.assertIn(dmenu.ACTION_APPEAL_OGP, actions)
        self.assertTrue(dmenu.needs_divider("government"))
        self.assertIsNotNone(group)

    def test_empty_sections_carry_the_note(self):
        # v81 (`fib_id_stamp`): у FIB появился документ «Постановление ID»,
        # пустыми остались три раздела.
        for key in ("ems", "weazel", "guard"):
            self.assertEqual(dmenu.documents_of(key), [])
        self.assertTrue(dmenu.EMPTY_NOTE)


class ProsecutorDecreeModeTests(unittest.TestCase):
    """Режим постановления прокурора (пункт 4.1, `new_tab_only`)."""

    def test_stages_are_renumbered_only_in_the_decree_window(self):
        self.assertEqual(modes.stage_number(modes.MODE_REVIEW, "measure"), 2)
        self.assertEqual(modes.stage_number(modes.MODE_DECREE, "measure"), 1)
        self.assertEqual(modes.node_display(modes.MODE_DECREE, "2.2"), "1.2")
        self.assertEqual(modes.node_display(modes.MODE_REVIEW, "2.2"), "2.2")
        self.assertEqual(
            modes.stage_title(modes.MODE_DECREE, "measure"),
            "Этап 1. Цепочка постановлений по существу")
        self.assertEqual(
            modes.stage_title(modes.MODE_REVIEW, "measure"),
            "Этап 2. Цепочка постановлений по существу")

    def test_intake_and_close_stages_are_hidden_in_decree(self):
        self.assertFalse(modes.stage_visible(modes.MODE_DECREE, "intake"))
        self.assertFalse(modes.stage_visible(modes.MODE_DECREE, "close"))
        self.assertTrue(modes.stage_visible(modes.MODE_REVIEW, "intake"))

    def test_window_words_come_from_the_profile(self):
        # Пин переписан в v89 (решение пользователя `window_names`): поле
        # ввода говорит «вставить целиком», как в рассмотрении обращения, а
        # дело режима зовётся ситуацией — «Новая ситуация».
        self.assertEqual(modes.text(modes.MODE_DECREE, "situation_label"),
                         "Описание ситуации (вставить целиком)")
        self.assertEqual(modes.text(modes.MODE_DECREE, "new_case_button"),
                         "Новая ситуация")
        self.assertEqual(modes.text(modes.MODE_DECREE, "cases_dir"),
                         "cases_decree")

    def test_request_files_follow_the_mode(self):
        self.assertEqual(ai_request.file_name_for(modes.MODE_DECREE),
                         "Описание ситуации.txt")
        self.assertEqual(ai_request.file_name_for(modes.MODE_REVIEW),
                         "Обращение.txt")
        self.assertIn("Описание ситуации.txt",
                      ai_request.intake_message(mode=modes.MODE_DECREE))
        self.assertIn("описание ситуации прокурора",
                      ai_request.document_message("Заявка.txt",
                                                  mode=modes.MODE_DECREE))

    def test_intake_request_speaks_about_the_situation(self):
        case = gcases.GovCase(number=9, appeal_raw="прокурор описал ситуацию")
        text = gcases.intake_request(case, "Jonathan Raine",
                                     mode=modes.MODE_DECREE)
        # v81 (`no_intake_gap_round`): приёма обращения в надзорном режиме
        # нет — заявка говорит о проверке полноты описания ситуации.
        self.assertIn("ЗАЯВКА НА ПРОВЕРКУ ПОЛНОТЫ ОПИСАНИЯ СИТУАЦИИ", text)
        self.assertIn("Описание ситуации.txt", text)
        # Служебные маркеры цепочки не меняются: их читает разбор клиента.
        self.assertIn(ogp_stages.CHAIN_START, text)
        # Маркеров приёма обращения в надзорной заявке больше нет.
        self.assertNotIn("===ПРОВЕРКА ОБРАЩЕНИЯ===", text)
        self.assertNotIn("Состояние:", text)
        review = gcases.intake_request(case, "Jonathan Raine")
        self.assertIn("ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ", review)

    def test_client_wires_the_mode_into_the_dossier(self):
        main = _src(MAIN)
        folder = _method(main, "_gov_dossier_folder")
        self.assertIn("Дело — итог по постановлению", folder)
        request = _method(main, "_gov_dossier_request")
        self.assertIn("parts_for_volume", request)
        self.assertIn("mode=window_mode", request)
        self.assertIn("def _gov_dossier_clarify", main)
        apply_body = _method(main, "_apply_gov_dossier")
        self.assertIn("merge_dossier_fields", apply_body)
        self.assertIn("dossier_clarify_due", apply_body)
        self.assertIn("dossier_needed_from_answer", _src(MAIN))


# --------------------------------------------------------------------------- #
#  5. Чистка вывода
# --------------------------------------------------------------------------- #

class OutputCleanupTests(unittest.TestCase):
    """Без разработческих подписей и программных этапов (пункт 5)."""

    def test_adaptive_caption_has_no_version_and_no_jargon(self):
        why = ogp_stages.ADAPTIVE_WHY
        self.assertNotIn("v68", why)
        self.assertNotIn("первый вариант ИИ", why)
        self.assertNotIn("пересобирает остаток", why)
        self.assertIn("Основная цепочка", why)

    def test_chain_list_wraps_by_window_width(self):
        source = _src(UI)
        body = _method(source, "_build_chain_tab")
        self.assertIn("self.plan_list.setWordWrap(True)", body)
        self.assertIn("self.plan_list.setUniformItemSizes(False)", body)

    def test_save_captions_wrap_and_follow_the_window_numbering(self):
        source = _src(UI)
        body = _method(source, "_build_chain_tab")
        self.assertEqual(body.count("setWordWrap(True)") >= 3, True)
        self.assertIn("self._node_caption(", body)
        caption = _method(source, "_node_caption")
        # Пин переписан в v88 (решение пользователя `flat_chain`): подпись
        # кнопки «Сформировать» больше не собирается из нумерации режима
        # (`modes.node_display`), её считает `gov_steps` по плоской цепочке —
        # «Сформировать постановление для Шага N» в обоих режимах.
        self.assertIn("ogp_stages.save_caption_for(self.case, node)", caption)
        self.assertNotIn("modes.node_display(self.mode, node)", caption)

    def test_decree_hint_leads_to_the_dossier_not_stage_three(self):
        hint = _method(_src(UI), "_step_hint_text")
        self.assertIn("modes.is_decree(self.mode)", hint)
        self.assertIn("можно формировать «Дело»", hint)

    def test_white_list_names_widgets_that_have_the_api(self):
        from test_v73_feedback import WORD_WRAP_CLASSES
        self.assertEqual(set(WORD_WRAP_CLASSES), {"QLabel", "QListWidget"})


# --------------------------------------------------------------------------- #
#  6. Промт 1.46
# --------------------------------------------------------------------------- #

class Prompt146Tests(unittest.TestCase):
    """Решение `new_146`: новый промт, прежние не тронуты."""

    PROMPTS = REPO / "Для новой версии" / "Текущий промт"

    def test_prompt_146_exists_with_the_new_blocks(self):
        path = self.PROMPTS / "promt 1.46.txt"
        self.assertTrue(path.is_file(), "нет promt 1.46.txt")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.46.", text.splitlines()[0])
        self.assertIn("ИТОГОВОЕ ДЕЛО: нужно", text)
        self.assertIn("[[текст-якорь|https://…]]", text)
        self.assertIn("СТАТЬИ ОБВИНЕНИЯ:", text)
        self.assertIn("Описание ситуации.txt", text)
        self.assertIn("ЧИСТОТА ДОКУМЕНТОВ", text)
        # Граница слоёв на месте: файл собирается в PDF тем же способом.
        self.assertIn("Далее правила проекта и нормативная база:", text)

    def test_older_prompts_are_untouched(self):
        # Решение `new_146`: выпуском становится 1.46, а 1.44 и 1.45 остаются
        # своими версиями — проверка по строке версии в первой строке файла.
        for name, version in (("promt 1.44.txt", "1.44"),
                              ("promt 1.45.txt", "1.45")):
            path = self.PROMPTS / name
            self.assertTrue(path.is_file(), name)
            head = path.read_text(encoding="utf-8").splitlines()[0]
            self.assertIn(f"Версия промта: {version}.", head)
            self.assertNotIn("1.46", head)


# --------------------------------------------------------------------------- #
#  Выпуск: архив и отметки
# --------------------------------------------------------------------------- #

class ReleaseV80Tests(unittest.TestCase):
    """Архив выпуска и версии (пункт 6, правила НАВИГАЦИИ)."""

    # v81: архив v80 заморожен в своей папке — пин читает его оттуда.
    ARCHIVE = (REPO / "TestLegalUniversal_v80" /
               "TestLegalUniversal_v80_полная_версия.tar.gz")

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src("config.py"))

    def test_archive_exists_and_carries_the_release(self):
        self.assertTrue(self.ARCHIVE.is_file(),
                        "нет замороженного архива v80 в своей папке")
        import tarfile
        with tarfile.open(self.ARCHIVE, "r:gz") as box:
            names = set(box.getnames())
        for wanted in ("TestLegalUniversal_v80/main.py",
                       "TestLegalUniversal_v80/dossier.py",
                       "TestLegalUniversal_v80/gov_modes.py",
                       "TestLegalUniversal_v80/documents_menu.py",
                       "TestLegalUniversal_v80/ИСПРАВЛЕНИЯ_v80.md",
                       "TestLegalUniversal_v80/tests/test_v80_feedback.py"):
            self.assertIn(wanted, names)
        # Снимок базы и кэш в архив не едут (правило НАВИГАЦИИ).
        for name in names:
            self.assertNotIn("data/law_base", name)
            self.assertNotIn("__pycache__", name)
            self.assertFalse(name.endswith(".pyc"))


if __name__ == "__main__":
    unittest.main()
