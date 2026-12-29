import unittest
from pathlib import Path

import instructions


class InstructionInheritanceTests(unittest.TestCase):
    def test_iad_id_profiles_share_common_rules_but_keep_only_own_route(self):
        expected = {
            "LSPD": "iad_lspd.txt",
            "LSCSD": "iad_sheriff.txt",
            "FIB": "id_fib.txt",
        }
        for department, own_file in expected.items():
            with self.subTest(department=department):
                names = [Path(path).name
                         for path in instructions.paths_for_action("iad", department)]
                self.assertEqual(names, ["iad_common.txt", own_file])
                self.assertNotIn("instruction_standard.txt", names)
                self.assertNotIn("iad_sheriff.txt" if department != "LSCSD" else "iad_lspd.txt",
                                 names)

    def test_each_runtime_family_common_instruction_has_content_preserving_cleanup(self):
        names = ("iad_common.txt", "gov_common.txt", "ib_common.txt", "ogp_appeal.txt")
        base = Path(__file__).resolve().parents[1] / "data" / "instructions"
        for name in names:
            with self.subTest(instruction=name):
                text = (base / name).read_text(encoding="utf-8")
                lower = text.lower()
                self.assertTrue(
                    "не меняя" in lower or "не меняй" in lower,
                    f"{name} must state that cleanup does not change content",
                )
                self.assertIn("значим", lower)

    def test_document_standard_remains_editorial_not_a_runtime_attachment(self):
        runtime_names = [Path(path).name for path in instructions.paths_for_action("iad", "LSPD")]
        self.assertNotIn("instruction_standard.txt", runtime_names)
        self.assertIn("iad_common.txt", runtime_names)


if __name__ == "__main__":
    unittest.main()
