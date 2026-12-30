from __future__ import annotations

from datetime import datetime
import tempfile
import unittest

import universal_case as uc


class UniversalCaseModelTests(unittest.TestCase):
    def _case_with_positions(self):
        case = uc.UniversalCase(case_id="universal-001", title="Одна ситуация",
                                source_text="Исходное обращение/ситуация")
        person = case.add_person(name="Петров Пётр", person_id_value="12345",
                                 role="проверяемое лицо")
        criminal = case.add_track(person["id"], uc.TRACK_CRIMINAL)
        administrative = case.add_track(person["id"], uc.TRACK_ADMINISTRATIVE)
        crime = case.add_position(person["id"], criminal["id"],
                                  article="ст. 17.3 УК", episode="эпизод A",
                                  qualification=uc.QUALIFICATION_POSSIBLE,
                                  facts=["Заявленное действие"], evidence=[])
        admin = case.add_position(person["id"], administrative["id"],
                                  article="ст. 5.1 АК", episode="эпизод B",
                                  qualification=uc.QUALIFICATION_POSSIBLE)
        return case, person, criminal, administrative, crime, admin

    def test_people_and_criminal_administrative_tracks_are_separate(self):
        case, person, criminal, administrative, crime, admin = self._case_with_positions()
        self.assertEqual(criminal["type"], uc.TRACK_CRIMINAL)
        self.assertEqual(administrative["type"], uc.TRACK_ADMINISTRATIVE)
        self.assertEqual(crime["qualification"], uc.QUALIFICATION_POSSIBLE)
        self.assertNotEqual(criminal["id"], administrative["id"])

        case.resolve_position(person["id"], criminal["id"], crime["id"],
                              outcome="Не подтверждено")
        self.assertFalse(case.person_complete(person["id"]))
        self.assertFalse(case.can_form_final_dja())
        case.resolve_position(person["id"], administrative["id"], admin["id"],
                              outcome="Передать в отдельный административный итог")
        self.assertTrue(case.person_complete(person["id"]))
        self.assertTrue(case.can_form_final_dja())

    def test_all_people_must_finish_all_positions_before_final_case(self):
        case, person, criminal, administrative, crime, admin = self._case_with_positions()
        other = case.add_person(name="Сидоров Сидор", role="свидетель/участник")
        other_track = case.add_track(other["id"], uc.TRACK_ADMINISTRATIVE)
        other_position = case.add_position(other["id"], other_track["id"],
                                           article="ст. 2 ЭК",
                                           qualification=uc.QUALIFICATION_POSSIBLE)
        case.resolve_position(person["id"], criminal["id"], crime["id"], outcome="A")
        case.resolve_position(person["id"], administrative["id"], admin["id"], outcome="B")
        self.assertFalse(case.can_form_final_dja())
        case.resolve_position(other["id"], other_track["id"], other_position["id"],
                              outcome="C")
        self.assertTrue(case.can_form_final_dja())
        request = case.final_dja_request()
        self.assertIn("Петров Пётр", request)
        self.assertIn("Сидоров Сидор", request)

    def test_intermediate_document_is_scoped_to_selected_people(self):
        case = uc.UniversalCase(case_id="intermediate")
        first = case.add_person(name="Лицо один")
        second = case.add_person(name="Лицо два")
        doc = case.add_intermediate_document(
            person_ids=[first["id"]], document_type="постановление",
            title="Промежуточное решение", body="Текст только по первому лицу")
        self.assertEqual(doc["person_ids"], [first["id"]])
        self.assertNotIn(second["id"], doc["person_ids"])
        with self.assertRaises(ValueError):
            case.add_intermediate_document(person_ids=[], document_type="x",
                                           title="x", body="x")

    def test_empty_track_requires_explicit_resolution(self):
        case = uc.UniversalCase(case_id="empty-track")
        person = case.add_person(name="Иванов Иван")
        track = case.add_track(person["id"], uc.TRACK_CRIMINAL)
        self.assertFalse(case.person_complete(person["id"]))
        with self.assertRaises(ValueError):
            case.resolve_empty_track(person["id"], track["id"], outcome="")
        case.resolve_empty_track(person["id"], track["id"],
                                 outcome="Состав по данному производству не установлен")
        self.assertTrue(case.person_complete(person["id"]))

    def test_later_fact_revision_is_current_and_history_is_retained(self):
        case = uc.UniversalCase(case_id="facts")
        case.add_fact_revision(fact_key="event_time", value="09:00", status="reported",
                               source="Обращение.txt")
        case.add_fact_revision(fact_key="event_time", value="09:30", status="confirmed",
                               source="Протокол.pdf", note="Уточнение заменило раннее время")
        self.assertEqual(len(case.facts), 2)
        self.assertEqual(case.current_fact("event_time")["value"], "09:30")
        self.assertEqual([row["value"] for row in case.current_facts()], ["09:30"])
        person = case.add_person(name="Петров Пётр")
        track = case.add_track(person["id"], uc.TRACK_CRIMINAL)
        position = case.add_position(person["id"], track["id"], article="ст. 1 УК",
                                     episode="эпизод", qualification=uc.QUALIFICATION_POSSIBLE)
        case.resolve_position(person["id"], track["id"], position["id"], outcome="Исход")
        request = case.final_dja_request()
        self.assertIn("09:30", request)
        self.assertNotIn("09:00", request)

    def test_new_conflicting_fact_reopens_resolved_positions_with_history(self):
        case = uc.UniversalCase(case_id="reopen-on-fact")
        person = case.add_person(name="Петров Пётр")
        track = case.add_track(person["id"], uc.TRACK_CRIMINAL)
        position = case.add_position(person["id"], track["id"], article="ст. 1 УК",
                                     episode="эпизод", qualification=uc.QUALIFICATION_POSSIBLE)
        case.add_fact_revision(fact_key="event_time", value="09:00", status="reported",
                               source="Первичный ввод")
        case.resolve_position(person["id"], track["id"], position["id"], outcome="Исход по 09:00")
        case.add_fact_revision(fact_key="event_time", value="09:30", status="confirmed",
                               source="Протокол")
        current = case.position(person["id"], track["id"], position["id"])
        self.assertEqual(current["status"], uc.POSITION_OPEN)
        self.assertEqual(current["outcome"], "")
        self.assertEqual(current["resolution_history"][0]["outcome"], "Исход по 09:00")
        self.assertFalse(case.can_form_final_dja())

    def test_dja_series_is_continuous_across_dates_and_track_types(self):
        date_one = datetime(2026, 12, 30, 10, 0)
        date_two = datetime(2027, 1, 1, 9, 0)
        with tempfile.TemporaryDirectory() as root:
            registry = uc.DJASequenceRegistry(root)
            self.assertEqual(registry.reserve(initials="MN", case_id="one",
                                              formed_at=date_one),
                             "DJA-301226MN-01")
            self.assertEqual(registry.reserve(initials="MN", case_id="two",
                                              formed_at=date_two),
                             "DJA-010127MN-02")
            self.assertEqual(registry.reserve(initials="MN", case_id="two",
                                              formed_at=date_two),
                             "DJA-010127MN-02")
            self.assertEqual(registry.reserve(initials="AB", case_id="three",
                                              formed_at=date_two),
                             "DJA-010127AB-01")

    def test_as_decision_is_gated_by_final_dja_and_exact_document_number(self):
        case, person, criminal, administrative, crime, admin = self._case_with_positions()
        with self.assertRaises(ValueError):
            case.record_as_decision("required", source_document_number="DJA-301226MN-01")
        case.resolve_position(person["id"], criminal["id"], crime["id"], outcome="A")
        case.resolve_position(person["id"], administrative["id"], admin["id"], outcome="B")
        formed = datetime(2026, 12, 30, 10, 0)
        with tempfile.TemporaryDirectory() as root:
            number = uc.DJASequenceRegistry(root).reserve(
                initials="MN", case_id=case.case_id, formed_at=formed)
        case.accept_final_dja(number=number, body="Финальный текст DJA", formed_at=formed)
        with self.assertRaises(ValueError):
            case.record_as_decision("required", source_document_number="DJA-301226MN-02")
        self.assertEqual(case.record_as_decision(
            "required", source_document_number=number)["decision"], "required")
        case.close(reason="Все производства по участникам разрешены")
        self.assertEqual(case.status, uc.CASE_CLOSED)

    def test_origin_lookup_scopes_overlapping_case_numbers_by_mode(self):
        with tempfile.TemporaryDirectory() as root:
            store = uc.UniversalCaseStore(root)
            government = store.create(
                title="Gov", origin_case_id="0001", origin_document_id="G-1",
                origin_mode="decree")
            ib = store.create(
                title="IB", origin_case_id="0001", origin_document_id="I-1",
                origin_mode="ib_situation")
            self.assertEqual(store.find_by_origin(
                origin_case_id="0001", origin_mode="decree").case_id,
                government.case_id)
            self.assertEqual(store.find_by_origin(
                origin_case_id="0001", origin_mode="ib_situation").case_id,
                ib.case_id)
            self.assertIsNone(store.find_by_origin(
                origin_case_id="0001", origin_mode="ib_review"))

    def test_case_store_round_trips_only_universal_schema(self):
        with tempfile.TemporaryDirectory() as root:
            store = uc.UniversalCaseStore(root)
            created = store.create(
                title="Обращение", source_kind="appeal", source_text="Текст обращения",
                origin_case_id="GOV-42", origin_document_id="DOC-7", origin_mode="appeal")
            person = created.add_person(name="Имя Фамилия")
            store.save(created)
            loaded = store.load(created.case_id)
        self.assertEqual(loaded.title, "Обращение")
        self.assertEqual(loaded.origin_case_id, "GOV-42")
        self.assertEqual(loaded.origin_document_id, "DOC-7")
        self.assertEqual(loaded.origin_mode, "appeal")
        self.assertEqual(loaded.source_text, "Текст обращения")
        self.assertEqual(loaded.persons[0]["id"], person["id"])
        self.assertEqual(len(loaded.persons), 1)


if __name__ == "__main__":
    unittest.main()
