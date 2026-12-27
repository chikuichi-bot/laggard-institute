#!/usr/bin/env python3
import unittest

from jules_nightly_bugcheck import extract_review, finding_headline, has_finding


class NightlyBugcheckTest(unittest.TestCase):
    def test_extract_review_keeps_claude_text(self):
        raw = "指摘なし\n"
        self.assertEqual(extract_review(raw), "指摘なし")

    def test_exact_clean_verdict_is_not_a_finding(self):
        self.assertFalse(has_finding("指摘なし"))
        self.assertFalse(has_finding("指摘なし。"))

    def test_negated_clean_phrase_is_a_finding(self):
        review = (
            "指摘なし、とは言い切れません。diff だけで確認できる範囲では、次の2点が気になります。\n"
            "1. foucault.js の描画状態の漏れ"
        )
        self.assertTrue(has_finding(review))
        self.assertTrue(has_finding("問題なし、とは言い切れません。境界条件が残っています。"))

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
