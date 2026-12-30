import unittest

import dossier
import gov_case
import gov_modes
import gov_steps
import ogp_stages
import ogp_chain
import doc_layout
import tempfile
import postanovlenie_prokuror_data as gov_docs


class GovernmentV110FixTests(unittest.TestCase):
    def _case(self, *, as_after_html=True, html="", as_need="",
              mode=gov_modes.MODE_DECREE):
        chain = {
            "letter": "A",
            "title": "Основная",
            "steps": [
                {"n": 1, "kind": "measure", "title": "Проверка материалов"},
                {"n": 2, "kind": "measure", "title": "Решение по существу"},
            ],
            "nodes": {},
        }
        return gov_case.GovCase(
            number="17", mode=mode,
            numbering="v66", doc_base="0001",
            flat_stage_folders=True, as_after_html=as_after_html,
            work_letter="A", work_chains=[chain],
            work_plan=[dict(row) for row in chain["steps"]],
            dossier={"html": html, "as_need": as_need},
        )

    def test_exact_enough_marker_allows_only_optional_period(self):
        marker = ogp_chain._CLARIFY_ENOUGH_MARKER
        self.assertTrue(ogp_chain.clarify_enough(marker))
        self.assertTrue(ogp_chain.clarify_enough(marker + "."))
        self.assertFalse(ogp_chain.clarify_enough(marker + " Дополнительный текст"))
        self.assertFalse(ogp_chain.clarify_enough(marker + " и вопросов нет"))

    def test_editable_base_number_is_used_for_new_document_folders_only(self):
        case = self._case()
        case.doc_base = "AB-42"
        self.assertEqual(case.ensure_doc_base(), "AB-42")
        self.assertEqual(case.doc_number_for("2.1"), "AB-42-1")
        with tempfile.TemporaryDirectory() as root:
            folder = case.stage_folder_v66(root, "2.1", "Проверка", create=False)
            self.assertIn("AB-42-1", str(folder))
            legacy = self._case()
            legacy.numbering = ""
            legacy.flat_stage_folders = False
            old_folder = legacy.stage_folder_v66(root, "2.1", "Проверка", create=False)
            self.assertNotIn("0001-1", str(old_folder))

    def test_html_alone_marks_dossier_printed(self):
        case = self._case(html="/case/DJA-01.html")
        self.assertTrue(case.dossier_printed())
        self.assertFalse(case.dossier_due())

    def test_as_requires_explicit_ai_marker_and_html(self):
        case = self._case(as_need="yes")
        self.assertEqual(case.ensure_as_step(), 0)
        case.set_dossier(html="/case/DJA-01.html")
        self.assertEqual(case.ensure_as_step(), 3)
        self.assertEqual(case.current_plan()[-1]["kind"], "as")
        self.assertEqual(case.current_plan()[-1]["title"], "Ордер AS")

    def test_legacy_case_does_not_gain_as_step(self):
        case = self._case(as_after_html=False, html="/case/DJA-01.html",
                          as_need="yes")
        self.assertEqual(case.ensure_as_step(), 0)
        self.assertEqual(len(case.current_plan()), 2)

    def test_as_is_terminal_and_flat_number_is_dynamic(self):
        case = self._case(html="/case/DJA-01.html", as_need="yes")
        case.ensure_as_step()
        self.assertEqual(gov_steps.number_by_case(case, "dossier"), 4)
        self.assertEqual(gov_steps.number_by_case(case, "2.3"), 5)
        self.assertEqual(
            doc_layout.stage_dir_name(
                "2.3", "Ордер AS", gov_modes.MODE_DECREE, 3,
                flat_index=gov_steps.number_by_case(case, "2.3")),
            "Шаг 5 — Ордер AS")
        self.assertEqual(
            doc_layout.file_stem(
                "0001-3", "2.3", "Ордер AS", gov_modes.MODE_DECREE, 3,
                flat_index=gov_steps.number_by_case(case, "2.3")),
            "0001-3 — Шаг 5")
        rows = ogp_stages.chain_rows(case)
        names = [row["title"] for row in rows]
        self.assertLess(names.index("Дело"), names.index("Ордер AS"))

    def test_as_marker_is_exact_and_conservative(self):
        self.assertEqual(dossier.as_needed_from_answer("УГОЛОВНОЕ ДЕЛО: подтверждено\nОРДЕР AS: нужно"), "yes")
        self.assertEqual(dossier.as_needed_from_answer("УГОЛОВНОЕ ДЕЛО: подтверждено\nОРДЕР AS: не нужно."), "no")
        self.assertEqual(dossier.as_needed_from_answer("УГОЛОВНОЕ ДЕЛО: подтверждено\nОРДЕР AS: нужно, если подтвердится"), "")
        self.assertEqual(dossier.as_needed_from_answer("ОРДЕР AS: нужно"), "")
        self.assertEqual(dossier.as_needed_from_answer(
            "УГОЛОВНОЕ ДЕЛО: не подтверждено\nОРДЕР AS: нужно"), "no")

    def test_as_request_uses_uploaded_zb_and_omits_static_warrant_law_table(self):
        for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_DECREE):
            case = self._case(html="/case/DJA-01.html", as_need="yes", mode=mode)
            case.ensure_as_step()
            request = gov_case.node_document_request(case, "2.3")
            self.assertIn("ЗБ.pdf", request)
            self.assertIn("должности автора", request)
            self.assertNotIn("ВИДЫ ОРДЕРОВ", request)
            self.assertNotIn("статья 6 Закона", request)
            self.assertIn("Ордер AS", request)

    def test_review_mode_defers_as_decision_until_after_html(self):
        case = self._case(mode=gov_modes.MODE_REVIEW)
        final_review_request = gov_case.node_document_request(case, "3")
        self.assertNotIn("ОРДЕР AS:", final_review_request)
        self.assertIn("ЗБ.pdf", final_review_request)
        case.set_dossier(html="/case/DJA-01.html", as_need="yes")
        self.assertEqual(case.ensure_as_step(), 3)
        self.assertEqual(gov_steps.number_by_case(case, "3"), 4)
        self.assertEqual(gov_steps.number_by_case(case, "dossier"), 5)
        self.assertEqual(gov_steps.number_by_case(case, "2.3"), 6)
        rows = ogp_stages.chain_rows(case)
        kinds = [row["kind"] for row in rows]
        self.assertLess(kinds.index("dossier"), kinds.index("2.3"))
        as_row = next(row for row in rows if row["kind"] == "2.3")
        self.assertEqual(as_row["index"], 6)

    def test_parsed_document_title_is_separate_from_machine_document_kind(self):
        answer = (
            "УСТАНОВИЛ\n"
            "Название документа: Ордер AS\n"
            "Кому: Суд\n"
            "Мотивировочная часть: Основание установлено.\n"
            "Резолюция: Оформить ордер.\n"
            "ПОСТАНОВИЛ\n"
            "1. Оформить ордер.\n"
        )
        parsed = gov_docs.parse_gov_answer(answer)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.printed_title, "Ордер AS")
        self.assertEqual(parsed.doc_type, "")
        self.assertEqual(parsed.title(), "Вид решения не установлен")
        self.assertIn("Ордер AS", parsed.to_document_txt())


if __name__ == "__main__":
    unittest.main()
