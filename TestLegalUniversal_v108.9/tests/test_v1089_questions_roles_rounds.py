# -*- coding: utf-8 -*-
"""Регрессии v108.9: разделение уточняющих вопросов и метки роли/раунда."""
from __future__ import annotations

import pathlib
import unittest

import ai_request
import gov_case
import gov_modes
import ogp_chain
import ogp_stages
import postanovlenie_prokuror_data as pgov


ROOT = pathlib.Path(__file__).resolve().parent.parent


def _block(*lines: str) -> str:
    return "\n".join([ogp_chain.CLARIFY_START, *lines,
                      ogp_chain.CLARIFY_END])


class ClarificationQuestionSplittingV1089Tests(unittest.TestCase):
    """Самостоятельные строки-вопросы не склеиваются в одно поле."""

    def test_unmarked_instruction_lines_are_separate_questions(self):
        text = _block(
            "В описании указано, что событие произошло 08.12.2026: уточните точное время.",
            "Уточните, какая видеозапись сохранилась и где она находится.",
            "Уточните, какой статус имел участник на момент события.",
            "Уточните, какие действия были выполнены и кем.",
            "Уточните, какие документы подтверждают изложенные обстоятельства.",
        )
        questions = ogp_chain.parse_questions(text)
        self.assertEqual(len(questions), 5)
        self.assertEqual([row["n"] for row in questions], [1, 2, 3, 4, 5])
        self.assertIn("точное время", questions[0]["text"])
        self.assertIn("видеозапись", questions[1]["text"])

    def test_numbered_main_window_copy_still_parses_as_five(self):
        text = _block(
            "1. В описании указано событие 08.12.2026: уточните точное время.",
            "2. Уточните, какая видеозапись сохранилась и где она находится.",
            "3. Уточните, какой статус имел участник на момент события.",
            "4. Уточните, какие действия были выполнены и кем.",
            "5. Уточните, какие документы подтверждают обстоятельства.",
        )
        questions = ogp_chain.parse_questions(text)
        self.assertEqual(len(questions), 5)
        self.assertEqual([row["n"] for row in questions], [1, 2, 3, 4, 5])

    def test_question_splitter_is_shared_by_government_and_ib(self):
        # parse_questions intentionally has no mode-specific branch: the same
        # response format is consumed by both domain profiles.
        text = _block(
            "Описание содержит дату 08.12.2026: уточните время.",
            "Уточните, кто проводил запись.",
        )
        self.assertEqual(len(ogp_chain.parse_questions(text)), 2)
        self.assertEqual(gov_modes.operator_role(gov_modes.MODE_REVIEW, "dative"),
                         "прокурору")
        self.assertEqual(gov_modes.operator_role(gov_modes.MODE_IB_SITUATION, "dative"),
                         "сотруднику IB")


class UnnumberedSituationChainParsingV1089Tests(unittest.TestCase):
    """Шаги нумерованного списка не теряются при чтении plain text чата."""

    def test_page_text_without_list_counters_still_yields_chain_options(self):
        page = """Чат в режиме ИИ
Ответ режима ИИ на следующие входные данные: 5 файлов
===ЦЕПОЧКИ ЭТАПА 2===
===ЦЕПОЧКА A: Полная проверка===
ЗАЧЕМ: Собирает доказательства и проверяет версию.
Постановление о возбуждении дела и принятии его к производству IB.
Постановление об истребовании видеозаписи и сведений из базы.
===ЦЕПОЧКА B: Быстрая проверка===
ЗАЧЕМ: Использует уже имеющиеся доказательства.
Постановление о приобщении видеозаписи к материалам дела.
Постановление о передаче материалов уполномоченному руководителю.
===КОНЕЦ ЦЕПОЧЕК===
===КОНЕЦ ОТВЕТА==="""
        cleaned = pgov.extract_ai_answer(page, want="intake")
        chains = ogp_stages.split_chains(cleaned)
        self.assertEqual([chain["letter"] for chain in chains], ["A", "B"])
        self.assertEqual([len(chain["steps"]) for chain in chains], [2, 2])
        self.assertIn("возбуждении дела", chains[0]["steps"][0]["title"])

    def test_ib_situation_nominal_actions_survive_full_answer_route(self):
        page = """Чат в режиме ИИ
Вы отправили 5 файлов
===ЦЕПОЧКИ ЭТАПА 2===
===ЦЕПОЧКА A: Возбуждение дела и расследование===
ЗАЧЕМ: Собрать доказательную базу и передать материалы в ОГП.
Вынесение постановления о возбуждении уголовного дела и принятии его к производству.
Вынесение постановления об истребовании полной видеофиксации с боди-камеры.
Вынесение постановления о вызове сотрудника на допрос.
Вынесение постановления о признании заявителя потерпевшим и вызове на допрос.
Составление обвинительного заключения, утверждение и направление материалов в ОГП.
===ЦЕПОЧКА B: Ускоренное производство===
ЗАЧЕМ: Использовать непосредственную видеофиксацию.
Вынесение постановления о возбуждении уголовного дела и принятии его к производству.
Вынесение постановления о вызове сотрудника на допрос с истребованием видеофиксации.
Составление обвинительного заключения и направление дела в ОГП.
===КОНЕЦ ЦЕПОЧЕК===
===КОНЕЦ ОТВЕТА===
Перейти к предыдущему запросу"""
        cleaned = pgov.extract_ai_answer(page, want="intake")
        chains = ogp_stages.split_chains(cleaned)
        self.assertEqual([chain["letter"] for chain in chains], ["A", "B"])
        self.assertEqual([len(chain["steps"]) for chain in chains], [5, 3])

        case = gov_case.GovCase(number="1", mode=gov_modes.MODE_IB_SITUATION,
                                adaptive=True)
        self.assertEqual(case.apply_chains(chains), 3)  # A, B + adaptive chain
        self.assertTrue({"A", "B"}.issubset(
            {chain["letter"] for chain in case.work_chains}))
        self.assertEqual(len(case.work_plan), 5)

    def test_error_reason_uses_ib_role_but_keeps_government_role(self):
        ib_reason = gov_modes.gap_unparsed_reason(gov_modes.MODE_IB_SITUATION)
        gov_reason = gov_modes.gap_unparsed_reason(gov_modes.MODE_DECREE)
        self.assertIn("вопросов сотруднику IB", ib_reason)
        self.assertIn("цепочки шагов", ib_reason)
        self.assertNotIn("прокурор", ib_reason.lower())
        self.assertIn("вопросов прокурору", gov_reason)
        self.assertIn("цепочки постановлений", gov_reason)


class CurrentClarificationRoundLabelV1089Tests(unittest.TestCase):
    def _case_with_round(self, mode: str, kind: str, label: str):
        case = gov_case.GovCase(
            number="1", mode=mode, adaptive=True,
            work_plan=[{"n": 1, "title": "Проверить"}],
            work_chains=[{"letter": "A", "title": "Проверка", "steps": [
                {"n": 1, "title": "Проверить"},
            ]}],
        )
        case.set_work_node(kind, clarify={
            "rounds": [{
                "n": 1,
                "label": label,
                "questions": [{"n": 1, "text": "Где находится документ?"}],
                "answers": [],
            }],
        })
        return case

    def test_ib_caption_uses_saved_current_round_not_next_number(self):
        case = self._case_with_round(
            gov_modes.MODE_IB_SITUATION, "1", "1-2")
        self.assertEqual(ogp_stages.clarify_current_label(case, "1"), "1-2")
        self.assertEqual(ogp_stages.clarify_label(case, "1"), "1-3")

    def test_waiting_caption_uses_submitted_round(self):
        case = self._case_with_round(
            gov_modes.MODE_IB_SITUATION, "1", "1-2")
        waiting = {"label": "1-3", "when": "11.10"}
        self.assertEqual(
            ogp_stages.clarify_current_label(case, "1", waiting), "1-3")

    def test_government_round_label_is_also_current(self):
        case = self._case_with_round(gov_modes.MODE_REVIEW, "2.1", "2.1-2")
        self.assertEqual(ogp_stages.clarify_current_label(case, "2.1"), "2-2")
        self.assertEqual(ogp_stages.clarify_label(case, "2.1"), "2.1-3")


class IbClarificationRoleWordingV1089Tests(unittest.TestCase):
    def _case(self, mode: str) -> gov_case.GovCase:
        return gov_case.GovCase(
            number="1", mode=mode, appeal_raw="Краткое описание фактов.",
            adaptive=True,
            work_plan=[{"n": 1, "title": "Проверить обстоятельства"}],
            work_chains=[{"letter": "A", "title": "Проверка", "steps": [
                {"n": 1, "title": "Проверить обстоятельства"},
            ]}],
        )

    def test_ib_situation_requests_use_staff_role_and_not_prosecutor_label(self):
        case = self._case(gov_modes.MODE_IB_SITUATION)
        requests = [
            gov_case.gap_request(case, "Alex Example"),
            gov_case.intake_clarify_request(case, gov_modes.MODE_IB_SITUATION,
                                            "Alex Example"),
            gov_case.clarify_request(case, "1", "Alex Example"),
            gov_case.node_request(case, "2.1", "Alex Example"),
            gov_case.node_document_request(case, "2.1", "Alex Example"),
        ]
        for request in requests:
            with self.subTest(start=request.splitlines()[0]):
                self.assertIn("Сотрудник IB: Alex Example", request)
                self.assertNotIn("прокурор", request.lower())

    def test_ib_appeal_request_does_not_inherit_ogp_user_role(self):
        case = self._case(gov_modes.MODE_IB_REVIEW)
        request = gov_case.intake_request(
            case, "Alex Example", gov_modes.MODE_IB_REVIEW)
        self.assertIn("Сотрудник IB: Alex Example", request)
        self.assertIn("компетенцию IB", request)
        self.assertNotIn("прокурор", request.lower())
        self.assertNotIn("форма ОГП", request)

    def test_government_intake_request_keeps_ogp_language(self):
        case = self._case(gov_modes.MODE_REVIEW)
        request = gov_case.intake_request(
            case, "Alex Example", gov_modes.MODE_REVIEW)
        self.assertIn("Прокурор: Alex Example", request)
        self.assertIn("Офиса Генерального прокурора", request)

    def test_ib_situation_profile_has_ib_placeholder(self):
        placeholder = gov_modes.text(
            gov_modes.MODE_IB_SITUATION, "situation_placeholder")
        self.assertIn("сотрудником Intelligence Branch", placeholder)
        self.assertNotIn("прокурор", placeholder.lower())

    def test_government_request_keeps_government_wording(self):
        case = self._case(gov_modes.MODE_DECREE)
        request = gov_case.gap_request(case, "Alex Example")
        self.assertIn("Прокурор: Alex Example", request)
        self.assertIn("вопросов прокурору", request.lower())

    def test_ib_legacy_chat_messages_use_staff_role(self):
        for mode in (gov_modes.MODE_IB_SITUATION, gov_modes.MODE_IB_REVIEW):
            messages = [
                ai_request.document_message("Заявка.txt", mode=mode),
                ai_request.clarify_message("Уточнение.txt", mode=mode),
                ai_request.plan_message("Порядок.txt", mode=mode),
            ]
            for message in messages:
                with self.subTest(mode=mode, message=message):
                    self.assertNotIn("прокурор", message.lower())
            self.assertIn("сотруднику ib", messages[1].lower())
            for message in messages:
                self.assertNotIn("постановлен", message.lower())
            self.assertNotIn("Прокурора", messages[0])

    def test_government_legacy_messages_keep_prosecutor_wording(self):
        mode = gov_modes.MODE_REVIEW
        self.assertIn("постановление прокурора", ai_request.document_message(
            "Заявка.txt", mode=mode).lower())
        self.assertIn("вопросы прокурору", ai_request.clarify_message(
            "Уточнение.txt", mode=mode).lower())

    def test_ib_context_and_answer_summary_use_staff_role(self):
        case = self._case(gov_modes.MODE_IB_SITUATION)
        case.set_work_node("1", input="Дополнительный факт", clarify={
            "rounds": [{
                "n": 1,
                "label": "1-2",
                "questions": [{"n": 1, "text": "Где документ?"}],
                "answers": [{"n": 1, "question": "Где документ?",
                             "text": "Он сохранён."}],
                "known": "Уточнены обстоятельства.",
            }],
        })
        self.assertNotIn("прокурор", ogp_stages.context_block(case, "2.1").lower())
        summary = ogp_stages.clarify_summary(case, "1")
        self.assertIn("ответ сотрудника ib", summary.lower())
        self.assertNotIn("прокурор", summary.lower())


if __name__ == "__main__":
    unittest.main()
