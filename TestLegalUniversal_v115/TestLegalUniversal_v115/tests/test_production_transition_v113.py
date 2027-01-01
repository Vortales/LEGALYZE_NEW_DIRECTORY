from datetime import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gov_case
import gov_modes
import production_cases
import production_registry
import production_transition


class SameActTransitionAtomicityTests(unittest.TestCase):
    BASIS = {"source": "ЗБ.pdf", "citation": "Статья 18, часть 2",
             "rule": "Материал требует указанного отдельного действия"}

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source_store = gov_case.GovCaseStore(
            self.root / "source", mode=gov_modes.MODE_REVIEW)
        self.admin_store = production_cases.ProductionCaseStore(
            self.root / "branches", "administrative")
        self.criminal_store = production_cases.ProductionCaseStore(
            self.root / "branches", "criminal")
        self.source = gov_case.GovCase(
            number="1", mode=gov_modes.MODE_REVIEW, appeal_raw="Материал обращения")
        self.source_store.save(self.source, force=True)
        self.admin, result = self.admin_store.create(
            initials="MN", source_case_id="1", source_episode_id="0001-2",
            route=gov_modes.MODE_REVIEW, mode=gov_modes.MODE_REVIEW,
            legal_basis=self.BASIS, user_confirmed=True,
            competence_confirmed=True, procedure_confirmed=True,
            subject="Лицо", event_summary="Одно деяние",
            facts=[{"key": "event", "value": "сообщено",
                    "status": "reported", "source": "обращение"}],
            when=datetime(2026, 12, 11))
        self.assertTrue(result["allowed"])
        self.source.add_production_ref({
            "production_id": self.admin.production_id,
            "production_type": self.admin.production_type,
            "production_number": self.admin.production_number,
            "source_episode_id": self.admin.source_episode_id,
            "route": self.admin.route, "mode": self.admin.mode,
            "status": self.admin.status})
        self.source_store.save(self.source, force=True)

    def allocator(self, branch, step, local_id):
        source = self.source_store.load("1")
        ref = ":".join((branch.production_id, str(step.get("id") or "step"),
                        str(local_id or "document")))
        number = source.allocate_linked_document_number(ref)
        self.source_store.save(source, force=True)
        return number

    def commit(self, **overrides):
        args = dict(
            administrative_store=self.admin_store,
            administrative_case=self.admin,
            criminal_store=self.criminal_store,
            source_store=self.source_store,
            source_case=self.source,
            initials="MN",
            criminal_start_basis=self.BASIS,
            administrative_closure_basis=self.BASIS,
            criminal_start_title="Документ о начале уголовного производства",
            criminal_start_body="Оформить начало по указанному основанию.",
            administrative_closure_title="Документ о закрытии административной ветви",
            administrative_closure_body="Закрыть эту ветвь в связи с переходом.",
            same_act_confirmed=True,
            competent_person_confirmed=True,
            procedure_confirmed=True,
            user_confirmed=True,
            document_number_allocator=self.allocator,
            when=datetime(2026, 12, 11))
        args.update(overrides)
        return production_transition.commit_same_act_transition(**args)

    def test_commits_two_separate_documents_and_links_all_histories(self):
        ai_response = (production_transition.TRANSITION_START + "\n" + json.dumps({
            "same_act": True,
            "same_act_analysis": "Один временной эпизод и источник.",
            "administrative_closure": {
                "title": "Свободное название закрытия",
                "body": "Закрытие административной ветви.",
                "legal_basis": self.BASIS},
            "criminal_start": {
                "title": "Свободное название начала",
                "body": "Начало уголовной ветви.",
                "legal_basis": self.BASIS}}, ensure_ascii=False)
            + "\n" + production_transition.TRANSITION_END)
        result = self.commit(ai_response=ai_response)
        self.assertTrue(result["allowed"], result)
        criminal = result["criminal_case"]
        admin = self.admin_store.load(self.admin.production_id)
        criminal_reloaded = self.criminal_store.load(criminal.production_id)
        source = self.source_store.load("1")
        self.assertEqual(admin.status, production_cases.STATUS_CLOSED)
        self.assertIn(criminal.production_id, admin.linked_productions)
        self.assertIn(admin.production_id, criminal_reloaded.linked_productions)
        self.assertNotEqual(admin.documents[-1]["id"],
                            criminal_reloaded.documents[-1]["id"])
        self.assertTrue(any(row.get("event") == "same_act_transition"
                            for row in admin.steps))
        self.assertTrue(any(row.get("event") == "same_act_transition"
                            for row in criminal_reloaded.steps))
        self.assertTrue(any(row.get("production_id") == criminal.production_id
                            for row in source.production_refs))
        self.assertTrue(Path(result["draft_path"]).is_file())
        draft = json.loads(Path(result["draft_path"]).read_text(encoding="utf-8"))
        self.assertIn("Свободное название закрытия", draft["ai_response_raw"])
        self.assertEqual(draft["administrative_closure"]["title"],
                         "Свободное название закрытия")
        self.assertEqual(len(self.admin_store.list_for_source("1")), 1)
        self.assertEqual(len(self.criminal_store.list_for_source("1")), 1)

    def test_failure_rolls_back_both_branches_but_keeps_draft(self):
        original_source_bytes = self.source_store.path("1").read_bytes()
        real_save = self.source_store.save

        def fail_when_criminal_backlink(source, force=False):
            if any(row.get("production_type") == "criminal"
                   for row in source.production_refs):
                raise OSError("simulated source backlink failure")
            return real_save(source, force=force)

        with patch.object(self.source_store, "save",
                          side_effect=fail_when_criminal_backlink):
            result = self.commit()

        self.assertFalse(result["allowed"])
        self.assertEqual(result["reason"], "transition_rolled_back")
        self.assertTrue(Path(result["draft_path"]).is_file())
        self.assertEqual(self.admin.status, production_cases.STATUS_ACTIVE)
        self.assertEqual(self.admin_store.load(self.admin.production_id).status,
                         production_cases.STATUS_ACTIVE)
        self.assertEqual(self.criminal_store.list_for_source("1"), [])
        self.assertEqual(self.source_store.path("1").read_bytes(),
                         original_source_bytes)
        self.assertEqual(len(list((self.admin_store._case_path(
            self.admin.production_id).parent / "documents").glob("*.txt"))), 0)
        # The failed reserved DJA is audit-marked but not returned by the active
        # registry lookup; its sequence can be reused.
        transition_id = next((row.name for row in
                              self.criminal_store.root.iterdir()
                              if row.is_dir()), "")
        self.assertEqual(transition_id, "")
        registry_file = production_registry.registry_path(self.root / "branches")
        payload = json.loads(registry_file.read_text(encoding="utf-8"))
        cancelled = [row for row in payload["reservations"]
                     if row.get("production_type") == "criminal"
                     and row.get("status") == "cancelled"]
        self.assertEqual(len(cancelled), 1)

    def test_partial_document_write_is_removed_and_admin_stays_active(self):
        documents = (self.admin_store._case_path(self.admin.production_id).parent
                     / "documents")
        def write_partial_then_fail(case, number, title, body):
            documents.mkdir(parents=True, exist_ok=True)
            (documents / "partial.txt").write_text("incomplete", encoding="utf-8")
            raise OSError("simulated partial document write")

        with patch.object(self.admin_store, "write_document",
                          side_effect=write_partial_then_fail):
            result = self.commit()

        self.assertFalse(result["allowed"])
        self.assertEqual(result["reason"], "transition_rolled_back")
        self.assertEqual(self.admin_store.load(self.admin.production_id).status,
                         production_cases.STATUS_ACTIVE)
        self.assertEqual(self.criminal_store.list_for_source("1"), [])
        self.assertEqual(list(documents.glob("*.txt")), [])
        self.assertTrue(Path(result["draft_path"]).is_file())

    def test_criminal_record_save_failure_restores_administrative_branch(self):
        real_save = self.criminal_store.save
        calls = 0

        def fail_second_save(case):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated criminal transition record failure")
            return real_save(case)

        with patch.object(self.criminal_store, "save", side_effect=fail_second_save):
            result = self.commit()

        self.assertFalse(result["allowed"])
        self.assertEqual(result["reason"], "transition_rolled_back")
        self.assertEqual(self.admin_store.load(self.admin.production_id).status,
                         production_cases.STATUS_ACTIVE)
        self.assertEqual(self.criminal_store.list_for_source("1"), [])
        self.assertTrue(Path(result["draft_path"]).is_file())

    def test_cannot_commit_without_same_act_or_whole_transition_confirmation(self):
        result = self.commit(same_act_confirmed=False)
        self.assertFalse(result["allowed"])
        self.assertEqual(result["reason"], "not_same_act")
        self.assertEqual(self.admin.status, production_cases.STATUS_ACTIVE)
        self.assertEqual(self.criminal_store.list_for_source("1"), [])

        result = self.commit(same_act_confirmed=True, user_confirmed=False)
        self.assertFalse(result["allowed"])
        self.assertIn("single_transition_confirmation", result["missing"])
        self.assertEqual(self.criminal_store.list_for_source("1"), [])


if __name__ == "__main__":
    unittest.main()
