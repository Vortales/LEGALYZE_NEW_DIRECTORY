import unittest
from datetime import date

import config
from trial_gate import expiry_date, parse_release_date, trial_settings, verdict


class ReleaseTrialConfigurationTests(unittest.TestCase):
    def test_release_uses_github_date_and_two_week_window(self):
        self.assertEqual(config.CURRENT_VERSION, "2.51.17")
        self.assertEqual(trial_settings(), ("2026-12-11", 14))
        release = parse_release_date()
        self.assertEqual(expiry_date(release, 14), date(2026, 12, 25))
        self.assertTrue(verdict(date(2026, 12, 25), release, 14)["allowed"])
        self.assertEqual(
            verdict(date(2026, 12, 26), release, 14)["reason"],
            "expired",
        )


if __name__ == "__main__":
    unittest.main()
