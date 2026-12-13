"""Regressions for v99: manual-send attachment recovery and user-owned case links."""
from pathlib import Path
import re
import shutil
import subprocess
from types import SimpleNamespace

import dossier
import gov_case
import gov_modes
import upload_gate

ROOT = Path(__file__).resolve().parents[1]


def _ai_fields(material=""):
    return {
        "number": "DJA-11122026JR-01",
        "directed": "Окружной суд",
        "date": "11.12.2026",
        "defendants": "Test Person",
        "general": "Общие сведения",
        "preamble": "Преамбула",
        "course": "Ход расследования",
        "legal": "Правовая оценка",
        "indictment": "Обвинительное заключение",
        "charges": "Статьи обвинения",
        "materials": material,
        "author": "Прокурор",
        "materials_links": [],
    }


def test_user_form_is_the_only_source_of_section_six_links():
    case = SimpleNamespace(
        dossier_links={
            "lines": [
                "Страница 1 постановления: https://example.test/order-page-1.png",
                "Видеозапись заседания: https://example.test/hearing.mp4",
                "Иной документ: https://example.test/evidence.pdf",
            ],
            "links": [],
            "imported_from_clarify": False,
            "skipped": False,
        },
        appeal_raw="Обращение содержит https://ai-origin.example/not-a-form-link",
        prosecutor_answer_rows=lambda: [
            {"text": "https://clarification.example/also-not-a-form-link"}
        ],
    )
    rows = dossier.manual_material_rows(case)
    assert len(rows) == 3
    assert "Страница 1 постановления" in rows[0]
    assert all("ai-origin" not in row and "clarification" not in row for row in rows)
    assert dossier.manual_materials_text(case) == "\n".join(rows)


def test_ai_link_imports_and_explicit_no_materials_are_excluded():
    legacy_import = SimpleNamespace(dossier_links={
        "lines": ["Видеозапись: https://example.test/old.mp4"],
        "imported_from_clarify": True,
    })
    explicit_none = SimpleNamespace(dossier_links={
        "lines": ["Частичная запись: https://example.test/partial.pdf"],
        "imported_from_clarify": False,
        "skipped": True,
    })
    assert dossier.manual_material_rows(legacy_import) == []
    assert dossier.manual_material_rows(explicit_none) == []


def test_ai_response_urls_are_removed_but_user_material_hyperlink_renders():
    case = SimpleNamespace(dossier_links={
        "lines": ["Видео заседания: https://example.test/hearing.mp4"],
        "imported_from_clarify": False,
        "skipped": False,
    })
    fields = dossier.strip_ai_urls(_ai_fields(
        "ИИ видео: https://ai.example/wrong.mp4"))
    fields["materials"] = dossier.manual_materials_text(case)
    fields["materials_links"] = dossier.collect_links(fields["materials"])
    assert "https://ai.example" not in " ".join(
        value for value in fields.values() if isinstance(value, str))
    page = dossier.dossier_html(fields, "1", "review")
    assert '<a href="https://example.test/hearing.mp4"' in page
    assert ">Видео заседания</a>" in page
    assert "ai.example" not in page


def test_ai_direct_links_are_removed_from_all_text_fields():
    fields = _ai_fields()
    fields["course"] = "Материал [[запись камеры|https://ai.example/camera]]"
    fields["legal"] = "См. https://ai.example/law"
    clean = dossier.strip_ai_urls(fields)
    assert clean["course"] == "Материал запись камеры"
    assert "https://" not in clean["course"]
    assert "https://" not in clean["legal"]
    assert clean["materials_links"] == []


def test_any_existing_case_url_does_not_skip_static_user_form_gate():
    case = gov_case.GovCase(number="1", appeal_raw=
                            "В исходных сведениях есть https://example.test/source")
    assert case.dossier_links_due()
    case.set_dossier_links(
        answered="11.12.2026 12:00",
        lines=["Рапорт: https://example.test/report.pdf"],
        links=["https://example.test/report.pdf"], skipped=False,
        imported_from_clarify=False, source="user_form")
    assert not case.dossier_links_due()
    legacy = gov_case.GovCase(number="2")
    legacy.set_dossier_links(
        answered="11.12.2026 12:00",
        lines=["Видео: https://example.test/ai-import.mp4"],
        links=["https://example.test/ai-import.mp4"], skipped=False,
        imported_from_clarify=True)
    assert legacy.dossier_links_due()


def test_legacy_decree_filename_strips_appeal_language():
    case = gov_case.GovCase(number="1", appeal_raw="Ситуация")
    case.mode = gov_modes.MODE_DECREE
    file_stem = gov_case.node_stem(
        case, "2.1", doc_number="0001-2",
        doc_type="О прекращении производства по обращению")
    assert "обращен" not in file_stem.casefold()
    assert "прекращении-производства" in file_stem.casefold()
    folder_label = gov_case.node_step_label(
        case, "2.1", "О постановлении по обращению")
    assert "обращен" not in folder_label.casefold()


def test_manual_form_has_no_ai_submit_and_uses_caption_url_pairs():
    ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    build = ui[ui.index("def _build_dossier_links_window"):
               ui.index("def _place_dossier_links_window")]
    submit = ui[ui.index("def _dossier_links_submit"):
                ui.index("def _build_clarify_window")]
    assert "Статическая форма" in build
    assert "QLineEdit" in build
    assert "Добавить материал" in build
    assert "ai_request" not in submit
    assert "self._dossier_links_finish" in submit
    assert "manual_materials_text(case)" in main
    assert "complete_material_links(fields, case)" not in main
    gate = main[main.index("def _gov_dossier_links_gate"):
                main.index("@pyqtSlot(str)\n    def _on_gov_dossier_links_answered")]
    assert "open_dossier_links" in gate
    assert "_gov_dossier_request" not in gate


def test_any_absent_file_is_rearmed_before_claims_suppress_its_upload():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    start = main.index("class UploadThread(QThread):")
    end = main.index("\nclass PromptSelectionWindow", start)
    upload = main[start:end]
    rearm = upload[upload.index("def _rearm_confirmed_missing"):
                   upload.index("    def run(self):")]
    run = upload[upload.index("    def run(self):"):]
    assert "missing = [path for path in self._missing_files(names)" in rearm
    assert "self.attachment_ledger.release_paths(missing)" in rearm
    assert 'reason="immediate-missing-path-retry"' in rearm
    assert "observed_attachment_names" not in rearm
    assert "not again_names" not in rearm
    assert run.index("self._rearm_confirmed_missing(state, names, chips)") < \
        run.index("self.attachment_ledger.claim_paths(candidates)")


def test_attachment_recovery_uses_editable_composer_not_old_button_id_only():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    upload = (ROOT / "upload_gate.py").read_text(encoding="utf-8")
    js = main.split('JS_SEND_BUTTON = r"""', 1)[1].split('"""', 1)[0]
    assert "composer_ready" in js
    assert "generation_active" in js
    assert "composerReady && !generationActive" in js
    assert "composer_ready = bool(state.get(\"composer_ready\")" in main
    assert "trusted-manual-send-and-editable-composer" in main
    assert "self._manual_send_ready_rounds >= 1" in main
    assert "composer_ready" in upload and "generation_active" in upload


def test_normalize_send_keeps_post_generation_signal_even_when_button_is_absent():
    state = upload_gate.normalize_send({
        "found": False, "composer_ready": True, "generation_active": False,
        "composer_count": 1,
    })
    assert state["found"] is False
    assert state["enabled"] is False
    assert state["composer_ready"] is True
    assert state["generation_active"] is False


def test_browser_scripts_parse_in_node_when_available():
    node = shutil.which("node")
    if not node:
        return
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    js = source.split('JS_SEND_BUTTON = r"""', 1)[1].split('"""', 1)[0]
    result = subprocess.run([node, "--check"], input=js, text=True,
                            capture_output=True, check=False)
    assert result.returncode == 0, result.stderr


def test_v100_government_instructions_are_split_by_mode():
    folder = ROOT / "data" / "instructions"
    common = (folder / "Инструкции — Government общие.txt").read_text(
        encoding="utf-8").casefold()
    review = (folder / "Инструкции — Government Постановление по обращению.txt").read_text(
        encoding="utf-8").casefold()
    decree = (folder / "Инструкции — Government Постановление по ситуации.txt").read_text(
        encoding="utf-8").casefold()
    assert "единственный источник актуального права" in common
    assert "обращение заявителя" in review
    assert "описание ситуации самим прокурором" in decree
    assert "самостоятельно описанной прокурором" not in review
    assert "обращения, поступившего от заявителя" not in decree
    assert "законодательство" not in common.split("инструкции не толкуют закон", 1)[-1]


def test_saved_page_captions_and_urls_round_trip_by_stable_png_identity():
    original = gov_case.GovCase(number="1")
    saved = {
        "answered": "11.12.2026 12:00",
        "imported_from_clarify": False,
        "skipped": False,
        "lines": [
            "Подписанное постановление: https://example.test/page-1.png",
            "Фрагмент постановления: https://example.test/page-2.png",
            "Видеозапись заседания: https://example.test/hearing.mp4",
            "Приложение: https://example.test/appendix.pdf",
        ],
        "links": [
            "https://example.test/page-1.png",
            "https://example.test/page-2.png",
            "https://example.test/hearing.mp4",
            "https://example.test/appendix.pdf",
        ],
        "page_rows": [
            {"source_label": "PDF A · 1 страница", "caption": "Подписанное постановление",
             "url": "https://example.test/page-1.png"},
            {"source_label": "PDF A · 2 страница", "caption": "Фрагмент постановления",
             "url": "https://example.test/page-2.png"},
        ],
        "video_material": {"caption": "Видеозапись заседания",
                           "url": "https://example.test/hearing.mp4"},
    }
    original.set_dossier_links(**saved)
    loaded = gov_case.GovCase.from_dict(original.to_dict())
    restored = gov_case.dossier_form_state(loaded.dossier_links, [
        {"label": "PDF A · 1 страница", "file": "page-1.png"},
        {"label": "PDF A · 2 страница", "file": "page-2.png"},
    ])
    assert restored["page_answers"] == {
        "PDF A · 1 страница": "https://example.test/page-1.png",
        "PDF A · 2 страница": "https://example.test/page-2.png",
    }
    assert restored["page_captions"] == {
        "PDF A · 1 страница": "Подписанное постановление",
        "PDF A · 2 страница": "Фрагмент постановления",
    }
    assert restored["video_caption"] == "Видеозапись заседания"
    assert restored["video_url"] == "https://example.test/hearing.mp4"
    assert restored["material_pairs"] == [("Приложение", "https://example.test/appendix.pdf")]
