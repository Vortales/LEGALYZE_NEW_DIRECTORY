"""v108.4: the form heading already says ПОСТАНОВЛЕНИЕ № …"""
from __future__ import annotations

import gov_case as gcase
import gov_modes
import gov_steps
import ogp_stages
import postanovlenie_prokuror_data as gdata


def test_document_title_prefix_removed_for_both_government_modes():
    for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_DECREE):
        doc = gdata.PostanovlenieProkurora(
            gov_mode=mode, doc_type="Постановление о возбуждении уголовного дела")
        assert doc.title() == "О возбуждении уголовного дела"
        assert doc.number_line() == "ПОСТАНОВЛЕНИЕ"


def test_chain_parser_removes_duplicate_word_but_keeps_grammatical_ob():
    case = ogp_stages._step_from_line(
        "Постановление об истребовании информации — запрос данных — "
        "ЗАЧЕМ: проверить сведения", 1, in_block=True)
    assert case["title"] == "Об истребовании информации"


def test_both_routes_render_normalized_step_titles():
    for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_DECREE):
        case = gcase.GovCase(number="1", mode=mode)
        case.work_plan = [{"n": 1, "title": "Постановление о возбуждении уголовного дела"}]
        assert gov_steps.step_title(case, "2.1") == "О возбуждении уголовного дела"


def test_legacy_completed_step_matches_unprefixed_replan():
    case = gcase.GovCase(number="1", mode=gov_modes.MODE_REVIEW)
    case.work_plan = [{"n": 1, "title": "Постановление о возбуждении уголовного дела",
                       "done": True, "doc_number": "0001-1", "png": "done.png",
                       "when": "today", "note": "retained", "verdict": "yes"}]
    case.apply_plan([{"title": "О возбуждении уголовного дела"}])
    assert case.work_plan[0]["title"] == "О возбуждении уголовного дела"
    assert case.work_plan[0]["done"] is True
    assert case.work_plan[0]["doc_number"] == "0001-1"
    assert case.work_plan[0]["png"] == "done.png"


def test_non_document_mode_names_are_not_stripped():
    assert gov_modes.clean_document_title("Постановление по ситуации") == \
        "Постановление по ситуации"


def test_replan_keeps_existing_node_when_only_redundant_prefix_changes():
    case = gcase.GovCase(number="1", mode=gov_modes.MODE_REVIEW)
    old_step = {"n": 1, "kind": "case",
                "title": "Постановление о возбуждении уголовного дела",
                "done": True, "doc_number": "0001-1", "png": "done.png"}
    case.work_plan = [old_step]
    case.work_chains = [{"letter": "A", "steps": [dict(old_step)],
                         "nodes": {"2.1": {"answer": "saved answer"}},
                         "dossier_planned": False}]
    case.work_letter = "A"

    case.apply_new_order([{"kind": "case",
                           "title": "О возбуждении уголовного дела"}])

    assert case.work_plan[0]["title"] == "О возбуждении уголовного дела"
    assert case.active_chain()["nodes"]["2.1"]["answer"] == "saved answer"


def test_shared_instruction_explains_no_duplicate_document_word():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / "data" / "instructions" /
            "gov_common.txt").read_text(encoding="utf-8")
    assert "НЕ ДУБЛИРУЙ В НАЗВАНИИ СЛОВО «ПОСТАНОВЛЕНИЕ»" in text
    assert "Об истребовании информации" in text
