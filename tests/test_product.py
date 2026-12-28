import unittest

import pipeline as pl
from tests.test_recheck_context import Q1, Q2, T, fake, run


class EditGraphTests(unittest.TestCase):
    def recheck(self, long=False):
        edge = dict(left_id="b001", right_id="b003", kind="contradiction",
                    left_quote=Q1, right_quote=T.split("3. ")[1], explanation="Спорные условия")
        original = run(fake([], [edge]))
        original["verification_summary"]["semantic_reviews"] = []
        groups = []

        def client(prompt, schema, **kw):
            if schema == pl.SEMANTIC_SCHEMA:
                raise TimeoutError
            if schema == pl.RELATION_SCHEMA:
                groups.append([b["id"] for b in original["blocks"] if b["id"] in prompt])
            return fake([], [])(prompt, schema, **kw)

        new = "1. " + ("Подробнее. " * (700 if long else 1)) + Q1
        updated, text, history = pl.edit_block_and_recheck(original, T, "b001", new, client=client)
        if long:
            self.assertIn(["b001", "b003"], groups)
        else:
            self.assertEqual(groups, [["b001", "b002", "b003"]])
        self.assertEqual(history["contradictions_after"], 1)
        edge = updated["relations"][0]
        self.assertEqual(edge["semantic_status"], "unchecked")
        self.assertEqual(text[edge["left_start"]:edge["left_end"]], Q1)

    def test_short_document_one_group(self):
        self.recheck()

    def test_known_pair_mandatory_even_without_new_anchor(self):
        self.recheck(long=True)


class ScopeTests(unittest.TestCase):
    def test_out_of_scope_before_model(self):
        for title in ("Агентский договор", "Договор поставки", "Договор займа", "Трудовой договор",
                      "Договор аренды склада", "Договор купли-продажи", "Договор строительного подряда",
                      "Соглашение о неразглашении", "NDA"):
            text = title + " № 10\nРаботник даёт согласие на обработку персональных данных."
            with self.subTest(title=title):
                r = pl.analyze_document(text, variant="methodology", product_review=True,
                                        client=lambda *a, **k: self.fail("unexpected model call"))
                self.assertEqual(r["detected_doc_type"], "unsupported")
                self.assertTrue(r["rules_only"])
                self.assertFalse(r["calls"])

    def test_uncertain_type_asks_user(self):
        r = pl.analyze_document("Стороны определяют дальнейший порядок работы.", variant="methodology",
                                product_review=True, client=lambda *a, **k: (dict(doc_type="terms", confidence=.3), {}))
        self.assertEqual(r["detected_doc_type"], "unknown")
        self.assertIn("Выберите", r["scope_notice"])
