from pathlib import Path

import doc_layout
import law_materials
import prompt_files


def test_safe_editable_case_numbers_keep_stage_suffixes_and_allow_duplicates():
    assert doc_layout.normalize_base("OGP-27") == "OGP-27"
    assert doc_layout.normalize_base("0007") == "0007"
    assert doc_layout.normalize_base("Case_27") == "Case_27"
    assert doc_layout.normalize_base("../unsafe") == ""
    assert doc_layout.normalize_base("CON") == ""
    assert doc_layout.document_number("OGP-27", 1) == "OGP-27-1"
    # Duplicate values remain valid; uniqueness is not enforced by the normalizer.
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
    prompt_set = prompts / "Memphis"
    source = prompt_set / "ПРОМТ" / "arbitrary-name.enc"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"encrypted")
    monkeypatch.setattr(law_materials, "decrypt_data_auto",
                        lambda _data: b"%PDF-1.7\nlegal base")

    workspace = Workspace(tmp_path / "secure")
    workspace.path.mkdir()
    paths, missing = law_materials.resolve_for_record(
        {"kind": "ordinary"}, workspace, prompts_dir=prompts,
        prompt_set="Memphis")
    assert not missing
    assert [path.name for path in paths] == ["ЗБ.pdf"]
    assert paths[0].read_bytes().startswith(b"%PDF")

    paths, missing = law_materials.resolve_for_record(
        {"kind": "intake", "mode": "review", "stage_kind": "intake",
         "document_kind": "gov"}, workspace, prompts_dir=prompts,
        prompt_set="Memphis")
    assert [path.name for path in paths] == ["ЗБ.pdf"]
    assert missing == ["Memphis/РЕГЛАМЕНТ ОГП (не найден .enc файл)"]


def _make_prompt_pack(root: Path, name="Memphis") -> Path:
    pack = root / name
    for folder in prompt_files.MATERIAL_FOLDERS.values():
        (pack / folder).mkdir(parents=True, exist_ok=True)
    return pack


def test_dropdown_lists_pack_folders_and_routes_by_subfolder_not_filename(tmp_path):
    prompts = tmp_path / "prompts"
    pack = _make_prompt_pack(prompts)
    (prompts / "stray-root-file.enc").write_bytes(b"ignored")
    (pack / "ПРОМТ" / "unpredictable-name.enc").write_bytes(b"main")
    (pack / "РЕГЛАМЕНТ ОГП" / "not-called-rogp.enc").write_bytes(b"regulation")
    (pack / "УСТАВ FIB" / "anything.enc").write_bytes(b"fib")
    (pack / "УСТАВ LSCSD" / "no-name-match.enc").write_bytes(b"sheriff")
    (pack / "УСТАВ LSPD" / "random.enc").write_bytes(b"lspd")

    assert prompt_files.list_prompt_sets(prompts) == ["Memphis"]
    assert prompt_files.resolve_prompt_set(prompts, "Memphis") == pack
    assert prompt_files.resolve_material_source(
        prompts, "Memphis", "zb")[0] == pack / "ПРОМТ" / "unpredictable-name.enc"
    assert prompt_files.resolve_material_source(
        prompts, "Memphis", "ogp_regulation")[0] == (
            pack / "РЕГЛАМЕНТ ОГП" / "not-called-rogp.enc")
    # Old config stored the prompt filename; migrate to its same-named pack.
    assert prompt_files.resolve_prompt_set(prompts, "Memphis.enc") == pack


def test_missing_or_ambiguous_function_folder_never_selects_a_random_enc(tmp_path):
    prompts = tmp_path / "prompts"
    pack = _make_prompt_pack(prompts)

    for material_key, folder_name in prompt_files.MATERIAL_FOLDERS.items():
        folder = pack / folder_name
        selected, issue, _folder = prompt_files.resolve_material_source(
            prompts, "Memphis", material_key)
        assert selected is None and issue == "missing"

        # A nested source is never treated as a direct file in the function folder.
        nested = folder / "nested"
        nested.mkdir()
        (nested / "hidden.enc").write_bytes(b"ignored")
        selected, issue, _folder = prompt_files.resolve_material_source(
            prompts, "Memphis", material_key)
        assert selected is None and issue == "missing"
        (nested / "hidden.enc").unlink()
        nested.rmdir()

        (folder / "first.enc").write_bytes(b"first")
        (folder / "second.enc").write_bytes(b"second")
        selected, issue, _folder = prompt_files.resolve_material_source(
            prompts, "Memphis", material_key)
        assert selected is None and issue == "multiple"

        (folder / "second.enc").unlink()
        selected, issue, _folder = prompt_files.resolve_material_source(
            prompts, "Memphis", material_key)
        assert selected == folder / "first.enc" and issue == ""
