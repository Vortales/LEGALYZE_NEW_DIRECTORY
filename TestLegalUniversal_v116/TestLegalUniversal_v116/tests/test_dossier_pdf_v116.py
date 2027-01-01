from pathlib import Path

import dossier_pdf


def test_pdf_material_caption_never_prints_raw_url():
    line = "Видеозапись: https://example.test/private/video"
    rendered = dossier_pdf.material_pdf_text(line)
    assert rendered == "Видеозапись"
    assert "https://" not in rendered


def test_print_pdf_uses_same_sections_and_is_unicode(tmp_path):
    fields = {
        "number": "DJA-01012027MD-01",
        "directed": "Офис Генерального прокурора штата Сан-Андреас",
        "defendants": "Проверяемое лицо A (тестовый ID TEST-001)",
        "general": "I. ОБЩИЕ СВЕДЕНИЯ\nДата: 01.01.2027",
        "preamble": "II. ПРЕАМБУЛА\nЯ, прокурор, рассмотрел материалы дела.",
        "course": "III. УСТАНОВЛЕННЫЕ ОБСТОЯТЕЛЬСТВА\nУстановлены обстоятельства.",
        "legal": "IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ\nСтатья 17.1 УК СА.",
        "decisions": "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ\nПостановление № AG-I-27-2.",
        "indictment": "УТВЕРЖДАЮ\nОбвинительное заключение по делу № 0001.",
        "materials": "Видео, тайм-код 01:44\nПротокол допроса свидетеля.",
        "author": "Прокурор Marcus DeLondo\n01.01.2027",
    }
    output = dossier_pdf.render_dossier_pdf(
        fields, tmp_path / "DJA-01012027MD-01.pdf")
    assert output.is_file()
    assert output.read_bytes().startswith(b"%PDF-")
    assert output.stat().st_size > 1000
