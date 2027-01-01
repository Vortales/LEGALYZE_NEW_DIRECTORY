import unittest
from unittest.mock import patch

import gov_modes
import dossier
import criminal_case_numbers
import ib_case
import ib_documents
import postanovlenie_prokuror_data as gov_docs
import gov_case
from gov_case import GovCase


class V111ArchivedRouteRegressionTests(unittest.TestCase):
    def test_plain_prose_recommendation_does_not_start_service_block(self):
        body = (
            "===ПОСТАНОВЛЕНИЕ===\n"
            "УСТАНОВИЛ:\n"
            "Адвокат высказал рекомендации об освобождении задержанного. "
            "Это обычное описание фактов, а не заголовок служебного блока.\n"
            "ПОСТАНОВИЛ:\n"
            "Истребовать видеозапись задержания и письменные объяснения.\n"
            "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n"
            "===КОНЕЦ ОТВЕТА==="
        )
        cleaned = gov_docs.strip_service_blocks(body)
        self.assertIn("рекомендации об освобождении задержанного", cleaned)
        self.assertIn("Истребовать видеозапись задержания", cleaned)

    def test_standalone_recommendation_service_block_is_removed(self):
        body = (
            "УСТАНОВИЛ:\nФакты дела.\nПОСТАНОВИЛ:\nРешение по делу.\n"
            "===РЕКОМЕНДАЦИИ===\nСлужебный совет клиенту.\n"
            "===КОНЕЦ РЕКОМЕНДАЦИЙ===\n===КОНЕЦ ОТВЕТА==="
        )
        cleaned = gov_docs.strip_service_blocks(body)
        self.assertIn("Факты дела", cleaned)
        self.assertIn("Решение по делу", cleaned)
        self.assertNotIn("Служебный совет клиенту", cleaned)

    def test_bare_postanovlenie_title_is_extracted_without_changing_machine_kind(self):
        raw = (
            "===ПОСТАНОВЛЕНИЕ===\n"
            "ПОСТАНОВЛЕНИЕ № 0001-2\n"
            "об истребовании доказательств и сведений\n"
            "УСТАНОВИЛ:\nУточнить обстоятельства.\n"
            "ПОСТАНОВИЛ:\nИстребовать доказательства.\n"
            "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n===КОНЕЦ ОТВЕТА==="
        )
        base = gov_docs.PostanovlenieProkurora(
            doc_type="Об отказе в принятии обращения к рассмотрению",
            gov_mode=gov_modes.MODE_REVIEW,
        )
        parsed = gov_docs.parse_gov_answer(raw, base_doc=base)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.printed_title,
                         "об истребовании доказательств и сведений")
        self.assertEqual(parsed.doc_type,
                         "Об отказе в принятии обращения к рассмотрению")
        self.assertEqual(parsed.stage(), gov_docs.GOV_STAGE_PRIMARY)
        self.assertIn("об истребовании доказательств и сведений",
                      parsed.to_document_txt())
        self.assertEqual(parsed.points, ["Истребовать доказательства."])

    def test_bare_close_title_does_not_change_or_inherit_machine_stage(self):
        raw = (
            "===ПОСТАНОВЛЕНИЕ===\n"
            "ПОСТАНОВЛЕНИЕ № 0001-7\n"
            "о завершении производства по обращению\n"
            "УСТАНОВИЛ:\nВсе необходимые действия выполнены.\n"
            "ПОСТАНОВИЛ:\nПризнать производство завершённым.\n"
            "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n===КОНЕЦ ОТВЕТА==="
        )
        base = gov_docs.PostanovlenieProkurora(
            doc_type="О результатах рассмотрения обращения и направлении дела",
            gov_mode=gov_modes.MODE_REVIEW,
        )
        machine_stage = base.stage()
        parsed = gov_docs.parse_gov_answer(raw, base_doc=base)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.printed_title,
                         "о завершении производства по обращению")
        self.assertEqual(parsed.doc_type,
                         "О результатах рассмотрения обращения и направлении дела")
        self.assertEqual(parsed.stage(), machine_stage)
        self.assertEqual(parsed.points, ["Признать производство завершённым."])

    def test_html_renames_section_three_without_changing_its_content(self):
        html = dossier.dossier_html({
            "number": "DJA-TEST-01",
            "course": "26.12.2026 — Проверка проведена по материалам дела.",
            "legal": "Правовая оценка отдельно.",
        }, case_number="1", mode=gov_modes.MODE_REVIEW)
        self.assertIn("III. УСТАНОВЛЕННЫЕ ОБСТОЯТЕЛЬСТВА", html)
        self.assertIn("Проверка проведена по материалам дела.", html)
        self.assertIn("IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ", html)
        self.assertNotIn("III. ХОД РАССЛЕДОВАНИЯ</h2>", html)

    def test_closing_document_type_and_as_decision_are_route_specific(self):
        expected = {
            gov_modes.MODE_REVIEW: "О завершении производства по обращению",
            gov_modes.MODE_DECREE: "О завершении производства по ситуации",
            gov_modes.MODE_IB_REVIEW: "О завершении производства по обращению IB",
            gov_modes.MODE_IB_SITUATION: "О завершении производства по ситуации IB",
        }
        for mode, title in expected.items():
            case = GovCase(number="1", mode=mode)
            request = gov_case.node_document_request(case, "3")
            self.assertIn(title, request)
            self.assertNotIn("ОРДЕР AS:", request)
            self.assertEqual(gov_case.close_document_title(mode), title)
            self.assertEqual(gov_docs.normalize_gov_doc_type(title), title)

    def test_criminal_number_registry_reserves_and_preserves_confirmed_values(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            first = criminal_case_numbers.reserve(
                root, route="review", case_id="1")
            second = criminal_case_numbers.reserve(
                root, route="situation", case_id="1")
            self.assertEqual((first, second), ("0001", "0002"))
            self.assertEqual(criminal_case_numbers.reserve(
                root, route="review", case_id="1"), "0001")
            external = criminal_case_numbers.reserve(
                root, route="ib_review", case_id="IB-0001", confirmed="EXT-77")
            self.assertEqual(external, "EXT-77")

    def test_transition_sufficiency_gate_for_both_government_modes_is_once_per_node(self):
        for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_DECREE):
            plan = [{"n": 1, "kind": "collect", "title": "Получить документы",
                     "activity": "Запросить документы"}]
            case = GovCase(
                number="1", mode=mode, adaptive=True, work_plan=plan,
                work_chains=[{"letter": "A", "title": "План",
                              "steps": plan, "nodes": {}}], work_letter="A")
            case.criminal_case_number = "CR-42"
            request = gov_case.clarify_request(case, "2.1")
            self.assertIn("ОБЯЗАТЕЛЬНЫЙ КОНТРОЛЬ ПЕРЕХОДА", request)
            self.assertIn("CR-42", request)
            self.assertIn("не спрашивай номер повторно", request)
            case.set_work_node("2.1", clarify={"rounds": [{
                "questions": [{"text": "Нужны ли дальнейшие шаги после результата?"}]
            }]})
            repeated = gov_case.clarify_request(case, "2.1")
            self.assertNotIn("ОБЯЗАТЕЛЬНЫЙ КОНТРОЛЬ ПЕРЕХОДА", repeated)
            self.assertIn("уже задан", repeated)

    def test_ib_appeal_and_situation_routes_get_transition_gate_only_after_prior_round(self):
        cases = (
            ("OGP_TRANSFERRED", ib_case.SOURCE_OGP_TRANSFERRED),
            ("DIRECT_REPORT", ib_case.SOURCE_DIRECT),
            ("IB_SITUATION", ib_case.SOURCE_SITUATION),
        )
        for action, source in cases:
            request = ib_documents.IBRequest(
                action=action, source=source, original_text="Материал",
                clarification_answers="Предыдущий раунд: ответ сотрудника.")
            self.assertIn("ОБЯЗАТЕЛЬНЫЙ КОНТРОЛЬ ПЕРЕХОДА",
                          request.to_chat_txt())
            initial = ib_documents.IBRequest(
                action=action, source=source, original_text="Материал")
            self.assertNotIn("ОБЯЗАТЕЛЬНЫЙ КОНТРОЛЬ ПЕРЕХОДА",
                             initial.to_chat_txt())
        for action in ("ROUTE_CLARIFICATION", "OGP_REFERRAL_REQUEST"):
            request = ib_documents.IBRequest(
                action=action, source=ib_case.SOURCE_UNCONFIRMED,
                original_text="Материал", clarification_answers="Предыдущий раунд.")
            self.assertNotIn("ОБЯЗАТЕЛЬНЫЙ КОНТРОЛЬ ПЕРЕХОДА",
                             request.to_chat_txt())

    def test_government_and_ib_stores_share_the_persistent_number_registry(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as root:
            shared = Path(root) / "common-registry"
            with patch.object(criminal_case_numbers, "registry_root", return_value=shared):
                gov_store = gov_case.GovCaseStore(Path(root) / "government",
                                                  mode=gov_modes.MODE_REVIEW)
                ordinary = GovCase(number="G-0", mode=gov_modes.MODE_REVIEW,
                                   work_plan=[{"n": 1, "kind": "request",
                                               "title": "Запросить пояснение"}])
                self.assertEqual(
                    gov_store.reserve_criminal_case_number_if_needed(ordinary), "")
                gov = GovCase(number="G-1", mode=gov_modes.MODE_REVIEW,
                              appeal_raw="В обращении указан номер уголовного дела № EXT-91.")
                self.assertEqual(gov_store.reserve_criminal_case_number_if_needed(gov),
                                 "EXT-91")
                ib_store = ib_case.IBCaseStore(Path(root) / "ib")
                ib, _ = ib_store.create(source=ib_case.SOURCE_SITUATION,
                                        source_text="Ситуация")
                self.assertEqual(ib_store.reserve_criminal_case_number(ib), "0001")
                decree_store = gov_case.GovCaseStore(Path(root) / "government",
                                                     mode=gov_modes.MODE_DECREE)
                decree = GovCase(
                    number="D-1", mode=gov_modes.MODE_DECREE,
                    work_plan=[{"n": 1, "kind": "case",
                                "title": "Возбудить уголовное дело"}])
                self.assertEqual(
                    decree_store.reserve_criminal_case_number_if_needed(decree),
                    "0002")

    def test_criminal_number_registry_can_upgrade_provisional_number_to_confirmed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(criminal_case_numbers.reserve(
                root, route="review", case_id="1"), "0001")
            self.assertEqual(criminal_case_numbers.reserve(
                root, route="review", case_id="1", confirmed="EXT-77"), "EXT-77")
            self.assertEqual(criminal_case_numbers.reserve(
                root, route="review", case_id="1"), "EXT-77")

    def test_ib_request_uses_registered_number_and_transition_gate(self):
        request = ib_documents.IBRequest(
            action="DIRECT_REPORT", source=ib_case.SOURCE_DIRECT,
            original_text="Повторное заявление", case_number="IB-0001",
            criminal_case_number="0009",
            clarification_answers=("===IB-УТОЧНЕНИЕ===\nВопрос: факт?\n"
                                  "Ответ: подтверждён.\n===КОНЕЦ IB-УТОЧНЕНИЯ==="))
        text = request.to_chat_txt()
        self.assertIn("Номер уголовного дела, назначенный реестром: 0009", text)
        self.assertIn("не запрашивай номер повторно", text)
        self.assertIn("ОБЯЗАТЕЛЬНЫЙ КОНТРОЛЬ ПЕРЕХОДА", text)

    def test_close_type_is_route_explicit_in_common_step_metadata(self):
        review = GovCase(number="1", mode=gov_modes.MODE_REVIEW)
        decree = GovCase(number="2", mode=gov_modes.MODE_DECREE)
        self.assertEqual(gov_docs.normalize_gov_doc_type(
            "Об истребовании доказательств и сведений"),
            "Об истребовании доказательств")
        self.assertEqual(gov_docs.normalize_gov_doc_type(
            "О завершении производства по обращению"),
            "О завершении производства по обращению")
        self.assertEqual(gov_docs.normalize_gov_doc_type(
            "О завершении производства по ситуации"),
            "О завершении производства по ситуации")
        self.assertEqual(review.case_mode(), gov_modes.MODE_REVIEW)
        self.assertEqual(decree.case_mode(), gov_modes.MODE_DECREE)


if __name__ == "__main__":
    unittest.main()
