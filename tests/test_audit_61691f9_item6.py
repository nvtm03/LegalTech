"""Red->green tests for audit item 6 (61691f9): external document/statute refs in annotate_open_question_refs."""
import unittest

from product_review import annotate_open_question_refs


class AuditItem6OpenQuestionRefsTests(unittest.TestCase):
    def _base_result(self, missing_fact, quote="Спорный пункт договора.", heading="1. Общие положения."):
        return {
            "blocks": [
                {"id": "b001", "start": 0, "end": len(heading), "text": heading},
                {"id": "b002", "start": len(heading) + 2, "end": len(heading) + 70, "text": "2. Предмет договора.\n4.4. Порядок расчётов между сторонами."},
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

    def test_attachment_other_contract_and_tz_refs_are_not_resolved(self):
        for fact in (
            "Указанный п. 4.4 Приложения № 2 не представлен в предоставленном тексте.",
            "Указанный п. 4.4 договора аренды № 7 не представлен в предоставленном тексте.",
            "Указанный п. 4.4 Технического задания не представлен в предоставленном тексте.",
            "Указанный п. 4.4 Правил не представлен в предоставленном тексте.",
        ):
            with self.subTest(fact=fact):
                result = self._base_result(fact, heading="ДОГОВОР оказания услуг\n1. Общие положения.")
                annotate_open_question_refs(result)
                q = result["open_questions"][0]
                self.assertNotIn("resolved_block_ids", q)
                self.assertFalse(q.get("internal_clause_present", False))

    def test_rules_ref_inside_rules_and_bare_ref_are_resolved(self):
        for heading, fact in (
            ("ПРАВИЛА оказания услуг\n1. Общие положения.", "Указанный п. 4.4 Правил не представлен в предоставленном тексте."),
            ("ДОГОВОР оказания услуг\n1. Общие положения.", "Указанный п. 4.4 не представлен в предоставленном тексте."),
        ):
            with self.subTest(heading=heading, fact=fact):
                result = self._base_result(fact, heading=heading)
                annotate_open_question_refs(result)
                q = result["open_questions"][0]
                self.assertEqual(q.get("resolved_block_ids"), ["b002"])
                self.assertTrue(q.get("internal_clause_present"))


if __name__ == "__main__":
    unittest.main()
