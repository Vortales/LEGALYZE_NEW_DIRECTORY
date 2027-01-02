import unittest

import postanovlenie_data as pdoc


class IadNamedContractTests(unittest.TestCase):
    def make_base(self):
        return pdoc.Postanovlenie(
            vedomstvo="LOS SANTOS POLICE DEPARTMENT",
            podrazdelenie="INTERNAL AFFAIRS DIVISION (IAD)",
            doc_type="Постановление о выдаче дисциплинарного взыскания",
            doc_number="LSPD-IAD-3",
            doc_date="26.12.2026",
            author_name="Marcus Nomad",
            author_rank="Сотрудник отдела IAD",
            subject_name="Aliya Nomad",
            subject_id="131485",
            situation="сырой текст заявки не должен подменять установленный факт",
            department="LSPD",
        )

    def test_named_fields_build_clean_signature_and_pre_resolution_facts(self):
        answer = """===ПОСТАНОВЛЕНИЕ===
Ведомство: LOS SANTOS POLICE DEPARTMENT
Подразделение: INTERNAL AFFAIRS DIVISION (IAD)
Вид документа: Постановление о выдаче дисциплинарного взыскания
Номер: LSPD-IAD-3
Дата: 26.12.2026
Подпись: Marcus Nomad, Сотрудник отдела IAD
Должность: Сотрудник отдела IAD
В отношении: Aliya Nomad
Удостоверение: 131485
Обстоятельства: 26.12.2026 подтверждено, что сотрудник нарушил субординацию.
Нарушенный акт: Устав Полицейского департамента Лос-Сантоса
Пункт нарушения: Глава III, статья 13
Нормативное основание: Устав Полицейского департамента Лос-Сантоса, глава III, статья 13.
Взыскание: выговор
ПОСТАНОВИЛ:
1. Выдать сотруднику Aliya Nomad дисциплинарное взыскание в виде выговора.
===КОНЕЦ ПОСТАНОВЛЕНИЯ===
===КОНЕЦ ОТВЕТА==="""

        doc = pdoc.parse_ai_answer(answer, base=self.make_base())

        self.assertIsNotNone(doc)
        self.assertEqual(doc.get("author_name"), "Marcus Nomad")
        self.assertEqual(doc.get("author_rank"), "Сотрудник отдела IAD")
        self.assertEqual(doc.signature(), "M. Nomad")
        self.assertEqual(doc.facts_text(),
                         "26.12.2026 подтверждено, что сотрудник нарушил субординацию.")
        self.assertNotIn("сырой текст заявки", doc.facts_text())
        self.assertEqual(len(doc.points), 1)

        preamble = doc.preamble()
        self.assertNotIn("настоящим кодексом", preamble)
        self.assertEqual(preamble.count("Сотрудник отдела IAD"), 1)

        rendered_text = doc.to_document_txt()
        self.assertLess(rendered_text.index("УСТАНОВИЛ:"),
                        rendered_text.index("ПОСТАНОВИЛ:"))
        self.assertLess(rendered_text.index("нарушил субординацию"),
                        rendered_text.index("ПОСТАНОВИЛ:"))
        self.assertIn("Подпись: Marcus Nomad", rendered_text)

    def test_explicit_established_section_takes_priority_over_situation_field(self):
        answer = """===ПОСТАНОВЛЕНИЕ===
Номер: LSPD-IAD-4
Дата: 26.12.2026
Подпись: Marcus Nomad
Должность: Сотрудник IAD
В отношении: Aliya Nomad
Удостоверение: 131485
Обстоятельства: Краткое поле заявки.
УСТАНОВИЛ:
По материалам подтвержден отдельный факт.
ПОСТАНОВИЛ:
1. Провести проверку.
===КОНЕЦ ПОСТАНОВЛЕНИЯ===
===КОНЕЦ ОТВЕТА==="""
        doc = pdoc.parse_ai_answer(answer, base=self.make_base())
        self.assertIsNotNone(doc)
        self.assertEqual(doc.facts_text(), "По материалам подтвержден отдельный факт.")

    def test_printed_title_does_not_change_machine_action_kind(self):
        doc = self.make_base()
        original_kind = doc.kind()
        doc.doc_title = "Снять дисциплинарное взыскание и закрыть проверку"
        self.assertEqual(doc.kind(), original_kind)
        # A missing AI decision must not be reconstructed from cached legal
        # assumptions merely because the stable action kind is known.
        self.assertEqual(doc.decision_points(), [])

    def test_generated_request_does_not_contain_answer_trigger_markers(self):
        request = self.make_base().to_chat_txt()
        self.assertNotIn(pdoc.TRIGGER_DOC_START, request)
        self.assertNotIn(pdoc.TRIGGER_DOC_END, request)
        self.assertNotIn(pdoc.TRIGGER_ANSWER_END, request)
        self.assertIn("Подпись", request)
        self.assertIn("Обстоятельства", request)


if __name__ == "__main__":
    unittest.main()
