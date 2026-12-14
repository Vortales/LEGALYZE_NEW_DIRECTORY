"""Regression tests for false-positive blocking on complete legal reasoning."""
from __future__ import annotations

import postanovlenie_prokuror_data as gdata


def test_ordinary_final_words_starting_with_pe_do_not_look_like_citations():
    assert not gdata.incomplete_legal_reference_at_end(
        "...обстоятельств произошедшего.")
    assert not gdata.incomplete_legal_reference_at_end(
        "...указаны дата и подпись.")


def test_real_dangling_citations_are_still_detected():
    for text in (
        "Обстоятельства подтверждены, однако применима ч. 1 ст.",
        "Действия оцениваются по ст.",
        "Основание предусмотрено п. «а»",
        "Основание предусмотрено пункт 2",
    ):
        assert gdata.incomplete_legal_reference_at_end(text), text


def test_complete_citation_is_not_reported_as_incomplete():
    assert not gdata.incomplete_legal_reference_at_end(
        "Нарушение предусмотрено ч. 1 ст. 8 Закона о прокуратуре.")


def test_user_excerpt_with_complete_final_sentence_does_not_block_print():
    answer = """===ПОСТАНОВЛЕНИЕ===
Вид документа: О принятии обращения к собственному производству
УСТАНОВИЛ:
В Офис Генерального прокурора поступило обращение гражданина Davide Romano.
При предварительном изучении обращения установлено, что обращение подано с соблюдением требований: указаны данные заявителя, сведения о лице, изложены обстоятельства и суть требований, приложены материалы, указаны дата и подпись.
Оснований для отказа, предусмотренных Главой III Регламента подачи обращений, не установлено. Сведения требуют проведения прокурорской проверки с исследованием видеозаписи и установлением всех фактических обстоятельств произошедшего.
ПОСТАНОВИЛ:
1. Принять обращение к собственному производству.
===КОНЕЦ ПОСТАНОВЛЕНИЯ===
===КОНЕЦ ОТВЕТА==="""
    doc = gdata.parse_gov_answer(answer)
    assert doc is not None
    assert not doc.quality_warnings
    assert doc.established.endswith("произошедшего.")
