import json

import config


def test_additional_template_fields_round_trip_to_export_file(tmp_path, monkeypatch):
    target = tmp_path / "Шаблон.txt"
    monkeypatch.setattr(config, "TEMPLATE_FILE", target)
    monkeypatch.setattr(config, "ensure_dirs", lambda: None)

    details = "Телефон: 555-0101\nПропуск: здание суда и архив"
    template = config.normalize_template({
        "Name": "Test Person",
        "AdditionalPosition": "Сенатор",
        "AdditionalInfo": details,
    })

    config.write_template_file(template)
    exported = json.loads(target.read_text(encoding="utf-8"))

    assert exported["AdditionalPosition"] == "Сенатор"
    assert exported["AdditionalInfo"] == details


def test_template_window_exposes_additional_position_and_free_description():
    from pathlib import Path

    source = Path(__file__).resolve().parents[1].joinpath("main.py").read_text(
        encoding="utf-8")
    template_window = source[source.index("class TemplateWindow("):
                             source.index("class HotkeyDialog(")]

    assert 'additional_position_label = QLabel("Доп. должность")' in template_window
    assert 'additional_info = QPlainTextEdit()' in template_window
    assert '"AdditionalInfo"' in template_window
    assert "widget.toPlainText().strip()" in template_window
