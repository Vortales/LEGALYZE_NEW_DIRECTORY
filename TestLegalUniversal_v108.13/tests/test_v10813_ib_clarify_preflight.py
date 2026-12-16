"""Regression tests for the two-stage IB clarification preflight."""
from pathlib import Path

import gov_case
import gov_modes
import postanovlenie_prokuror_data as pgov


def _case(mode=gov_modes.MODE_IB_SITUATION):
    return gov_case.GovCase(
        number="IB-1",
        mode=mode,
        appeal_raw="Описание фактов ситуации.",
        work_plan=[{"n": "1", "title": "Оценить исходные сведения",
                    "activity": "процессуальный шаг", "why": "основание проверяется"}],
    )


def _answer(status_line, phase="regulation", approval="ПОДТВЕРЖДЕНЫ"):
    evidence = ("Источник и требование процедуры: глава 2, пункт 3, стр. 7"
                if phase == "regulation" else
                "Основание, обязательные согласования и прямо разрешённые "
                "варианты: глава 2, пункт 3, стр. 7")
    lines = [gov_case.IB_CLARIFY_PREFLIGHT_START, status_line, evidence]
    if phase == "competence":
        lines.append("Статус обязательных согласований: " + approval)
    lines.append(gov_case.IB_CLARIFY_PREFLIGHT_END)
    return "\n".join(lines)


def test_regulation_and_competence_are_separate_ordered_requests():
    case = _case()
    regulation = gov_case.ib_clarify_preflight_request(
        case, "1", "regulation", "Сотрудник")
    assert "ТОЛЬКО ПРОВЕРКА РЕГЛАМЕНТА" in regulation
    assert "Статус регламента:" in regulation
    assert "это отдельный следующий этап" in regulation
    assert "Не задавай вопросы сотруднику" in regulation
    assert "не оформляй" in regulation

    for mode in (gov_modes.MODE_IB_SITUATION, gov_modes.MODE_IB_REVIEW):
        assert gov_case.ib_clarify_preflight_request(
            _case(mode), "1", "regulation", "Сотрудник")

    first = gov_case.parse_ib_clarify_preflight(
        _answer("Статус регламента: ПОДТВЕРЖДЁН"), "regulation")
    assert first["regulation"] == "confirmed"
    case.ib_preflight_node = "1"
    case.ib_preflight_regulation = first["regulation"]
    case.ib_preflight_report = first["report"]
    assert not gov_case.ib_clarify_preflight_complete(case, "1")

    competence = gov_case.ib_clarify_preflight_request(
        case, "1", "competence", "Сотрудник")
    assert "ТОЛЬКО ПРОВЕРКА КОМПЕТЕНЦИИ И СОГЛАСОВАНИЙ" in competence
    assert first["report"] in competence
    assert "Статус обязательных согласований:" in competence
    assert "Статус компетенции IB:" in competence
    assert gov_case.parse_ib_clarify_preflight(
        _answer("Статус компетенции IB: ПОДТВЕРЖДЕНА", "competence"),
        "competence")["competence"] == "confirmed"
    approval_result = gov_case.parse_ib_clarify_preflight(
        _answer("Статус компетенции IB: ПОДТВЕРЖДЕНА", "competence",
                approval="НЕ ПОДТВЕРЖДЕНЫ"), "competence")
    assert approval_result["approval"] == "not_confirmed"


def test_missing_or_negative_gate_never_authorizes_ib_investigation():
    case = _case()
    case.ib_preflight_node = "1"
    case.ib_preflight_regulation = "not_confirmed"
    case.ib_preflight_competence = "confirmed"
    case.ib_preflight_approval = "approved"
    case.ib_preflight_report = "Отчёт обоих этапов."
    assert gov_case.ib_clarify_preflight_complete(case, "1")
    assert not gov_case.ib_clarify_preflight_authorized(case, "1")

    assert not gov_case.parse_ib_clarify_preflight(
        _answer("Статус компетенции IB: неизвестен"), "competence")
    assert not gov_case.parse_ib_clarify_preflight(
        "ИИ ответил без служебного блока", "regulation")

    case.ib_preflight_regulation = "confirmed"
    case.ib_preflight_competence = "confirmed"
    case.ib_preflight_approval = "not_confirmed"
    assert not gov_case.ib_clarify_preflight_authorized(case, "1")
    case.ib_preflight_approval = "not_required"
    assert gov_case.ib_clarify_preflight_authorized(case, "1")
    restored = gov_case.GovCase.from_dict(case.to_dict())
    assert gov_case.ib_clarify_preflight_authorized(restored, "1")
    assert not gov_case.ib_clarify_preflight_authorized(case, "2.1")


def test_unconfirmed_preflight_constrains_the_clarification_options():
    case = _case()
    case.ib_preflight_node = "1"
    case.ib_preflight_report = "Результаты двух предварительных проверок."
    case.ib_preflight_regulation = "unknown"
    case.ib_preflight_competence = "not_confirmed"
    case.ib_preflight_approval = "unknown"
    request = gov_case.clarify_request(case, "1", "Сотрудник IB")
    assert "Попроси недостающий акт/пункт/страницу" in request
    assert "только подтверждённые базой законные варианты" in request
    assert "Ходатайство/передачу включай" in request
    assert "только если приложенная база прямо разрешает такой" in request


def test_unestablished_preflight_result_is_still_a_completed_non_authorizing_stage():
    regulation = gov_case.parse_ib_clarify_preflight(
        """===ПРОВЕРКА РЕГЛАМЕНТА И КОМПЕТЕНЦИИ IB===
Статус регламента: НЕ УСТАНОВЛЕН
Источник и требование процедуры: Норма не установлена в приложенной базе.
Установленное регламентом обязательное согласование: не установлено
===КОНЕЦ ПРОВЕРКИ IB===""",
        "regulation")
    competence = gov_case.parse_ib_clarify_preflight(
        """===ПРОВЕРКА РЕГЛАМЕНТА И КОМПЕТЕНЦИИ IB===
Статус компетенции IB: НЕ УСТАНОВЛЕНА
Основание, обязательные согласования и прямо разрешённые варианты: Не установлено в приложенной базе.
Статус обязательных согласований: НЕ УСТАНОВЛЕНЫ
===КОНЕЦ ПРОВЕРКИ IB===""",
        "competence")
    assert regulation["regulation"] == "unknown"
    assert competence["competence"] == "unknown"
    case = _case(gov_modes.MODE_IB_REVIEW)
    case.ib_preflight_node = "1"
    case.ib_preflight_report = regulation["report"] + "\n" + competence["report"]
    case.ib_preflight_regulation = regulation["regulation"]
    case.ib_preflight_competence = competence["competence"]
    case.ib_preflight_approval = competence["approval"]
    assert gov_case.ib_clarify_preflight_complete(case, "1")
    assert not gov_case.ib_clarify_preflight_authorized(case, "1")


def test_ib_preflight_response_survives_echo_cleanup_and_closes_immediately():
    marker = gov_case.IB_CLARIFY_PREFLIGHT_START
    end = gov_case.IB_CLARIFY_PREFLIGHT_END
    request = ("Заявка на preflight\n" + marker + "\n" +
               "Статус регламента: ПОДТВЕРЖДЁН | НЕ ПОДТВЕРЖДЁН | НЕ УСТАНОВЛЕН")
    response = "\n".join([
        "Чат в режиме ИИ:",
        marker,
        "Статус регламента: НЕ УСТАНОВЛЕН",
        "Источник и требование процедуры: Регламент не найден в приложенной базе.",
        "Установленное регламентом обязательное согласование: не установлено",
        end,
        "Перейти к предыдущему запросу",
        "Memphis.pdf",
    ])
    extracted = pgov.extract_ai_answer(response, request)
    assert marker in extracted
    assert end in extracted
    assert "Перейти к предыдущему запросу" not in extracted
    parsed = gov_case.parse_ib_clarify_preflight(extracted, "regulation")
    assert parsed["regulation"] == "unknown"
    assert gov_case.ib_clarify_preflight_answer_complete(response)
    assert not gov_case.ib_clarify_preflight_answer_complete(marker + "\nнезавершённый ответ")


def test_ib_review_clarification_captures_prior_acceptance_and_route():
    case = _case(gov_modes.MODE_IB_REVIEW)
    case.outcome = "accepted"
    case.status = "accepted"
    case.ib_route_status = "unknown"
    case.ib_petition_issued = True
    case.ib_petition_approved = True
    request = gov_case.clarify_request(case, "1", "Сотрудник IB")
    assert "материалы уже официально переданы/переадресованы" in request
    assert "кто принял/одобрил обращение" in request
    assert "не считай само прежнее решение подтверждением законности" in request
    assert "реквизиты решения ОГП/IB" in request


def test_ui_and_answer_dispatch_keep_preflight_out_of_document_pipeline():
    root = Path(__file__).parents[1]
    ui = (root / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    main = (root / "main.py").read_text(encoding="utf-8")
    assert "_send_ib_clarify_preflight(kind, phase)" in ui
    assert "if modes.is_ib(self.mode):" in ui
    assert "_send_clarify_request(preflight_node)" in ui
    intake = ui.split("def _intake_check", 1)[1].split("def _", 1)[0]
    assert "ib_clarify_preflight_complete(self.case, preflight_node)" in intake
    assert "self._send_clarify_request(preflight_node)" in intake
    assert "ib_clarify_preflight_authorized" not in intake
    assert "ib_clarify_preflight_authorized(self.case, ib_kind)" in ui
    callback = ui.split("def _on_ib_clarify_preflight_answer", 1)[1].split(
        "def _send_adaptive_request", 1)[0]
    assert 'self._send_clarify_request(str(self.case.ib_preflight_node or "1"))' in callback
    assert "_apply_gov_ib_clarify_preflight(text, mode)" in main
    assert "pcases.ib_clarify_preflight_answer_complete(saved_text)" in main
    assert "kind=f\"ib_preflight_{phase}\"" in ui
