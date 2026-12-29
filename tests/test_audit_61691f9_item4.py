"""Red->green tests for empty boilerplate/unilateral carve-outs vs real substantive exceptions."""
import unittest

import product_review as pr


class AuditItem4InlineCarveoutTests(unittest.TestCase):
    def _run_remove(self, block_text, quote, evidence):
        q_start = block_text.index(quote)
        result = {
            "blocks": [{"id": "b001", "start": 0, "end": len(block_text), "text": block_text}],
            "risks": [
                {
                    "block_id": "b001",
                    "criterion_id": "liability_intentional_excluded",
                    "severity": "high",
                    "source": "llm",
                    "quote": quote,
                    "quote_start": q_start,
                    "quote_end": q_start + len(quote),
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
                            "reason": "Обнаружена оговорка в тексте.",
                            "evidence": evidence,
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        return result

    def test_statutory_boilerplate_inside_quote_retains_risk_without_partial(self):
        quote = (
            "В случае спора дело передаётся в суд по месту нахождения Исполнителя, "
            "если иное не предусмотрено законом."
        )
        result = self._run_remove(quote, quote, "если иное не предусмотрено законом")
        self.assertEqual(len(result["risks"]), 1)
        self.assertFalse(result.get("partial", False))
        self.assertEqual(result["risks"][0]["context_review"], "keep")
        self.assertEqual(result["risks"][0]["context_status"], "inline_caveat")
        self.assertTrue(result["risks"][0].get("context_note"))

    def test_unilateral_exception_inside_quote_retains_risk_without_partial(self):
        quote = (
            "Исполнитель не возмещает убытки Заказчика, "
            "за исключением случаев, определяемых Исполнителем."
        )
        result = self._run_remove(quote, quote, "за исключением случаев, определяемых Исполнителем")
        self.assertEqual(len(result["risks"]), 1)
        self.assertFalse(result.get("partial", False))
        self.assertEqual(result["risks"][0]["context_review"], "keep")
        self.assertEqual(result["risks"][0]["context_status"], "inline_caveat")
        self.assertTrue(result["risks"][0].get("context_note"))

    def test_statutory_boilerplate_outside_short_quote_still_retains_risk(self):
        sentence = "спор передаётся в суд по месту нахождения Компании, если иное не предусмотрено законом."
        quote = "спор передаётся в суд по месту нахождения Компании"
        for evidence in ("если иное не предусмотрено законом", sentence):
            with self.subTest(evidence=evidence):
                result = self._run_remove(sentence, quote, evidence)
                self.assertEqual(len(result["risks"]), 1)
                self.assertFalse(result.get("partial", False))
                self.assertEqual(result["risks"][0]["context_review"], "keep")
                self.assertEqual(result["risks"][0]["context_status"], "inline_caveat")
                self.assertTrue(result["risks"][0].get("context_note"))

    def test_unilateral_exception_outside_short_quote_still_retains_risk(self):
        sentence = "Исполнитель не возмещает убытки Заказчика, за исключением случаев, определяемых Исполнителем."
        quote = "Исполнитель не возмещает убытки Заказчика"
        result = self._run_remove(sentence, quote, "за исключением случаев, определяемых Исполнителем")
        self.assertEqual(len(result["risks"]), 1)
        self.assertFalse(result.get("partial", False))
        self.assertEqual(result["risks"][0]["context_review"], "keep")
        self.assertEqual(result["risks"][0]["context_status"], "inline_caveat")

    def test_real_intent_exception_inside_quote_allows_removal(self):
        quote = (
            "Исполнитель не несёт ответственности за убытки, "
            "за исключением случаев умысла или грубой неосторожности."
        )
        result = self._run_remove(quote, quote, "за исключением случаев умысла или грубой неосторожности")
        self.assertEqual(result["risks"], [])
        self.assertFalse(result.get("partial", False))
        self.assertEqual(result["context_reviews"][0]["decision"], "remove")

    def test_real_consumer_exception_inside_quote_allows_removal(self):
        quote = (
            "Исполнитель ограничивает ответственность суммой оплаты за месяц. "
            "Ограничение ответственности не распространяется на потребителей."
        )
        result = self._run_remove(quote, quote, "не распространяется на потребителей")
        self.assertEqual(result["risks"], [])
        self.assertFalse(result.get("partial", False))
        self.assertEqual(result["context_reviews"][0]["decision"], "remove")

    def test_unilateral_discretion_intensifier_outside_short_quote_retains_risk(self):
        sentence = (
            "Оплаченные средства не возвращаются ни при каких условиях, "
            "за исключением случаев, определяемых Исполнителем по своему усмотрению."
        )
        quote = "Оплаченные средства не возвращаются"
        evidence = "ни при каких условиях, за исключением случаев, определяемых Исполнителем по своему усмотрению"
        result = self._run_remove(sentence, quote, evidence)
        self.assertEqual(len(result["risks"]), 1)
        self.assertFalse(result.get("partial", False))
        self.assertEqual(result["risks"][0]["context_review"], "keep")
        self.assertEqual(result["risks"][0]["context_status"], "inline_caveat")

    def test_five_boilerplate_phrases_adjacent_to_short_quote_retain_risk(self):
        quote = "Оплаченные средства не возвращаются"
        phrases = (
            "если иное прямо не предусмотрено законом",
            "если законом не установлено иное",
            "в пределах, допускаемых законодательством РФ",
            "насколько это разрешено применимым правом",
            "кроме случаев, прямо предусмотренных законом",
        )
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                sentence = f"{quote}, {phrase}."
                result = self._run_remove(sentence, quote, phrase)
                self.assertEqual(len(result["risks"]), 1)
                self.assertFalse(result.get("partial", False))
                self.assertEqual(result["risks"][0]["context_review"], "keep")
                self.assertEqual(result["risks"][0]["context_status"], "inline_caveat")

    def test_real_willful_breach_exception_allows_removal(self):
        sentence = "Исполнитель не несёт ответственности за убытки, кроме случаев умышленного нарушения."
        evidence = "кроме случаев умышленного нарушения"
        for quote in (sentence, "Исполнитель не несёт ответственности за убытки"):
            with self.subTest(quote=quote):
                result = self._run_remove(sentence, quote, evidence)
                self.assertEqual(result["risks"], [])
                self.assertFalse(result.get("partial", False))
                self.assertEqual(result["context_reviews"][0]["decision"], "remove")


if __name__ == "__main__":
    unittest.main()
