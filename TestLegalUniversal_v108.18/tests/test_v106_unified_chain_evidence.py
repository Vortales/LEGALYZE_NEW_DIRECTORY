"""Regression tests for v106 Government unified chains and dossier evidence."""

import ast
from pathlib import Path

import dossier
import gov_case
import gov_modes
import ogp_chain
import ogp_stages
import postanovlenie_data


def _chain(steps):
    return [{"letter": "A", "title": "План", "why": "", "steps": steps}]


def test_standalone_dossier_marker_is_not_a_criminal_case_action():
    assert ogp_chain.step_kind_from_text("Дело") == "dossier"
    assert ogp_chain.step_kind_from_text("Итоговое дело") == "dossier"
    assert ogp_chain.step_kind_from_text("О возбуждении уголовного дела") == "case"


def test_situation_plan_keeps_description_first_and_dossier_last():
    case = gov_case.GovCase(mode=gov_modes.MODE_DECREE, adaptive=False)
    case.apply_chains(_chain([
        {"title": "Описание ситуации"},
        {"title": "О возбуждении уголовного дела"},
        {"title": "Утверждение обвинительного заключения"},
        {"title": "Авторизация ордера AS"},
        {"title": "Дело"},
    ]))

    active = case.active_chain()
    assert [step["title"] for step in active["steps"]] == [
        "О возбуждении уголовного дела",
        "Утверждение обвинительного заключения",
        "Авторизация ордера AS",
    ]
    assert active["dossier_planned"] is True
    rows = ogp_stages.chain_rows(case)
    assert [row["caption"] for row in rows] == [
        "Шаг 1", "Шаг 2", "Шаг 3", "Шаг 4", "Шаг 5",
    ]
    assert rows[-1]["kind"] == "dossier"
    assert rows[-1]["title"] == "Дело"
    assert rows[-1]["enabled"] is False
    case.set_work_node("2.1", answer="готово", done=True)
    assert case.dossier_due() is False
    case.set_work_node("2.2", answer="готово", done=True)
    assert case.dossier_due() is False
    case.set_work_node("2.3", answer="готово", done=True)
    assert case.dossier_due() is True
    assert ogp_stages.chain_rows(case)[-1]["enabled"] is True


def test_refresh_chain_view_uses_declared_stage_widget_mapping():
    ui_path = Path(__file__).resolve().parents[1] / "postanovlenie_prokuror_ui.py"
    tree = ast.parse(ui_path.read_text(encoding="utf-8"))
    refresh = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
        and node.name == "_refresh_chain_view"
    )
    names = {
        node.id for node in ast.walk(refresh)
        if isinstance(node, ast.Name)
    }
    assert "STAGE_MODE_WIDGETS" in names
    assert "STAGE_WIDGETS" not in names


def test_no_separate_stage3_panel_for_new_chain_but_keep_legacy_fallback():
    review = gov_case.GovCase(mode=gov_modes.MODE_REVIEW)
    review.apply_chains(_chain([
        {"title": "О возбуждении уголовного дела"},
        {"title": "О завершении производства по обращению"},
    ]))
    assert ogp_stages.close_panel_visible(review) is False

    old_review = gov_case.GovCase(mode=gov_modes.MODE_REVIEW)
    old_review.work_plan = [{"n": 1, "title": "О возбуждении дела", "kind": "case"}]
    assert ogp_stages.close_panel_visible(old_review) is True

    decree = gov_case.GovCase(mode=gov_modes.MODE_DECREE)
    assert ogp_stages.close_panel_visible(decree) is False


def test_dossier_intent_survives_reordering_and_adaptive_copy():
    case = gov_case.GovCase(mode=gov_modes.MODE_DECREE, adaptive=True)
    case.apply_chains(_chain([
        {"title": "О возбуждении уголовного дела"},
        {"title": "Дело"},
    ]))
    assert case.active_chain()["dossier_planned"] is True
    case.apply_new_order([{"title": "Об утверждении обвинительного заключения"}])
    assert case.active_chain()["dossier_planned"] is True
    adaptive = ogp_stages.adaptive_seed(case.work_chains)
    assert adaptive["dossier_planned"] is True


def test_review_intake_is_not_duplicated_and_close_document_is_not_stage3():
    case = gov_case.GovCase(mode=gov_modes.MODE_REVIEW, adaptive=False)
    case.outcome = ogp_chain.OUTCOME_ACCEPT
    case.intake_doc_type = "О принятии обращения к собственному производству"
    case.apply_chains(_chain([
        {"title": "О принятии обращения к собственному производству"},
        {"title": "О возбуждении уголовного дела"},
        {"title": "О завершении производства по обращению"},
        {"title": "Дело"},
    ]))

    active = case.active_chain()
    assert [step["title"] for step in active["steps"]] == [
        "О возбуждении уголовного дела",
        "О завершении производства по обращению",
    ]
    assert active["dossier_planned"] is True
    rows = ogp_stages.chain_rows(case)
    assert [row["kind"] for row in rows] == ["1", "2.1", "2.2", "dossier"]
    assert rows[-1]["caption"] == "Шаг 4"


def test_new_mode_folders_use_exact_agency_names_without_renaming_legacy_paths(tmp_path):
    assert postanovlenie_data.appeal_folder_name() == "Постановление по обращению ОГП"
    assert postanovlenie_data.decree_folder_name() == "Постановление по ситуации ОГП"
    assert postanovlenie_data.legacy_appeal_folder_name("7") == "Обращение №7"
    assert postanovlenie_data.legacy_decree_folder_name("7") == \
        "Постановление прокурора №7"

    old_folder = tmp_path / "Обращение"
    old_folder.mkdir()
    old_marker = old_folder / "legacy-document.png"
    old_marker.write_bytes(b"untouched")
    new_folder = postanovlenie_data.appeal_folder(tmp_path, "7")
    assert new_folder.name == "Постановление по обращению ОГП"
    assert old_marker.read_bytes() == b"untouched"


def test_page_scan_finds_both_legacy_and_new_government_wrappers(tmp_path):
    case = gov_case.GovCase(mode=gov_modes.MODE_REVIEW, doc_base="0007")
    old = tmp_path / "Обращение" / "0007" / "Шаг 2"
    new = tmp_path / "Постановление по обращению" / "0007" / "Шаг 3"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (old / "0007-2 — Возбуждение — стр. 1.png").write_bytes(b"old")
    (new / "0007-3 — Завершение — стр. 1.png").write_bytes(b"new")

    rows = gov_case.png_page_rows(tmp_path, case, "0007")
    assert [row["number"] for row in rows] == ["0007-2", "0007-3"]
    assert (old / "0007-2 — Возбуждение — стр. 1.png").read_bytes() == b"old"


def test_dossier_evidence_caption_is_clickable_html_text():
    fields = {
        "number": "DJA-TEST-01",
        "date": "11.12.2026",
        "materials": "Видео с места события: https://example.org/evidence/video",
    }
    page = dossier.dossier_html(fields, "1", mode=gov_modes.MODE_DECREE)
    assert "VI. ДОКАЗАТЕЛЬСТВА" in page
    assert '<a href="https://example.org/evidence/video"' in page
    assert ">Видео с места события</a>" in page
    assert "https://example.org/evidence/video</a>" not in page


def test_v107_form_action_prefers_the_selected_chain_node():
    # Visible «Шаг 4» row is backed by plan node 2.3; persisted work_step can
    # lag or refer to another index. The selected canonical node must win.
    assert ogp_stages.selected_document_node("2.3", fallback_step=2) == "2.3"
    assert ogp_stages.selected_document_node("1", fallback_step=2) == "2.2"
    assert ogp_stages.selected_document_node("dossier", fallback_step=0) == ""


def test_v107_answer_keeps_request_repeated_facts_inside_ruling():
    import postanovlenie_prokuror_data as parser

    repeated = "Постановлением № 0001-2 утверждено обвинительное заключение по делу №1."
    request = "История предыдущих шагов:\n" + repeated
    raw = (
        "Чат в режиме ИИ\n"
        + repeated + "\n"
        + "===ПОСТАНОВЛЕНИЕ===\n"
        + "УСТАНОВИЛ:\n"
        + repeated + "\n"
        + "ПОСТАНОВИЛ:\nНазначить наказание сроком на 4 года.\n"
        + "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n===КОНЕЦ ОТВЕТА==="
    )
    answer = parser.extract_ai_answer(raw, request, want="document")
    assert answer.count(repeated) == 1
    assert "Назначить наказание сроком на 4 года." in answer


def test_v107_material_caption_with_filename_links_without_visible_url():
    title = "О принятии дела к собственному производству № 0001-1"
    rows = [
        ("1", "https://docossum.com/document/YwwaOKnnfCHT7puoHP3Ioos6fT1SHXui"),
        ("2", "https://docossum.com/document/1T5LhMdSwO68PJIfg1oUEa4OrXRFS7PS"),
    ]
    for page, url in rows:
        caption = (
            f"{title} — {page} страница · файл: "
            f"0001-1 — Шаг 2 — стр. {page}"
        )
        rendered = dossier.materials_line_html(f"{caption}: {url}", {})
        expected = (
            f'<a href="{url}" target="_blank" rel="noopener">'
            f"<strong>{title} —</strong></a> "
            f'<a href="{url}" target="_blank" rel="noopener">'
            f"<strong>стр. {page}</strong></a>"
        )
        assert rendered == expected
        assert f"{page} страница" not in rendered
        assert "файл:" not in rendered
        assert f">{url}</a>" not in rendered
        assert '<sup class="note">' not in rendered


def test_v107_material_page_caption_removes_formatting_delimiters():
    source_title = "**О принятии дела** ++к собственному производству++ № 0001-1"
    clean_title = "О принятии дела к собственному производству № 0001-1"
    url = "https://docossum.com/document/YwwaOKnnfCHT7puoHP3Ioos6fT1SHXui"
    caption = f"{source_title} — 1 страница · файл: 0001-1 — Шаг 2 — стр. 1"

    rendered = dossier.materials_line_html(f"{caption}: {url}", {})

    assert f"<strong>{clean_title} —</strong>" in rendered
    assert "<strong>стр. 1</strong>" in rendered
    assert rendered.count(f'href="{url}"') == 2
    assert "**" not in rendered
    assert "++" not in rendered
    assert "файл:" not in rendered


def test_v107_shared_government_instruction_has_penalty_based_conviction_rule():
    from pathlib import Path

    import instructions

    instruction = Path("data/instructions/gov_common.txt").read_text(encoding="utf-8")
    assert "Никогда не утверждай, что внесение отметки о судимости" in instruction
    assert "конкретное назначенное наказание и его срок" in instruction
    assert "звёздного рейтинга статьи" in instruction
    for mode in ("review", "decree"):
        attached_names = {path.name for path in instructions.paths_for_mode(mode)}
        assert "gov_common.txt" in attached_names


def test_v107_plan_selection_survives_active_step_advance():
    available = ["1", "2.1", "2.2", "2.3", "dossier"]
    assert ogp_stages.preferred_plan_selection("2.3", available, "2.2") == "2.3"
    assert ogp_stages.preferred_plan_selection("2.3", ["1", "2.1"], "2.1") == "2.1"


def test_v107_rebuild_button_targets_selected_node_and_archives_its_request():
    from pathlib import Path

    ui = Path("postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    layout = Path("doc_layout.py").read_text(encoding="utf-8")
    assert 'self.step_save = QPushButton("Пересобрать")' in ui
    assert 'request_name="Заявка (Пересобрать).txt"' in ui
    assert 'title_prefix="Пересобрать"' in ui
    assert '"Заявка (*).txt"' in layout
    assert "preferred_plan_selection(" in ui
    assert "self._selected_plan_kind" in ui


def test_v107_rebuild_snapshots_old_output_then_replaces_live_files(tmp_path):
    import doc_layout

    stage = tmp_path / "Шаг 4 — запрос ордера"
    stage.mkdir()
    old_files = {
        "0001-3 — стр. 1.png": b"old png",
        "ИИ-документ.txt": b"old ruling",
        "ИИ-ответ.txt": b"old answer",
        "ИИ-поля.json": b"old fields",
        "Заявка (Шаг 4).txt": b"original request",
        "Заявка (Сформировать).txt": b"older manual request",
        "Заявка (Пересобрать).txt": b"rebuild request",
        "Заявка-поля.json": b"old request fields",
        "Проверка.txt": b"old notes",
    }
    for name, content in old_files.items():
        (stage / name).write_bytes(content)

    archived = doc_layout.snapshot_current(stage)
    assert archived is not None
    assert {path.name for path in archived.iterdir()} == set(old_files)
    assert {path.name for path in stage.iterdir()} == {"Архив"}

    for name in old_files:
        (stage / name).write_bytes(b"new generated content")
    assert all((archived / name).read_bytes() == content
               for name, content in old_files.items())
    assert all((stage / name).read_bytes() == b"new generated content"
               for name in old_files)
