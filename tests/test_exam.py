"""The published exam figures must follow from the stored answers and the untouched key."""
import json
import unittest

from scripts import evaluate_exam as exam


class ExamTests(unittest.TestCase):
    def test_key_and_documents_match_checksum(self):
        self.assertEqual(exam.key_checksum(), (exam.EXAM / "key.sha256").read_text().strip())

    def test_scores_recomputed_from_stored_answers(self):
        groups = exam.summarize()["groups"]
        expected = {"known_before": (62, 69, 45, 48, 11, 21, 6, 18), "known_after": (42, 46, 31, 32, 10, 14, 2, 12),
                    "new": (19, 24, 16, 18, 11, 18, 7, 6)}
        names = ("risks", "risks_total", "important", "important_total", "contradictions", "contradictions_total", "extra", "runs")
        for group, values in expected.items():
            self.assertEqual(tuple(groups[group][name] for name in names), values)
            self.assertEqual(groups[group]["false_alarms"], 0)

    def test_quote_from_another_clause_is_not_a_hit(self):
        key = {"risks": {"1.1": "x"}, "high": [], "contr": {"1.1|1.2": "x"}, "soft": [], "traps": ["1.2"]}
        text = "1.1. Первый пункт.\n1.2. Второй пункт."
        run = {"risks": [{"quote": "Второй пункт"}],
               "contradictions": [{"left_quote": "Первый", "right_quote": "Первый"}]}
        score = exam.score_run(run, key, text)
        self.assertEqual((score["risks"], score["false_alarms"], score["contradictions"], score["extra"]), (0, 1, 0, 1))

    def test_stored_answers_have_no_service_identifiers(self):
        raw = json.dumps(json.loads(exam.RUNS.read_text(encoding="utf-8")))
        for word in ("job_id", "attempt_id", "/private/tmp/", "/Users/"):
            self.assertNotIn(word, raw)


if __name__ == "__main__":
    unittest.main()
