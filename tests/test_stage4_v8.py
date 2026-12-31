import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import evaluate_stage4_v8 as bench


class GraphBenchTests(unittest.TestCase):
    def test_frozen_sources_coordinates_and_pairs(self):
        docs = list(bench.probes())
        self.assertEqual(len(docs), 4)
        for doc in docs:
            self.assertEqual(len(doc["expected_relations"]), 2)
            for pair in [*doc["expected_relations"], doc["exception"]]:
                for quote in pair.values():
                    self.assertEqual(doc["text"].count(quote), 1)
            for i, ins in enumerate(doc["insertions"]):
                self.assertEqual(ins["pair"], i % 3 + 1)
                self.assertEqual(ins["label"], "exception" if i % 3 == 2 else "contradiction")

    def test_disputed_edges_count_against_precision_and_zero_is_undefined(self):
        doc = next(bench.probes())
        edges = [dict(kind="contradiction", left_id="a", right_id="b", left_quote=t["right_needle"],
                      right_quote=t["left_needle"]) for t in (doc["expected_relations"][0], doc["exception"])]
        labels = dict(zip(map(bench.signature, edges), ("contradiction", "disputed")))
        result = bench.measure(doc, edges, labels)
        self.assertEqual(result["precision"], .5)
        self.assertEqual((result["strict"], result["exception"]), (1, 1))
        self.assertIsNone(bench.measure(doc, [], labels)["precision"])

    def test_count_retries_reuse_cache_and_refuse_excess(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bench, "CACHE", Path(tmp)), \
                patch.object(bench, "OLD", Path(tmp) / "old"), \
                patch.object(bench, "LEDGER", Path(tmp) / "requests.json"), \
                patch.object(bench.time, "sleep"), patch.object(bench, "generate_json") as generate:
            generate.side_effect = [bench.ModelError("temporary", http_status=503),
                                    ({"ok": True}, {"served_by": bench.MAIN})]
            call = bench.client_for("S", "sample", True)
            self.assertEqual(call("input", {})[0], {"ok": True})
            self.assertTrue(call("input", {})[1]["cached"])
            log = bench.read(bench.LEDGER)
            self.assertEqual(len(log), 2)
            bench.save(bench.LEDGER, log * 50)
            with self.assertRaises(bench.LimitReached):
                call("different", {})
            self.assertEqual(generate.call_count, 2)

    def test_graph_counts_reconstruct_from_labels_and_decisions(self):
        graph = bench.read(Path("results/graph-S-v8.json"))
        source = bench.DATA / "graph_labels_S.json"
        self.assertEqual(graph["labels"], bench.digest(source.read_bytes()))
        self.assertEqual(graph["probe"], bench.digest(bench.PROBE.read_bytes()))
        labels = bench.read(source)["labels"]
        self.assertEqual(len(graph["rows"]), 19)
        for row in graph["rows"]:
            truth = {x["edge"]: x["label"] for x in labels.get(row["doc"], [])}
            self.assertCountEqual([x["edge"] for x in row["decisions"]], truth.keys())
            for mode in ("before", "after"):
                kept = [truth[x["edge"]] for x in row["decisions"]
                        if mode == "before" or x["decision"] in ("contradiction", "unchecked", "deterministic_tool")]
                self.assertEqual(len(kept), row[mode]["emitted"])
                self.assertEqual(kept.count("contradiction"), row[mode]["confirmed"])
                self.assertEqual(kept.count("disputed"), row[mode]["disputed"])
        for sample, aggregate in graph["summary"].items():
            subset = [r for r in graph["rows"] if r["sample"] == sample]
            self.assertEqual(len(subset), aggregate["docs"])
            for mode in ("before", "after"):
                m = aggregate[mode]
                for key in ("confirmed", "disputed", "emitted", "strict", "exception"):
                    self.assertEqual(sum(r[mode][key] for r in subset), m[key])
                self.assertEqual(m["precision"], m["confirmed"]/m["emitted"] if m["emitted"] else None)

    def test_old_pairs_and_daily_accounting(self):
        blind = bench.read(Path("results/blind-v7-v8.json"))
        self.assertEqual(len(blind["rows"]), 12)
        self.assertEqual(blind["summary"], bench.summarize_scored_rows(blind["rows"]))
        daily = {}
        for row in bench.read(Path("results/requests-v8.json"))["batches"]:
            self.assertEqual(row["attempts"], sum(row["served_by"].values()) + row["without_response"])
            self.assertLessEqual(set(row["served_by"]), {row["model"]})
            key = row["day"], row["model"]
            daily[key] = daily.get(key, 0) + row["attempts"]
        self.assertTrue(daily)
        self.assertLessEqual(max(daily.values()), 100)

    def test_every_field_has_english_description_only_in_D(self):
        import pipeline
        import risk_methodology

        def check(before, after):
            if "items" in before:
                check(before["items"], after["items"])
            self.assertEqual(list(before.get("properties", {})), list(after.get("properties", {})))
            for key, field in before.get("properties", {}).items():
                described = after["properties"][key]
                self.assertRegex(described.pop("description"), r"^[A-Z][ -~]{10,}$")
                check(field, described)

        schemas = [schema for module in (pipeline, risk_methodology)
                   for name, schema in vars(module).items()
                   if name.endswith("SCHEMA") and isinstance(schema, dict) and "properties" in schema]
        self.assertGreaterEqual(len(schemas), 10)
        for schema in schemas:
            saved = copy.deepcopy(schema)
            described = pipeline.described_schema(schema)
            self.assertEqual(schema, saved)
            check(schema, described)
            self.assertEqual(described, saved)

    def test_selected_version_satisfies_all_four_predeclared_conditions(self):
        import risk_methodology
        g = bench.read(Path("results/graph-S-v8.json"))["summary"]
        self.assertEqual(g["bad"]["before"]["strict"], 3)
        self.assertGreaterEqual(g["bad"]["after"]["strict"], g["bad"]["before"]["strict"])
        self.assertEqual(g["shared"]["before"]["emitted"], 7)
        self.assertLess(g["shared"]["after"]["emitted"], g["shared"]["before"]["emitted"])
        probe = g["probe"]
        self.assertLessEqual(probe["before"]["confirmed"] - probe["after"]["confirmed"], 1)
        self.assertGreater(probe["after"]["precision"], probe["before"]["precision"])
        self.assertEqual(risk_methodology.METHODOLOGY_VERSION, "risk-methodology-v8")
