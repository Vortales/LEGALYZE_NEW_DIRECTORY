"""Coverage for the complete Government intake keyword contract (v113)."""
from __future__ import annotations

import unittest

import ogp_chain
import postanovlenie_prokuror_data as gov_docs


class IntakeKeywordCoverageTests(unittest.TestCase):
    def test_every_declared_keyword_round_trips_into_document_model(self):
        values = {
            key: f"value_{index:02d}"
            for index, key in enumerate(gov_docs.INTAKE_KEYWORD_KEYS, start=1)
        }
        # These two fields are normalized as paired name/identifier values.
        values["applicant_name"] = "Иванов Иван"
        values["applicant_id"] = "12345"
        values["subject_name"] = "Петров Пётр"
        values["subject_id"] = "67890"
        lines = ["===ПРОВЕРКА ОБРАЩЕНИЯ===", "Состояние: Принято"]
        for key in gov_docs.INTAKE_KEYWORD_KEYS:
            alias = next(
                name for name, target in gov_docs._INTAKE_KEY_ALIASES.items()
                if target == key
            )
            lines.append(f"{alias}: {values[key]}")
        lines.append("===КОНЕЦ ПРОВЕРКИ===")

        parsed = gov_docs.parse_intake_answer("\n".join(lines))
        self.assertTrue(parsed["ok"])
        self.assertEqual(set(parsed["keywords"]), set(gov_docs.INTAKE_KEYWORD_KEYS))
        self.assertEqual(parsed["keywords"], values)

        document = gov_docs.PostanovlenieProkurora()
        document.apply_keywords(parsed["keywords"])
        for key, value in values.items():
            self.assertEqual(document.get(key), value, key)

    def test_each_declared_keyword_alias_is_recognized_individually(self):
        keyword_keys = set(gov_docs.INTAKE_KEYWORD_KEYS)
        aliases = [
            (name, target)
            for name, target in gov_docs._INTAKE_KEY_ALIASES.items()
            if target in keyword_keys
        ]
        self.assertTrue(aliases)
        for index, (alias, target) in enumerate(aliases, start=1):
            with self.subTest(alias=alias, target=target):
                value = f"alias_value_{index:02d}"
                answer = (
                    "===ПРОВЕРКА ОБРАЩЕНИЯ===\n"
                    "Состояние: Принято\n"
                    f"{alias}: {value}\n"
                    "===КОНЕЦ ПРОВЕРКИ==="
                )
                parsed = gov_docs.parse_intake_answer(answer)
                self.assertTrue(parsed["ok"])
                self.assertEqual(parsed["keywords"].get(target), value)

    def test_unknown_or_incomplete_intake_does_not_invent_fields(self):
        parsed = gov_docs.parse_intake_answer(
            "===ПРОВЕРКА ОБРАЩЕНИЯ===\n"
            "Незнакомое поле: значение\n"
            "===КОНЕЦ ПРОВЕРКИ==="
        )
        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed["keywords"], {})

    def test_keyword_fields_and_alias_contract_stay_in_sync(self):
        declared = set(gov_docs.INTAKE_KEYWORD_KEYS)
        mapped = {
            target for target in gov_docs._INTAKE_KEY_ALIASES.values()
            if target in declared
        }
        self.assertEqual(mapped, declared)
        self.assertEqual(set(gov_docs.GOV_KEYWORD_FIELDS), declared)
        self.assertEqual(set(gov_docs.GOV_KEYWORD_FIELDS.values()), declared)

    def test_every_document_keyword_alias_normalizes_to_its_target_field(self):
        for alias, target in gov_docs.GOV_ALIASES.items():
            with self.subTest(alias=alias):
                self.assertEqual(gov_docs._normalize_gov_key(alias), target)
        for key, _form, label in gov_docs.GOV_FIELDS:
            with self.subTest(form_label=label):
                self.assertEqual(gov_docs._normalize_gov_key(label), key)

    def test_enough_information_marker_closes_only_an_empty_question_round(self):
        marker = ogp_chain._CLARIFY_ENOUGH_MARKER
        block = ogp_chain.CLARIFY_START + "\n" + marker + "\n" + ogp_chain.CLARIFY_END
        self.assertTrue(ogp_chain.clarify_enough(block))
        self.assertTrue(ogp_chain.clarify_enough(block.replace(marker, marker + ".")))

        question_block = (
            ogp_chain.CLARIFY_START + "\n"
            "1. Какова дата события?\n" + marker + "\n"
            + ogp_chain.CLARIFY_END
        )
        self.assertFalse(ogp_chain.clarify_enough(question_block))
        self.assertFalse(ogp_chain.clarify_enough(
            block.replace(marker, marker + " Дополнительный текст")))
        self.assertFalse(ogp_chain.clarify_enough("Сведений достаточно"))
        self.assertFalse(ogp_chain.clarify_enough(
            "Дополнительные сведения не требуются"))


if __name__ == "__main__":
    unittest.main()
