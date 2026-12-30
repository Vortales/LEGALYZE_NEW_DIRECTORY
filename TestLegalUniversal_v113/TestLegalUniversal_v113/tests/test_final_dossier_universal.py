import dossier
import gov_case
import gov_modes


def test_final_dossier_request_carries_both_branch_summary_and_non_criminal_contract():
    case = gov_case.GovCase(number="7", appeal_raw="Source facts")
    case.mode = gov_modes.MODE_REVIEW
    branch_context = (
        "СВЯЗАННЫЕ САМОСТОЯТЕЛЬНЫЕ ПРОИЗВОДСТВА\n"
        "УГОЛОВНОЕ DJA-27122026MN-02-УГ\n"
        "АДМИНИСТРАТИВНОЕ DJA-27122026MN-03-АД"
    )
    request = dossier.dossier_request(
        case, "М.Н.", number="DJA-27122026MN-01", mode=gov_modes.MODE_REVIEW,
        production_context=branch_context)
    assert "Номер делопроизводства: DJA-27122026MN-01" in request
    assert "УГОЛОВНОЕ DJA-27122026MN-02-УГ" in request
    assert "АДМИНИСТРАТИВНОЕ DJA-27122026MN-03-АД" in request
    assert "включай каждое сохранённое связанное производство, не выбирай одно" in request
    assert "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ:" in request
    assert "Лица, в отношении которых ведутся производства:" in request
    assert "КВАЛИФИКАЦИЯ И ПРИМЕНИМЫЕ НОРМЫ:" in request
    assert "СТАТЬИ ОБВИНЕНИЯ:" not in request
    assert "ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:" not in request
    assert "фактически приложенных к текущему делу, включая дополнительные PDF" in request
    assert "пункт, часть, статья, точное название акта" in request


def test_parser_reads_generalized_final_dossier_labels_and_legacy_aliases():
    block = """===ДЕЛО===
Номер делопроизводства: DJA-27122026MN-01
Лица, в отношении которых ведутся производства: А. Б. — административная ветвь
I. ОБЩИЕ СВЕДЕНИЯ: подтверждённые сведения
II. ПРЕАМБУЛА: вводная часть
III. УСТАНОВЛЕННЫЕ ОБСТОЯТЕЛЬСТВА: установленные факты
IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ: правовая оценка
V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ: статус ветвей
КВАЛИФИКАЦИЯ И ПРИМЕНИМЫЕ НОРМЫ: административная норма отдельно
===КОНЕЦ ДЕЛА==="""
    fields = dossier.parse_dossier(block)
    assert fields["number"] == "DJA-27122026MN-01"
    assert "административная ветвь" in fields["defendants"]
    assert fields["indictment"] == "статус ветвей"
    assert "административная норма отдельно" in fields["charges"]
    fields["date"] = "27.12.2026"
    fields["directed"] = "Офис Генерального прокурора"
    fields = dossier.append_production_summary(
        fields, "ВЕТВЬ УГОЛОВНОЕ: номер DJA-01-УГ; статус active\\n"
        "ВЕТВЬ АДМИНИСТРАТИВНОЕ: номер DJA-02-АД; статус closed")
    rendered = dossier.dossier_html(fields, "7", gov_modes.MODE_REVIEW)
    assert "Лица, в отношении которых ведутся производства" in rendered
    assert "административная ветвь" in rendered
    assert "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ" in rendered
    assert "КВАЛИФИКАЦИЯ И ПРИМЕНИМЫЕ НОРМЫ" in rendered
    assert "ВЕТВЬ УГОЛОВНОЕ" in rendered
    assert "ВЕТВЬ АДМИНИСТРАТИВНОЕ" in rendered

    legacy = block.replace(
        "Лица, в отношении которых ведутся производства:", "Обвиняемые:")
    legacy = legacy.replace(
        "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ:",
        "V. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:")
    legacy = legacy.replace(
        "КВАЛИФИКАЦИЯ И ПРИМЕНИМЫЕ НОРМЫ:", "СТАТЬИ ОБВИНЕНИЯ:")
    old_fields = dossier.parse_dossier(legacy)
    assert old_fields["number"] == "DJA-27122026MN-01"
    assert old_fields["indictment"] == "статус ветвей"
    assert "административная норма отдельно" in old_fields["charges"]
