import gov_modes
import postanovlenie_prokuror_data as gov_documents


def test_basis_in_reasoning_stays_in_narrative_without_duplication():
    first = (
        "В соответствии со статьей 8 Закона об ОГП, а также положениями "
        "главы I и главы II Регламента подачи обращений, обращение "
        "подлежит принятию к производству.")
    second = (
        "Кроме того, на основании пункта 4 части 1 статьи 32 "
        "Процессуального кодекса сотрудник обязан сохранить материалы.")
    response = (
        "===ПОСТАНОВЛЕНИЕ===\n"
        "Название документа: Постановление о принятии обращения\n"
        "УСТАНОВИЛ:\n"
        "Обращение рассмотрено. " + first + " " + second + "\n"
        "ПОСТАНОВИЛ:\nПринять обращение к производству.\n"
        "===КОНЕЦ ПОСТАНОВЛЕНИЯ===")
    base = gov_documents.PostanovlenieProkurora(
        doc_type="Постановление о принятии обращения",
        gov_mode=gov_modes.MODE_REVIEW,
        author_name="Прокурор",
        applicant_name="Заявитель",
        appeal_date="01.01.2027",
    )

    doc = gov_documents.parse_gov_answer(response, base_doc=base)

    assert doc is not None
    assert doc.legal_basis == ""
    assert gov_documents._extract_ai_narrative_legal_basis(doc.established) == (
        first + "\n" + second)
    assert doc.preamble_basis == ""
    assert first in doc.facts_text() and second in doc.facts_text()
    assert doc.basis_text() == ""
    rendered = doc.to_document_txt()
    assert rendered.count(first) == 1
    assert rendered.count(second) == 1
    assert "Правовая оценка и основание:" not in rendered
    assert not any("основание не указано" in issue.lower()
                   for issue in gov_documents.check_gov_document(doc))


def test_noncontiguous_narrative_basis_sentences_are_not_rendered_again():
    first = (
        "В соответствии со статьей 8 Закона об ОГП обращение подлежит "
        "принятию к производству.")
    intervening = (
        "Заявитель также просит проверить изложенные обстоятельства и "
        "приложенные материалы.")
    second = (
        "На основании статьи 10 Закона об ОГП проводится надзорная проверка.")
    response = (
        "===ПОСТАНОВЛЕНИЕ===\n"
        "Название документа: О принятии обращения\n"
        "УСТАНОВИЛ:\n"
        "Обращение зарегистрировано. " + first + " " + intervening + " "
        + second + "\nПОСТАНОВИЛ:\nПринять обращение.\n"
        "===КОНЕЦ ПОСТАНОВЛЕНИЯ===")

    doc = gov_documents.parse_gov_answer(response)

    assert doc is not None
    assert doc.legal_basis == ""
    assert doc.basis_text() == ""
    rendered = doc.to_document_txt()
    assert rendered.count(first) == 1
    assert rendered.count(intervening) == 1
    assert rendered.count(second) == 1
    assert "Правовая оценка и основание:" not in rendered


def test_only_basis_sentences_already_in_facts_are_suppressed():
    repeated = "В соответствии со статьей 8 Закона об ОГП принимается обращение."
    additional = "Часть 1 статьи 10 того же Закона определяет надзорные полномочия."
    doc = gov_documents.PostanovlenieProkurora(
        established=repeated,
        legal_basis=repeated + "\n" + additional,
    )

    unique_basis = additional.rstrip(".")
    assert doc.basis_text() == unique_basis
    rendered = doc.to_document_txt()
    assert rendered.count(repeated) == 1
    assert rendered.count(unique_basis) == 1
    assert "Правовая оценка и основание: " + unique_basis in rendered


def test_narrative_reference_without_explicit_legal_basis_cue_is_not_promoted():
    response = (
        "УСТАНОВИЛ:\nОбращение соответствует статье 8 Закона.\n"
        "ПОСТАНОВИЛ:\nПринять обращение к производству.")
    doc = gov_documents.parse_gov_answer(response)

    assert doc is not None
    assert doc.legal_basis == ""
    assert doc.preamble_basis == ""


def test_structural_basis_fallback_is_shared_by_all_four_modes():
    # Synthetic citation text verifies parser parity only; it is not a legal
    # assertion and is not an instruction to reuse substantive wording.
    citation = (
        "В соответствии со статьей 8 условного кодекса, "
        "действие подлежит рассмотрению.")
    response = (
        "===ПОСТАНОВЛЕНИЕ===\n"
        "Название документа: О проверке\n"
        "УСТАНОВИЛ:\n" + citation + "\n"
        "ПОСТАНОВИЛ:\nПродолжить проверку.\n"
        "===КОНЕЦ ПОСТАНОВЛЕНИЯ===")

    for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_DECREE,
                 gov_modes.MODE_IB_REVIEW, gov_modes.MODE_IB_SITUATION):
        base = gov_documents.PostanovlenieProkurora(gov_mode=mode)
        doc = gov_documents.parse_gov_answer(response, base_doc=base)

        assert doc is not None
        assert doc.legal_basis == ""
        assert gov_documents._extract_ai_narrative_legal_basis(
            doc.established) == citation
        assert citation in doc.facts_text()
        rendered = doc.to_document_txt()
        assert rendered.count(citation) == 1
        assert "Правовая оценка и основание:" not in rendered
