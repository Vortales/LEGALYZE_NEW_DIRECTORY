from pathlib import Path
import re

import instructions

ROOT = Path(__file__).resolve().parents[1]
INS = ROOT / "data" / "instructions"


def names(paths):
    return [Path(path).name for path in paths]


def test_iad_and_id_get_only_family_common_and_selected_department():
    assert names(instructions.paths_for(instructions.SECTION_LSPD)) == [
        instructions.IAD_COMMON_FILE,
        instructions.IAD_DEPARTMENT_FILES[instructions.SECTION_LSPD],
    ]
    assert names(instructions.paths_for(instructions.SECTION_SHERIFF)) == [
        instructions.IAD_COMMON_FILE,
        instructions.IAD_DEPARTMENT_FILES[instructions.SECTION_SHERIFF],
    ]
    assert names(instructions.paths_for(instructions.SECTION_FIB)) == [
        instructions.IAD_COMMON_FILE,
        instructions.IAD_DEPARTMENT_FILES[instructions.SECTION_FIB],
    ]


def test_government_mode_and_internal_stage_routing_are_pinned():
    for mode, own_file in instructions.GOVERNMENT_MODE_FILES.items():
        record = {"kind": "document", "document_kind": "gov",
                  "mode": mode, "section": instructions.SECTION_GOVERNMENT,
                  "node_kind": "internal-stage"}
        assert names(instructions.paths_for_record(record)) == [
            instructions.GOVERNMENT_COMMON_FILE, own_file,
        ]


def test_government_instructions_do_not_mix_modes():
    common = (INS / instructions.GOVERNMENT_COMMON_FILE).read_text(encoding="utf-8").casefold()
    review = (INS / instructions.GOVERNMENT_MODE_FILES["review"]).read_text(encoding="utf-8").casefold()
    decree = (INS / instructions.GOVERNMENT_MODE_FILES["decree"]).read_text(encoding="utf-8").casefold()
    assert "обращение сотрудника" not in common
    assert "ситуация, самостоятельно описанной прокурором" not in common
    assert "ситуации прокурором" not in review
    assert "обращение сотрудника" not in decree
    assert "итогового дела" in review and "итогового дела" in decree


def test_ogp_is_standalone_and_ib_is_not_yet_attached():
    assert names(instructions.paths_for_action("appeal_ogp")) == [
        instructions.OGP_APPEAL_FILE,
    ]
    assert names(instructions.paths_for_record({
        "action": "appeal_ogp", "mode": "review",
        "section": instructions.SECTION_GOVERNMENT,
    })) == [instructions.OGP_APPEAL_FILE]
    assert instructions.paths_for_action("ib_decree") == []
    assert (INS / instructions.IB_FILE).is_file()


def test_active_instruction_files_use_pdf_as_only_law_source_and_no_citations():
    active = [instructions.IAD_COMMON_FILE, *instructions.IAD_DEPARTMENT_FILES.values(),
              instructions.GOVERNMENT_COMMON_FILE, *instructions.GOVERNMENT_MODE_FILES.values(),
              instructions.OGP_APPEAL_FILE]
    concrete_citation = re.compile(
        r"\b(?:ст(?:атья|\.)\s*\d+|ч(?:асть|\.)\s*\d+|пункт\s*\d+\s*ст)",
        re.IGNORECASE,
    )
    for name in active:
        text = (INS / name).read_text(encoding="utf-8")
        assert not concrete_citation.search(text), name
    for name in (instructions.IAD_COMMON_FILE, instructions.GOVERNMENT_COMMON_FILE,
                 instructions.OGP_APPEAL_FILE):
        text = (INS / name).read_text(encoding="utf-8").casefold()
        assert "единственный источник" in text, name
    assert "статья X, часть Y" in (INS / instructions.IAD_COMMON_FILE).read_text(
        encoding="utf-8")


def test_menu_request_composer_stays_file_only_including_ogp():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    handler = source.split("def _on_appeal_ogp_requested", 1)[1].split(
        "def _apply_appeal_ogp", 1)[0]
    assert "request_path, request_body=body" in handler
    assert "self.instruction_paths = instr.paths_for_ogp_appeal()" in handler
    assert "text_inserted=False" in handler
    assert "fill_composer" not in handler
    assert "send_message" not in handler
    assert "self._auto_send_document_request()" not in source
    pending = source.split("def _try_send_pending", 1)[1].split(
        "def _on_manual_documents_request_sent", 1)[0]
    assert "JS_STOP_AND_SEND" not in pending
    assert "user_action_required=True" in pending
    manual = source.split("def _on_manual_documents_request_sent", 1)[1].split(
        "def _on_pending_send_done", 1)[0]
    assert "self._watch_document_answer()" in manual
