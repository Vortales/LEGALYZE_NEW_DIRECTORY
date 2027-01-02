import diagnostics
import postanovlenie_prokuror_data as gov_docs


def test_dropped_fragment_diagnostics_never_contain_source_text(monkeypatch):
    records = []
    monkeypatch.setattr(
        gov_docs,
        "diag_event",
        lambda event, **fields: records.append((event, fields)),
    )

    private_marker = "PRIVATE_CASE_TEXT_MARKER"
    tail = f"A complete sentence. {private_marker} followed by a long incomplete clause,"
    result = gov_docs._drop_unfinished_tail(tail)

    assert result == "A complete sentence."
    assert records == [("gov.unfinished_fragment_dropped", {"reason": "unterminated_tail"})]
    assert private_marker not in repr(records)


def test_dropped_sentence_diagnostics_are_metadata_only(monkeypatch):
    records = []
    monkeypatch.setattr(
        gov_docs,
        "diag_event",
        lambda event, **fields: records.append((event, fields)),
    )

    private_marker = "PRIVATE_MODEL_TEXT_MARKER"
    unfinished = (
        f"{private_marker} followed by enough words to qualify as a long sentence, "
        "but this final generated sentence remains incomplete"
    )
    gov_docs.append_unique([], "A finished sentence. " + unfinished)

    assert records
    assert all(fields == {"reason": "unterminated_final_sentence"}
               for event, fields in records
               if event == "gov.unfinished_fragment_dropped")
    assert private_marker not in repr(records)


def test_clarification_diagnostics_redact_questions_and_user_answers():
    marker = "PRIVATE_CLARIFICATION_TEXT_MARKER"
    parsed = diagnostics._privacy_fields("gov.clarify.question_parsed", {
        "number": 2, "type": "text", "text": marker, "options": [marker],
        "partially_answered": False,
    })
    widget = diagnostics._privacy_fields("ui.gov.clarify.question", {
        "number": 2, "question": marker, "question_parts": [marker],
        "options": [marker], "selected": [marker], "free_answer": marker,
        "node": "step_2",
    })
    snapshot = diagnostics._privacy_fields("ui.gov.clarify.snapshot", {
        "question_count": 1, "known_text": marker,
        "known_text_parts": [marker], "header": marker, "status": marker,
        "questions": [{"free_answer": marker}], "waiting": False,
    })

    assert parsed == {"number": 2, "type": "text", "partially_answered": False}
    assert widget == {"number": 2, "node": "step_2"}
    assert snapshot == {"question_count": 1, "waiting": False}
    assert marker not in repr((parsed, widget, snapshot))


def test_answer_reasons_and_page_text_are_not_diagnostic_fields():
    marker = "PRIVATE_RESPONSE_MARKER"
    assert diagnostics._privacy_fields("ui.gov.answer_reason", {
        "text": marker, "mode": "as_decision",
    }) == {"mode": "as_decision"}
    assert diagnostics._privacy_fields("gov.unfinished_fragment_dropped", {
        "value": marker, "reason": "unterminated_tail",
    }) == {"reason": "unterminated_tail"}


def test_diagnostic_urls_keep_only_origin():
    safe = diagnostics._privacy_fields("browser.devtools", {
        "url": "wss://user:secret@example.test/devtools/abc?token=hidden#fragment",
    })
    assert safe == {"url_origin": "wss://example.test"}
    assert "hidden" not in repr(safe)
    assert "secret" not in repr(safe)
