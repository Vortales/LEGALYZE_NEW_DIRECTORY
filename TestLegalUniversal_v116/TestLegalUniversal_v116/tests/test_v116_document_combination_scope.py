import gov_case


def test_only_supported_mixed_criminal_administrative_decision_may_be_combined():
    rule = gov_case.separate_document_rule()

    assert "уголовное и административное производства" in rule
    assert "одним смешанным постановлением" in rule
    assert "нормативные PDF подтверждают такую форму" in rule
    assert "раздели правовую оценку и резолютивные решения по каждой ветви" in rule
    assert "сохрани их отдельные реквизиты/учёт" in rule
    assert "не объединяй иные документы" in rule
    assert "при недостатке правового основания запроси уточнение или источник" in rule
