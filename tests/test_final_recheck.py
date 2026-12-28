"""Regression for conflicts restored after editing known clauses."""
import json
import unittest

import pipeline as pl
from tests.test_recheck_context import fake


class ChangedScopeTests(unittest.TestCase):
    def test_explicit_exception_resolves_conflict_but_unrelated_edit_does_not(self):
        left = "Исполнитель вправе расторгнуть договор без уведомления заказчика."
        right = "Расторжение договора возможно только после уведомления за 30 дней."
        third = "Стороны отправляют документы по почте."
        text = f"1. {left}\n\n2. {right}\n\n3. {third}"
        exception = " Исключение: уведомление не требуется в случаях пункта 1."
        edge = dict(left_id="b001", right_id="b002", kind="contradiction",
                    left_quote=left, right_quote=right, explanation="Не совпадает срок уведомления")
        judge = []

        def client(prompt, schema, **options):
            if schema == pl.SEMANTIC_SCHEMA:
                payload = json.loads(prompt)
                judge.extend(payload)
                return dict(reviews=[dict(id=row["id"], same_party=True, same_subject=True,
                                          incompatible=exception.strip() not in row.get("right_context", ""),
                                          no_exception=exception.strip() not in row.get("right_context", ""),
                                          reason="Проверены условия расторжения") for row in payload]), {}
            if "conflicts" in schema["properties"]:
                items = json.loads(prompt)
                a = next((p["index"] for p in items if left in p["text"]), None)
                b = next((p["index"] for p in items if right in p["text"]), None)
                # Independent extraction can still propose the old pair.
                return dict(conflicts=[dict(left=a, right=b, same_scope=True, incompatible=True,
                                            no_exception=True, reason="Различие")] if a is not None and b is not None else []), {}
            return fake([], [edge])(prompt, schema, **options)

        initial = pl.analyze_document(text, "service_contract", client=client, variant="methodology",
                                      segmentation="paragraphs", check_relations=True, semantic_review=True,
                                      product_review=True, enable_llm_judge=False)
        self.assertEqual(len(initial["relations"]), 1)
        for block, revised, expected in (("b003", "3. Документы передаются через электронный кабинет.", 1),
                                         ("b002", "2. " + right + exception, 0)):
            with self.subTest(block=block):
                judge.clear()
                saved, new_text, change = pl.edit_block_and_recheck(initial, text, block, revised, client=client)
                self.assertEqual(change["contradictions_after"], expected)
                self.assertEqual(len(saved["relations"]), expected)
                if expected:
                    relation = saved["relations"][0]
                    self.assertEqual(new_text[relation["left_start"]:relation["left_end"]], left)
                    self.assertEqual(new_text[relation["right_start"]:relation["right_end"]], right)
                else:
                    self.assertTrue(any(exception.strip() in row.get("right_context", "") for row in judge))
                    self.assertEqual(saved["verification_summary"]["semantic_reviews"][0]["decision"], "tension")
