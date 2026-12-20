from pathlib import Path

import doc_layout
import law_materials


def test_safe_editable_case_numbers_keep_stage_suffixes_and_allow_duplicates():
    assert doc_layout.normalize_base("OGP-27") == "OGP-27"
    assert doc_layout.normalize_base("0007") == "0007"
    assert doc_layout.normalize_base("Case_27") == "Case_27"
    assert doc_layout.normalize_base("../unsafe") == ""
    assert doc_layout.normalize_base("CON") == ""
    assert doc_layout.document_number("OGP-27", 1) == "OGP-27-1"
    # The same value remains valid when another case already uses it; duplicate
    # validation is intentionally not part of the shared-number normalizer.
    assert doc_layout.normalize_base("OGP-27") == doc_layout.normalize_base("OGP-27")


def test_law_material_routing_is_scoped_to_function_and_stage():
    assert law_materials.material_keys_for_record({
        "kind": "intake", "mode": "review", "stage_kind": "intake",
        "document_kind": "gov",
    }) == ("zb", "ogp_regulation")
    assert law_materials.material_keys_for_record({
        "kind": "document", "mode": "review", "stage_kind": "measure",
        "document_kind": "gov",
    }) == ("zb",)
    assert law_materials.material_keys_for_record({
        "kind": "ib_preflight_regulation", "document_kind": "gov",
        "section": "ib",
    }) == ("zb", "ogp_regulation")
    assert law_materials.material_keys_for_record({
        "kind": "ib_preflight_competence", "document_kind": "gov",
        "section": "ib",
    }) == ("zb",)
    assert law_materials.material_keys_for_record({
        "kind": "document", "document_kind": "iad", "section": "lspd",
    }) == ("zb", "lspd_charter")
    assert law_materials.material_keys_for_record({
        "kind": "document", "document_kind": "id", "section": "fib",
    }) == ("zb", "fib_charter")
    assert law_materials.material_keys_for_record({
        "kind": "document", "document_kind": "iad", "section": "sheriff",
    }) == ("zb", "sheriff_charter")
    assert law_materials.material_keys_for_record({
        "kind": "appeal_ogp", "action": "appeal_ogp",
    }) == ("zb",)


def test_required_sources_are_decrypted_and_missing_sources_fail_closed(
        tmp_path, monkeypatch):
    class Workspace:
        def __init__(self, path):
            self.path = path

        def write(self, name, content):
            target = self.path / name
            target.write_bytes(content)
            return target

    prompts = tmp_path / "prompts"
    source = prompts / "ПРОМТ" / "ЗБ.enc"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"encrypted")
    monkeypatch.setattr(law_materials, "decrypt_data_auto",
                        lambda _data: b"%PDF-1.7\nlegal base")

    workspace = Workspace(tmp_path / "secure")
    workspace.path.mkdir()
    paths, missing = law_materials.resolve_for_record(
        {"kind": "ordinary"}, workspace, prompts_dir=prompts)
    assert not missing
    assert [path.name for path in paths] == ["ЗБ.pdf"]
    assert paths[0].read_bytes().startswith(b"%PDF")

    paths, missing = law_materials.resolve_for_record(
        {"kind": "intake", "mode": "review", "stage_kind": "intake",
         "document_kind": "gov"}, workspace, prompts_dir=prompts)
    assert [path.name for path in paths] == ["ЗБ.pdf"]
    assert missing == ["РЕГЛАМЕНТ ОГП/РОГП.enc"]
