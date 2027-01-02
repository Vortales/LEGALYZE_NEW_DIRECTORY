import pytest

import gov_case
import gov_modes


def _case():
    return gov_case.GovCase(
        number="1", mode=gov_modes.MODE_REVIEW, doc_base="AG-I-27",
        work_step=1,
        work_plan=[{"n": 1, "kind": "as", "title": "Ордер AS"}],
    )


def test_as_authority_preflight_requires_role_and_recipient_when_not_authorized():
    case = _case()

    assert not case.record_as_authority_preflight("", True)
    assert not case.record_as_authority_preflight("Прокурор", False)
    assert case.as_authority_preflight() == {}

    assert case.record_as_authority_preflight(
        "Прокурор", False, "Судья Верховного суда")
    decision = case.as_authority_preflight()
    assert decision["role"] == "Прокурор"
    assert decision["authorized"] is False
    assert decision["recipient"] == "Судья Верховного суда"


def test_authorized_as_decision_is_explicit_and_clears_recipient():
    case = _case()
    assert case.record_as_authority_preflight("Судья", True, "ignored")

    decision = case.as_authority_preflight()
    assert decision["authorized"] is True
    assert decision["recipient"] == ""
    assert decision["confirmed_at"]
    request = gov_case.node_document_request(case, "2.1", "Судья")
    assert "акт авторизации ордера AS" in request
    assert "не утверждай, что ордер фактически выдан/исполнен" in request


def test_as_document_request_fails_closed_until_preflight_is_recorded():
    case = _case()
    with pytest.raises(ValueError, match="explicit role/authority preflight"):
        gov_case.node_document_request(case, "2.1", "Прокурор")

    case.record_as_authority_preflight("Прокурор", False, "Судья")
    request = gov_case.node_document_request(case, "2.1", "Прокурор")
    assert "AS" in request
    assert "Судья" in request
