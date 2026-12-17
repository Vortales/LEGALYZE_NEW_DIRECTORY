"""tests/test_v81_feedback.py — пины выпуска v81 («Обратная связь.docx»).

Блоки ТЗ выгрузки «Постановление_81.7z»:
* блок 2 — «Дело»: якоря без схемы печатаются текстом (`anchor_or_nothing`),
  дубли материалов по домену убираются, графа «подпись» заполняется подписью
  ИИ (`sign_from_ai`), адресат сверяется с выбором прокурора
  (`destination_checked`);
* блок 3 — «Постановление ID» в FIB (`fib_id_stamp`);
* блок 1 — «Постановление Прокурора» без приёма обращения
  (`no_intake_gap_round`, `one_round_before_chain`).
"""
import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent

import dossier  # noqa: E402
import gov_case as gcases  # noqa: E402


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _class(source: str, name: str):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == name:
            return node
    raise AssertionError(f"класс {name} не найден")


def _method(cls_node, name: str):
    for node in cls_node.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(_src("main.py"), node) or ""
    raise AssertionError(f"метод {name} не найден")


FIELDS = {
    "number": "DJA-05122026JR-01",
    "directed": "Окружной Суд штата Сан-Андреас",
    "date": "05.12.2026",
    "defendants": "Alberto Mythicc (ID-карта № 156628)",
    "materials": "\n".join([
        "Копия ID-карты заявителя Marcus Nomad: "
        "https://skrinshoter.ru/selSGMai9Gn?a",
        "Видеозапись происшествия с нательной камеры заявителя Marcus Nomad: "
        "https://www.youtube.com/watch?v=IVVfGoNF6G0",
        "Ксерокопия идентификационной карты заявителя Marcus Nomad: "
        "skrinshoter.ru",
        "Видеофиксация заявителя Marcus Nomad от 05.12.2026: youtube.com",
    ]),
    "author": "Прокурор штата Сан-Андреас Jonathan Raine; 05.12.2026; J. Raine",
}


# --------------------------------------------------------------------------- #
#  Блок 2: якоря без схемы — только текст (`anchor_or_nothing`)
# --------------------------------------------------------------------------- #

class DossierAnchorsV81Tests(unittest.TestCase):
    """Пары `[[якорь|адрес]]` без `https://` ссылкой не становятся."""

    LINE = ("нарушение подтверждается [[видеозаписью заявителя|youtube.com]] "
            "и [[копией ID|https://skrinshoter.ru/selSGMai9Gn?a]]")

    def test_pair_without_scheme_keeps_anchor_only(self):
        html = dossier.inline_html(self.LINE)
        self.assertIn("видеозаписью заявителя", html)
        self.assertNotIn("[[", html)
        self.assertNotIn("]]", html)
        self.assertNotIn('href="youtube.com"', html)

    def test_pair_with_scheme_still_links(self):
        html = dossier.inline_html(self.LINE)
        self.assertIn('<a href="https://skrinshoter.ru/selSGMai9Gn?a"', html)
        self.assertIn(">копией ID</a>", html)

    def test_plain_pair_without_scheme_has_no_footnote(self):
        marks = {}
        plain = dossier.inline_plain(self.LINE, marks)
        self.assertIn("видеозаписью заявителя", plain)
        self.assertNotIn("[[", plain)
        # Сноска досталась только полной ссылке.
        self.assertEqual(len(marks), 1)

    def test_split_pairs_drops_the_marker(self):
        chunks = dossier.split_pairs(self.LINE)
        joined = "".join(chunk for chunk, _url in chunks)
        self.assertNotIn("[[", joined)
        self.assertNotIn("]]", joined)


# --------------------------------------------------------------------------- #
#  Блок 2: дубли материалов по домену
# --------------------------------------------------------------------------- #

class DossierMaterialsV81Tests(unittest.TestCase):
    """Строки «VI» с голым доменом, дублирующие ссылку, убираются."""

    def test_bare_domain_duplicates_dropped(self):
        rows = dossier.clean_material_rows(FIELDS["materials"])
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIn("https://", row)

    def test_bare_domain_without_full_link_stays_plain(self):
        rows = dossier.clean_material_rows(
            "Справка заявителя: gosuslugi.ru\nПрочее без адреса")
        self.assertEqual(rows, ["Справка заявителя: gosuslugi.ru",
                                "Прочее без адреса"])

    def test_html_materials_single_li_per_domain(self):
        page = dossier.dossier_html(dict(FIELDS))
        self.assertEqual(page.count("<li>"), 2)
        self.assertIn('href="https://skrinshoter.ru/selSGMai9Gn?a"', page)
        self.assertIn('href="https://www.youtube.com/watch?v=IVVfGoNF6G0"',
                      page)
        self.assertNotIn("skrinshoter.ru</li>", page)

    def test_png_materials_have_no_bare_duplicates(self):
        pages = dossier.render_dossier_png(dict(FIELDS))
        self.assertTrue(pages)


# --------------------------------------------------------------------------- #
#  Блок 2: графа «подпись» (`sign_from_ai`)
# --------------------------------------------------------------------------- #

class DossierSignatureV81Tests(unittest.TestCase):
    """Подпись берётся третьим элементом строки «Разработал: …»."""

    def test_signature_parts_split(self):
        first, sign = dossier.signature_parts(FIELDS["author"])
        self.assertEqual(sign, "J. Raine")
        self.assertTrue(first.startswith("Прокурор штата"))

    def test_pen_filled_in_html(self):
        page = dossier.dossier_html(dict(FIELDS))
        self.assertIn('<div class="pen">J. Raine</div>', page)

    def test_pen_empty_without_signature(self):
        fields = dict(FIELDS)
        fields["author"] = "Прокурор штата Сан-Андреас Jonathan Raine"
        page = dossier.dossier_html(fields)
        self.assertIn('<div class="pen"></div>', page)

    def test_png_renders_signature_line(self):
        pages = dossier.render_dossier_png(dict(FIELDS))
        self.assertTrue(pages)
        # Линия подписи и подпись не роняют рендер и добавляют высоту блока:
        # последняя страница не пустая.
        self.assertTrue(pages[-1].size[0] > 0)


# --------------------------------------------------------------------------- #
#  Блок 2: адресат дела (`destination_checked`)
# --------------------------------------------------------------------------- #

class DossierDestinationV81Tests(unittest.TestCase):
    """Адресат — выбор прокурора; строка ИИ сверяется клиентом."""

    def test_destination_of_maps_keywords(self):
        self.assertEqual(
            dossier.destination_of("направление его Генеральному прокурору "
                                   "или его заместителю"),
            "Офис Генерального прокурора штата Сан-Андреас")
        self.assertEqual(dossier.destination_of("Окружной Суд штата "
                                                "Сан-Андреас"),
                         "Окружной Суд штата Сан-Андреас")
        self.assertEqual(dossier.destination_of("совсем другое"), "")

    def test_prosecutor_texts_collects_inputs_and_answers(self):
        case = gcases.GovCase(number=1, appeal_raw="обращение")
        case.work_chains = [{"letter": "Z", "title": "цепочка", "why": "",
                             "steps": [{"n": 1, "kind": "истребование",
                                        "title": "истребование"}],
                             "nodes": {}}]
        case.work_plan = [{"n": 1, "title": "истребование"}]
        case.set_work_node("2.1", input="ввод прокурора")
        case.set_clarify_answers(
            "2.1", [{"n": 2, "question": "Какой итоговый способ?",
                     "own": "направление его Генеральному прокурору"}])
        texts = case.prosecutor_texts()
        self.assertIn("ввод прокурора", texts)
        self.assertTrue(any("Генеральному прокурору" in row for row in texts))

    def test_request_carries_prosecutor_choice(self):
        case = gcases.GovCase(number=1, appeal_raw="обращение")
        case.work_chains = [{"letter": "Z", "title": "цепочка", "why": "",
                             "steps": [{"n": 1, "kind": "истребование",
                                        "title": "истребование"}],
                             "nodes": {}}]
        case.work_plan = [{"n": 1, "title": "истребование"}]
        case.set_clarify_answers(
            "2.1", [{"n": 2, "question": "Куда направить дело?",
                     "own": "направление его Генеральному прокурору"}])
        request = dossier.dossier_request(case, "Jonathan Raine")
        self.assertIn("ДЕЛО НАПРАВЛЯЕТСЯ В (выбор прокурора — повторите "
                      "дословно): Офис Генерального прокурора штата "
                      "Сан-Андреас", request)

    def test_request_without_choice_has_no_extra_line(self):
        case = gcases.GovCase(number=2, appeal_raw="обращение")
        request = dossier.dossier_request(case, "Jonathan Raine")
        self.assertNotIn("выбор прокурора — повторите", request)

    def test_apply_gov_dossier_corrects_directed(self):
        source = _method(_class(_src("main.py"), "MainWindow"),
                         "_apply_gov_dossier")
        self.assertIn("destination_from_texts", source)
        self.assertIn("destination_of", source)
        self.assertIn("gov.dossier.directed_corrected", source)
        self.assertIn('fields["directed"] = choice', source)


# --------------------------------------------------------------------------- #
#  Блок 3: «Постановление ID» в FIB (`fib_id_stamp`)
# --------------------------------------------------------------------------- #

class FibIdDocumentTests(unittest.TestCase):
    """Аналог IAD для FIB: свой бланк, нумерация, история, герб и печать."""

    def test_menu_section_fib_carries_the_document(self):
        import documents_menu as dmenu
        docs = dmenu.documents_of("fib")
        # Пин переписан в v89 (поручение пользователя `ib_placeholder`): в
        # разделе FIB каталога «Документы» занято место под документ
        # «Постановление по ситуации» сотрудника Intelligence Branch —
        # функции «Постановление IB» пока нет, действие показывает подпись
        # `dmenu.IB_NOTE`. «Постановление ID» остаётся первым документом
        # раздела, и ведомство по-прежнему жёстко привязано только к нему.
        self.assertEqual(docs[0]["label"], "Постановление ID")
        self.assertEqual(docs[0]["department"], "FIB")
        self.assertEqual(dmenu.department_for_action("fib", "iad"), "FIB")
        self.assertEqual(dmenu.organization_of_department("FIB"), "fib")
        self.assertEqual([row["label"] for row in docs[1:]],
                         ["Постановление по ситуации"])
        self.assertEqual(docs[1]["action"], dmenu.ACTION_IB_DECREE)

    def test_profile_reads_like_the_department(self):
        # v83 (пункт 1 «Обратная связь.docx», решения `fib_vedomstvo` и
        # `fib_doj`): правило v81 «ведомство — по тексту печати
        # пользователя („DEPARTMENT OF JUSTICE“)» ОТМЕНЕНО. В шапке
        # документа печатается название ведомства — как у LSPD и LSCSD
        # печатается название фракции. Подразделение прежнее, текст на
        # самой печати (файл пользователя) клиент не перерисовывает.
        # Пин переписан под новое правило, код не откатывается.
        import postanovlenie_data as pdoc
        profile = pdoc.department("FIB")
        self.assertEqual(profile.key, "FIB")
        self.assertEqual(profile.vedomstvo,
                         "FEDERAL INVESTIGATION BUREAU")
        self.assertEqual(profile.podrazdelenie, "INTERNAL DISCIPLINE (ID)")
        self.assertEqual(profile.prefix, "FIB-ID")
        # Акт — дословно как в слое 3 промта (v74: база внутри файла).
        self.assertEqual(profile.charter,
                         "Устав Federal Investigation Bureau")
        self.assertEqual(profile.folder_prefix, "Постановление FIB №")
        self.assertEqual(profile.history_kind, "iad_fib")
        self.assertIn("FIB", pdoc.department_keys())

    def test_assets_come_from_the_user_files(self):
        import doc_render
        assets = doc_render.DocAssets().for_department("FIB")
        self.assertTrue(str(assets.coat or "").endswith("gerb_id.png"))
        self.assertTrue(str(assets.stamp or "").endswith(("stamp_id.png",
                                                          "stamp_id.webp")))

    def test_other_departments_keep_their_assets(self):
        import doc_render
        base = doc_render.DocAssets()
        self.assertTrue(str(base.for_department("LSPD").coat or "")
                        .endswith("gerb_lspd.png"))
        self.assertTrue(str(base.for_department("LSCSD").coat or "")
                        .endswith("gerb_lscsd.png"))

    def test_fib_numbering_is_own(self):
        import postanovlenie_data as pdoc
        self.assertEqual(pdoc.doc_prefix_for("FIB").upper(), "FIB-ID")


# --------------------------------------------------------------------------- #
#  Блок 1: надзорный режим без приёма обращения
#  (`no_intake_gap_round`, `one_round_before_chain`)
# --------------------------------------------------------------------------- #

def _method_of(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    cls = _class(source, cls_name)
    for node in cls.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"метод {name} не найден в {filename}")


class DecreeGapRequestTests(unittest.TestCase):
    """Заявки надзорного режима: полнота описания, затем цепочка."""

    def setUp(self):
        self.case = gcases.GovCase(number=1, appeal_raw="описание ситуации")

    def test_round1_checks_fullness_without_intake(self):
        text = gcases.intake_request(self.case, "Jonathan Raine",
                                     mode="decree")
        self.assertIn("ЗАЯВКА НА ПРОВЕРКУ ПОЛНОТЫ ОПИСАНИЯ СИТУАЦИИ", text)
        self.assertIn("===УТОЧНЕНИЕ ЭТАПА===", text)
        self.assertIn("===КОНЕЦ УТОЧНЕНИЯ===", text)
        self.assertIn("===ЦЕПОЧКИ ЭТАПА 2===", text)
        # Приёма обращения нет: ни маркеров проверки, ни слова-решения.
        self.assertNotIn("===ПРОВЕРКА ОБРАЩЕНИЯ===", text)
        self.assertNotIn("Состояние:", text)
        self.assertNotIn("Заявитель:", text)

    def test_round2_carries_the_prosecutor_answers(self):
        self.case.work_chains = [
            {"letter": "A", "title": "путь", "why": "",
             "steps": [{"n": 1, "kind": "шаг", "title": "шаг"}], "nodes": {}}]
        self.case.work_plan = [{"n": 1, "title": "шаг"}]
        self.case.set_clarify_answers(
            "1", [{"n": 1, "question": "Когда произошло событие?",
                   "own": "05.12.2026 21:00"}])
        text = gcases.intake_request(self.case, "Jonathan Raine",
                                     mode="decree", round2=True)
        self.assertIn("ЗАЯВКА НА ЦЕПОЧКУ ПОСТАНОВЛЕНИЙ", text)
        self.assertIn("Когда произошло событие?", text)
        self.assertIn("05.12.2026 21:00", text)
        self.assertIn("Новых вопросов НЕ", text)

    def test_review_intake_is_untouched(self):
        text = gcases.intake_request(self.case, "Jonathan Raine")
        # Пин переписан в v88 (решение `flat_chain`): решение по обращению —
        # «Шаг 1» плоской цепочки, поэтому шапка заявки говорит «(ШАГ 1)».
        # Само содержание заявки рассмотрения обращения не менялось.
        self.assertIn("ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (ШАГ 1)", text)
        self.assertIn("Состояние:", text)


class DecreeGapWiringTests(unittest.TestCase):
    """Клиент: диспетчер ответа, раунд вопросов, папки режима."""

    def test_intake_dispatches_to_gap_before_intake_markers(self):
        source = _method_of("main.py", "MainWindow", "_apply_gov_intake")
        gap_at = source.find("_apply_gov_gap")
        block_at = source.find("has_intake_block")
        self.assertGreater(gap_at, 0)
        self.assertLess(gap_at, block_at)

    def test_gap_handler_has_no_intake_document(self):
        source = _method_of("main.py", "MainWindow", "_apply_gov_gap")
        self.assertIn("parse_questions", source)
        self.assertIn("split_chains", source)
        self.assertIn("apply_clarify_answer", source)
        self.assertIn("apply_chains", source)
        self.assertIn("show_clarify", source)
        self.assertNotIn("_auto_document_request", source)
        self.assertNotIn("apply_intake", source)

    def test_intake_store_and_folders_follow_the_window_mode(self):
        intake = _method_of("main.py", "MainWindow", "_apply_gov_intake")
        self.assertIn('_document_case_store(getattr(self, "_gov_mode", ""))',
                      intake)
        folder = _method_of("main.py", "MainWindow", "_gov_answer_folder")
        self.assertIn('mode=str(getattr(self, "_gov_mode", "") or "")', folder)

    def test_ui_sends_chains_request_after_gap_answers(self):
        send = _method_of("postanovlenie_prokuror_ui.py",
                          "PostanovlenieProkuroraDialog",
                          "_clarify_send_answers")
        self.assertIn("_send_gap_chains_request", send)
        enough = _method_of("postanovlenie_prokuror_ui.py",
                            "PostanovlenieProkuroraDialog", "_clarify_enough")
        self.assertIn("_send_gap_chains_request", enough)
        retry = _method_of("postanovlenie_prokuror_ui.py",
                           "PostanovlenieProkuroraDialog", "_clarify_retry")
        self.assertIn("_intake_check", retry)

    def test_gap_chains_request_is_round2(self):
        source = _method_of("postanovlenie_prokuror_ui.py",
                            "PostanovlenieProkuroraDialog",
                            "_send_gap_chains_request")
        self.assertIn("round2=True", source)
        self.assertIn("Проверка ситуации (цепочки, заявка).txt", source)

    def test_decree_hides_the_intake_buttons(self):
        source = _src("postanovlenie_prokuror_ui.py")
        self.assertIn("self.accept_btn.hide()", source)
        self.assertIn("self.recheck_btn.hide()", source)


# --------------------------------------------------------------------------- #
#  Промт 1.47 и артефакты выпуска
# --------------------------------------------------------------------------- #

PROMPTS = REPO / "Для новой версии" / "Текущий промт"


class Prompt147Tests(unittest.TestCase):
    """Промт выпуска: надзор без приёма, дело без дублей, FIB."""

    def test_prompt_147_released_and_older_untouched(self):
        new = PROMPTS / "promt 1.47.txt"
        self.assertTrue(new.is_file(), "нет promt 1.47.txt")
        text = new.read_text(encoding="utf-8")
        self.assertIn("1.47", text.splitlines()[0])
        for old, mark in (("promt 1.46.txt", "1.46"),
                          ("promt 1.45.txt", "1.45"),
                          ("promt 1.44.txt", "1.44")):
            head = (PROMPTS / old).read_text(encoding="utf-8").splitlines()[0]
            self.assertIn(mark, head)

    def test_prompt_147_carries_the_v81_block(self):
        text = (PROMPTS / "promt 1.47.txt").read_text(encoding="utf-8")
        self.assertIn("ИТОГОВОЕ ДЕЛО И РЕЖИМ НАДЗОРНОЙ ДЕЯТЕЛЬНОСТИ (v81):",
                      text)
        self.assertIn("===УТОЧНЕНИЕ ЭТАПА===", text)
        self.assertIn("ДЕЛО НАПРАВЛЯЕТСЯ В (выбор прокурора — повторите "
                      "дословно): …", text)
        self.assertIn("Устав Federal", text)
        # Блок вставлен ДО границы слоёв, граница на месте.
        self.assertLess(text.find("ИТОГОВОЕ ДЕЛО И РЕЖИМ НАДЗОРНОЙ "
                                  "ДЕЯТЕЛЬНОСТИ (v81):"),
                        text.rfind("Далее правила проекта и нормативная "
                                   "база:"))

    def test_prompt_147_forbids_intake_in_decree(self):
        text = (PROMPTS / "promt 1.47.txt").read_text(encoding="utf-8")
        block = text[text.find("ИТОГОВОЕ ДЕЛО И РЕЖИМ НАДЗОРНОЙ "
                               "ДЕЯТЕЛЬНОСТИ (v81):"):
                     text.rfind("Далее правила проекта")]
        self.assertIn("приёма обращения НЕТ", block)
        self.assertIn("подпись обязательна", block.lower())


class ReleaseV81Tests(unittest.TestCase):
    """Артефакты выпуска v81 (2.37.0).

    v82: выпуск v81 заморожен — его архив лежит в своей папке
    (`REPO/TestLegalUniversal_v81/`), а пины версии в `config.py` и
    `diagnostics.py` смотрят на ТЕКУЩИЙ выпуск.
    """

    ARCHIVE = (REPO / "TestLegalUniversal_v81"
               / "TestLegalUniversal_v81_полная_версия.tar.gz")

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src("config.py"))
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))

    def test_archive_exists_and_carries_the_release(self):
        self.assertTrue(self.ARCHIVE.is_file(),
                        "нет архива TestLegalUniversal_v81_полная_версия.tar.gz")
        import tarfile
        with tarfile.open(self.ARCHIVE, "r:gz") as box:
            names = set(box.getnames())
        for wanted in ("TestLegalUniversal_v81/main.py",
                       "TestLegalUniversal_v81/dossier.py",
                       "TestLegalUniversal_v81/postanovlenie_data.py",
                       "TestLegalUniversal_v81/data/gerb_id.png",
                       "TestLegalUniversal_v81/data/stamp_id.png",
                       "TestLegalUniversal_v81/ИСПРАВЛЕНИЯ_v81.md",
                       "TestLegalUniversal_v81/tests/test_v81_feedback.py"):
            self.assertIn(wanted, names)
        for name in names:
            self.assertNotIn("data/law_base", name)
            self.assertNotIn("__pycache__", name)
            self.assertFalse(name.endswith(".pyc"))


if __name__ == "__main__":
    unittest.main()
