import unittest
from datetime import date

import config
from trial_gate import block_text, expiry_date, parse_release_date, trial_settings, verdict


class ReleaseTrialConfigurationTests(unittest.TestCase):
    def test_trial_runs_fourteen_days_from_december_27(self):
        self.assertEqual(config.CURRENT_VERSION, "2.51.18")
        self.assertEqual(trial_settings(), ("2026-12-27", 14))
        release = parse_release_date()
        self.assertEqual(expiry_date(release, 14), date(2027, 1, 10))
        self.assertTrue(verdict(date(2027, 1, 10), release, 14)["allowed"])
        expired = verdict(date(2027, 1, 11), release, 14)
        self.assertEqual(expired["reason"], "expired")
        self.assertIn("14-дневный", block_text(expired)[1])


if __name__ == "__main__":
    unittest.main()
