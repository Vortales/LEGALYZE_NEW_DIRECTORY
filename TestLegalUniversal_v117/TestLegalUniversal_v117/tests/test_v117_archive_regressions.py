import gov_modes
from audio_attachment import retry_composer_probe
from gui_state_transitions import audio_indicator_labels
from postanovlenie_prokuror_data import PostanovlenieProkurora


def test_applicant_id_is_in_review_preamble_and_not_duplicated():
    doc = PostanovlenieProkurora(
        gov_mode=gov_modes.MODE_REVIEW,
        author_name="Прокурор", applicant_name="Wolf Avenor",
        applicant_id="20334", appeal_date="02.01.2027",
    )

    preamble = doc.preamble()

    assert "рассмотрев обращение гражданина Wolf Avenor (ID-карта № 20334)" in preamble
    assert preamble.count("20334") == 1


def test_applicant_id_is_in_ib_review_preamble_too():
    doc = PostanovlenieProkurora(
        gov_mode=gov_modes.MODE_IB_REVIEW,
        author_name="Agent Example", applicant_name="Wolf Avenor",
        applicant_id="20334", appeal_date="02.01.2027",
    )

    assert "гражданина Wolf Avenor (ID-карта № 20334)" in doc.preamble()


def test_ib_situation_date_uses_a_real_date_pattern():
    doc = PostanovlenieProkurora(
        gov_mode=gov_modes.MODE_IB_SITUATION,
        author_name="Agent Example", event_date="15.12.2026",
    )

    assert "рассматривая материалы самостоятельно выявленной ситуации от 15.12.2026" in doc.preamble()


def test_document_output_canonicalizes_english_state_spelling():
    doc = PostanovlenieProkurora(
        doc_type="Постановление о проверке",
        applicant_name="Заявитель",
        established="На основании закона штата San-Andreas проведена проверка.",
    )

    rendered = doc.to_document_txt()

    assert "San-Andreas" not in rendered
    assert "Сан-Андреас" in rendered


def test_transient_browser_probe_timeout_is_retried_before_failing():
    results = iter((
        {"probe_ok": False, "names": []},
        {"probe_ok": False, "names": []},
        {"probe_ok": True, "names": ["report.pdf"]},
    ))
    delays = []

    state, attempts = retry_composer_probe(
        lambda: next(results), attempts=3, delay=0.4, sleep=delays.append)

    assert state["probe_ok"] is True
    assert state["names"] == ["report.pdf"]
    assert attempts == 3
    assert delays == [0.4, 0.4]


def test_audio_action_remains_visibly_marked_through_finalize_and_upload():
    assert audio_indicator_labels("attach", "recording") == ("● З", "З+О")
    assert audio_indicator_labels("send", "finalizing") == ("З", "… З+О")
    assert audio_indicator_labels("send", "uploading") == ("З", "↑ З+О")
    assert audio_indicator_labels() == ("З", "З+О")
