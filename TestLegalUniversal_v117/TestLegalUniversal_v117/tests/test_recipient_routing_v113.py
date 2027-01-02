import unittest

import recipient_routing


class RecipientRoutingV113Tests(unittest.TestCase):
    BASIS = {"source": "ЗБ.pdf", "citation": "Статья 12, часть 2",
             "rule": "Передачу допускает подтверждённое правило"}

    def test_unlisted_recipient_can_pass_only_with_family_route_and_conflict_checks(self):
        result = recipient_routing.evaluate_recipient(
            family="government", route="complaint-review",
            recipient="Новое подразделение специального надзора",
            legal_basis=self.BASIS,
            competence_family="government", competence_route="complaint-review",
            competence_confirmed=True, conflict_checked=True,
            challenged_party="Департамент расследований")
        self.assertTrue(result["allowed"])
        self.assertEqual(result["recipient"],
                         "Новое подразделение специального надзора")
        self.assertFalse(result["handoff_recorded"])

    def test_no_default_to_ib_or_route_substitution_when_competence_missing(self):
        result = recipient_routing.evaluate_recipient(
            family="government", route="complaint-review",
            recipient="Предложенный адресат", legal_basis=self.BASIS,
            competence_family="ib", competence_route="complaint-review",
            competence_confirmed=True, conflict_checked=True)
        self.assertFalse(result["allowed"])
        self.assertEqual(result["recipient"], "Предложенный адресат")
        self.assertIn("family_specific_competence", result["missing"])

    def test_conflicted_target_is_blocked_and_never_redirected(self):
        result = recipient_routing.evaluate_recipient(
            family="ib", route="independent-review",
            recipient="Unit Alpha", legal_basis=self.BASIS,
            competence_family="ib", competence_route="independent-review",
            competence_confirmed=True, conflict_checked=True,
            challenged_party="Unit Alpha")
        self.assertFalse(result["allowed"])
        self.assertEqual(result["status"], "blocked_conflict")
        self.assertEqual(result["recipient"], "Unit Alpha")

    def test_missing_recipient_or_conflict_check_stays_in_clarification(self):
        result = recipient_routing.evaluate_recipient(
            family="government", route="complaint-review", recipient="",
            legal_basis=self.BASIS, competence_family="government",
            competence_route="complaint-review", competence_confirmed=True)
        self.assertFalse(result["allowed"])
        self.assertEqual(result["reason"], "recipient_not_identified")


if __name__ == "__main__":
    unittest.main()
