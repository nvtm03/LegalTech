"""Additional adversarial cases for the product checks."""
import json
import unittest

import pipeline as pl
from tests.test_recheck_context import fake


class PaymentConflictTests(unittest.TestCase):
    def test_shorter_extraction_cannot_replace_the_original_evidence(self):
        left = "Заказчик перечисляет всю сумму в течение пяти дней после приёмки."
        right = "Заказчик перечисляет всю сумму до начала оказания услуг."
        text = f"1. {left}\n\n2. {right}"
        edge = dict(left_id="b001", right_id="b002", kind="contradiction", left_quote=left,
                    right_quote=right, explanation="Разные сроки оплаты.")
        initial = pl.analyze_document(text, "service_contract", client=fake([], [edge]),
                                      variant="methodology", segmentation="paragraphs", check_relations=True)
        initial["verification_summary"]["semantic_reviews"] = []
        initial["risk_candidates"] = []
        seen = []

        def client(prompt, schema, **options):
            if schema == pl.SEMANTIC_SCHEMA:
                reviews = []
                for item in json.loads(prompt):
                    seen.append(item["left_quote"])
                    reviews.append(dict(id=item["id"], same_party=True, same_subject=True,
                                        incompatible=item["left_quote"] == left, no_exception=True,
                                        reason="Сверка сроков оплаты"))
                return dict(reviews=reviews), {}
            if "conflicts" in schema["properties"]:
                return dict(conflicts=[]), {}
            return fake([], [dict(edge, left_quote="Заказчик перечисляет всю сумму")])(prompt, schema)

        result, updated, history = pl.edit_block_and_recheck(
            initial, text, "b001", "1. " + left + " Уведомление по почте.", client=client)
        self.assertEqual(history["contradictions_after"], 1)
        self.assertEqual(seen, [left])
        saved = result["relations"][0]
        self.assertEqual(updated[saved["left_start"]:saved["left_end"]], left)
