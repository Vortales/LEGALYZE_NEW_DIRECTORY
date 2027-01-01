import unittest
from types import SimpleNamespace
from unittest.mock import patch

import gov_case
import gov_modes
import ogp_chain
import postanovlenie_data as iad_docs
import postanovlenie_prokuror_data as gov_docs


class ConfirmedV113DefectTests(unittest.TestCase):
    def test_close_route_never_treats_reserved_number_as_criminal_start(self):
        for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_IB_REVIEW):
            with self.subTest(mode=mode):
                case = gov_case.GovCase(
                    number="0001", mode=mode, criminal_case_number="0001",
                    work_plan=[{"n": 1, "kind": "case",
                                "title": "Завершить производство"}],
                )
                request = gov_case.node_request(case, "3")
                self.assertIn("Закрой только производство по обращению", request)
                self.assertIn("прокурорскую проверку", request)
                self.assertIn("не доказывает возбуждение", request)
                self.assertIn("Не упоминай прекращение уголовного дела", request)
                number_lines = " ".join(gov_case.criminal_case_number_lines(case))
                self.assertIn("НЕ доказывает", number_lines)

    def test_decree_close_route_only_closes_supervisory_review_without_start_document(self):
        case = gov_case.GovCase(
            number="D-1", mode=gov_modes.MODE_DECREE,
            criminal_case_number="0001",
            work_plan=[{"n": 1, "kind": "case", "title": "Итог"}],
        )
        request = gov_case.node_request(case, "3")
        self.assertIn("Заверши только надзорную проверку", request)
        self.assertIn("Не прекращай уголовное дело", request)
        self.assertIn("не доказывает возбуждение", request)

    def test_document_generation_scope_matches_for_government_and_ib_appeals(self):
        for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_IB_REVIEW):
            with self.subTest(mode=mode):
                case = gov_case.GovCase(
                    number="0001", mode=mode, criminal_case_number="0001",
                    ib_route_status=gov_case.IB_ROUTE_TRANSFERRED,
                    work_plan=[{"n": 1, "kind": "case", "title": "Итог"}],
                )
                request = gov_case.node_document_request(case, "3")
                self.assertIn("Закрой только производство по обращению", request)
                self.assertIn("прокурорскую проверку", request)
                self.assertIn("Не упоминай прекращение уголовного дела", request)
                self.assertIn("не доказывает возбуждение", request)

    def test_only_separately_issued_start_document_proves_criminal_initiation(self):
        case = gov_case.GovCase(
            number="0001", mode=gov_modes.MODE_REVIEW,
            criminal_case_number="0001",
            production_refs=[{"production_id": "crime-1",
                              "production_type": "criminal"}],
        )

        class Store:
            def __init__(self, branch):
                self.branch = branch

            def load(self, _production_id):
                return self.branch

        for documents, expected in (
            ([], False),
            ([{"kind": "start", "status": "draft"}], False),
            ([{"kind": "start", "status": "issued"}], True),
        ):
            branch = SimpleNamespace(
                source_case_id="0001", production_type="criminal",
                documents=documents)
            with self.subTest(documents=documents), patch(
                    "production_cases.ProductionCaseStore.for_application",
                    return_value=Store(branch)):
                self.assertEqual(gov_case.criminal_case_initiated(case), expected)

        # A number or a planned action, without a linked issued start document,
        # never satisfies the proof check.
        no_branch = gov_case.GovCase(
            number="0002", criminal_case_number="0002",
            work_plan=[{"n": 1, "kind": "case",
                        "title": "Возбудить уголовное дело"}],
        )
        self.assertFalse(gov_case.criminal_case_initiated(no_branch))

    def test_adaptive_route_rebuild_keeps_activity_and_resets_changed_kind_state(self):
        plan = [{"n": 1, "kind": "request", "title": "Получить материалы",
                 "activity": "Запросить документы", "why": "Сверить факты"}]
        case = gov_case.GovCase(
            number="A-1", mode=gov_modes.MODE_REVIEW, adaptive=True,
            work_plan=plan,
            work_chains=[{"letter": "A", "title": "План", "steps": plan,
                          "nodes": {"2.1": {"clarify": {"rounds": [{
                              "questions": [{"text": "Какие документы?"}],
                              "answers": []}]},
                              "doc_number": "A-1-1", "png": "old.png"}}}],
            work_letter="A",
        )
        case.apply_new_order([{
            "title": "Получить материалы", "kind": "case",
            "activity": "Открыть отдельную уголовную ветвь",
            "why": "Новый правовой контекст",
        }])
        rebuilt = case.current_plan()[0]
        self.assertEqual(rebuilt["kind"], "case")
        self.assertEqual(rebuilt["activity"], "Открыть отдельную уголовную ветвь")
        self.assertEqual(rebuilt["why"], "Новый правовой контекст")
        self.assertEqual(case.work_node("2.1"), {})
        self.assertEqual(rebuilt.get("doc_number", ""), "")
        self.assertEqual(rebuilt.get("png", ""), "")

    def test_adaptive_route_preserves_activity_for_an_unchanged_step(self):
        plan = [{"n": 1, "kind": "request", "title": "Запросить запись",
                 "activity": "Запросить видеозапись", "why": "Проверить событие"}]
        case = gov_case.GovCase(
            number="A-2", mode=gov_modes.MODE_REVIEW, adaptive=True,
            work_plan=plan,
            work_chains=[{"letter": "A", "title": "План", "steps": plan,
                          "nodes": {"2.1": {"clarify": {"rounds": [{
                              "questions": [{"text": "Уточнить источник?"}],
                              "answers": []}]}}}}],
            work_letter="A",
        )
        case.apply_new_order([{
            "title": "Запросить запись", "kind": "request",
            "activity": "Запросить видеозапись", "why": "Проверить событие",
        }])
        self.assertEqual(case.current_plan()[0]["activity"], "Запросить видеозапись")
        self.assertTrue(case.work_node("2.1").get("clarify"))

    def test_as_positive_response_adds_step_idempotently_without_document(self):
        plan = [
            {"n": 1, "kind": "request", "title": "Шаг 1"},
            {"n": 2, "kind": "request", "title": "Шаг 2"},
        ]
        case = gov_case.GovCase(
            number="AS-1", mode=gov_modes.MODE_REVIEW, as_after_html=True,
            work_plan=plan,
            work_chains=[{"letter": "A", "title": "План", "steps": plan,
                          "nodes": {}}],
            work_letter="A", dossier={"html": "/case/DJA-01.html"},
        )
        self.assertTrue(case.apply_as_decision("yes", "ОРДЕР AS: нужно"))
        self.assertEqual(case.current_plan()[-1]["kind"], "as")
        self.assertEqual(case.current_plan()[-1]["title"], "Ордер AS")
        self.assertFalse(case.current_plan()[-1].get("done"))
        self.assertFalse(case.current_plan()[-1].get("png"))
        self.assertFalse(case.current_plan()[-1].get("doc_number"))
        self.assertFalse(case.apply_as_decision("yes", "ОРДЕР AS: нужно"))
        self.assertEqual(sum(step.get("kind") == "as"
                             for step in case.current_plan()), 1)

    def test_government_basis_stays_complete_and_repeated_clipped_tail_is_removed(self):
        basis = "пунктом 2 части 1 статьи 8 Закона «О прокуратуре»"
        response = (
            "===ПОСТАНОВЛЕНИЕ===\n"
            f"Руководствуясь {basis}, рассмотрев обращение гражданина Marcus Nomad "
            "от 30.12.2026,\n"
            "УСТАНОВИЛ:\n"
            f"Проверка проведена на основании {basis}. "
            "Материалы обращения исследованы. "
            f"Повторно руководствуясь {basis}, а также частью 1 статьи\n"
            "ПОСТАНОВИЛ:\nЗавершить производство по обращению.\n"
            "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n===КОНЕЦ ОТВЕТА==="
        )
        doc = gov_docs.parse_gov_answer(
            response,
            base_doc=gov_docs.PostanovlenieProkurora(gov_mode=gov_modes.MODE_REVIEW),
        )
        self.assertIsNotNone(doc)
        self.assertIn(basis, doc.preamble())
        self.assertIn(basis, doc.established)
        self.assertNotIn("Повторно руководствуясь", doc.established)
        self.assertNotIn("частью 1 статьи", doc.established)
        self.assertFalse(doc.quality_warnings)
        rendered = doc.to_document_txt()
        self.assertLess(rendered.index("УСТАНОВИЛ:"), rendered.index("ПОСТАНОВИЛ:"))
        self.assertNotIn("Повторно руководствуясь", rendered)

    def test_government_legal_basis_is_rendered_in_reasoning_before_decision(self):
        doc = gov_docs.PostanovlenieProkurora(
            gov_mode=gov_modes.MODE_REVIEW,
            established="Проверены материалы обращения и видеозапись.",
            legal_basis="часть 1 статьи 10 Закона о деятельности офиса",
            points=["Принять обращение к рассмотрению."],
        )
        rendered = doc.to_document_txt()
        rationale = rendered.index("УСТАНОВИЛ:")
        legal = rendered.index("Правовая оценка и основание:")
        decision = rendered.index("ПОСТАНОВИЛ:")
        self.assertLess(rationale, legal)
        self.assertLess(legal, decision)
        self.assertNotIn("Основание:", rendered[decision:])

    def test_structured_iad_json_import_drops_labelled_signer_from_points(self):
        for department in ("LSCSD", "LSPD"):
            for name in ("Marcus DeLondo", "Marcus Nomad"):
                with self.subTest(department=department, name=name):
                    doc = iad_docs.Postanovlenie.from_dict({
                        "department": department,
                        "author_name": name,
                        "author_rank": "Сотрудник IAD",
                        "points": [
                            f"Имя Фамилия: {name}",
                            "Выдать сотруднику предупреждение.",
                        ],
                    })
                    self.assertEqual(doc.points,
                                     ["Выдать сотруднику предупреждение."])
                    self.assertEqual(doc.decision_points(),
                                     ["Выдать сотруднику предупреждение."])

    def test_structured_government_and_ib_json_import_drops_labelled_signer(self):
        for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_IB_REVIEW):
            with self.subTest(mode=mode):
                doc = gov_docs.PostanovlenieProkurora.from_dict({
                    "gov_mode": mode,
                    "author_name": "Marcus DeLondo",
                    "author_rank": "Специальный агент Intelligence Branch",
                    "points": [
                        "Имя Фамилия: Marcus DeLondo",
                        "Провести проверку по материалам.",
                    ],
                })
                self.assertEqual(doc.points, ["Провести проверку по материалам."])

    def test_live_iad_parser_also_drops_numbered_signer_line(self):
        answer = (
            "===ПОСТАНОВЛЕНИЕ===\n"
            "Подпись: Marcus DeLondo\nДолжность: Сотрудник IAD\n"
            "В отношении: Alex Example\nУдостоверение: 1200\n"
            "УСТАНОВИЛ:\nПроверка проведена.\nПОСТАНОВИЛ:\n"
            "1. Имя Фамилия: Marcus DeLondo\n"
            "2. Провести проверку.\n"
            "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n===КОНЕЦ ОТВЕТА==="
        )
        doc = iad_docs.parse_ai_answer(answer)
        self.assertIsNotNone(doc)
        self.assertEqual(doc.points, ["Провести проверку."])


if __name__ == "__main__":
    unittest.main()
