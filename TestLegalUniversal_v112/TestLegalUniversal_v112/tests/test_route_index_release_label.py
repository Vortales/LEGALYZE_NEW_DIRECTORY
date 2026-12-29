import unittest

import build_route_index


class RouteIndexReleaseLabelTests(unittest.TestCase):
    def test_generated_indexes_use_this_release_directory(self):
        release = build_route_index.ROOT.name.removeprefix("TestLegalUniversal_")
        expected = f"TestLegalUniversal {release}"

        index, markdown = build_route_index.build()

        self.assertEqual(index["release"], expected)
        self.assertIn(f"# Route index — {expected}", markdown)


if __name__ == "__main__":
    unittest.main()
