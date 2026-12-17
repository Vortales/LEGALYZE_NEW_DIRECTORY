"""Regression coverage for fixed first-step IB petition metadata."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import gov_case
import gov_modes


def _case():
    return gov_case.GovCase(
        number="IB-15",
        mode=gov_modes.MODE_IB_REVIEW,
        appeal_raw="Обращение IB",
        ib_route_status=gov_case.IB_ROUTE_PENDING,
        ib_route_answer="Передачи ещё нет; сотрудник IB хочет ходатайствовать.",
    )


def _block(*questions):
    return "\n".join([
        gov_case.ogp_chain.CLARIFY_START,
        *[f"{i}. {question} [тип: свободный ответ]"
          for i, question in enumerate(questions, 1)],
        gov_case.ogp_chain.CLARIFY_END,
    ])


def test_permuted_fixed_metadata_questions_are_recognized_only_for_petition():
    questions = [
        "Нужно ли согласование руководства для подготовки ходатайства?",
        "Какой датой оформить ходатайство в ОГП?",
        "Кому адресовать запрос о передаче материалов?",
        "Получено ли согласование руководства IB / руководства FIB на "
        "направление ходатайства в Офис Генерального прокурора о передаче "
        "материалов дела?",
    ]
    expected = [
        {"leadership_approval"},
        {"document_date"},
        {"ogp_recipient"},
        {"leadership_approval"},
    ]
    assert [gov_case.ib_petition_default_slots(q) for q in questions] == expected

    case = _case()
    request = gov_case.clarify_request(case, "1", "Сотрудник IB")
    assert "разрешение руководства fib/ib считается полученным" in request.casefold()
    assert "Дата исходящего документа:" in request
    assert datetime.now().strftime("%d.%m.%Y") in request
    assert "Офис Генерального прокурора" in request
    assert "Они не означают, что ОГП уже одобрил" in request

    # Fixed fields are not global defaults: a transferred route or another
    # node cannot use petition-only assumptions.
    case.ib_route_status = gov_case.IB_ROUTE_TRANSFERRED
    assert not gov_case.ib_petition_route_pending(case, "1")
    assert gov_case.ib_petition_default_slots(questions[0]) == {
        "leadership_approval"}


def test_fixed_questions_are_suppressed_but_other_required_facts_survive():
    case = _case()
    response = _block(
        "Какой датой оформить ходатайство в ОГП?",
        "Нужно ли согласование руководства для подготовки ходатайства?",
        "Кому адресовать запрос о передаче материалов?",
        "Какой регистрационный номер обращения уже присвоен ОГП?",
        "Как назвать обращение в ОГП в ходатайстве?",
        "Какое основание ходатайства нужно указать?",
        "Какая норма разрешает сотруднику IB подать ходатайство в ОГП?",
    )
    result = case.apply_clarify_answer("1", response)
    assert result["questions"] == []
    node = case.work_node("1")["clarify"]
    suppressed = (node["rounds"][0]["defaults_suppressed"]
                  if node.get("rounds") else node.get("petition_defaults_questions"))
    assert suppressed
    assert {slot for item in suppressed for slot in item["slots"]} == {
        "document_date", "leadership_approval", "ogp_recipient", "appeal_title"}
    defaults = gov_case.ib_petition_defaults_text(case, "1")
    assert "обращение в ОГП от гражданина Имя_Фамилия" in defaults
    assert "не спрашивай и не выдумывай номер" in defaults
    assert "не выбирай и не спрашивай конкретного должностного лица" in defaults
    # The route clarification is no longer a request for a draft document.
    # Internal approval is treated as received, and the pending petition is a
    # separate editable chain step rather than a hard gate.
    request = gov_case.node_document_request(case, "1", "Сотрудник IB")
    assert "внутренний результат" in request.casefold()
    assert "не формируй" in request.casefold()
    assert "разрешение руководства fib/ib считается полученным" in request.casefold()


def test_fixed_metadata_questions_do_not_close_or_fabricate_transfer():
    case = _case()
    response = _block(
        "Получено ли согласование руководства IB / руководства FIB на "
        "направление ходатайства в Офис Генерального прокурора о передаче "
        "материалов дела?",
        "Какую дату поставить на документе о направлении?",
        "На имя какого должностного лица направить ходатайство в ОГП?",
    )
    result = case.apply_clarify_answer("1", response)
    assert result["questions"] == []
    assert result["petition_defaults_only"] is True
    node = case.work_node("1")["clarify"]
    assert not node.get("closed")
    assert node["enough_ai"] is False
    assert node["petition_defaults_only"]
    assert gov_case.ib_petition_route_pending(case, "1")
    assert case.ib_route_status == gov_case.IB_ROUTE_PENDING


def test_route_gate_keeps_same_questions_when_no_petition_is_pending():
    case = _case()
    case.ib_route_status = gov_case.IB_ROUTE_TRANSFERRED
    response = _block("Нужно ли согласование руководства для ходатайства?")
    result = case.apply_clarify_answer("1", response)
    assert len(result["questions"]) == 1
    assert not result.get("petition_defaults_only")


def test_petition_route_never_reasks_which_norm_allows_the_filing():
    case = _case()
    case.apply_chains([{
        "letter": "A", "title": "Маршрут обращения", "steps": [
            {"title": "Подготовить ходатайство ОГП о передаче обращения в IB",
             "kind": "request"},
            {"title": "Рассмотрение обращения", "kind": "request"},
        ],
    }])
    clarify_request = gov_case.clarify_request(case, "1", "Сотрудник IB")
    document_request = gov_case.node_document_request(case, "2.1", "Сотрудник IB")
    instructions = (Path(gov_modes.__file__).parent /
                    "data/instructions/ib_review.txt").read_text(encoding="utf-8")
    for text in (clarify_request, document_request, instructions):
        assert "не спрашивай" in text.casefold()
        assert "норм" in text.casefold()
    assert "подготовь текст отдельного ходатайства" in clarify_request.casefold()
    assert "подготовь ходатайство по обращению гражданина" in document_request.casefold()


def test_question_about_event_date_is_not_mistaken_for_document_date():
    assert not gov_case.ib_petition_default_slots(
        "Какова дата события, из-за которого подаётся ходатайство?")
