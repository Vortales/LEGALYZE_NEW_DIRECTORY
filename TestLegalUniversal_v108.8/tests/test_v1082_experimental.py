"""Regression tests for the local v108.2 experiment (not a release gate)."""
from pathlib import Path

import dossier
import gov_case
import ogp_stages
import postanovlenie_prokuror_data as pgov

ROOT = Path(__file__).resolve().parents[1]


def _case_with_clarification():
    questions = [{
        "n": 1,
        "text": "Требуется ли истребовать видеозапись?",
        "type": "free",
        "options": [],
    }]
    clarification = {
        "rounds": [{
            "n": 1,
            "label": "2.1-2",
            "asked": "11.12.2026 12:00",
            "questions": questions,
            "answers": [],
            "known": "",
            "answered": "",
            "ai_text": "ответ",
        }],
    }
    plan = [
        {"n": 1, "kind": "video", "title": "Об истребовании видеофиксации"},
        {"n": 2, "kind": "interrogation", "title": "О вызове на допрос"},
    ]
    chain = {
        "letter": "Z",
        "title": "Адаптивная цепочка",
        "steps": [dict(step) for step in plan],
        "nodes": {"2.1": {"clarify": clarification}},
        "dossier_planned": False,
    }
    return gov_case.GovCase(
        number="1", mode="decree", adaptive=True, work_letter="Z",
        work_plan=[dict(step) for step in plan], work_chains=[chain],
        work_step=1, work_adapt_pending=True,
    )


def test_clarification_questions_and_plan_in_same_answer_defer_plan():
    row = {"questions": [{"n": 1, "text": "Требуется ли истребовать видео?"}]}
    assert gov_case.should_defer_plan_after_clarify(row, True)
    assert not gov_case.should_defer_plan_after_clarify(row, False)
    assert not gov_case.should_defer_plan_after_clarify({"questions": []}, True)
    assert not gov_case.should_defer_plan_after_clarify({}, True)


def test_apply_new_order_keeps_round_on_same_named_step():
    case = _case_with_clarification()
    old_rounds = case.clarify_node("2.1")["rounds"]

    case.apply_new_order([
        {"kind": "video", "title": "Об истребовании видеофиксации"},
        {"kind": "case", "title": "О возбуждении уголовного дела"},
    ])

    assert case.work_plan[0]["title"] == "Об истребовании видеофиксации"
    assert case.clarify_node("2.1")["rounds"] == old_rounds
    assert case.active_chain()["nodes"]["2.1"]["clarify"]["rounds"]


def test_removed_step_clarification_is_archived_not_attached_to_replacement():
    case = _case_with_clarification()

    case.apply_new_order([
        {"kind": "case", "title": "О возбуждении уголовного дела"},
    ])

    assert not case.clarify_node("2.1").get("rounds")
    archive = case.active_chain().get("clarify_archive") or []
    assert len(archive) == 1
    assert archive[0]["source_title"] == "Об истребовании видеофиксации"
    assert archive[0]["clarify"]["rounds"][0]["questions"][0]["text"] == \
        "Требуется ли истребовать видеозапись?"
    assert case.archived_clarification("2.1")["source_title"] == \
        "Об истребовании видеофиксации"


def test_clarify_answer_parser_records_recoverable_unparsed_metadata():
    case = _case_with_clarification()
    case.work_plan = [{"n": 1, "kind": "video",
                       "title": "Об истребовании видеофиксации"}]
    case.active_chain()["steps"] = [dict(case.work_plan[0])]
    raw = "===УТОЧНЕНИЕ ЭТАПА===\n\n===КОНЕЦ УТОЧНЕНИЯ==="

    result = case.apply_clarify_answer("2.1", raw, raw=raw)

    assert not result.get("questions")
    data = case.clarify_node("2.1")
    assert data.get("unparsed")
    assert data["unparsed_meta"]["block_detected"] is True
    assert data["unparsed_meta"]["parsed_questions"] == 0
    assert data["unparsed_meta"]["raw_chars"] == len(raw)


def test_clarification_summary_deduplicates_normalized_pairs_only_in_context():
    case = _case_with_clarification()
    rounds = case.clarify_node("2.1")["rounds"]
    rounds[0]["answers"] = [{"n": 1, "text": "Да, истребовать."}]
    rounds.append({
        "n": 2,
        "label": "2.1-2",
        "asked": "11.12.2026 12:05",
        "questions": [{
            "n": 1,
            "text": "ТРЕБУЕТСЯ ли истребовать видеозапись!",
            "type": "free",
            "options": [],
        }],
        "answers": [{"n": 1, "text": "да истребовать"}],
        "known": "",
        "answered": "11.12.2026 12:06",
        "ai_text": "ответ",
    })

    summary = ogp_stages.clarify_summary(case, "2.1")

    assert summary.lower().count("требуется ли истребовать видеозапись") == 1
    assert summary.lower().count("ответ прокурора: да, истребовать.") == 1
    # Deduplication is only for prompt context; source history remains intact.
    assert len(ogp_stages.clarify_rounds(case, "2.1")) == 2


def test_incomplete_legal_reference_is_flagged_but_complete_reference_is_not():
    assert pgov.incomplete_legal_reference_at_end(
        "Правовая оценка подтверждается, в соответствии с ч. 1 ст.")
    assert not pgov.incomplete_legal_reference_at_end(
        "Правовая оценка подтверждается ч. 1 ст. 16.1.1 УК СА.")


def test_gov_parser_sets_quality_warning_for_incomplete_citation():
    answer = """Постановление № 0001-1
УСТАНОВИЛ:
Установлено, что материалы подтверждают обстоятельства по ч. 1 ст.
ПОСТАНОВИЛ:
1. Продолжить проверку материалов дела.
===КОНЕЦ ПОСТАНОВЛЕНИЯ===
"""
    doc = pgov.parse_gov_answer(answer)

    assert doc is not None
    assert doc.quality_warnings
    assert "незавершённым реквизитом" in doc.quality_warnings[0]
    restored = pgov.PostanovlenieProkurora.from_dict(doc.to_dict())
    assert restored.quality_warnings == doc.quality_warnings
    assert any("незавершённым реквизитом" in issue
               for issue in pgov.check_gov_document(doc))


def test_dossier_html_uses_direct_link_without_unexplained_number_marker():
    url = "https://example.test/evidence"
    html = dossier.dossier_html({
        "number": "DJA-11122026MN-01",
        "date": "11.12.2026",
        "materials": f"Видеозапись: {url}",
    })
    assert f'href="{url}"' in html
    assert "Видеозапись</a>" in html
    assert '<sup class="note">' not in html


def test_experimental_government_instructions_resolve_numbering_and_context_rules():
    decree = (ROOT / "data" / "instructions" / "gov_decree.txt").read_text(
        encoding="utf-8")
    common = (ROOT / "data" / "instructions" / "gov_common.txt").read_text(
        encoding="utf-8")
    assert "НОМЕР ШАГА И НОМЕР ДОКУМЕНТА — РАЗНЫЕ СЧЁТЧИКИ" in decree
    assert "первое постановление может относиться к «Шагу 2», но иметь номер «0001-1»" in decree
    assert "0001-2» НЕ используется" not in decree
    assert "КАНОНИЧЕСКАЯ ПАМЯТЬ УТОЧНЕНИЙ" in common
    assert "РАЗДЕЛЯЙ ФАКТЫ И ИДЕНТИФИКАТОРЫ" in common
    assert "ССЫЛКИ И МАРКЕРЫ ИСТОЧНИКОВ" in common
    assert "0001-2»" not in common.split("ИМЕНА ФАЙЛОВ — В НУМЕРАЦИИ РЕЖИМА", 1)[1][:400]


def test_main_defers_adaptation_and_exposes_unparsed_diagnostic():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "pcases.should_defer_plan_after_clarify" in source
    assert "gov.plan.deferred_for_clarify" in source
    assert "gov.clarify.unparsed_diagnostic" in source
    assert "gov.document.blocked_incomplete" in source


def test_clarification_archive_has_user_visible_explanation():
    ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    assert "сохранён в истории и не перенесён на другой шаг" in ui
    assert "текущий слой не содержит вопросов для нового шага" in ui
