from pathlib import Path

import doc_layout
import gov_case
import gov_modes


def test_all_case_roots_have_explicit_route_and_agency_names(tmp_path):
    expected = {
        gov_modes.MODE_REVIEW: "Постановление по обращению ОГП",
        gov_modes.MODE_DECREE: "Постановление по ситуации ОГП",
        gov_modes.MODE_IB_REVIEW: "Постановление по обращению IB",
        gov_modes.MODE_IB_SITUATION: "Постановление по ситуации IB",
    }
    for mode, folder in expected.items():
        assert gov_modes.folder_name(mode) == folder
        case_path = doc_layout.case_dir(tmp_path, "1", "0001", mode=mode)
        assert case_path.parts[-2:] == (folder, "0001")


def test_ib_common_carries_shared_identity_cleanliness_and_clarification_rules():
    instructions = (Path(__file__).resolve().parents[1]
                    / "data" / "instructions" / "ib_common.txt").read_text(
                        encoding="utf-8")
    assert "номер удостоверения, номер ID-карты и номер ОПЗ" in instructions
    assert "Не спрашивай уже указанный номер повторно" in instructions
    assert "ЧИСТОТА ОТВЕТА И ДОКУМЕНТОВ" in instructions
    assert "не называй внутренние этапы/подэтапы интерфейса" in instructions
    assert "УТОЧНЕНИЯ: ИСТОРИЯ, ПОВТОРЫ И ФОРМАТ" in instructions
    assert "ни дословно, ни перефразированно, ни в другом порядке" in instructions
    assert "первый вопрос о подтверждении переадресации" in instructions


def test_ogp_page_scan_does_not_include_ib_folder_with_same_case_number(tmp_path):
    cases = (
        (gov_modes.MODE_REVIEW, "Постановление по обращению ОГП", "0001-1"),
        (gov_modes.MODE_IB_REVIEW, "Постановление по обращению IB", "0001-2"),
    )
    for mode, folder, number in cases:
        page_dir = tmp_path / folder / "0001" / "Шаг 1"
        page_dir.mkdir(parents=True)
        (page_dir / f"{number} — Шаг 1 — стр. 1.png").write_bytes(b"png")

    ogp = gov_case.GovCase(mode=gov_modes.MODE_REVIEW, doc_base="0001")
    ib = gov_case.GovCase(mode=gov_modes.MODE_IB_REVIEW, doc_base="0001")
    assert [row["number"] for row in gov_case.png_page_rows(tmp_path, ogp, "0001")] == ["0001-1"]
    assert [row["number"] for row in gov_case.png_page_rows(tmp_path, ib, "0001")] == ["0001-2"]
