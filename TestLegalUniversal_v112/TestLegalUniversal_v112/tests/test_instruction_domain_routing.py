import unittest
from pathlib import Path

import gov_instructions
import ib_instructions
import instructions


def names(paths):
    return [Path(path).name for path in paths]


class InstructionDomainRoutingTests(unittest.TestCase):
    def test_government_resolver_owns_only_government_mode_files(self):
        self.assertEqual(names(gov_instructions.paths_for_mode("review")), [
            "evidence_statuses.txt",
            "gov_common.txt",
            "gov_review.txt",
        ])
        self.assertEqual(names(gov_instructions.paths_for_mode("decree")), [
            "evidence_statuses.txt",
            "gov_common.txt",
            "gov_decree.txt",
        ])
        self.assertEqual(gov_instructions.paths_for_mode("ib_review"), [])

    def test_ib_resolver_keeps_its_aliases_and_owns_only_ib_files(self):
        review_names = ["evidence_statuses.txt", "ib_common.txt", "ib_review.txt"]
        for action in (
            "ib_review",
            "ib_appeal",
            "appeal",
            "route_clarification",
            "ogp_referral_request",
            "ogp_transferred",
            "direct_report",
        ):
            with self.subTest(action=action):
                self.assertEqual(names(ib_instructions.paths_for_ib(action)), review_names)

        situation_names = ["evidence_statuses.txt", "ib_common.txt", "ib_decree.txt"]
        for action in ("ib_situation", "ib_decree", "situation", "decree"):
            with self.subTest(action=action):
                self.assertEqual(names(ib_instructions.paths_for_ib(action)), situation_names)

    def test_shared_facade_routes_government_and_ib_to_their_own_resolvers(self):
        expected = {
            "review": ["evidence_statuses.txt", "gov_common.txt", "gov_review.txt"],
            "decree": ["evidence_statuses.txt", "gov_common.txt", "gov_decree.txt"],
            "ib_review": ["evidence_statuses.txt", "ib_common.txt", "ib_review.txt"],
            "ib_situation": ["evidence_statuses.txt", "ib_common.txt", "ib_decree.txt"],
        }
        for mode, files in expected.items():
            with self.subTest(mode=mode):
                self.assertEqual(names(instructions.paths_for_mode(mode)), files)

        self.assertEqual(names(instructions.paths_for_record({
            "document_kind": "gov",
            "mode": "review",
        })), expected["review"])
        self.assertEqual(names(instructions.paths_for_record({
            "document_kind": "ib",
            "mode": "ib_situation",
        })), expected["ib_situation"])
        self.assertEqual(names(instructions.paths_for_record({
            "document_kind": "ib",
            "action": "direct_report",
        })), expected["ib_review"])
        self.assertEqual(instructions.paths_for_record({
            "document_kind": "gov",
        }), [])

    def test_iad_id_and_citizen_ogp_routes_remain_separate_and_unchanged(self):
        self.assertEqual(names(instructions.paths_for_action("iad", "LSPD")), [
            "iad_common.txt",
            "iad_lspd.txt",
        ])
        self.assertEqual(names(instructions.paths_for_action("id", "FIB")), [
            "iad_common.txt",
            "id_fib.txt",
        ])
        self.assertEqual(names(instructions.paths_for_action("appeal_ogp")), [
            "ogp_appeal.txt",
        ])
        self.assertEqual(names(instructions.paths_for_record({
            "document_kind": "ib",
            "action": "ogp_referral_request",
        })), ["evidence_statuses.txt", "ib_common.txt", "ib_review.txt"])
        self.assertEqual(names(instructions.paths_for_record({
            "document_kind": "appeal_ogp",
            "action": "ogp_appeal",
        })), ["ogp_appeal.txt"])

        all_runtime_names = {
            Path(path).name
            for paths in (
                instructions.paths_for_action("iad", "LSPD"),
                instructions.paths_for_action("id", "FIB"),
                instructions.paths_for_action("appeal_ogp"),
                gov_instructions.paths_for_mode("review"),
                ib_instructions.paths_for_ib("ib_review"),
            )
            for path in paths
        }
        self.assertNotIn("instruction_standard.txt", all_runtime_names)


if __name__ == "__main__":
    unittest.main()
