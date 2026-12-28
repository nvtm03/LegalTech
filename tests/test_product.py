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
