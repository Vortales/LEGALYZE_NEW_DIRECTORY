from __future__ import annotations

import unittest

import documents_menu as menu


class UniversalCaseRouteTests(unittest.TestCase):
    def test_universal_case_is_available_from_government_and_fib(self):
        by_key = {row["key"]: row for row in menu.organizations()}
        for section in ("government", "fib"):
            with self.subTest(section=section):
                actions = {row["action"] for row in by_key[section]["documents"]}
                self.assertIn(menu.ACTION_UNIVERSAL_CASE, actions)


if __name__ == "__main__":
    unittest.main()
