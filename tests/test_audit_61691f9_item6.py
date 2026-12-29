"""Red->green tests for audit item 6 (61691f9): external document/statute refs in annotate_open_question_refs."""
import unittest

from product_review import annotate_open_question_refs


class AuditItem6OpenQuestionRefsTests(unittest.TestCase):
    def _base_result(self, missing_fact, quote="Спорный пункт договора."):
        return {
            "blocks": [
                {"id": "b001", "start": 0, "end": 20, "text": "1. Общие положения."},
                {"id": "b002", "start": 22, "end": 90, "text": "2. Предмет договора.\n4.4. Порядок расчётов между сторонами."},
            ],
            "open_questions": [
                {
                    "block_id": "b001",
                    "quote": quote,
                    "missing_fact": missing_fact,
                }
            ],
        }

    def test_external_reglament_ref_is_not_resolved_to_current_contract(self):
        result = self._base_result("Указанный п. 4.4 Регламента не представлен в предоставленном тексте.")
        annotate_open_question_refs(result)
        q = result["open_questions"][0]
        self.assertNotIn("resolved_block_ids", q)
        self.assertFalse(q.get("internal_clause_present", False))

    def test_external_reglament_ref_with_trailing_dot_is_not_resolved(self):
        result = self._base_result("Указанный п. 4.4. Регламента не представлен в предоставленном тексте.")
        annotate_open_question_refs(result)
        q = result["open_questions"][0]
        self.assertNotIn("resolved_block_ids", q)
        self.assertFalse(q.get("internal_clause_present", False))

    def test_external_law_article_ref_is_not_resolved_to_current_contract(self):
        result = self._base_result("Указанный п. 2 ст. 10 Закона не представлен в предоставленном тексте.")
        annotate_open_question_refs(result)
        q = result["open_questions"][0]
        self.assertNotIn("resolved_block_ids", q)
        self.assertFalse(q.get("internal_clause_present", False))

    def test_internal_contract_ref_is_still_resolved(self):
        result = self._base_result("Указанный п. 4.4 настоящего Договора не представлен в предоставленном тексте.")
        annotate_open_question_refs(result)
        q = result["open_questions"][0]
        self.assertEqual(q.get("resolved_block_ids"), ["b002"])
        self.assertTrue(q.get("internal_clause_present"))


if __name__ == "__main__":
    unittest.main()
