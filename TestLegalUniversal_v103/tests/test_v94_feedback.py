# -*- coding: utf-8 -*-
"""Regression pins for the v94 decree/dossier clarification fixes."""
from pathlib import Path
from types import SimpleNamespace

import gov_case
import gov_modes
import ogp_stages

ROOT = Path(__file__).resolve().parents[1]


def _clarify_block(*questions):
    return "\n".join([
        "===УТОЧНЕНИЕ ЭТАПА===",
        *questions,
        "===КОНЕЦ УТОЧНЕНИЯ===",
    ])


class TestDossierStepV94:
    def test_decree_dossier_due_becomes_last_step_without_fictional_stage_three(self):
        case = SimpleNamespace(
            mode=gov_modes.MODE_DECREE,
            adaptive=True,
            appeal_raw="описание ситуации",
            intake_answer="",
            stages=[],
            work_plan=[{"n": 1, "kind": "warrant", "title": "Запрос AS"}],
            work_chains=[],
            work_nodes={},
            dossier_due=lambda: True,
            dossier_printed=lambda: False,
            next_work_step=lambda: 0,
            current_plan=lambda: [{"n": 1, "kind": "warrant", "title": "Запрос AS"}],
            work_node=lambda _kind: {},
        )
        assert ogp_stages.dossier_step(case)
        assert ogp_stages.clarify_target(case) == ""

    def test_dossier_step_is_not_ready_when_case_says_not_due(self):
        case = SimpleNamespace(
            mode=gov_modes.MODE_DECREE,
            dossier_due=lambda: False,
            dossier_printed=lambda: False,
        )
        assert not ogp_stages.dossier_step(case)


class TestSemanticRepeatV94:
    def test_paraphrased_answered_questions_are_removed_but_new_fact_survives(self):
        case = gov_case.GovCase(mode=gov_modes.MODE_DECREE, adaptive=True)
        first = _clarify_block(
            "1. В каком государственном ведомстве и отделе состоит на службе "
            "сотрудник Donald Mythic с ОПЗ № 1000? [тип: свободный ответ]",
            "2. Укажите точную дату и время события? [тип: свободный ответ]",
            "3. Где именно происходило событие — помещение, КПЗ или территория? "
            "[тип: свободный ответ]",
        )
        first_row = case.apply_clarify_answer("1", first)
        questions = first_row["questions"]
        case.set_clarify_answers("1", [
            {"n": questions[0]["n"], "question": questions[0]["text"],
             "own": "Los Santos Police Department (LSPD), отдел IAD",
             "text": "Los Santos Police Department (LSPD), отдел IAD"},
            {"n": questions[1]["n"], "question": questions[1]["text"],
             "own": "11.12.2026 16:00", "text": "11.12.2026 16:00"},
            {"n": questions[2]["n"], "question": questions[2]["text"],
             "own": "КПЗ LSPD (Мишн-Роу)", "text": "КПЗ LSPD (Мишн-Роу)"},
        ])

        paraphrases = _clarify_block(
            "1. В каком ведомстве и подразделении проходит службу сотрудник "
            "Donald Mythic (ОПЗ 1000)? [тип: свободный ответ]",
            "2. Какая дата и точное время происшествия по времени штата? "
            "[тип: свободный ответ]",
            "3. Где находилось место события — помещение или территория? "
            "[тип: свободный ответ]",
            "4. Какое звание имел Donald Mythic в подразделении IAD? "
            "[тип: свободный ответ]",
        )
        row = case.apply_clarify_answer("1", paraphrases)
        node = case.clarify_node("1")
        assert row.get("repeated")
        assert int(row.get("repeated_count") or 0) == 3
        assert [q["text"] for q in row.get("questions") or []] == [
            "Какое звание имел Donald Mythic в подразделении IAD?"
        ]
        assert len(node.get("rounds") or []) == 2
        assert not node.get("closed")

    def test_compound_question_keeps_only_fact_slots_missing_from_partial_answer(self):
        case = gov_case.GovCase(mode=gov_modes.MODE_DECREE, adaptive=True)
        first = _clarify_block(
            "1. Укажите точную дату и время события? [тип: свободный ответ]",
        )
        first_row = case.apply_clarify_answer("1", first)
        prior = first_row["questions"][0]
        case.set_clarify_answers("1", [{
            "n": prior["n"], "question": prior["text"],
            "own": "11.12.2026", "text": "11.12.2026",
        }])
        next_round = _clarify_block(
            "1. Какая дата и точное время происшествия? [тип: свободный ответ]",
        )
        row = case.apply_clarify_answer("1", next_round)
        assert len(row["questions"]) == 1
        assert row["questions"][0]["text"] == (
            "Укажите только недостающие сведения: время события.")

    def test_fully_repeated_question_set_closes_without_creating_an_empty_round(self):
        case = gov_case.GovCase(mode=gov_modes.MODE_DECREE, adaptive=True)
        first = _clarify_block(
            "1. В каком ведомстве проходит службу сотрудник Donald Mythic? "
            "[тип: свободный ответ]",
        )
        row = case.apply_clarify_answer("1", first)
        q = row["questions"][0]
        case.set_clarify_answers("1", [{
            "n": q["n"], "question": q["text"], "own": "LSPD", "text": "LSPD"
        }])
        repeated = _clarify_block(
            "1. В какой государственной структуре состоит на службе "
            "Donald Mythic? [тип: свободный ответ]",
        )
        duplicate = case.apply_clarify_answer("1", repeated)
        node = case.clarify_node("1")
        assert duplicate.get("repeated")
        assert not duplicate.get("questions")
        assert node.get("repeated_only")
        assert node.get("closed")
        assert len(node.get("rounds") or []) == 1


class TestUiAndPromptV94:
    def test_link_form_has_per_page_and_video_fields_without_duplicate_as_field(self):
        ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
        assert 'QPushButton("Уточнение дела…")' not in ui
        assert "_dossier_as_request_edit" not in ui
        assert "_dossier_video_edit" in ui
        assert "Видеофиксация надзорной деятельности — URL" in ui
        submit = ui.split("def _dossier_links_submit", 1)[1].split(
            "def _dossier_links_skip", 1)[0]
        assert "self._dossier_links_finish" in submit
        assert "self.dossier_requested.emit" not in submit
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        save_handler = main.split("def _on_gov_dossier_links_answered", 1)[1].split(
            "def _gov_dossier_request", 1)[0]
        assert "_gov_dossier_request(" not in save_handler
        assert "_on_gov_dossier_requested(" not in save_handler

    def test_decree_clarification_prompt_routes_urls_and_as_authorization_out(self):
        source = (ROOT / "gov_case.py").read_text(encoding="utf-8")
        assert "НИКОГДА не спрашивай" in source
        assert "авторизован ли ордер AS" in source
        assert "НЕ спрашивай в " in source and "прямые URL на видео" in source

    def test_wait_banner_is_not_cleared_before_questions_are_saved(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        body = source.split("def _apply_gov_clarify", 1)[1].split(
            "def _gov_adaptive_retry", 1)[0]
        applied_at = body.index("case.apply_clarify_answer")
        answered_at = body.rindex("self._pending_answer_received(node_kind)")
        assert applied_at < answered_at
        assert body.index("store.save(case)") < answered_at
        assert body.index("case.apply_clarify_answer") < body.index(
            "dialog.refresh_case(case)")
        assert "note_clarify(node_kind)" not in body
