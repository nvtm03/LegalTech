"""Red->green tests for audit item 4 (61691f9): inline carve-outs do not remove risk or mark partial."""
import unittest

import product_review as pr


class AuditItem4InlineCarveoutTests(unittest.TestCase):
    def _run_remove_with_inline(self, quote, evidence):
        result = {
            "blocks": [{"id": "b001", "start": 0, "end": len(quote), "text": quote}],
            "risks": [
                {
                    "block_id": "b001",
                    "criterion_id": "liability_intentional_excluded",
                    "severity": "high",
                    "source": "llm",
                    "quote": quote,
                    "quote_start": 0,
                    "quote_end": len(quote),
                    "reason": "Исключение ответственности или односторонняя оговорка.",
                }
            ],
            "risk_counts": {"low": 0, "medium": 0, "high": 1, "critical": 0},
            "open_questions": [],
            "calls": [],
        }

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "remove",
                            "reason": "Внутри цитаты присутствует оговорка.",
                            "evidence": evidence,
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        return result

    def test_statutory_boilerplate_inline_carveout_retains_risk_without_partial(self):
        quote = (
            "В случае спора дело передаётся в суд по месту нахождения Исполнителя, "
            "если иное не предусмотрено законом."
        )
        carveout = "если иное не предусмотрено законом"
        result = self._run_remove_with_inline(quote, carveout)
        self.assertEqual(len(result["risks"]), 1)
        self.assertFalse(result.get("partial", False))
        kept = result["risks"][0]
        self.assertEqual(kept["context_review"], "keep")
        self.assertEqual(kept["context_status"], "inline_caveat")
        self.assertTrue(kept.get("context_note"))

    def test_unilateral_exception_inline_carveout_retains_risk_without_partial(self):
        quote = (
            "Исполнитель не возмещает убытки Заказчика, "
            "за исключением случаев, определяемых Исполнителем."
        )
        carveout = "за исключением случаев, определяемых Исполнителем"
        result = self._run_remove_with_inline(quote, carveout)
        self.assertEqual(len(result["risks"]), 1)
        self.assertFalse(result.get("partial", False))
        kept = result["risks"][0]
        self.assertEqual(kept["context_review"], "keep")
        self.assertEqual(kept["context_status"], "inline_caveat")
        self.assertTrue(kept.get("context_note"))


if __name__ == "__main__":
    unittest.main()
