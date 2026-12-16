import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts"))

from sync_prs import format_pr_table, is_external_pr, replace_marker_block


class TestSyncPrs(unittest.TestCase):
    def test_is_external_pr_filters_personal_repos(self):
        self.assertFalse(is_external_pr({"repository": {"nameWithOwner": "Ppp2048/Voyant"}}))
        self.assertFalse(is_external_pr({"repository": {"nameWithOwner": "ppp2048/ppp2048"}}))
        self.assertTrue(is_external_pr({"repository": {"nameWithOwner": "comet-ml/opik"}}))

    def test_format_pr_table_collapses_after_top_k(self):
        sample = [
            {
                "repository": {"nameWithOwner": f"org/repo-{i}"},
                "title": f"fix: case {i} | edge",
                "url": f"https://github.com/org/repo-{i}/pull/{i}",
                "createdAt": "2026-12-15T00:00:00Z",
                "number": i,
                "isDraft": i == 6,
            }
            for i in range(1, 8)
        ]
        rendered = format_pr_table(sample, kind="open", top_k=5)
        self.assertIn("<details>", rendered)
        self.assertIn("Expand 2 Additional Open PRs", rendered)
        self.assertIn("case 1 \\| edge", rendered)
        self.assertIn('alt="Draft"', rendered)

    def test_replace_marker_block(self):
        doc = "before\n<!-- TEST_START -->\nold\n<!-- TEST_END -->\nafter"
        updated, found = replace_marker_block(doc, "TEST", "new content")
        self.assertTrue(found)
        self.assertIn("new content", updated)
        self.assertNotIn("old", updated)


if __name__ == "__main__":
    unittest.main()
