"""Offline cross-checks for the measurements shipped with the standalone report."""
import json
from pathlib import Path
import unittest

from scripts.generate_stage4_report import build_report


ROOT = Path(__file__).resolve().parents[1]


def result(name):
    return json.loads((ROOT / "results" / f"{name}.json").read_text(encoding="utf-8"))


class Stage4ResultsTests(unittest.TestCase):
    def test_published_report_matches_current_inputs(self):
        published = (ROOT / "reports/LegalTech-stage4.html").read_text(encoding="utf-8")
        self.assertMultiLineEqual(published, build_report())

    def test_replay_has_complete_documents_and_records_serving_models(self):
        for name, key in (("bad-full-docs-e2e-v4", "id"), ("clean-real-full-docs-e2e-v5", "doc_id")):
            docs = result(name)["docs"]
            self.assertEqual(len({d[key] for d in docs}), len(docs))
            for doc in docs:
                with self.subTest(document=doc[key]):
                    post = doc["post_t01"]
                    row = post["replay"]
                    self.assertEqual(row["status"], "ok")
                    self.assertEqual(row["served_by"], doc["served_by"])
                    self.assertTrue(row["served_by"])
                    self.assertEqual(post["live_responses"] > 0, post["graph_replay"] == "cache_and_live")
                    if key == "id":
                        self.assertEqual(row["relation_review"]["status"], "completed")

    def test_replay_scores_are_consistent_with_document_hits_and_all_emitted_signals(self):
        benchmark = result("bad-full-docs-e2e-v4")
        source = json.loads((ROOT / "data/evaluation/bad_full_docs_v2.json").read_text(encoding="utf-8"))
        targets = {doc["id"]: doc for doc in source["docs"]}
        docs = benchmark["docs"]
        self.assertCountEqual([doc["id"] for doc in docs], targets.keys())
        for summary, baseline in (("summary_all_v2", None), ("summary_v1_subset", True),
                                  ("summary_new_4_docs", False)):
            rows = [{**d, **d["post_t01"]["replay"]} for d in docs
                    if baseline is None or targets[d["id"]]["is_v1_baseline"] == baseline]
            scores = benchmark["comparison"]["replay"][summary]
            self.assertEqual(len(rows), scores["docs_count"])
            for metric, field, hit_key, emitted in (
                ("risk", "risks", "hit", "risks"),
                ("contradiction", "relations", "verbatim_match", "contradictions"),
            ):
                with self.subTest(summary=summary, metric=metric):
                    hits = [h for row in rows for h in row[f"expected_{field}_hits"]]
                    total = sum(len(targets[row["id"]][f"expected_{field}"]) for row in rows)
                    found = sum(h[hit_key] for h in hits)
                    issued = sum(len(row[emitted]) for row in rows)
                    self.assertEqual(len(hits), total)
                    self.assertEqual(scores[f"emitted_{emitted}_total"], issued)
                    self.assertEqual(scores[f"target_{metric}_precision"], round(found / issued, 4))
                    self.assertEqual(scores[f"target_{metric}_f1"], round(2 * found / (issued + total), 4))
                    if metric == "risk":
                        self.assertEqual(scores["injected_risks_recall"], round(found / total, 4))
                    else:
                        self.assertEqual(scores["strict_both_quotes_recall"], round(found / total, 4))
                        self.assertEqual(scores["injected_relations_block_pair_hits"],
                                         sum(h["block_pair_match"] for h in hits))

    def test_graph_charts_steps_and_primary_segmentation_source(self):
        from unittest.mock import patch
        from scripts.generate_stage4_report import load

        notes = result("stage4-notes-v8")
        values = list(notes["first_boundary_f1"].values())
        self.assertEqual(len(values), 6)
        self.assertEqual(round(sum(values)/len(values), 4), .6879)
        report = build_report()
        self.assertIn("0 → 17 → 7 → 1", report)
        self.assertIn("ablation-stage4-v1 · n = 27", report)
        self.assertIn("task-175.log", report)
        self.assertEqual(report.count('<article class="card">'), 7)
        product = result("product-v9")
        self.assertIn("Точность на этих текстах ещё не измерена", report)
        self.assertEqual(len(product["services"]), 15)
        self.assertEqual(len(product["steps"]), 7)
        for card in product["steps"]:
            self.assertRegex(card["Критерий"], r"\d")
            for key in ("Что", "Как", "Почему", "Критерий"):
                self.assertIn(card[key], report)

        def altered(name, *args):
            data = load(name, *args)
            if name == "graph-S-v8":
                data["summary"]["shared"]["after"]["emitted"] = 6
            return data

        with patch("scripts.generate_stage4_report.load", side_effect=altered):
            self.assertIn("0 → 17 → 7 → 6", build_report())

    def test_followup_distinguishes_fixed_cases_and_new_requests_from_baseline(self):
        report = build_report()
        self.assertIn("Повторная проверка после исправлений", report)
        data = result("product-recheck-v9")
        self.assertTrue(data["demo"]["semantic"]["complete"])
        self.assertEqual(data["sweb"]["before"], 1)
        self.assertEqual(data["sweb"]["after"], 0)
        self.assertEqual(data["sweb"]["topic_review"], "completed")
        self.assertEqual(sum(row["attempts"] for row in data["requests"]), data["attempts"])
        self.assertEqual(sum(sum(row["served_by"].values()) for row in data["requests"]), data["responses"])
        self.assertLessEqual(data["responses"], data["attempts"])
        self.assertEqual(len(data["services"]), 15)
        self.assertIn(f'подтверждено ответов модели — {data["responses"]}', report)
        for word in ("job_id", "exam_v1", "/Users/", "/private/tmp/"):
            self.assertNotIn(word, json.dumps(data))

    def test_recovered_graph_and_edit_scenarios_have_distinct_outcomes(self):
        data = result("product-recheck-v9")
        graphs = [r for r in data["graph"] if r["doc"].startswith("bad_")]
        self.assertEqual(len(graphs), len({r["doc"] for r in graphs}))
        self.assertEqual((len(graphs), sum(r["after"][1] for r in graphs)), (8, 5))
        for name, risks, unchecked in (("2.1", 5, 2), ("4.1", 4, 1)):
            edit = data["demo"][name]
            self.assertTrue(edit["roundtrip"] and edit["neighbors_preserved"])
            self.assertFalse(edit["complete"])
            self.assertEqual((edit["risks"], edit["unchecked"]), (risks, unchecked))
        rows = data["context"]
        self.assertEqual(len(rows), len({r["doc"] for r in rows}))
        self.assertEqual((sum(r["unchecked"] for r in rows), sum(r["after"] for r in rows)), (31, 56))
