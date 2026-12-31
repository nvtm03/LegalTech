import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


class ServiceReviewTests(unittest.TestCase):
    def test_blind_sheet_and_exports(self):
        from scripts.evaluate_stage4_v9 import write_sheet
        with TemporaryDirectory() as folder:
            dest = Path(folder)/"risks.html"
            write_sheet([dict(id="r1", document="Doc", before="left", quote="<script>raw</script>",
                              after="right", norm="норма", reason="обоснование", decision="private verdict")], dest)
            html = dest.read_text()
            for item in ("left", "right", "верно", "неверно", "не уверен", "JSON", "textarea"):
                self.assertIn(item, html)
            self.assertNotIn("private verdict", html)
            self.assertNotIn("<script>raw</script>", html)

    def test_partial_does_not_count_as_completed(self):
        from scripts.evaluate_stage4_v9 import summary
        self.assertFalse(summary(dict(partial=True, risks=[], relations=[], calls=[]))["complete"])
        self.assertFalse(summary(dict(risks=[], relations=[], calls=[]))["complete"])

    def test_limit_counts_failures_and_does_not_count_replay(self):
        from unittest.mock import patch
        from scripts import evaluate_stage4_v9 as ev
        with TemporaryDirectory() as folder, patch.object(ev, "RUN", Path(folder)), \
                patch.object(ev, "generate_json") as model:
            name = "gemma-4-31b-it"
            model.side_effect = [({"value": 1}, dict(model=name, provider="router", latency_s=1, served_by=name)),
                                 ev.ModelError("temporary", http_status=429)]
            client = ev.tracked_client(name, "router", 3, 198, "v8")
            self.assertEqual(client("first", {})[0], {"value": 1})
            self.assertTrue(client("first", {})[1]["cached"])
            with self.assertRaises(ev.Pause):
                client("second", {})
            resumed = ev.tracked_client(name, "router", 3, 198, "v8")
            with self.assertRaises(ev.Pause):
                resumed("third", {})
            self.assertEqual(model.call_count, 2)
            self.assertEqual(len(json.loads((ev.RUN/"requests.json").read_text())), 2)

    def test_resume_queued_job_even_at_daily_cap(self):
        from unittest.mock import patch
        from scripts import evaluate_stage4_v9 as ev
        name = "gemma-4-31b-it"

        def request(*args, checkpoint=None, **kwargs):
            if checkpoint is None:
                raise ev.ModelError("timeout", transient=True)
            existing = checkpoint("payload")
            if not existing:
                checkpoint("payload", {"id": "job_test", "status": "queued"})
                raise ev.ModelError("timeout", transient=True)
            self.assertEqual(existing["id"], "job_test")
            return {"ok": True}, dict(model=name, provider="router", latency_s=1, served_by=name)

        with TemporaryDirectory() as folder, patch.object(ev, "RUN", Path(folder)), \
                patch.object(ev, "generate_json", side_effect=request):
            with self.assertRaises(ev.Pause):
                ev.tracked_client(name, "router", 1, 199, "v8")("waiting", {})
            resumed = ev.tracked_client(name, "router", 1, 199, "v8")
            self.assertTrue(resumed("waiting", {})[0]["ok"])
            with self.assertRaises(ev.Pause):
                resumed("different", {})
            log = ev.read(ev.RUN/"requests.json")
            self.assertEqual(len(log), 1)
            self.assertEqual(log[0]["served_by"], name)
            self.assertNotIn("job_test", str(log))

    def test_supplement_never_spends_on_partial_or_changed_baseline(self):
        from scripts import evaluate_stage4_v9 as ev
        from unittest.mock import Mock, patch
        with TemporaryDirectory() as folder, patch.object(ev, "RUN", Path(folder)):
            path = Path(folder)/"contract.txt"
            path.write_text("Исходный текст")
            result = dict(document_sha256=ev.sha(path.read_text()), partial=True, risks=[], relations=[], calls=[])
            ev.save(ev.RUN/"v8"/"contract.json", result)
            model = Mock()
            self.assertIsNone(ev.supplement(path, model))
            path.write_text("Изменённый текст")
            with self.assertRaises(ValueError):
                ev.supplement(path, model)
            model.assert_not_called()

    def test_graph_with_unchecked_semantic_decision_is_incomplete(self):
        from scripts.evaluate_stage4_v9 import summary
        result = dict(risks=[], calls=[], relations=[], relation_review={"status": "completed"},
                      verification_summary={"semantic_reviews": [{"decision": "unchecked"}]})
        self.assertFalse(summary(result)["complete"])
