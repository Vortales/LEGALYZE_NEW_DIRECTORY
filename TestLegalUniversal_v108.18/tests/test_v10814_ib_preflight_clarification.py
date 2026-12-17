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


def test_unconfirmed_preflight_still_leads_to_one_simple_route_question():
    case = _case(gov_modes.MODE_IB_REVIEW)
    case.ib_preflight_node = "1"
    case.ib_preflight_report = "Результаты двух предварительных проверок."
    case.ib_preflight_regulation = "unknown"
    case.ib_preflight_competence = "not_confirmed"
    case.ib_preflight_approval = "unknown"
    request = gov_case.clarify_request(case, "1", "Сотрудник IB")
    assert "окно «Уточнение»" in request
    assert "ровно один" in request
    assert "ОГП уже официально передал материал в IB" in request
    assert "передачи ещё нет; сотрудник IB хочет ходатайствовать" in request
    assert "Не запрашивай реквизиты" in request
    assert "не спрашивай сотрудника, какая норма разрешает подачу" not in request
    assert "не спрашивай повторно норму о подаче ходатайства" in request.casefold()
    assert "Попроси недостающий акт/пункт/страницу" not in request


def test_known_official_route_is_not_asked_again_even_if_preflight_is_unknown():
    case = _case(gov_modes.MODE_IB_REVIEW)
    case.ib_preflight_node = "1"
    case.ib_preflight_report = "Регламент не установлен; компетенция не подтверждена."
    case.ib_preflight_regulation = "unknown"
    case.ib_preflight_competence = "not_confirmed"
    case.ib_preflight_approval = "unknown"
    case.ib_route_status = gov_case.IB_ROUTE_TRANSFERRED
    case.ib_route_answer = "Да, ОГП уже официально передал материал в IB."
    request = gov_case.clarify_request(case, "1", "Сотрудник IB")
    assert "Не спрашивай его повторно" in request
    assert "поступивший в IB" in request
    assert "только действиями, для которых приложенная база подтверждает" in request
    assert "ПЕРВЫЙ ВОПРОС IB — ровно один" not in request


def test_route_answer_classification_requires_explicit_route_and_preserves_answer():
    question = "ОГП уже официально передал материал в IB или передачи ещё нет?"
    transferred, answer = gov_case.classify_ib_route_answer(
        question, "Да, ОГП уже официально передал материал в IB (есть документ).")
    assert transferred == gov_case.IB_ROUTE_TRANSFERRED
    assert "есть документ" in answer
    pending, answer = gov_case.classify_ib_route_answer(
        question, "Нет, передачи ещё нет; сотрудник IB хочет ходатайствовать о передаче.")
    assert pending == gov_case.IB_ROUTE_PENDING
    assert "хочет ходатайствовать" in answer
    assert gov_case.classify_ib_route_answer(question, "Не знаю")[0] == gov_case.IB_ROUTE_UNKNOWN


def test_route_answer_helper_reads_only_an_explicit_answer_to_route_question():
    rows = [{
        "question": "ОГП уже официально передал материал в IB или нет?",
        "chosen": ["Нет, передачи ещё нет; сотрудник IB хочет ходатайствовать о передаче."],
        "own": "",
    }]
    status, answer = gov_case.ib_route_from_clarify_answers(rows)
    assert status == gov_case.IB_ROUTE_PENDING
    assert "хочет ходатайствовать" in answer
    unrelated = [{"question": "Какое решение выбрано?", "chosen": [
        "Официальной передачи ещё нет; сотрудник IB хочет ходатайствовать." ]}]
    assert gov_case.ib_route_from_clarify_answers(unrelated)[0] == gov_case.IB_ROUTE_UNKNOWN


def test_ib_intake_after_preflight_keeps_registration_distinct_from_action_authority():
    case = _case(gov_modes.MODE_IB_REVIEW)
    case.ib_preflight_node = "1"
    case.ib_preflight_report = "Регламент не установлен; компетенция требует уточнения."
    case.ib_preflight_regulation = "unknown"
    case.ib_preflight_competence = "not_confirmed"
    case.ib_preflight_approval = "unknown"
    case.ib_route_status = gov_case.IB_ROUTE_TRANSFERRED
    case.ib_route_answer = "ОГП официально передал материал в IB, документ имеется."

    request = gov_case.intake_request(case, "Сотрудник IB")
    assert "функциональное продолжение работы" in request.lower()
    assert "не блокирует функциональное прохождение" in request.lower()
    assert "Регламент: Не подтверждено" in request
    assert "Компетенция IB: Не подтверждено по приложенной базе" in request
    assert "отдельный файл не требуй" in request.lower()
    # The source document is not available in this synthetic test; the saved
    # explicit route response must nevertheless be given to the model.
    assert "ОФИЦИАЛЬНО ПЕРЕДАНО" in request
    assert "каждое действие" in request.lower()
    assert "не создавай повторное ходатайство" in request.lower()
    assert "выбери Отказано" not in request


def test_preflight_summary_shows_separate_plain_statuses_and_is_not_a_gate():
    case = _case(gov_modes.MODE_IB_REVIEW)
    case.ib_preflight_regulation = "unknown"
    case.ib_preflight_competence = "not_confirmed"
    case.ib_preflight_approval = "approved"
    summary = gov_case.ib_clarify_preflight_summary(case)
    assert "Регламент: Не подтверждено по приложенной базе" in summary
    assert "Компетенция IB: Не подтверждено по приложенной базе" in summary
    assert "Согласования: Согласование подтверждено" in summary
    assert "Следом откроется «Уточнение»" in summary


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
    assert regulation["regulation"] == "not_confirmed"
    assert competence["competence"] == "not_confirmed"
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
    assert parsed["regulation"] == "not_confirmed"
    assert gov_case.ib_clarify_preflight_answer_complete(response)
    assert not gov_case.ib_clarify_preflight_answer_complete(marker + "\nнезавершённый ответ")


def test_ib_review_clarification_uses_saved_route_without_reasking():
    case = _case(gov_modes.MODE_IB_REVIEW)
    case.outcome = "accepted"
    case.status = "accepted"
    case.ib_route_status = gov_case.IB_ROUTE_TRANSFERRED
    case.ib_route_answer = "Да, оформленная передача уже есть."
    case.ib_petition_issued = True
    case.ib_petition_approved = True
    case.ib_preflight_node = "1"
    case.ib_preflight_report = "Результаты preflight."
    case.ib_preflight_regulation = "unknown"
    case.ib_preflight_competence = "not_confirmed"
    case.ib_preflight_approval = "unknown"
    request = gov_case.clarify_request(case, "1", "Сотрудник IB")
    assert "маршрут уже указан в памяти дела" in request
    assert "Не спрашивай его повторно" in request
    assert "Да, оформленная передача уже есть" in request
    assert "первичное решение IB" not in request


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
    assert "ib_clarify_preflight_authorized(self.case, ib_kind)" not in ui
    assert 'ib_kind == "1"' in ui
    assert "_show_ib_preflight_result()" in ui
    assert "ib_route_from_clarify_answers" in ui
    assert "_show_ib_preflight_result" in ui
    result_dialog = ui.split("def _show_ib_preflight_result", 1)[1].split(
        "def _on_ib_clarify_preflight_answer", 1)[0]
    assert "setDetailedText" in result_dialog
    assert "ib_clarify_preflight_summary" in result_dialog
    stage1 = ui.split("def _set_stage1", 1)[1].split("def _custom_titles", 1)[0]
    assert "ib_preflight_done" in stage1
    assert "IB_ROUTE_TRANSFERRED" not in stage1
    assert "ib_route_status" not in stage1
    assert "постановления IB" in stage1
    callback = ui.split("def _on_ib_clarify_preflight_answer", 1)[1].split(
        "def _send_adaptive_request", 1)[0]
    assert 'self._send_clarify_request(str(self.case.ib_preflight_node or "1"))' in callback
    assert "_apply_gov_ib_clarify_preflight(text, mode)" in main
    assert "pcases.ib_clarify_preflight_answer_complete(saved_text)" in main
    assert "kind=f\"ib_preflight_{phase}\"" in ui
