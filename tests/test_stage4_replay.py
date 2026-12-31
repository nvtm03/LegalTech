"""Model attribution and completeness of the recorded stage 4 comparison."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import evaluate_stage4 as evaluation


class Stage4ReplayTests(unittest.TestCase):
    def test_clean_run_uses_the_recorded_model_per_document_and_marks_partial(self):
        def analyze(text, *args, model, **kwargs):
            return {"blocks": [{"text": text}], "risks": [], "relations": [], "open_questions": [],
                    "partial": len(text) < 4000,
                    "calls": [{"served_by": model, "cached": True, "latency_s": 2.5}]}

        with patch.object(evaluation, "save_json"), patch.object(evaluation, "make_client"), \
                patch.object(evaluation, "analyze_document", side_effect=analyze):
            result = evaluation.run_clean_real_v5()
        rows = {r["doc_id"]: r for r in result["docs"]}
        self.assertEqual(rows["hh_terms"]["served_by"], ["gemini-3.5-flash-lite"])
        self.assertEqual(rows["cloudru_consent"]["model"], "gemini-3.1-flash-lite")
        self.assertEqual(rows["skillbox_consent"]["status"], "partial")
        self.assertEqual(result["summary"]["orig6_completed"], 5)
        self.assertEqual(rows["cloudru_consent"]["latency_s"], 2.5)

    def test_incomplete_graph_cannot_replace_the_full_document_benchmark(self):
        with patch.object(evaluation, "save_json"), patch.object(evaluation, "make_client"), \
                patch.object(evaluation, "analyze_document", return_value={"partial": True, "blocks": []}):
            with self.assertRaisesRegex(ValueError, "bad_skillbox_consent"):
                evaluation.run_bad_full_docs_v4()

    def test_partial_run_does_not_overwrite_archived_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            saved = root / "clean-real-full-docs-e2e-v5.json"
            original = {"comparison": {"fixed_graph": {"orig6_contradictions": 12}}}
            saved.write_text(json.dumps(original))
            with patch.object(evaluation, "ROOT", root), patch.object(evaluation, "RESULTS_DIR", root), \
                    patch.object(evaluation, "make_client"), \
                    patch.object(evaluation, "analyze_document", side_effect=evaluation.ModelError("offline")):
                evaluation.run_clean_real_v5()
            self.assertEqual(json.loads(saved.read_text()), original)
            replay = json.loads((root / "data/runtime/stage4_replay" / saved.name).read_text())
            self.assertEqual(replay["summary"]["total_completed"], 0)

    def test_expanded_graph_only_compares_documents_with_two_complete_reviews(self):
        docs = json.loads((evaluation.EVAL_DIR / "bad_full_docs_v2.json").read_text())["docs"]
        timeweb = next(d["text"] for d in docs if d["id"] == "bad_timeweb_privacy")

        def analyze(text, *args, relation_max_pairs, **kwargs):
            incomplete = relation_max_pairs == 25 and text == timeweb
            return {"blocks": [], "relations": [], "partial": incomplete,
                    "relation_review": {"review_groups_completed": 3},
                    "calls": [{"latency_s": 5.2, "cached": True, "served_by": "test"}]}

        with patch.object(evaluation, "save_json"), patch.object(evaluation, "make_client"), \
                patch.object(evaluation, "analyze_document", side_effect=analyze):
            experiment = evaluation.run_failed_experiments()["experiments"][1]
        self.assertEqual(experiment.get("compared_docs"), ["bad_rambler_privacy"])
        self.assertEqual(experiment["results"][0]["latency_s"], 5.2)

    def test_v8_editor_enables_semantic_review_for_all_five_cases(self):
        def analyze(text, *args, **kwargs):
            self.assertTrue(kwargs["semantic_review"])
            return dict(blocks=[dict(id="b001", text=text)], calls=[dict(served_by="model", latency_s=1)])
        def rewrite(base, text, block, **kwargs):
            entry = dict(risks_before=1, risks_after=0, contradictions_before=1, contradictions_after=0,
                         incremental_calls=1)
            calls = base["calls"] + [dict(stage=s, served_by="model", latency_s=1)
                                     for s in ("semantic_judge", "block_rewrite")]
            return dict(base, calls=calls), text, entry, "ok"
        with patch.object(evaluation, "analyze_document", analyze), \
                patch.object(evaluation, "rewrite_block_safely", rewrite), \
                patch.object(evaluation, "export_clean_docx", return_value=b"x"), \
                patch.object(evaluation, "export_annotated_docx", return_value=b"x"), \
                patch.object(evaluation, "_extract_docx_bytes", return_value=""), \
                patch.object(evaluation, "save_json") as save:
            out = evaluation.run_block_edit_stress_test(client=object(), semantic_review=True)
        self.assertEqual(save.call_args.args[0].name, "block-editing-v8.json")
        self.assertEqual(out["methodology_version"], "risk-methodology-v8")
        self.assertEqual(len(out["scenarios"]), 5)
        self.assertTrue(all(x["served_by"] == ["model"] for x in out["scenarios"]))

    def test_paired_editor_runs_use_the_same_inputs_and_record_valid_exports(self):
        def read(name):
            return json.loads((evaluation.RESULTS_DIR / name).read_text())
        old = read("block-editing-stress-test-v1.json")
        new = read("block-editing-v8.json")
        for version, data in (("v7", old), ("v8", new)):
            self.assertEqual(data["methodology_version"], "risk-methodology-" + version)
            rows = data["scenarios"]
            self.assertEqual(len(rows), 5)
            for metric in ("risks_before", "risks_after", "contradictions_before", "contradictions_after"):
                self.assertEqual(sum(r[metric] for r in rows), data["summary"]["total_" + metric])
            self.assertTrue(all(r["docx_roundtrip_lossless"] for r in rows))
        for a, b in zip(old["scenarios"], new["scenarios"]):
            for key in ("sample_id", "doc_type", "block_id", "clause_marker"):
                self.assertEqual(a[key], b[key])
            self.assertEqual(b["served_by"], [new["model"]])
            self.assertEqual(b["unchecked"], 0)

    def test_v8_video_inputs_and_model_attribution(self):
        from app import DEMO_SAMPLES

        run = json.loads((evaluation.RESULTS_DIR / "app-samples-v8.json").read_text())
        samples = {s["sample_id"]: s for s in run["samples"]}
        self.assertCountEqual(samples, [s["id"] for s in DEMO_SAMPLES])
        for row in samples.values():
            self.assertEqual(row["version"], "risk-methodology-v8")
            self.assertTrue(row["clean_roundtrip"] and row["annotated_readable"])
            self.assertEqual(list(row["served_by"]), [run["model"]])
        service = samples["sample_service_contract"]
        self.assertEqual((service["requested"], service["detected"]), ("unknown", "service_contract"))
        self.assertTrue(service["editable_4_1"])
        self.assertTrue(service["postal_edge"])
