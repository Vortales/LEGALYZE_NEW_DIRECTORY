from pathlib import Path

import documents_menu
import gov_case
import gov_modes
import postanovlenie_prokuror_data as pgov


MODES_AND_FOLDERS = (
    (gov_modes.MODE_REVIEW, "Делопроизводство по обращению ОГП"),
    (gov_modes.MODE_DECREE, "Делопроизводство по ситуации ОГП"),
    (gov_modes.MODE_IB_REVIEW, "Ходатайства в ОГП по обращениям IB"),
    (gov_modes.MODE_IB_SITUATION, "Делопроизводство по ситуации IB"),
)


def test_new_case_save_creates_only_its_mode_specific_wrapper(tmp_path):
    for mode, expected_wrapper in MODES_AND_FOLDERS:
        root = tmp_path / mode
        store = gov_case.GovCaseStore(root, mode=mode)
        case = gov_case.GovCase(
            number="0001", mode=mode, doc_base="0001",
            appeal_raw="Исходный материал")

        saved = store.save(case, force=True)

        assert saved == root / gov_modes.cases_dir(mode) / "0001" / "case.json"
        assert (root / expected_wrapper).is_dir()
        other_wrappers = {name for other_mode, name in MODES_AND_FOLDERS
                          if other_mode != mode}
        assert not any((root / name).exists() for name in other_wrappers)


def test_all_four_function_profiles_have_unique_case_and_document_roots():
    case_roots = [gov_modes.cases_dir(mode) for mode, _ in MODES_AND_FOLDERS]
    document_roots = [wrapper for _, wrapper in MODES_AND_FOLDERS]

    assert len(set(case_roots)) == len(MODES_AND_FOLDERS)
    assert len(set(document_roots)) == len(MODES_AND_FOLDERS)


def test_mode_specific_document_histories_and_review_controls(tmp_path):
    assert gov_modes.history_kind(gov_modes.MODE_REVIEW) == "gov_review"
    assert gov_modes.history_kind(gov_modes.MODE_DECREE) == "gov_decree"
    assert gov_modes.history_kind(gov_modes.MODE_IB_REVIEW) == "gov_ib_review"
    assert gov_modes.history_kind(gov_modes.MODE_IB_SITUATION) == "gov_ib_situation"

    histories = [pgov.GovHistory(tmp_path, kind=gov_modes.history_kind(mode))
                 for mode, _ in MODES_AND_FOLDERS]
    assert len({history.folder for history in histories}) == len(MODES_AND_FOLDERS)
    issued = pgov.PostanovlenieProkurora()
    issued.doc_number = "AG-41"
    histories[0].save(issued)
    assert histories[0].used_numbers() == ["AG-41"]
    assert all(not history.used_numbers() for history in histories[1:])

    assert gov_modes.text(gov_modes.MODE_IB_REVIEW,
                          "intake_action_label") == "Повторить оценку IB"
    assert gov_modes.text(gov_modes.MODE_IB_REVIEW,
                          "recheck_action_label") == "Проверить IB ещё раз"
    assert not gov_modes.profile(gov_modes.MODE_IB_REVIEW)["manual_accept_available"]
    assert gov_modes.profile(gov_modes.MODE_REVIEW)["manual_accept_available"]


def test_document_menu_maps_government_and_fib_to_their_own_modes():
    government = {row["action"] for row in documents_menu.documents_of("government")}
    fib = {row["action"] for row in documents_menu.documents_of("fib")}

    assert documents_menu.ACTION_REVIEW_APPEAL in government
    assert documents_menu.ACTION_PROSECUTOR_DECREE in government
    assert documents_menu.ACTION_IB_APPEAL in fib
    assert documents_menu.ACTION_IB_DECREE in fib
    assert documents_menu.ACTION_IB_APPEAL not in government
    assert documents_menu.ACTION_IB_DECREE not in government


def test_ui_routes_recheck_and_history_by_the_active_case_mode():
    root = Path(__file__).resolve().parents[1]
    ui_source = (root / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    app_source = (root / "main.py").read_text(encoding="utf-8")

    assert "is_ib and not modes.is_decree(self.mode)" in ui_source
    assert 'self.mode, "recheck_action_label"' in ui_source
    assert 'self.mode, "recheck_action_tooltip"' in ui_source
    assert 'str(getattr(case, "mode", "") or self._gov_answer_mode())' in app_source
    assert "if gmodes.is_decree(answer_mode):" in app_source
    assert "return self._apply_gov_gap(text, context=context)" in app_source
    assert "self._document_case_store(answer_mode)" in app_source
    assert 'gmodes.normalize(getattr(dialog, "mode", mode)) == mode' in app_source
    assert 'getattr(case, "mode", "") or getattr(self, "_gov_mode", "")' in app_source
    assert "self._load_pending_fields(pending_record, source_path)" in app_source
    assert 'getattr(dialog, "mode", answer_mode)' in app_source
    assert "self._document_case_store(gov_mode), case, kind" in app_source
    assert 'window_mode = gmodes.normalize(' in app_source
    assert 'dossier_links_answered = pyqtSignal(str, str)' in ui_source
    assert 'self.dossier_links_answered.emit(str(self.case.number), self.mode)' in ui_source


def test_four_mode_intake_requests_keep_their_distinct_process_contracts():
    requests = {}
    for mode, _ in MODES_AND_FOLDERS:
        case = gov_case.GovCase(number="0001", mode=mode,
                                appeal_raw="Source material")
        requests[mode] = gov_case.intake_request(case)

    assert "ОБРАЩЕНИЕ ГРАЖДАНИНА" in requests[gov_modes.MODE_REVIEW]
    assert "IB самостоятельно выявил ситуацию" not in requests[gov_modes.MODE_REVIEW]
    assert "ПЕРВЫЙ ШАГ — ПРОВЕРКА ПОЛНОТЫ ОПИСАНИЯ" in requests[gov_modes.MODE_DECREE]
    assert "свидетель, а не заявитель" in requests[gov_modes.MODE_DECREE]
    assert "МАРШРУТ FIB / INTELLIGENCE BRANCH" in requests[gov_modes.MODE_IB_REVIEW]
    assert "ОБРАЩЕНИЕ ГРАЖДАНИНА" not in requests[gov_modes.MODE_IB_REVIEW]
    assert "IB самостоятельно выявил ситуацию" in requests[gov_modes.MODE_IB_SITUATION]
    assert "не создавай ходатайство огп" in requests[gov_modes.MODE_IB_SITUATION].casefold()


def test_pending_intake_context_overrides_another_focused_mode():
    pending = {"kind": "intake", "mode": gov_modes.MODE_IB_REVIEW,
               "case_number": "IB-12", "request_text": "IB request",
               "appeal_text": "IB source", "created_at": 42}
    context = gov_modes.intake_answer_context(
        pending, fallback_mode=gov_modes.MODE_DECREE,
        fallback_case="GOV-2", fallback_request="wrong-mode request",
        fallback_appeal="wrong-mode source")
    assert context["mode"] == gov_modes.MODE_IB_REVIEW
    assert context["case_number"] == "IB-12"
    assert context["request_text"] == "IB request"
    assert context["appeal_text"] == "IB source"

    document = {"kind": "document", "mode": gov_modes.MODE_IB_REVIEW,
                "case_number": "IB-13"}
    fallback = gov_modes.intake_answer_context(
        document, fallback_mode=gov_modes.MODE_DECREE,
        fallback_case="GOV-3", fallback_request="current intake")
    assert fallback["mode"] == gov_modes.MODE_DECREE
    assert fallback["case_number"] == "GOV-3"
    assert fallback["request_text"] == "current intake"


def test_pending_ogp_route_state_changes_only_for_ib_appeal():
    redirected = {"state": gov_case.INTAKE_REDIRECTED,
                  "status": "Передано", "basis": "Needs route confirmation"}
    ib_case = gov_case.GovCase(number="0001", mode=gov_modes.MODE_IB_REVIEW,
                               ib_route_status=gov_case.IB_ROUTE_PENDING)
    gov_case_obj = gov_case.GovCase(number="0001", mode=gov_modes.MODE_REVIEW,
                                    ib_route_status=gov_case.IB_ROUTE_PENDING)
    ib_situation = gov_case.GovCase(number="0001",
                                    mode=gov_modes.MODE_IB_SITUATION,
                                    ib_route_status=gov_case.IB_ROUTE_PENDING)

    ib_result = gov_case.ib_pending_route_result(ib_case, redirected)
    assert ib_result["state"] == gov_case.INTAKE_ACCEPTED
    assert redirected["state"] == gov_case.INTAKE_REDIRECTED  # pure, non-mutating
    assert gov_case.ib_pending_route_result(gov_case_obj, redirected)["state"] \
        == gov_case.INTAKE_REDIRECTED
    assert gov_case.ib_pending_route_result(ib_situation, redirected)["state"] \
        == gov_case.INTAKE_REDIRECTED


def test_situation_chain_count_instruction_is_consistent_across_organizations():
    for mode in (gov_modes.MODE_DECREE, gov_modes.MODE_IB_SITUATION):
        case = gov_case.GovCase(number="0001", mode=mode,
                                appeal_raw="Situation description")
        request = gov_case.gap_request(case)
        assert "столько вариантов, сколько объективно обосновано — от одного" in request
        assert "Вариантов — не менее двух" not in request


def test_fact_source_json_contract_is_present_on_all_question_paths():
    marker = gov_case.EVIDENCE_BLOCK_START
    closing = gov_case.EVIDENCE_BLOCK_END
    for mode, _ in MODES_AND_FOLDERS:
        case = gov_case.GovCase(number="0001", mode=mode,
                                appeal_raw="Sample facts")
        request = gov_case.clarify_request(case, "1")
        assert marker in request and closing in request

    review = gov_case.GovCase(number="0001", mode=gov_modes.MODE_REVIEW,
                              appeal_raw="Sample appeal")
    intake_questions = gov_case.intake_clarify_request(review, "review")
    assert marker in intake_questions and closing in intake_questions

    for mode in (gov_modes.MODE_DECREE, gov_modes.MODE_IB_SITUATION):
        case = gov_case.GovCase(number="0001", mode=mode,
                                appeal_raw="Sample situation")
        first_round = gov_case.gap_request(case, round2=False)
        chains_only = gov_case.gap_request(case, round2=True)
        assert marker in first_round and closing in first_round
        assert marker not in chains_only and closing not in chains_only

    for mode, _ in MODES_AND_FOLDERS:
        case = gov_case.GovCase(
            number="0001", mode=mode, appeal_raw="Sample facts", adaptive=True,
            work_plan=[{"n": 1, "kind": "collect", "title": "Установить событие"}],
            work_chains=[{"letter": "A", "title": "План",
                          "steps": [{"n": 1, "kind": "collect",
                                     "title": "Установить событие"}],
                          "nodes": {}}], work_letter="A")
        answer = (marker + '[{"key":"event","value":"сообщено событие",'
                  '"status":"reported","source":"текст материала"}]'
                  + closing + "\n===УТОЧНЕНИЕ ЭТАПА===\n"
                  "1. Когда произошло событие?\n===КОНЕЦ УТОЧНЕНИЯ===")
        applied = case.apply_clarify_answer("1", answer, raw=answer)
        assert len(applied["questions"]) == 1
        assert case.clarify_node("1")["evidence_facts"][0]["status"] == "reported"
