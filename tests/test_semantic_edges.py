"""Semantic review must never silently discard unverified candidates."""
import json
import unittest

from jsonschema import validate
import pipeline as pl
from model_client import ModelError


def edge(n=0):
    return dict(id=f"r{n}", kind="contradiction", left_id="b001", right_id="b002",
                left_quote=f"Сервис доступен каждый день {n}.", right_quote="Кроме дней технических работ.",
                source="llm", explanation="Возможное расхождение.")


def review(i, **changes):
    return dict(dict(id=i, same_party=True, same_subject=True, incompatible=True,
                     no_exception=True, reason="Несовместимые условия."), **changes)


class SemanticEdges(unittest.TestCase):
    def apply(self, edges, client, **kwargs):
        return pl.review_contradictions(edges, client=client, calls=[], **kwargs)

    def test_each_check_is_required_and_reason_kept(self):
        def client(*args, **kwargs):
            flags = ("same_party", "same_subject", "incompatible", "no_exception")
            rows = [review(f"r{i}", **{flag: False}) for i, flag in enumerate(flags)]
            return {"reviews": [review("r4"), *rows]}, {}

        edges = [edge(i) for i in range(5)] + [dict(edge(5), kind="exception")]
        kept, records = self.apply(edges, client)
        self.assertEqual([x["id"] for x in kept], ["r4", "r5"])
        self.assertEqual([x["decision"] for x in records],
                         ["not_related", "not_related", "tension", "tension", "contradiction"])
        self.assertTrue(all(x["reason"] for x in records))

    def test_batches_fail_open_and_isolate_malformed_response(self):
        def client(*args, **kwargs):
            if not getattr(client, "called", False):
                client.called = True
                raise ModelError("temporary")
            return {"reviews": [review("r10", no_exception=False)]}, {}

        kept, records = self.apply([edge(i) for i in range(11)], client)
        self.assertEqual(len(kept), 10)
        self.assertTrue(all(e["semantic_status"] == "unchecked" for e in kept))
        self.assertEqual(records[-1]["decision"], "tension")
        for invalid in [[], [review("r0"), review("r0")], [review("x")], [review("r0", reason=" ")]]:
            kept, _ = self.apply([edge()], lambda *a, **k: ({"reviews": invalid}, {}))
            self.assertEqual(kept[0]["semantic_status"], "unchecked")

    def test_postal_edge_bypasses_judge_even_after_edit(self):
        text = ("1. Адрес исполнителя: 420500, г. Иннополис, ул. Первая, д. 1.\n\n"
                "2. Адрес заказчика не указан.\n\n"
                "3. Адрес исполнителя: 1420500, г. Иннополис, ул. Первая, д. 1.")
        batches = []

        def client(prompt, schema, **kwargs):
            fields = schema["properties"]
            if "reviews" in fields:
                ids = [r["id"] for r in json.loads(prompt)]
                batches.append(ids)
                return {"reviews": [review(i, incompatible=False) for i in ids]}, {}
            if "relations" in fields:
                return {"relations": []}, {}
            blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            return {"blocks": [dict(id=b["id"], title="Раздел", summary="Сводка") for b in blocks],
                    "risks": [], "open_questions": []}, {}

        result = pl.analyze_document(text, "service_contract", client=client, segmentation="paragraphs",
                                     variant="methodology", check_relations=True, semantic_review=True)
        self.assertEqual(result["prompt_version"], "risk-methodology-v8")
        updated, _, _ = pl.edit_block_and_recheck(result, text, "b002", "2. Порядок расчётов согласован.", client=client)
        for analysis in (result, updated):
            self.assertEqual([r["source"] for r in analysis["relations"]], ["deterministic_tool"])
            self.assertNotIn("semantic_status", analysis["relations"][0])
            self.assertEqual(analysis["verification_summary"]["semantic_reviews"], [])
        self.assertEqual(batches, [])
        self.assertTrue(updated["risks"])

    def test_tool_edge_ignores_legacy_rejection_and_only_model_edge_is_sent(self):
        tool = dict(edge(), source="deterministic_tool")
        def client(prompt, *args, **kwargs):
            self.assertEqual([r["id"] for r in json.loads(prompt)], ["r1"])
            return {"reviews": [review("r1", incompatible=False)]}, {}

        kept, ledger = self.apply([tool, edge(1)], client, previous=[dict(tool, decision="tension")])
        self.assertEqual(kept, [tool])
        self.assertEqual([r["source"] for r in ledger], ["llm"])

    def test_example_validates(self):
        validate(pl.SEMANTIC_EXAMPLE["output"], pl.SEMANTIC_SCHEMA)

    def test_unrelated_edit_retries_unchecked_but_not_final_decisions(self):
        def first(*args, **kwargs):
            raise ModelError("temporary")
        kept, ledger = self.apply([edge()], first)
        self.assertEqual(kept[0]["semantic_status"], "unchecked")
        self.assertEqual(ledger[0]["decision"], "unchecked")
        final = dict(edge(1), decision="contradiction", reason="Условия несовместимы.")
        def retry(prompt, *args, **kwargs):
            self.assertEqual([x["id"] for x in json.loads(prompt)], ["r0"])
            return {"reviews": [review("r0", no_exception=False)]}, {}
        kept, records = self.apply([*kept, edge(1)], retry, previous=[*ledger, final], changed="b003")
        self.assertEqual([e["id"] for e in kept], ["r1"])
        self.assertCountEqual([r["decision"] for r in records], ["tension", "contradiction"])
