"""Offline regressions for the independent Stage 4 review."""
import unittest

import pipeline as pl
from tests.test_recheck_context import fake


class GraphIndexTests(unittest.TestCase):
    text = ("1. Подписка продлевается только по заявлению.\n\n"
            "2. Подписка автоматически продлевается без заявления.")

    @staticmethod
    def pair(i, j):
        return dict(left=i, right=j, same_scope=True, incompatible=True, no_exception=True, reason="Разный порядок")

    def test_integral_json_indices_through_analyze_document(self):
        def client(prompt, schema, **options):
            if "conflicts" in schema["properties"]:
                return {"conflicts": [self.pair(0.0, 1.0), self.pair(1, 0), self.pair(0, 0.0),
                                      self.pair(-1.0, 0), self.pair(0, 2.0)]}, {}
            return fake([], [])(prompt, schema, **options)

        result = pl.analyze_document(self.text, "terms", client=client, variant="methodology",
                                     segmentation="paragraphs", enable_llm_judge=False, check_relations=True,
                                     product_review=True)
        self.assertEqual(result["topic_review"], "completed")
        self.assertEqual([r["id"] for r in result["relations"]], ["topic-0-1"])
        for side in ("left", "right"):
            edge = result["relations"][0]
            self.assertEqual(self.text[edge[side + "_start"]:edge[side + "_end"]], edge[side + "_quote"])

    def test_fractional_or_bool_is_not_coerced_to_index(self):
        for invalid in (0.25, False, True, "0"):
            with self.subTest(invalid=invalid):
                r = dict(blocks=pl.split_blocks(self.text), relations=[], calls=[])
                pl.find_conflicts(r, client=lambda *a, **k: ({"conflicts": [self.pair(invalid, 1)]}, {}))
                self.assertEqual((r["topic_review"], r["relations"]), ("unchecked", []))
