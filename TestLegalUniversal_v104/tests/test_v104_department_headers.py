"""Regression tests for editable department-header defaults in v104."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import postanovlenie_data as pdoc  # noqa: E402


def _answer(vedomstvo="FEDERAL INVESTIGATION BUREAU",
            podrazdelenie="INTERNAL DISCIPLINE (ID)"):
    return f"""===ПОСТАНОВЛЕНИЕ===
Ведомство: {vedomstvo}
Подразделение: {podrazdelenie}
Номер: LSCSD-IAD-1
Дата: 13.12.2026
В отношении: Aliya Nomad
ПОСТАНОВИЛ:
1. Назначить сотруднику выговор.
===КОНЕЦ ПОСТАНОВЛЕНИЯ===
===КОНЕЦ ОТВЕТА===
"""


def test_blank_header_fields_fall_back_to_the_selected_department_profile():
    assert pdoc.department_header_value("vedomstvo", "", "LSCSD") == (
        pdoc.department("LSCSD").vedomstvo)
    assert pdoc.department_header_value("podrazdelenie", "", "LSCSD") == (
        pdoc.department("LSCSD").podrazdelenie)
    assert pdoc.department_header_value("vedomstvo", "", "LSPD") == (
        pdoc.department("LSPD").vedomstvo)


def test_custom_header_text_is_kept_and_not_replaced_by_profile_defaults():
    assert pdoc.department_header_value("vedomstvo", "My Sheriff Office", "LSCSD") == (
        "My Sheriff Office")
    assert pdoc.department_header_value("podrazdelenie", "My Unit", "LSCSD") == (
        "My Unit")


def test_form_template_does_not_overwrite_header_defaults():
    source = (ROOT / "postanovlenie_ui.py").read_text(encoding="utf-8")
    body = source.split("def _fill_defaults(", 1)[1].split("\n    def ", 1)[0]
    assert 'Postanovlenie(department=self.department)' in body
    assert 'defaults["author_name"]' in body
    assert 'defaults["author_rank"]' in body
    assert 'defaults["vedomstvo"]' not in body
    assert 'defaults["division"]' not in body


def test_collect_and_history_load_restore_profile_default_when_header_is_blank():
    source = (ROOT / "postanovlenie_ui.py").read_text(encoding="utf-8")
    collect = source.split("def _collect(", 1)[1].split("\n    def ", 1)[0]
    set_document = source.split("def set_document(", 1)[1].split("\n    def ", 1)[0]
    assert "pdata.department_header_value(key, value, self.department)" in collect
    assert "pdata.department_header_value(key, value, wanted)" in set_document


def test_ai_response_cannot_replace_default_header_values_from_the_form():
    request = pdoc.Postanovlenie(department="LSCSD", doc_number="LSCSD-IAD-1")
    answer = pdoc.parse_ai_answer(_answer(), base=request)
    assert answer is not None
    assert answer.get("vedomstvo") == pdoc.department("LSCSD").vedomstvo
    assert answer.get("podrazdelenie") == pdoc.department("LSCSD").podrazdelenie
    exported = answer.to_document_txt()
    assert pdoc.department("LSCSD").vedomstvo in exported
    assert pdoc.department("LSCSD").podrazdelenie in exported
    assert "FEDERAL INVESTIGATION BUREAU" not in exported


def test_ai_response_preserves_user_written_header_overrides_from_the_form():
    request = pdoc.Postanovlenie(
        department="LSCSD", doc_number="LSCSD-IAD-1",
        vedomstvo="Los Santos County Sheriff's Office",
        podrazdelenie="Major Crimes Unit",
    )
    answer = pdoc.parse_ai_answer(_answer(), base=request)
    assert answer is not None
    assert answer.get("vedomstvo") == "Los Santos County Sheriff's Office"
    assert answer.get("podrazdelenie") == "Major Crimes Unit"
    exported = answer.to_document_txt()
    assert "Los Santos County Sheriff's Office" in exported
    assert "Major Crimes Unit" in exported
    assert "FEDERAL INVESTIGATION BUREAU" not in exported


def test_empty_user_values_are_reset_to_lscsd_profile_values_before_print():
    request = pdoc.Postanovlenie(
        department="LSCSD", doc_number="LSCSD-IAD-1",
        vedomstvo="", podrazdelenie="",
    )
    assert request.get("vedomstvo") == pdoc.department("LSCSD").vedomstvo
    assert request.get("podrazdelenie") == pdoc.department("LSCSD").podrazdelenie
