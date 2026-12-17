from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import dossier
import doc_render
import gov_case
import gov_modes
import instructions
import postanovlenie_prokuror_data as documents


def test_ib_modes_have_independent_names_folders_and_chain_shapes():
    appeal = gov_modes.MODE_IB_REVIEW
    situation = gov_modes.MODE_IB_SITUATION
    assert gov_modes.normalize(appeal) == appeal
    assert gov_modes.normalize(situation) == situation
    assert gov_modes.is_ib(appeal) and gov_modes.is_ib(situation)
    assert gov_modes.is_ib_appeal(appeal)
    assert not gov_modes.is_decree(appeal)
    assert gov_modes.is_decree(situation)
    assert gov_modes.case_caption(appeal, "1") != gov_modes.case_caption(
        situation, "1")
    assert gov_modes.cases_dir(appeal) == "cases_ib_review"
    assert gov_modes.cases_dir(situation) == "cases_ib_situation"
    assert gov_modes.folder_name(appeal) != gov_modes.folder_name("review")
    assert gov_modes.folder_name(situation) != gov_modes.folder_name("decree")


def test_ib_instruction_selection_is_not_id_or_government_rules():
    appeal_paths = instructions.paths_for_mode(gov_modes.MODE_IB_REVIEW)
    situation_paths = instructions.paths_for_mode(gov_modes.MODE_IB_SITUATION)
    assert [Path(path).name for path in appeal_paths] == [
        "ib_common.txt", "ib_review.txt"]
    assert [Path(path).name for path in situation_paths] == [
        "ib_common.txt", "ib_decree.txt"]
    assert Path(appeal_paths[0]).is_file()
    assert Path(appeal_paths[0]).name != "id_fib.txt"
    assert instructions.paths_for_record({"mode": "ib_review"}) == appeal_paths


def test_ib_appeal_first_clarifies_route_and_never_repeats_transfer_petition(tmp_path):
    case = gov_case.GovCase(number="1", mode=gov_modes.MODE_IB_REVIEW,
                            appeal_raw="Полный текст обращения")
    first = gov_case.intake_request(case, mode=gov_modes.MODE_IB_REVIEW)
    assert "ПЕРВЫЙ ОТВЕТ ОБЯЗАТЕЛЬНО" in first
    assert "ОГП одобрило ходатайство и переадресовало обращение" in first
    assert "не требуй отдельный файл" in first
    assert "не блокируй остальную цепочку" in first
    legacy_unknown = gov_case.GovCase(
        number="legacy", mode=gov_modes.MODE_IB_REVIEW,
        appeal_raw="Старый материал", intake_checks=3)
    assert "ПЕРВЫЙ ОТВЕТ ОБЯЗАТЕЛЬНО" in gov_case.intake_request(
        legacy_unknown, mode=gov_modes.MODE_IB_REVIEW)

    transfer_file = tmp_path / "Решение-ОГП.txt"
    transfer_file.write_text("Решение ОГП о передаче материала в IB", encoding="utf-8")
    transfer_case = gov_case.GovCase(
        number="2", mode=gov_modes.MODE_IB_REVIEW,
        appeal_raw="Полный переданный материал", source="government_transfer",
        source_document=str(transfer_file), intake_checks=1,
        ib_route_status=gov_case.IB_ROUTE_TRANSFERRED,
        ib_route_answer="ОГП одобрило ходатайство и переадресовало обращение")
    transferred = gov_case.intake_request(
        transfer_case, mode=gov_modes.MODE_IB_REVIEW)
    assert "переадресация подтверждена сотрудником ib" in transferred.lower()
    assert "не требуй приложенного файла" in transferred.lower()
    assert "не создавай повторное ходатайство" in transferred.lower()

    pending_case = gov_case.GovCase(
        number="3", mode=gov_modes.MODE_IB_REVIEW,
        appeal_raw="Материал", ib_route_status=gov_case.IB_ROUTE_PENDING,
        ib_route_answer="ОГП ещё не принял решение")
    pending_prompt = gov_case.intake_request(
        pending_case, mode=gov_modes.MODE_IB_REVIEW)
    assert "ПЕРВЫЙ ОТВЕТ ОБЯЗАТЕЛЬНО" not in pending_prompt
    assert "ПЕРЕДАЧА НЕ ПОДТВЕРЖДЕНА" in pending_prompt

    case.intake_doc_type = "Определит ИИ по обращению"
    document_request = gov_case.node_document_request(case, "1")
    case.ib_route_status = gov_case.IB_ROUTE_PENDING
    document_request = gov_case.node_document_request(case, "1")
    assert "переадресация не подтверждена" in document_request.casefold()
    assert "не формируй и не сохраняй постановление" in document_request.casefold()

    case.ib_route_status = gov_case.IB_ROUTE_PENDING
    case.apply_chains([{
        "letter": "A", "title": "Путь IB", "steps": [
            {"title": "Запросить подтверждение обстоятельств",
             "kind": "request", "why": "Проверить источник"},
        ],
    }])
    plan = case.current_plan()
    assert "ходатайство" in plan[0]["title"].casefold()
    assert plan[1]["title"] == "Запросить подтверждение обстоятельств"
    assert case.remove_work_step(1)
    assert [step["title"] for step in case.current_plan()] == [
        "Запросить подтверждение обстоятельств"]


def test_ib_route_parser_uses_explicit_latest_answer_not_prompt_examples():
    text = ("Маршрут материала IB: ОФИЦИАЛЬНО ПЕРЕДАН\n"
            "Маршрут материала IB: ПЕРЕДАЧА НЕ ПОДТВЕРЖДЕНА\n"
            "Ответ сотрудника IB о маршруте: ОГП пока не передавал, ожидается решение")
    assert gov_case.parse_ib_route_status(text) == gov_case.IB_ROUTE_PENDING
    assert gov_case.parse_ib_route_answer(text) == "ОГП пока не передавал, ожидается решение"
    assert gov_case.parse_ib_route_status("Маршрут не описан") == gov_case.IB_ROUTE_UNKNOWN


def test_ib_ai_preflight_does_not_mark_production_acceptance():
    case = gov_case.GovCase(number="3", mode=gov_modes.MODE_IB_REVIEW,
                            appeal_raw="Материал")
    case.apply_intake({
        "state": gov_case.INTAKE_ACCEPTED,
        "status": gov_case.STATUS_IN_PROGRESS,
        "basis": "Предварительная проверка",
        "raw": "ответ",
    })
    case.set_outcome("accept")
    assert case.status == gov_case.STATUS_PRELIMINARY
    assert not case.accepted()
    case.set_outcome("accept", manual_accept=True)
    assert case.accepted()  # workflow may continue; publication remains route-gated
    assert not case.ib_can_publish_document("2.1")
    case.ib_route_status = gov_case.IB_ROUTE_TRANSFERRED
    case.set_outcome("accept", manual_accept=True)
    assert case.accepted()
    assert case.ib_can_publish_document("2.1")


def test_ib_situation_is_self_initiated_and_never_ogp_handoff():
    case = gov_case.GovCase(number="1", mode=gov_modes.MODE_IB_SITUATION,
                            appeal_raw="Ситуация, выявленная сотрудниками IB")
    request = gov_case.intake_request(case, mode=gov_modes.MODE_IB_SITUATION)
    assert "самостоятельно выявил ситуацию" in request
    assert "ОГП-ходатайство, направление материалов в ОГП" in request
    assert "передавай материалы в ОГП" in request
    assert "Предложи столько вариантов" in request
    assert "Вариантов — не менее двух" not in request


def test_ib_document_and_final_dossier_use_fib_identity():
    appeal = documents.PostanovlenieProkurora(
        gov_mode=gov_modes.MODE_IB_REVIEW,
        vedomstvo="FEDERAL BUREAU OF INVESTIGATION",
        podrazdelenie="INTELLIGENCE BRANCH",
        author_name="Morgan Agent", doc_date="11.12.2026",
        applicant_name="Levi Killas")
    text = appeal.to_document_txt()
    assert "INTELLIGENCE BRANCH" in text
    assert "Специальный агент Intelligence Branch" in appeal.preamble()
    assert "OFFICE OF THE ATTORNEY GENERAL" not in text
    assert "Прокурор штата" not in appeal.preamble()

    rendered = dossier.dossier_html(
        {"number": "DJA-IB-01", "date": "11.12.2026"},
        "1", gov_modes.MODE_IB_SITUATION)
    assert "FEDERAL BUREAU OF INVESTIGATION" in rendered
    assert "INTELLIGENCE BRANCH" in rendered
    assert "OFFICE OF THE ATTORNEY GENERAL" not in rendered
    assert "Герб FIB / Intelligence Branch" in rendered


def test_ib_uses_version_data_artwork_and_keeps_id_artwork_separate():
    ib_coat = ROOT / "data" / "gerb_ib.png"
    ib_stamp = ROOT / "data" / "stamp_ib.png"
    assert ib_coat.is_file() and ib_stamp.is_file()
    assert not (ROOT.parent / "IB" / "gerb_ib.png").exists()
    assert not (ROOT.parent / "IB" / "stamp_ib.png").exists()

    ib_assets = doc_render.DocAssets(ROOT).for_ib()
    id_assets = doc_render.DocAssets(ROOT).for_department("FIB")
    assert Path(ib_assets.coat).resolve() == ib_coat.resolve()
    assert Path(ib_assets.stamp).resolve() == ib_stamp.resolve()
    assert Path(id_assets.coat).resolve() == (ROOT / "data" / "gerb_id.png").resolve()
    assert Path(id_assets.stamp).resolve() == (ROOT / "data" / "stamp_id.png").resolve()
    assert Path(ib_assets.coat) != Path(id_assets.coat)
    assert Path(ib_assets.stamp) != Path(id_assets.stamp)

    # Both IB modes embed bytes from this version's IB assets.
    import base64
    for mode in (gov_modes.MODE_IB_REVIEW, gov_modes.MODE_IB_SITUATION):
        coat_uri = dossier.coat_data_uri(mode)
        stamp_uri = dossier.stamp_data_uri(mode)
        assert base64.b64decode(coat_uri.split(",", 1)[1]) == dossier._shrink_png(
            ib_coat, dossier.IMAGE_MAX_PX)
        assert base64.b64decode(stamp_uri.split(",", 1)[1]) == dossier._shrink_png(
            ib_stamp, dossier.IMAGE_MAX_PX)

    # Government keeps its own artwork and is unaffected by IB selection.
    gov_assets = doc_render.DocAssets(ROOT).for_gov()
    gov_coat = ROOT / "data" / "gerb_gov.png"
    gov_stamp = ROOT / "data" / "stamp_gov.png"
    assert Path(gov_assets.coat).resolve() == gov_coat.resolve()
    assert Path(gov_assets.stamp).resolve() == gov_stamp.resolve()
    gov_coat_uri = dossier.coat_data_uri("")
    gov_stamp_uri = dossier.stamp_data_uri("")
    assert base64.b64decode(gov_coat_uri.split(",", 1)[1]) == dossier._shrink_png(
        gov_coat, dossier.IMAGE_MAX_PX)
    assert base64.b64decode(gov_stamp_uri.split(",", 1)[1]) == dossier._shrink_png(
        gov_stamp, dossier.IMAGE_MAX_PX)

    main = (ROOT / "main.py").read_text(encoding="utf-8")
    dossier_source = (ROOT / "dossier.py").read_text(encoding="utf-8")
    assert "gov_assets.for_ib()" in main
    assert "workflow_core.select_assets(assets, mode)" in dossier_source


def test_redirect_assessment_requires_two_explicit_positive_findings():
    positive = ("Форма обращения: СООТВЕТСТВУЕТ\n"
                "Компетенция IB: ПОДТВЕРЖДЕНА")
    assert gov_case.ib_redirect_assessment_confirmed(positive)
    assert not gov_case.ib_redirect_assessment_confirmed(
        "Форма обращения: СООТВЕТСТВУЕТ")
    assert not gov_case.ib_redirect_assessment_confirmed(
        "Компетенция IB: ПОДТВЕРЖДЕНА")
    assert not gov_case.ib_redirect_assessment_confirmed(
        "Форма обращения: НЕ СООТВЕТСТВУЕТ\nКомпетенция IB: ПОДТВЕРЖДЕНА")


def test_redirect_button_is_a_preflight_not_a_document_action():
    ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert 'self._intake_check(redirect_check=True)' in ui
    assert 'request_name="Заявка (переадресация).txt"' not in ui
    assert "Форма обращения: СООТВЕТСТВУЕТ" in (ROOT / "gov_case.py").read_text(
        encoding="utf-8")
    assert "Компетенция IB: ПОДТВЕРЖДЕНА" in (ROOT / "gov_case.py").read_text(
        encoding="utf-8")
    assert "redirect_check and not redirect_positive" in main
    assert "case.redirect_check_passed" in main
    assert 'reason="unstructured_final_reply"' in main
    assert 'reason="unparsed_final_reply"' in main
    assert "ib_case.receive_government_transfer(" in main
    assert "ib_record.source = \"government_transfer\"" not in main
