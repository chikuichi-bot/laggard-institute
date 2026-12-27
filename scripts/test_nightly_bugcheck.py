#!/usr/bin/env python3
import unittest

from jules_nightly_bugcheck import extract_review, finding_headline, has_finding


class NightlyBugcheckTest(unittest.TestCase):
    def test_extract_review_keeps_last_codex_block(self):
        raw = "noise\ncodex\nThe drag monitor captures button gestures.\n\n- [P2] Restrict dragging\n"
        self.assertIn("drag monitor", extract_review(raw))

    def test_no_finding_when_review_says_none(self):
        review = "The change is coherent, with no actionable regressions identified."
        self.assertFalse(has_finding(review))
        self.assertEqual(finding_headline(review), review)

    def test_finding_when_review_reports_a_bug(self):
        review = "The fallback window-drag monitor captures gestures that begin on interactive controls."
        self.assertTrue(has_finding(review))

    def test_clean_review_phrases_are_not_findings(self):
        self.assertFalse(has_finding("No findings."))
        self.assertFalse(has_finding('{"findings": []}'))
        self.assertFalse(has_finding(
            "The changes update the visuals without introducing an identifiable functional regression."
        ))


if __name__ == "__main__":
    unittest.main()
