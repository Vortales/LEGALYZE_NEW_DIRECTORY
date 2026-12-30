"""Regression tests for clarification rounds with unanswered vague references."""
from __future__ import annotations

import unittest

import gov_case
import ogp_chain


class ClarificationDedupeRegressionTests(unittest.TestCase):
    def test_vague_answer_to_compound_question_does_not_hide_questions_2_and_3(self):
        old_question = (
            "Какие именно нарушения и по каким статьям Уголовного, "
            "Административного или Этического кодексов штата San-Andreas "
            "подтверждены имеющимися материалами в отношении сотрудника "
            "LSCSD Mike Razdor (#90941) и государственного адвоката "
            "Eldarkhan Akimatov (#165931), либо в действиях обоих лиц "
            "нарушений не установлено?"
        )
        new_round = "\n".join((
            ogp_chain.CLARIFY_START,
            "Какие конкретные материалы и доказательства имеются в распоряжении "
            "Офиса Генерального прокурора? [тип: свободный ответ]",
            "Какой перечень нарушений по конкретным статьям Уголовного, "
            "Административного и Этического кодексов подтверждён в отношении "
            "сотрудника LSCSD Mike Razdor (#90941)? [тип: несколько вариантов]",
            "- ст. 15.6 ч. 1 УК",
            "- Нарушений не установлено",
            "Какой перечень нарушений по конкретным статьям Уголовного, "
            "Административного или Этического кодексов подтверждён в отношении "
            "государственного адвоката Eldarkhan Akimatov (#165931)? "
            "[тип: несколько вариантов]",
            "- ст. 15.6 ч. 1 УК",
            "- Нарушений не установлено",
            "Какие конкретные меры прокурорского реагирования включить в "
            "остаток цепочки шагов? [тип: несколько вариантов]",
            "- Возбуждение уголовного дела",
            "- Итоговое постановление по обращению",
            ogp_chain.CLARIFY_END,
        ))
        questions = ogp_chain.parse_questions(new_round)
        self.assertEqual([row["n"] for row in questions], [1, 2, 3, 4])

        prior_rounds = [{
            "questions": [{"n": 3, "text": old_question}],
            "answers": [{
                "n": 3,
                "question": old_question,
                "text": "Согласно описанию",
                "own": "Согласно описанию",
                "chosen": [],
            }],
        }]
        self.assertEqual(gov_case.repeated_questions(questions, prior_rounds), [])

    def test_only_bare_reference_acknowledgements_are_non_substantive(self):
        for answer in (
            "Согласно описанию",
            "Все подтвердилось согласно описанию.",
            "Установлено по предыдущему ответу",
        ):
            with self.subTest(answer=answer):
                self.assertTrue(gov_case._is_vague_reference_answer(answer))
        self.assertFalse(gov_case._is_vague_reference_answer(
            "По сотруднику Mike Razdor подтверждены ст. 15.6 ч. 1 УК"))

    def test_specific_answer_still_allows_duplicate_suppression(self):
        question = "Какие меры применить к сотруднику Mike Razdor?"
        rounds = [{
            "questions": [{"n": 1, "text": question}],
            "answers": [{
                "n": 1,
                "question": question,
                "text": "Вынести итоговое постановление и направить материалы в суд.",
                "own": "Вынести итоговое постановление и направить материалы в суд.",
                "chosen": [],
            }],
        }]
        new_question = {"n": 1, "text": question}
        self.assertTrue(gov_case.prior_semantic_question_answer(new_question, rounds))


if __name__ == "__main__":
    unittest.main()
