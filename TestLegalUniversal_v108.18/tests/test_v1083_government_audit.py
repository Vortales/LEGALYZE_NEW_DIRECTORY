"""Regression coverage for the paired Government route audit (v108.3)."""
from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

import dossier
import gov_case as gcase
import gov_modes
import config


class DossierInitialsRegistryTests(unittest.TestCase):
    def test_v1083_build_version_is_coherent(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        self.assertEqual(config.CURRENT_VERSION, "2.51.7")
        self.assertIn("--file-version=2.51.7.0",
                      (root / "СБОРКА_NUITKA.txt").read_text(encoding="utf-8"))
        self.assertIn('"--product-version=2.51.7.0"',
                      (root / "build_nuitka_standalone.ps1").read_text(
                          encoding="utf-8"))

    def _store(self, root: str, mode: str) -> gcase.GovCaseStore:
        return gcase.GovCaseStore(pathlib.Path(root) / "postanovleniya", mode)

    def _case(self, number: str, mode: str) -> gcase.GovCase:
        return gcase.GovCase(number=number, mode=mode)

    def test_shared_routes_share_suffix_for_same_initials_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            decree = self._store(tmp, gov_modes.MODE_DECREE)
            review = self._store(tmp, gov_modes.MODE_REVIEW)
            jr_first = decree.reserve_dossier_number(
                self._case("1", gov_modes.MODE_DECREE), "Jonathan Raine")
            jr_second = review.reserve_dossier_number(
                self._case("2", gov_modes.MODE_REVIEW), "Jonathan Raine")
            as_first = review.reserve_dossier_number(
                self._case("3", gov_modes.MODE_REVIEW), "Alice Smith")

            self.assertTrue(jr_first.endswith("JR-01"))
            self.assertTrue(jr_second.endswith("JR-02"))
            self.assertTrue(as_first.endswith("AS-01"))
            self.assertEqual(decree.dossier_registry_path(),
                             review.dossier_registry_path())
            self.assertEqual(decree.used_dossier_seqs(initials="JR"), {1, 2})
            self.assertEqual(decree.used_dossier_seqs(initials="AS"), {1})

            saved = json.loads(decree.dossier_registry_path().read_text(
                encoding="utf-8"))["номера"]
            self.assertEqual({(r["initials"], r["seq"]) for r in saved},
                             {("JR", 1), ("JR", 2), ("AS", 1)})

    def test_legacy_registry_rows_are_mapped_from_full_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._store(tmp, gov_modes.MODE_REVIEW)
            path = store.dossier_registry_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"номера": [
                {"seq": 1, "number": "DJA-14122026JR-01"},
                {"seq": 1, "number": "DJA-14122026AS-01"},
            ]}), encoding="utf-8")
            self.assertEqual(store.used_dossier_seqs(initials="JR"), {1})
            self.assertEqual(store.used_dossier_seqs(initials="AS"), {1})
            self.assertEqual(store.next_dossier_seq(initials="JR"), 2)
            self.assertEqual(store.next_dossier_seq(initials="AB"), 1)

    def test_unlabelled_legacy_reservation_is_conservatively_global(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._store(tmp, gov_modes.MODE_REVIEW)
            path = store.dossier_registry_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"номера": [{"seq": 1}]}),
                            encoding="utf-8")
            self.assertEqual(store.used_dossier_seqs(initials="JR"), {1})
            self.assertEqual(store.used_dossier_seqs(initials="AS"), {1})

    def test_release_requires_initials_when_suffix_is_ambiguous(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._store(tmp, gov_modes.MODE_REVIEW)
            store.reserve_dossier_seq(1, "DJA-14122026JR-01", "1")
            store.reserve_dossier_seq(1, "DJA-14122026AS-01", "2")
            self.assertFalse(store.release_dossier_seq(1))
            self.assertTrue(store.release_dossier_seq(1, initials="JR"))
            self.assertEqual(store.used_dossier_seqs(initials="JR"), set())
            self.assertEqual(store.used_dossier_seqs(initials="AS"), {1})

    def test_collected_history_is_counted_only_for_its_initials(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._store(tmp, gov_modes.MODE_REVIEW)
            jr = self._case("1", gov_modes.MODE_REVIEW)
            jr.add_dossier_history({"number": "DJA-13122026JR-02"})
            store.save(jr, force=True)
            other = self._case("2", gov_modes.MODE_DECREE)
            other.add_dossier_history({"number": "DJA-14122026AS-01"})
            decree_store = self._store(tmp, gov_modes.MODE_DECREE)
            decree_store.save(other, force=True)
            self.assertEqual(store.used_dossier_seqs(initials="JR"), {2})
            section_as_used = (store.used_dossier_seqs(initials="AS")
                               | decree_store.used_dossier_seqs(initials="AS"))
            self.assertEqual(section_as_used, {1})


class ClarificationContextTests(unittest.TestCase):
    def _case(self):
        case = gcase.GovCase(number="1", mode=gov_modes.MODE_REVIEW,
                             appeal_raw="Краткое фактическое описание")
        case.numbering = "v66"
        case.doc_base = "0001"
        case.doc_index = {"2.1": 4}
        case.apply_chains([{"letter": "Z", "title": "Проверка",
                            "steps": [{"n": 1, "kind": "query",
                                        "title": "Истребование сведений"},
                                      {"n": 2, "kind": "measure",
                                        "title": "Принятие решения"}]}])
        return case

    def test_clarification_request_carries_assigned_step_number_and_guards(self):
        case = self._case()
        request = gcase.clarify_request(case, "2.1", "Jonathan Raine")
        self.assertIn("НОМЕР ПОСТАНОВЛЕНИЯ: 0001-4", request)
        self.assertIn("назначен клиентом", request)
        self.assertIn("Номер, уже назначенный клиентом, не переспрашивай", request)
        self.assertIn("сохрани это решение дословно", request)
        self.assertIn("Запрос ордера и его авторизация — разные действия", request)
        self.assertNotIn("номер у прокурора НЕ спрашивай", request)

    def test_already_answered_question_is_removed_without_renumbering_new_question(self):
        case = self._case()
        repeated = "Какой номер постановления назначен текущему шагу?"
        response = ("===УТОЧНЕНИЕ ЭТАПА===\n"
                    f"1. {repeated} [тип: свободный ответ]\n"
                    "2. Какой адресат получит материалы после выполнения шага? "
                    "[тип: свободный ответ]\n"
                    "===КОНЕЦ УТОЧНЕНИЯ===")
        first = case.apply_clarify_answer("2.1", response)
        self.assertEqual([q["n"] for q in first["questions"]], [1, 2])
        case.set_clarify_answers("2.1", [{"n": 1, "question": repeated,
                                           "own": "0001-4",
                                           "text": "0001-4"}])
        second = case.apply_clarify_answer("2.1", response)
        self.assertEqual([q["n"] for q in second["questions"]], [2])
        self.assertTrue(second["repeated"])

    def test_question_only_rounds_keep_their_original_numbers(self):
        case = self._case()
        raw = ("===УТОЧНЕНИЕ ЭТАПА===\n"
               "1. Какой адресат получит материалы после выполнения шага? "
               "[тип: свободный ответ]\n"
               "3. Какой срок уже назначен для исполнения? "
               "[тип: свободный ответ]\n"
               "===КОНЕЦ УТОЧНЕНИЯ===")
        row = case.apply_clarify_answer("2.1", raw)
        self.assertEqual([q["n"] for q in row["questions"]], [1, 3])


if __name__ == "__main__":
    unittest.main()
