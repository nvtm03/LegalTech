"""Offline regressions for the independent Stage 4 review."""
import json
import unittest

import pipeline as pl
from tests.test_recheck_context import Q1, Q2, fake, risk, run


class ContextPacketTests(unittest.TestCase):
    def test_bad_row_retries_only_its_risk_once(self):
        for retry, expected in ((False, "unchecked"), (True, "keep")):
            with self.subTest(retry=retry):
                extractor = fake([risk(Q1), dict(risk(Q2), block_id="b002")], [])
                seen = []

                def client(prompt, schema, **options):
                    if "reviews" not in schema["properties"]:
                        return extractor(prompt, schema, **options)
                    items = json.loads(prompt)["risks"]
                    seen.append([i["quote"] for i in items])
                    row = dict(index=0, decision="keep", reason="Проверено", evidence=items[0]["quote"])
                    if len(seen) == 1:
                        return {"reviews": [row, dict(index=1, decision="keep", reason="Нет evidence")]}, {}
                    return {"reviews": [row] if retry else []}, {}

                result = pl.analyze_document(f"1. {Q1}\n\n2. {Q2}", "terms", client=client,
                                             variant="methodology", segmentation="paragraphs",
                                             product_review=True, enable_llm_judge=False)
                self.assertEqual(seen, [[Q1, Q2], [Q2]])
                self.assertEqual([r["context_review"] for r in result["risks"]], ["keep", expected])
                self.assertEqual(bool(result.get("partial")), not retry)
                if not retry:
                    self.assertEqual(result["relation_review"]["retry_action"], "retry")

    def test_invalid_duplicate_cannot_confirm_a_valid_removal(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                result = run(fake([risk(Q1)], []))
                result["risks"].append(dict(result["risks"][0], quote=Q2, block_id="b002"))
                seen = []

                def client(prompt, schema, **options):
                    seen.append([i["quote"] for i in json.loads(prompt)["risks"]])
                    rows = [dict(index=0, decision="remove", reason="Обоснование", evidence=Q1),
                            dict(index=0.0, decision="keep", reason="Нет evidence")]
                    if reverse:
                        rows.reverse()
                    return {"reviews": rows + [dict(index=1, decision="keep", reason="Проверено", evidence=Q2),
                                               None, {"index": True}]} if len(seen) == 1 else {"reviews": []}, {}

                pl.review_risk_context(result, client=client)
                self.assertEqual(seen, [[Q1, Q2], [Q1]])
                self.assertEqual([r["context_review"] for r in result["risks"]], ["unchecked", "keep"])
