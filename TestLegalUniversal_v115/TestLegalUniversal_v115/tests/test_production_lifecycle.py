from concurrent.futures import ProcessPoolExecutor
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch
from pathlib import Path

import dossier
import gov_case
import gov_modes
import ib_case
import production_cases
import production_registry
import production_workflow


def _reserve_from_process(args):
    root, index = args
    return production_registry.reserve(
        root, production_type="administrative", initials="MN",
        source_case_id="0001", production_id=f"process-{index}",
        when=datetime(2026, 6, 11))


class ProductionRegistryTests(unittest.TestCase):
    def test_starting_branch_requires_an_issued_document_from_a_completed_chain_step(self):
        source = gov_case.GovCase(number="1", appeal_raw="Source material")
        source.apply_chains([{"letter": "A", "steps": [
            {"title": "Проверить событие"}]}])
        self.assertIsNone(production_cases.completed_source_episode(source, 1))
        source.set_work_node("2.1", answer="Ответ ИИ по шагу",
                             done=True, doc_number="0001-2")
        source.set_work_node("2.1", clarify={"rounds": [{
            "label": "2.1-2",
            "questions": [{"n": 1, "text": "Где это произошло?"}],
            "answers": [{"n": 1, "text": "В офисе"}],
            "known": "Есть дополнительная видеозапись",
        }]})
        reference = production_cases.completed_source_episode(source, 1)
        self.assertEqual(reference["source_episode_id"], "0001-2")
        self.assertEqual(reference["step_title"], "Проверить событие")
        self.assertIn("Ответ ИИ по шагу", reference["answer_context"])
        self.assertIn("В офисе", reference["answer_context"])
        self.assertIn("видеозапись", reference["answer_context"])
        source.set_work_node("2.1", clarify={"rounds": [{
            "label": "2.1-2",
            "questions": [{"n": 1, "text": "Где это произошло?"}],
            "answers": [],
        }]})
        self.assertIsNone(production_cases.completed_source_episode(source, 1))
        source.close_clarify("2.1", note="Проверка завершена прокурором")
        self.assertIsNotNone(production_cases.completed_source_episode(source, 1))
        source.set_work_node("2.1", clarify={"closed": False,
                                                "unparsed": "ответ ИИ не разобран"})
        self.assertIsNone(production_cases.completed_source_episode(source, 1))
        self.assertIsNone(production_cases.completed_source_episode(source, 2))

    def test_series_are_independent_by_type_and_initials_but_cross_route_and_date(self):
        with tempfile.TemporaryDirectory() as root:
            first_criminal = production_registry.reserve(
                root, production_type="criminal", initials="MN",
                source_case_id="0001", production_id="crime-a", route="review",
                when=datetime(2026, 12, 1))
            second_criminal = production_registry.reserve(
                root, production_type="criminal", initials="MN",
                source_case_id="0002", production_id="crime-b", route="ib_situation",
                when=datetime(2027, 1, 1))
            first_admin = production_registry.reserve(
                root, production_type="administrative", initials="MN",
                source_case_id="0002", production_id="admin-a", route="ib_review",
                when=datetime(2027, 1, 1))
            self.assertEqual(first_criminal, "DJA-01122026MN-01-УГ")
            self.assertEqual(second_criminal, "DJA-01012027MN-02-УГ")
            self.assertEqual(first_admin, "DJA-01012027MN-01-АД")
            self.assertNotEqual(second_criminal, first_admin)
            self.assertEqual(production_registry.reserve(
                root, production_type="criminal", initials="MN",
                source_case_id="0001", production_id="crime-a", route="review",
                when=datetime(2030, 1, 1)), first_criminal)

    def test_typed_dja_suffix_is_parsed_and_dossier_format_helpers_keep_it(self):
        criminal = "DJA-11062026MN-01-УГ"
        administrative = "DJA-11062026MN-01-АД"
        self.assertEqual(production_registry.parse_number(criminal)["production_type"],
                         production_registry.CRIMINAL)
        self.assertEqual(production_registry.parse_number(administrative)["production_type"],
                         production_registry.ADMINISTRATIVE)
        self.assertTrue(dossier.dossier_number_ok(criminal))
        self.assertTrue(dossier.dossier_number_ok(administrative))
        self.assertTrue(dossier.dossier_number_ok("DJA-11062026MN-01-УК"))
        self.assertTrue(dossier.dossier_number_ok("DJA-11062026MN-01-К"))
        self.assertEqual(dossier.seq_of(criminal), 1)
        self.assertEqual(dossier.initials_from_dossier_number(administrative), "MN")
        self.assertEqual(dossier.make_dossier_number(
            "M N", when=datetime(2026, 6, 11), seq=1,
            production_type="criminal"), "DJA-11062026MN-01-УК")
        self.assertEqual(dossier.make_dossier_number(
            "M N", when=datetime(2026, 6, 11), seq=1,
            production_type="complex"), "DJA-11062026MN-01-К")
        self.assertEqual(dossier.final_dossier_kind(
            {production_registry.ADMINISTRATIVE}), production_registry.ADMINISTRATIVE)
        self.assertEqual(dossier.final_dossier_kind(
            {production_registry.CRIMINAL}), production_registry.CRIMINAL)
        self.assertEqual(dossier.final_dossier_kind(
            {production_registry.ADMINISTRATIVE, production_registry.CRIMINAL}), "complex")
        self.assertEqual(dossier.retag_dossier_number(
            "DJA-11062026MN-01", "complex"), "DJA-11062026MN-01-К")
        self.assertTrue(dossier.dossier_number_ok("DJA-11062026MN-01"))

    def test_confirmed_number_must_have_matching_production_suffix(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError, "production type"):
                production_registry.reserve(
                    root, production_type="criminal", initials="MN",
                    source_case_id="0001", production_id="crime-a",
                    confirmed="DJA-11062026MN-01-АД")

    def test_distinct_initials_have_distinct_sequences(self):
        with tempfile.TemporaryDirectory() as root:
            first = production_registry.reserve(
                root, production_type="administrative", initials="MN",
                source_case_id="0001", production_id="a")
            other = production_registry.reserve(
                root, production_type="administrative", initials="VK",
                source_case_id="0001", production_id="b")
            self.assertEqual(first, "DJA-" + datetime.now().strftime("%d%m%Y") + "MN-01-АД")
            self.assertEqual(other, "DJA-" + datetime.now().strftime("%d%m%Y") + "VK-01-АД")

    def test_concurrent_processes_reserve_unique_suffixes(self):
        with tempfile.TemporaryDirectory() as root:
            with ProcessPoolExecutor(max_workers=4) as pool:
                numbers = list(pool.map(_reserve_from_process,
                                       [(root, index) for index in range(8)]))
            self.assertEqual(len(set(numbers)), 8)
            self.assertEqual(
                {production_registry.parse_number(number)["sequence"]
                 for number in numbers}, set(range(1, 9)))
            self.assertTrue(all(number.endswith("-АД") for number in numbers))

    def test_ambiguous_untyped_legacy_dja_reservation_fails_closed(self):
        with tempfile.TemporaryDirectory() as root:
            path = production_registry.registry_path(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                '{"reservations":[{"number":"DJA-01122026MN-01"}]}',
                encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "untyped legacy DJA"):
                production_registry.reserve(
                    root, production_type="administrative", initials="MN",
                    source_case_id="0001", production_id="a")

    def test_registry_type_and_number_suffix_conflict_fails_closed(self):
        with tempfile.TemporaryDirectory() as root:
            path = production_registry.registry_path(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                '{"reservations":[{"production_type":"administrative",'
                '"number":"DJA-11062026MN-01-УГ"}]}',
                encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "conflicts"):
                production_registry.reserve(
                    root, production_type="administrative", initials="MN",
                    source_case_id="0001", production_id="admin-a")

    def test_corrupt_registry_is_not_treated_as_empty(self):
        with tempfile.TemporaryDirectory() as root:
            path = production_registry.registry_path(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("not-json", encoding="utf-8")
            with self.assertRaises(ValueError):
                production_registry.reserve(
                    root, production_type="criminal", initials="MN",
                    source_case_id="0001", production_id="a")
            self.assertEqual(path.read_text(encoding="utf-8"), "not-json")


class ProductionLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.legal_basis = {
            "source": "ЗБ.pdf",
            "citation": "Процессуальный кодекс, ст. 12, ч. 1",
            "rule": "Норма подтверждает требуемое действие и компетенцию",
        }

    def test_decline_or_incomplete_authority_creates_no_record_or_number(self):
        with tempfile.TemporaryDirectory() as root:
            store = production_cases.ProductionCaseStore(root, "administrative")
            case, result = store.create(
                initials="MN", source_case_id="0001", source_episode_id="episode-a",
                route="review", mode="ib_review", legal_basis=self.legal_basis,
                user_confirmed=False, competence_confirmed=True,
                procedure_confirmed=True)
            self.assertIsNone(case)
            self.assertEqual(result["reason"], "operator_confirmation_required")
            self.assertEqual(store.list_for_source("0001"), [])
            self.assertFalse((Path(root) / "documents" / "production_numbers.json").exists())

            case, result = store.create(
                initials="MN", source_case_id="0001", source_episode_id="episode-a",
                route="review", mode="ib_review", legal_basis={},
                user_confirmed=True, competence_confirmed=True,
                procedure_confirmed=True)
            self.assertIsNone(case)
            self.assertEqual(result["reason"], "legal_basis_incomplete")
            self.assertFalse((Path(root) / "documents" / "production_numbers.json").exists())

            for competence, procedure, expected in (
                    (False, True, "competence_unconfirmed"),
                    (True, False, "procedure_unconfirmed")):
                case, result = store.create(
                    initials="MN", source_case_id="0001",
                    source_episode_id="episode-a", route="review",
                    mode="ib_review", legal_basis=self.legal_basis,
                    user_confirmed=True,
                    competence_confirmed=competence,
                    procedure_confirmed=procedure)
                self.assertIsNone(case)
                self.assertEqual(result["reason"], expected)
                self.assertFalse((Path(root) / "documents" /
                                  "production_numbers.json").exists())

    def test_start_creates_separate_admin_record_only_after_all_gates(self):
        with tempfile.TemporaryDirectory() as root:
            store = production_cases.ProductionCaseStore(root, "administrative")
            case, result = store.create(
                initials="MN", source_case_id="0001", source_episode_id="incident-1",
                route="review", mode="review", legal_basis=self.legal_basis,
                user_confirmed=True, competence_confirmed=True,
                procedure_confirmed=True,
                administrative_articles=[{"article": "9.3", "part": "1"}],
                facts=[{"key": "event", "status": "reported", "source": "appeal"}])
            self.assertTrue(result["allowed"])
            self.assertEqual(case.production_type, "administrative")
            self.assertEqual(case.production_number, "DJA-" + datetime.now().strftime("%d%m%Y") + "MN-01-АД")
            self.assertEqual(case.administrative_articles[0]["article"], "9.3")
            self.assertTrue(case.start_confirmations["user_confirmed"])
            self.assertTrue(case.start_confirmations["competence_confirmed"])
            self.assertTrue(case.start_confirmations["procedure_confirmed"])
            self.assertTrue(case.start_confirmations["confirmed_at"])
            loaded = store.load(case.production_id)
            self.assertEqual(loaded.source_case_id, "0001")
            self.assertEqual(loaded.production_number, case.production_number)

    def test_branch_cannot_be_linked_to_a_different_source_route(self):
        with tempfile.TemporaryDirectory() as root:
            source_store = gov_case.GovCaseStore(
                Path(root) / "source", mode=gov_modes.MODE_REVIEW)
            source = gov_case.GovCase(number="1", appeal_raw="Source material")
            source_store.save(source, force=True)
            branch_store = production_cases.ProductionCaseStore(
                Path(root) / "shared", "administrative")
            branch, result = branch_store.create_for_source(
                source_store=source_store, source_case=source,
                source_episode_id="episode-1", initials="MN",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True,
                route=gov_modes.MODE_REVIEW, mode=gov_modes.MODE_DECREE)
            self.assertIsNone(branch)
            self.assertEqual(result["reason"], "source_mode_mismatch")
            self.assertEqual(source.production_refs, [])

    def test_final_dossier_reserves_one_classified_dja_independent_of_branch(self):
        with tempfile.TemporaryDirectory() as root:
            source_store = gov_case.GovCaseStore(
                Path(root) / "source", mode=gov_modes.MODE_REVIEW)
            source = gov_case.GovCase(number="1", appeal_raw="Source material")
            source_store.save(source, force=True)
            branch_store = production_cases.ProductionCaseStore(
                Path(root) / "shared", "administrative")
            branch, result = branch_store.create_for_source(
                source_store=source_store, source_case=source,
                source_episode_id="episode-1", initials="MN",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True,
                route="government_review", mode=gov_modes.MODE_REVIEW)
            self.assertTrue(result["allowed"])
            reloaded = source_store.load("1")
            self.assertEqual(len(reloaded.production_refs), 1)
            with patch.object(production_registry, "registry_root",
                              return_value=Path(root) / "shared"):
                final_number = source_store.reserve_dossier_number(
                    reloaded, "M N", production_types={production_registry.ADMINISTRATIVE})
                reused = source_store.reserve_dossier_number(
                    reloaded, "M N", production_types={production_registry.ADMINISTRATIVE})
            self.assertEqual(final_number, reused)
            self.assertRegex(final_number, r"^DJA-\d{8}MN-02-АД$")
            self.assertNotEqual(final_number, branch.production_number)
            reloaded.production_refs[0]["mode"] = gov_modes.MODE_DECREE
            self.assertEqual(source_store.reserve_dossier_number(reloaded, "M N"),
                             final_number.removesuffix("-АД"))

    def test_unlinked_source_case_can_reserve_its_final_dja(self):
        with tempfile.TemporaryDirectory() as root:
            store = gov_case.GovCaseStore(
                Path(root) / "source", mode=gov_modes.MODE_REVIEW)
            case = gov_case.GovCase(number="1", appeal_raw="Source material")
            store.save(case, force=True)
            number = store.reserve_dossier_number(case, "M N")
            self.assertRegex(number, r"^DJA-\d{8}MN-01$")
            self.assertTrue(store.dossier_registry_path().is_file())
            saved = store.load("1")
            self.assertEqual(saved.dossier_number(), number)
            self.assertEqual(saved.reserved_dossier_number(), number)

    def test_final_dossier_context_includes_each_verified_branch_separately(self):
        with tempfile.TemporaryDirectory() as root:
            source_store = gov_case.GovCaseStore(
                Path(root) / "source", mode=gov_modes.MODE_REVIEW)
            source = gov_case.GovCase(number="1", appeal_raw="Source material")
            source_store.save(source, force=True)
            stores = {}
            for kind in ("administrative", "criminal"):
                branch_store = production_cases.ProductionCaseStore(
                    Path(root) / "shared", kind)
                stores[kind] = branch_store
                branch, _ = branch_store.create_for_source(
                    source_store=source_store, source_case=source,
                    source_episode_id="episode-1", initials="MN",
                    legal_basis=self.legal_basis, user_confirmed=True,
                    competence_confirmed=True, procedure_confirmed=True,
                    route="government_review", mode=gov_modes.MODE_REVIEW)
                branch.subject = f"subject-{kind}"
                branch.event_summary = f"event-{kind}"
                branch.facts = [{"fact": f"fact-{kind}", "status": "reported",
                                 "source": ("https://example.com/evidence" if kind == "administrative"
                                            else f"doc-{kind}")}]
                branch_store.save(branch)
            source = source_store.load("1")
            context = production_cases.final_dossier_context(
                source, store_factory=lambda kind: stores[kind])
            self.assertIn("АДМИНИСТРАТИВНОЕ", context)
            self.assertIn("УГОЛОВНОЕ", context)
            self.assertIn("subject-administrative", context)
            self.assertIn("subject-criminal", context)
            self.assertIn("fact-administrative", context)
            self.assertIn("fact-criminal", context)
            verified_types = production_cases.final_dossier_types(
                source, store_factory=lambda kind: stores[kind])
            self.assertEqual(verified_types, {
                production_registry.ADMINISTRATIVE, production_registry.CRIMINAL})
            summary = production_cases.final_dossier_context(
                source, store_factory=lambda kind: stores[kind], summary=True)
            self.assertIn("ВЕТВЬ УГОЛОВНОЕ", summary)
            self.assertIn("ВЕТВЬ АДМИНИСТРАТИВНОЕ", summary)
            self.assertIn("fact-administrative", summary)
            self.assertIn("fact-criminal", summary)
            self.assertNotIn("https://example.com", summary)

    def test_multiple_linked_productions_need_no_final_dossier_branch_selection(self):
        with tempfile.TemporaryDirectory() as root:
            source_store = gov_case.GovCaseStore(
                Path(root) / "source", mode=gov_modes.MODE_REVIEW)
            source = gov_case.GovCase(number="1", appeal_raw="Source material")
            source_store.save(source, force=True)
            for kind in ("administrative", "criminal"):
                production_cases.ProductionCaseStore(
                    Path(root) / "shared", kind).create_for_source(
                        source_store=source_store, source_case=source,
                        source_episode_id="episode-1", initials="MN",
                        legal_basis=self.legal_basis, user_confirmed=True,
                        competence_confirmed=True, procedure_confirmed=True,
                        route="government_review", mode=gov_modes.MODE_REVIEW)
            source = source_store.load("1")
            linked_types = production_cases.final_dossier_types(
                source, store_factory=lambda kind: production_cases.ProductionCaseStore(
                    Path(root) / "shared", kind))
            number = source_store.reserve_dossier_number(
                source, "M N", production_types=linked_types)
            self.assertRegex(number, r"^DJA-\d{8}MN-01-К$")
            self.assertFalse(source.dossier.get("production_id"))
            self.assertEqual(len(source.production_refs), 2)

    def test_same_act_transition_requires_two_cited_bases_and_two_documents(self):
        base = self.legal_basis
        blocked = production_cases.same_act_transition_gate(
            same_act=True, criminal_start=base, administrative_closure={},
            competent_person_confirmed=True, procedure_confirmed=True,
            closure_document_id="0001-5", criminal_start_document_id="0001-6")
        self.assertFalse(blocked["allowed"])
        self.assertTrue(any(value.startswith("administrative_closure_")
                            for value in blocked["missing"]))

        unconfirmed = production_cases.same_act_transition_gate(
            same_act=True, criminal_start=base, administrative_closure=base,
            competent_person_confirmed=True, procedure_confirmed=True,
            user_confirmed=False, closure_document_id="0001-5",
            criminal_start_document_id="0001-6")
        self.assertIn("single_transition_confirmation", unconfirmed["missing"])

        ready = production_cases.same_act_transition_gate(
            same_act=True, criminal_start=base, administrative_closure=base,
            competent_person_confirmed=True, procedure_confirmed=True,
            user_confirmed=True, closure_document_id="0001-5",
            criminal_start_document_id="0001-6")
        self.assertTrue(ready["allowed"])
        same_document = production_cases.same_act_transition_gate(
            same_act=True, criminal_start=base, administrative_closure=base,
            competent_person_confirmed=True, procedure_confirmed=True,
            closure_document_id="0001-5", criminal_start_document_id="0001-5")
        self.assertIn("separate_transition_documents", same_document["missing"])
        self.assertFalse(production_cases.same_act_transition_gate(
            same_act=False, criminal_start=base, administrative_closure=base,
            competent_person_confirmed=True, procedure_confirmed=True,
            closure_document_id="0001-5", criminal_start_document_id="0001-6")["allowed"])

    def test_adaptive_source_plan_can_propose_and_preserve_separate_production_step(self):
        source = gov_case.GovCase(
            number="1", mode=gov_modes.MODE_REVIEW, adaptive=True,
            work_plan=[{"n": 1, "kind": "collect", "title": "Проверить материалы"}],
            work_chains=[])
        source.apply_new_order([
            {"title": "Возбудить отдельное административное производство",
             "why": "Самостоятельный административный факт"},
            {"title": "Запросить видеозапись", "why": "Проверить событие"},
        ])
        proposed = source.current_plan()[0]
        self.assertEqual(proposed["kind"], "production_branch")
        self.assertEqual(proposed["production_type"], "administrative")
        source.add_production_ref({
            "production_id": "admin-proposed", "production_type": "administrative",
            "production_number": "DJA-01122026MN-01-АД", "source_episode_id": "0001-2"})
        bound = source.current_plan()[0]
        self.assertEqual(bound["production_id"], "admin-proposed")
        source.apply_new_order([{"title": "Запросить письменные материалы",
                                 "why": "Адаптация по ответам"}])
        self.assertTrue(any(row.get("production_id") == "admin-proposed"
                            for row in source.current_plan()))

    def test_same_act_transition_links_closed_admin_to_separate_criminal_start(self):
        admin = production_cases.ProductionCase(
            production_id="admin-transition", production_type="administrative",
            source_case_id="0001", source_episode_id="0001-4", route="review",
            mode="review", production_number="DJA-01122026MN-01-АД",
            documents=[{"id": "0001-5", "kind": "closure", "status": "issued"}])
        criminal = production_cases.ProductionCase(
            production_id="crime-transition", production_type="criminal",
            source_case_id="0001", source_episode_id="0001-4", route="review",
            mode="review", production_number="DJA-01122026MN-01-УГ",
            documents=[{"id": "0001-6", "kind": "start", "status": "issued"}])
        result = production_cases.record_same_act_transition(
            admin, criminal, criminal_start_basis=self.legal_basis,
            administrative_closure_basis=self.legal_basis,
            competent_person_confirmed=True, procedure_confirmed=True,
            closure_document_id="0001-5", criminal_start_document_id="0001-6",
            user_confirmed=True)
        self.assertTrue(result["allowed"])
        self.assertEqual(admin.status, production_cases.STATUS_CLOSED)
        self.assertIn(criminal.production_id, admin.linked_productions)
        self.assertIn(admin.production_id, criminal.linked_productions)
        self.assertNotEqual(result["transition"]["administrative_closure_document_id"],
                            result["transition"]["criminal_start_document_id"])

    def test_ai_response_parser_exposes_title_body_and_outcome_for_transport(self):
        response = (
            production_workflow.ProductionWorkflow.AI_DOCUMENT_START
            + '\n{"title":"Решение по материалам",'
              '"body":"Проверить подтверждённые сведения.",'
              '"outcome":"review"}\n'
            + production_workflow.ProductionWorkflow.AI_DOCUMENT_END)
        self.assertEqual(
            production_workflow.parse_ai_document_response(response),
            {"title": "Решение по материалам",
             "body": "Проверить подтверждённые сведения.",
             "outcome": "review"})
        with self.assertRaisesRegex(ValueError, "markers are missing"):
            production_workflow.parse_ai_document_response('{"title":"x"}')

    def test_independent_chain_parses_clarifications_issues_documents_and_closes(self):
        with tempfile.TemporaryDirectory() as root:
            store = production_cases.ProductionCaseStore(root, "administrative")
            case, result = store.create(
                initials="MN", source_case_id="0001", source_episode_id="0001-2",
                route="government_review", mode="government_review",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True,
                subject="Событие", event_summary="Проверяемое событие")
            self.assertTrue(result["allowed"])
            sequence_before = ["0001-1", "0001-2"]
            workflow = production_workflow.ProductionWorkflow(store, case)
            opening = case.steps[0]
            workflow.issue_document(
                step_id=opening["id"], document_id="opening-1",
                title="Документ о начале производства", body="Начать производство",
                kind="start")
            step = workflow.add_step(
                title="Проверка материалов", instruction="Запросить документы",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True)
            questions = workflow.add_clarifications(
                step["id"], "1. Где находился предмет?\n2) Кто видел событие?")
            self.assertEqual([row["id"] for row in questions], ["1", "2"])
            with self.assertRaisesRegex(ValueError, "unanswered clarification"):
                workflow.issue_document(step_id=step["id"], document_id="step-1",
                                        title="Запрос", body="Черновик")
            with self.assertRaisesRegex(ValueError, "all started steps"):
                workflow.close(reason="решение", legal_basis=self.legal_basis,
                               document_id="close-1", title="Закрытие", body="Текст",
                               user_confirmed=True, competence_confirmed=True,
                               procedure_confirmed=True)
            independent = workflow.add_step(
                title="Независимое действие", instruction="Подготовить материал",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True)
            workflow.issue_document(
                step_id=independent["id"], document_id="independent-1",
                title="Материал независимого шага", body="Текст")
            # A recorded unknown/no-response remains a blocker for the material
            # question, but does not prevent an unrelated step from completing.
            workflow.answer_clarification(
                step["id"], "round-001", "1", "", response_status="unknown")
            with self.assertRaisesRegex(ValueError, "unanswered clarification"):
                workflow.issue_document(step_id=step["id"], document_id="still-blocked",
                                        title="Запрос", body="Черновик")
            with self.assertRaisesRegex(ValueError, "unanswered material clarification"):
                workflow.close_clarification_round(
                    step["id"], "round-001", user_confirmed=True,
                    reason="Недостаточно данных")
            workflow.answer_clarification(step["id"], "round-001", "1", "В кабинете")
            workflow.answer_clarification(step["id"], "round-001", "2", "Сотрудник А")
            document_id = case.production_number + "-1"
            document = workflow.issue_document(
                step_id=step["id"], document_id=document_id, title="Запрос",
                body="Операторский текст документа")
            self.assertEqual(document["status"], "issued")
            self.assertTrue((store._case_path(case.production_id).parent
                             / document["path"]).is_file())
            self.assertEqual(sequence_before, ["0001-1", "0001-2"])
            step_count = len(case.steps)
            with self.assertRaisesRegex(ValueError, "legal basis"):
                workflow.close(reason="решение", legal_basis={},
                               document_id="bad-close", title="Закрытие", body="Текст",
                               user_confirmed=True, competence_confirmed=True,
                               procedure_confirmed=True)
            self.assertEqual(len(case.steps), step_count)
            workflow.close(reason="решение по результату проверки",
                           legal_basis=self.legal_basis, document_id="DJA-CLOSE-1",
                           title="Решение о закрытии", body="Текст документа",
                           user_confirmed=True, competence_confirmed=True,
                           procedure_confirmed=True)
            self.assertEqual(case.status, production_cases.STATUS_CLOSED)
            self.assertTrue(any(row.get("kind") == "closure" and
                                row.get("status") == "issued"
                                for row in case.documents))
            self.assertEqual(store.load(case.production_id).status,
                             production_cases.STATUS_CLOSED)

    def test_nonmaterial_unknown_does_not_block_its_step_after_explicit_operator_decision(self):
        with tempfile.TemporaryDirectory() as root:
            store = production_cases.ProductionCaseStore(root, "administrative")
            case, result = store.create(
                initials="MN", source_case_id="0001", source_episode_id="0001-2",
                route="government_review", mode="government_review",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True)
            self.assertTrue(result["allowed"])
            workflow = production_workflow.ProductionWorkflow(store, case)
            step = workflow.add_step(
                title="Независимый шаг", instruction="Подготовить документ",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True)
            question = workflow.add_clarifications(
                step["id"],
                "1. Какова дополнительная деталь? [BLOCKS_STEP:no]")[0]
            self.assertFalse(question["ai_materiality_suggestion"])
            self.assertTrue(question["material_to_step"])
            workflow.answer_clarification(
                step["id"], "round-001", question["id"], "",
                response_status="unknown")
            with self.assertRaisesRegex(ValueError, "unanswered clarification"):
                workflow.issue_document(
                    step_id=step["id"], document_id="blocked-1",
                    title="Документ", body="Текст")
            workflow.set_clarification_materiality(
                step["id"], "round-001", question["id"],
                material_to_step=False, user_confirmed=True,
                reason="Этот факт не нужен для данного действия")
            workflow.issue_document(
                step_id=step["id"], document_id="independent-1",
                title="Документ", body="Текст")
            self.assertEqual(case.steps[-1]["status"], "completed")
            self.assertEqual(question["materiality_decision"]["ai_suggestion"], False)
            self.assertTrue(question["materiality_decision"]["user_confirmed"])

    def test_clarification_evidence_block_persists_status_and_rejects_confirmed_without_source(self):
        source = gov_case.GovCase(
            number="1", mode=gov_modes.MODE_REVIEW, adaptive=True,
            work_plan=[{"n": 1, "kind": "collect", "title": "Проверить материалы"}],
            work_chains=[{"letter": "A", "title": "План",
                          "steps": [{"n": 1, "kind": "collect",
                                     "title": "Проверить материалы"}],
                          "nodes": {}}], work_letter="A")
        good = (gov_case.EVIDENCE_BLOCK_START
                + '[{"key":"location","value":"событие произошло в офисе",'
                  '"status":"reported","source":"обращение 0001"}]'
                + gov_case.EVIDENCE_BLOCK_END + "\n"
                + "===УТОЧНЕНИЕ ЭТАПА===\n1. Кто подтвердил место?\n"
                + "===КОНЕЦ УТОЧНЕНИЯ===")
        result = source.apply_clarify_answer("2.1", good, raw=good)
        self.assertEqual(len(result["questions"]), 1)
        self.assertEqual(source.clarify_node("2.1")["evidence_facts"][0]["status"],
                         "reported")
        bad = (gov_case.EVIDENCE_BLOCK_START
               + '[{"key":"location","value":"подтверждено",'
                 '"status":"confirmed","source":""}]'
               + gov_case.EVIDENCE_BLOCK_END + "\n"
               + "===УТОЧНЕНИЕ ЭТАПА===\n1. Кто подтвердил место?\n"
               + "===КОНЕЦ УТОЧНЕНИЯ===")
        rejected = source.apply_clarify_answer("2.1", bad, raw=bad)
        self.assertTrue(rejected["unparsed"])
        self.assertEqual(rejected["evidence_error"], "confirmed_fact_source_missing")

    def test_government_and_ib_appeals_register_motions_with_mandatory_chain_response(self):
        for mode in (gov_modes.MODE_REVIEW, gov_modes.MODE_IB_REVIEW):
            source = gov_case.GovCase(
                number="1", mode=mode, status=gov_case.STATUS_IN_PROGRESS,
                work_plan=[{"n": 1, "kind": "request", "title": "Проверить факт"}])
            petition = source.add_incoming_petition(
                text="Прошу исследовать видеозапись", petitioner="Заявитель",
                attachments=["video.mp4"])
            self.assertEqual(petition["response_step"], 2)
            step = source.current_plan()[1]
            self.assertTrue(step["mandatory_petition_response"])
            self.assertEqual(step["petition_id"], petition["id"])
            request = gov_case.node_document_request(source, "2.2")
            self.assertIn("ОБЯЗАТЕЛЬНЫЙ ОТДЕЛЬНЫЙ ОТВЕТ", request)
            self.assertIn("Прошу исследовать видеозапись", request)
            restored = gov_case.GovCase.from_dict(source.to_dict())
            self.assertEqual(restored.incoming_petitions[0]["id"], petition["id"])
        situation = gov_case.GovCase(
            number="2", mode=gov_modes.MODE_DECREE,
            status=gov_case.STATUS_IN_PROGRESS)
        with self.assertRaisesRegex(ValueError, "only in Government/IB appeals"):
            situation.add_incoming_petition(text="Не применяется")

    def test_external_production_documents_share_source_numbering_and_are_idempotent(self):
        with tempfile.TemporaryDirectory() as root:
            source = gov_case.GovCase(number="1", mode=gov_modes.MODE_REVIEW,
                                      doc_base="0001", numbering="v66",
                                      doc_index={"2.1": 1})
            first = source.allocate_linked_document_number("prod-x:step-1:first")
            retry = source.allocate_linked_document_number("prod-x:step-1:first")
            second = source.allocate_linked_document_number("prod-x:step-2:second")
            self.assertEqual((first, retry, second), ("0001-2", "0001-2", "0001-3"))
            self.assertEqual(set(source.doc_index.values()), {1, 2, 3})

    def test_evidence_statuses_require_a_concrete_source_for_confirmed_facts(self):
        case = production_cases.ProductionCase(
            production_id="admin-facts", production_type="administrative",
            source_case_id="0001", source_episode_id="0001-2", route="review",
            mode="review", production_number="DJA-01122026MN-01-АД")
        with self.assertRaisesRegex(ValueError, "specific source"):
            case.add_fact({"key": "event", "value": "Occurred", "status": "confirmed"})
        fact = case.add_fact({"key": "event", "value": "Occurred",
                              "status": "confirmed", "source": "video.mp4 00:14"})
        unknown = case.add_fact({"key": "intent", "status": "unknown"})
        self.assertEqual(fact["source"], "video.mp4 00:14")
        self.assertEqual(unknown["status"], "unknown")
        with self.assertRaisesRegex(ValueError, "recognized evidence status"):
            case.add_fact({"key": "event", "status": "proven"})

    def test_incoming_petition_requires_separate_mandatory_answer_in_review_route(self):
        case = production_cases.ProductionCase(
            production_id="admin-petition", production_type="administrative",
            source_case_id="0001", source_episode_id="0001-2", route="review",
            mode="review", production_number="DJA-01122026MN-01-АД")
        store = production_cases.ProductionCaseStore(tempfile.mkdtemp(), "administrative")
        workflow = production_workflow.ProductionWorkflow(store, case)
        petition = workflow.add_incoming_petition(
            text="Прошу приобщить запись", petitioner="Заявитель",
            attachments=["evidence/video.mp4"])
        self.assertEqual(petition["status"], "received")
        response_step = next(row for row in case.steps
                             if row["id"] == petition["response_step_id"])
        self.assertTrue(response_step["mandatory_petition_response"])
        with self.assertRaisesRegex(ValueError, "full, partial or refused"):
            workflow.issue_document(step_id=response_step["id"],
                                    document_id="0001-3", title="Ответ",
                                    body="Обоснованный ответ")
        with self.assertRaisesRegex(ValueError, "appeal/review"):
            situation = production_cases.ProductionCase(
                production_id="admin-situation", production_type="administrative",
                source_case_id="0002", source_episode_id="0002-1", route="situation",
                mode="decree", production_number="DJA-01122026MN-02-АД")
            situation.add_incoming_petition(text="Не применяется в ситуации")

    def test_adaptive_chain_preserves_done_steps_and_unresolved_clarification_state(self):
        with tempfile.TemporaryDirectory() as root:
            store = production_cases.ProductionCaseStore(root, "criminal")
            case, _ = store.create(
                initials="MN", source_case_id="0001", source_episode_id="0001-2",
                route="review", mode="review", legal_basis=self.legal_basis,
                user_confirmed=True, competence_confirmed=True,
                procedure_confirmed=True)
            workflow = production_workflow.ProductionWorkflow(store, case)
            completed = workflow.add_step(
                title="Сохранить запись", instruction="Сохранить источник",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True)
            workflow.issue_document(step_id=completed["id"], document_id="d-1",
                                    title="Акт сохранения", body="Запись сохранена")
            pending = workflow.add_step(
                title="Опросить свидетеля", instruction="Получить показания",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True)
            workflow.add_clarifications(pending["id"], "1. Кто присутствовал?")
            adapted = workflow.apply_adaptive_plan([
                {"title": "Опросить свидетеля", "instruction": "Уточнить показания"},
                {"title": "Получить видеозапись", "instruction": "Запросить видео"},
            ])
            self.assertEqual([row["title"] for row in adapted],
                             ["Сохранить запись", "Опросить свидетеля",
                              "Получить видеозапись"])
            self.assertEqual(adapted[0]["status"], "completed")
            self.assertEqual(adapted[1]["id"], pending["id"])
            self.assertEqual(adapted[1]["clarification_rounds"][0]["questions"][0]["text"],
                             "Кто присутствовал?")

    def test_ai_document_request_and_final_response_use_flexible_title(self):
        with tempfile.TemporaryDirectory() as root:
            store = production_cases.ProductionCaseStore(root, "administrative")
            case, _ = store.create(
                initials="MN", source_case_id="0001", source_episode_id="0001-2",
                route="review", mode="review", legal_basis=self.legal_basis,
                user_confirmed=True, competence_confirmed=True,
                procedure_confirmed=True,
                facts=[{"key": "event", "value": "reported", "status": "reported",
                        "source": "appeal text"}])
            workflow = production_workflow.ProductionWorkflow(store, case)
            step = workflow.add_step(
                title="Оценить материалы", instruction="Сопоставить факт",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True)
            prompt = workflow.document_generation_request(step["id"])
            self.assertIn("не используй закрытый список", prompt)
            self.assertIn("facts_with_status_and_sources", prompt)
            response = (workflow.AI_DOCUMENT_START +
                        '{"title":"Определение о приобщении материалов",'
                        '"body":"УСТАНОВИЛ: сведения поступили со слов заявителя.",'
                        '"outcome":""}' + workflow.AI_DOCUMENT_END)
            result = workflow.issue_ai_document(step_id=step["id"], response=response,
                                                document_id="ai-doc-1")
            self.assertEqual(result["status"], "issued")
            self.assertEqual(result["title"], "Определение о приобщении материалов")
            self.assertEqual(result["kind"], "ai_final")

    def test_ib_source_can_link_branch_only_from_existing_issued_decision(self):
        with tempfile.TemporaryDirectory() as root:
            ib_store = ib_case.IBCaseStore(root)
            source, _ = ib_store.create(source=ib_case.SOURCE_DIRECT,
                                        source_text="Исходный текст IB")
            original_docs = []
            self.assertIsNone(production_cases.completed_ib_source_episode(
                source, "IB-0001-1"))
            issued_path = Path(root) / "cases_ib" / source.number / "IB-0001-1.txt"
            issued_path.parent.mkdir(parents=True, exist_ok=True)
            issued_path.write_text("Выданный документ IB", encoding="utf-8")
            source.add_document({"id": "IB-0001-1", "kind": "decision",
                                 "path": str(issued_path)})
            source.notes.append(
                "===IB-УТОЧНЕНИЕ===\n1. Где находился предмет?\n"
                "===КОНЕЦ IB-УТОЧНЕНИЯ===")
            self.assertIsNone(production_cases.completed_ib_source_episode(
                source, "IB-0001-1"))
            self.assertTrue(source.answer_clarification_for_production(
                0, "1", "В служебном помещении"))
            ib_store.save(source)
            episode = production_cases.completed_ib_source_episode(source, "IB-0001-1")
            self.assertIsNotNone(episode)
            self.assertIn("В служебном помещении", episode["answer_context"])
            branch_store = production_cases.ProductionCaseStore(root, "criminal")
            branch, result = branch_store.create_for_source(
                source_store=ib_store, source_case=source,
                source_episode_id=episode["source_episode_id"], initials="MN",
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True,
                route="ib", mode="ib", subject="Субъект", event_summary="Событие")
            self.assertTrue(result["allowed"])
            reloaded = ib_store.load(source.number)
            self.assertEqual(len(reloaded.documents), 1)
            self.assertEqual(reloaded.documents, source.documents)
            self.assertEqual(reloaded.production_refs[0]["production_id"],
                             branch.production_id)
            self.assertEqual(branch.production_number[-3:], "-УГ")
            self.assertIsNone(production_cases.completed_ib_source_episode(
                reloaded, "not-a-document"))

    def test_closure_needs_legal_basis_and_a_separate_document_reference(self):
        case = production_cases.ProductionCase(
            production_id="admin-1", production_type="administrative",
            source_case_id="0001", source_episode_id="incident-1", route="review",
            mode="review", production_number="DJA-01122026MN-01-АД")
        with self.assertRaisesRegex(ValueError, "legal basis"):
            case.close(reason="same_act_criminal_transition", legal_basis={},
                       document_id="0001-5")
        with self.assertRaisesRegex(ValueError, "document"):
            case.close(reason="same_act_criminal_transition", legal_basis=self.legal_basis)
        case.close(reason="same_act_criminal_transition", legal_basis=self.legal_basis,
                   document_id="0001-5")
        self.assertEqual(case.status, production_cases.STATUS_CLOSED)
        self.assertEqual(case.documents[-1]["id"], "0001-5")
        self.assertFalse(case.indictment_ready)

    def test_only_explicit_criminal_closure_marks_indictment_ready(self):
        with tempfile.TemporaryDirectory() as root:
            store = production_cases.ProductionCaseStore(root, "criminal")
            case, result = store.create(
                initials="MN", source_case_id="0001", source_episode_id="episode-1",
                route="government_review", mode=gov_modes.MODE_REVIEW,
                legal_basis=self.legal_basis, user_confirmed=True,
                competence_confirmed=True, procedure_confirmed=True)
            self.assertTrue(result["allowed"])
            workflow = production_workflow.ProductionWorkflow(store, case)
            opening = case.steps[0]
            workflow.issue_document(
                step_id=opening["id"], document_id="open-criminal-1",
                title="Начало уголовного производства", body="Подтверждённый документ",
                kind="start")
            workflow.close(
                reason="Завершение расследования",
                legal_basis=self.legal_basis, document_id="close-criminal-1",
                title="Документ о закрытии", body="Подготовка к направлению подтверждена",
                user_confirmed=True, competence_confirmed=True,
                procedure_confirmed=True, indictment_ready=True)
            self.assertTrue(case.indictment_ready)
            self.assertTrue(store.load(case.production_id).indictment_ready)


if __name__ == "__main__":
    unittest.main()
