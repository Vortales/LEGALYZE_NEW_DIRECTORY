import unittest

import ib_documents
import postanovlenie_prokuror_data as gov_documents
import gov_modes


class DynamicDocumentTitleV113Tests(unittest.TestCase):
    def test_ib_free_title_does_not_change_route_or_machine_action(self):
        response = """===ПОСТАНОВЛЕНИЕ IB===
Название документа: Решение о проверке материалов и сохранении доказательств
Код решения: INITIATE
Статус решения: Работа может начинаться
Номер документа: IB-0001-1
Дата: 11.12.2026
Должностное лицо: Agent Example
Установленные обстоятельства: Материалы требуют проверки.
Оценка компетенции и подследственности: Компетенция подтверждена приложенной нормой.
Статус иммунитета и ордер: Иммунитета нет.
Мотивировка: Основание подтверждено.
Постановил: Начать предусмотренную проверку.
===КОНЕЦ ПОСТАНОВЛЕНИЯ IB==="""
        document = ib_documents.IBDocument.from_response(response)
        self.assertIsNotNone(document)
        self.assertEqual(
            document.document_type,
            "Решение о проверке материалов и сохранении доказательств")
        self.assertEqual(document.decision_code, "INITIATE")
        self.assertTrue(document.type_matches_source("ib_situation"))
        self.assertTrue(document.decision_valid())

    def test_government_print_title_is_not_used_as_machine_route(self):
        base = gov_documents.PostanovlenieProkurora(
            doc_type="О результатах рассмотрения обращения",
            gov_mode=gov_modes.MODE_REVIEW,
        )
        response = """===ПОСТАНОВЛЕНИЕ===
Название документа: Свободное название, которого нет в каталоге
УСТАНОВИЛ:
Установленный текст по материалам.
ПОСТАНОВИЛ:
1. Выполнить подтверждённое действие.
===КОНЕЦ ПОСТАНОВЛЕНИЯ==="""
        document = gov_documents.parse_gov_answer(response, base_doc=base)
        self.assertIsNotNone(document)
        self.assertEqual(document.printed_title,
                         "Свободное название, которого нет в каталоге")
        self.assertEqual(document.doc_type, base.doc_type)
        self.assertEqual(document.stage(), base.stage())
        self.assertIn(document.printed_title, document.to_document_txt())


if __name__ == "__main__":
    unittest.main()
