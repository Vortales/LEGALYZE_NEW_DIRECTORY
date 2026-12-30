import unittest

import config
import gov_case
import gov_modes
import postanovlenie_prokuror_data as gov_docs
import ogp_chain


class GovernmentRegressionTests(unittest.TestCase):
    def test_automatic_document_seed_copies_active_template_signature(self):
        cfg = {
            "template_active": "Marcus",
            "templates": [{
                "name": "Marcus",
                "template": {
                    "Name": "Marcus Nomad",
                    "ID": "85028",
                    "JobTitle": "Прокурор",
                    "Rang": "Прокурор",
                },
            }],
        }
        defaults = config.document_defaults(cfg)
        doc = gov_docs.PostanovlenieProkurora()

        gov_case.seed_document_author_fields(doc, defaults, gov_modes.MODE_REVIEW)

        self.assertEqual(doc.author_name, "Marcus Nomad")
        self.assertEqual(doc.author_id, "85028")
        self.assertEqual(doc.author_rank, "Прокурор")

    def test_redirect_button_state_waits_for_adaptive_clarification(self):
        case = gov_case.GovCase(number="1", mode=gov_modes.MODE_REVIEW)
        self.assertEqual(gov_case.stage1_redirect_action(case), "clarify")
        self.assertTrue(case.redirect_clarify_pending)

        case.set_work_node("1", clarify={"rounds": [{
            "n": 1, "questions": [{"n": 1, "text": "Какой орган?"}],
            "answers": [],
        }]})
        self.assertEqual(gov_case.stage1_redirect_action(case), "answer")

        case.set_work_node("1", clarify={"rounds": [{
            "n": 1, "questions": [{"n": 1, "text": "Какой орган?"}],
            "answers": [{"n": 1, "text": "Орган X"}],
        }], "closed": True})
        self.assertEqual(gov_case.stage1_redirect_action(case), "commit")
        self.assertFalse(case.redirect_clarify_pending)

        enough_case = gov_case.GovCase(number="2", mode=gov_modes.MODE_REVIEW)
        gov_case.stage1_redirect_action(enough_case)
        enough_case.set_work_node("1", clarify={"enough_ai": True})
        self.assertEqual(gov_case.stage1_redirect_action(enough_case), "commit")

    def test_redirect_clarification_uses_shared_question_markers_in_review_and_ib(self):
        for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_IB_REVIEW):
            with self.subTest(mode=mode):
                case = gov_case.GovCase(
                    number="1", mode=mode, appeal_raw="Материал обращения",
                    adaptive=True)
                request = gov_case.clarify_request(
                    case, "1", "Marcus Nomad", purpose="redirect")
                self.assertIn(ogp_chain.CLARIFY_START, request)
                self.assertIn(ogp_chain.CLARIFY_END, request)
                self.assertIn("Документ в этом ответе НЕ нужен", request)
        review = gov_case.clarify_request(
            gov_case.GovCase(number="1", mode=gov_modes.MODE_REVIEW,
                             appeal_raw="Материал", adaptive=True),
            "1", purpose="redirect")
        self.assertIn("какой орган или подразделение компетентно", review)
        ib = gov_case.clarify_request(
            gov_case.GovCase(number="1", mode=gov_modes.MODE_IB_REVIEW,
                             appeal_raw="Материал", adaptive=True),
            "1", purpose="redirect")
        self.assertIn("ОГП уже официально передал материал", ib)

    def test_ib_first_step_markers_parse_explicit_route_and_preflight_only(self):
        ib_case = gov_case.GovCase(
            number="1", mode=gov_modes.MODE_IB_REVIEW,
            appeal_raw="Материал обращения")
        ib_request = gov_case.intake_request(ib_case, mode=gov_modes.MODE_IB_REVIEW)
        self.assertFalse(gov_case.parse_intake_answer(ib_request)["ok"])
        self.assertIn("Маршрут материала IB: ОФИЦИАЛЬНО ПЕРЕДАН", ib_request)

        answer = (
            "===ПРОВЕРКА ОБРАЩЕНИЯ===\n"
            "Состояние: Принято\nОснование: проверено\n"
            "Вид решения: Предварительная оценка\nЧто проверить: маршрут\n"
            "===КОНЕЦ ПРОВЕРКИ===\n"
            "Маршрут материала IB: ОФИЦИАЛЬНО ПЕРЕДАН\n"
            "Ответ сотрудника IB о маршруте: ОГП подтвердило передачу\n"
            "===КОНЕЦ ОТВЕТА===")
        parsed = gov_case.parse_intake_answer(answer)
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["state"], gov_case.INTAKE_ACCEPTED)
        self.assertEqual(gov_case.parse_ib_route_status(answer),
                         gov_case.IB_ROUTE_TRANSFERRED)
        self.assertEqual(gov_case.parse_ib_route_answer(answer),
                         "ОГП подтвердило передачу")
        self.assertEqual(gov_case.parse_ib_route_status(
            "Маршрут материала IB: передача состоялась"),
            gov_case.IB_ROUTE_UNKNOWN)

        request_case = gov_case.GovCase(
            number="1", mode=gov_modes.MODE_IB_REVIEW,
            appeal_raw="Материал обращения")
        request = gov_case.ib_clarify_preflight_request(
            request_case, "1", "regulation", "Marcus Nomad")
        marker_answer = (
            f"{gov_case.IB_CLARIFY_PREFLIGHT_START}\n"
            "Статус регламента: ПОДТВЕРЖДЁН\n"
            "Источник и требование процедуры: статья 4; порядок регистрации\n"
            "Установленное регламентом обязательное согласование: не требуется\n"
            f"{gov_case.IB_CLARIFY_PREFLIGHT_END}")
        self.assertIn(gov_case.IB_CLARIFY_PREFLIGHT_START, request)
        self.assertTrue(gov_case.ib_clarify_preflight_answer_complete(marker_answer))
        self.assertEqual(gov_case.parse_ib_clarify_preflight(
            marker_answer, "regulation")["regulation"], "confirmed")

    def test_template_seed_does_not_replace_an_explicit_signature(self):
        doc = gov_docs.PostanovlenieProkurora()
        doc.author_name = "Manual Prosecutor"
        doc.author_id = "111"
        doc.author_rank = "Старший прокурор"

        gov_case.seed_document_author_fields(doc, {
            "author_name": "Marcus Nomad",
            "author_id": "85028",
            "author_rank": "Прокурор",
        }, gov_modes.MODE_REVIEW)

        self.assertEqual(doc.author_name, "Manual Prosecutor")
        self.assertEqual(doc.author_id, "111")
        self.assertEqual(doc.author_rank, "Старший прокурор")


if __name__ == "__main__":
    unittest.main()
