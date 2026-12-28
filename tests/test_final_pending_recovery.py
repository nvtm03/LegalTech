"""Repeated unresolved Router jobs need a deliberate, quota-aware escape hatch."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from model_client import ModelError
from product_review import mark_review_incomplete


class PendingJobRecoveryTests(unittest.TestCase):
    def exercise(self, unknown_submission=False, stalled_stage="semantic-check", mixed=False, hard=False):
        posts = []
        can_finish = False
        invalid_answer = mixed

        def remote(url, key, body=None, **options):
            if body is None:
                return {"id": "job_semantic", "status": "running"}
            prompt = body["contents"][0]["parts"][0]["text"]
            posts.append(prompt)
            if prompt == stalled_stage and not can_finish:
                if unknown_submission:
                    raise ModelError("lost submission response", retry_action="resume", transient=True,
                                     error_code="provider_timeout")
                return {"id": "job_semantic", "status": "queued"}
            answer = '{"invalid": true}' if prompt == "context" and invalid_answer else "{}"
            return {"id": "job_" + prompt + str(len(posts)), "status": "done",
                    "result": {"text": answer, "usage": {"total": 10}}}

        def analyze(text, *args, client, **kwargs):
            result = dict(blocks=[], risks=[], calls=[])
            for stage in ("extraction", "semantic-check", "context"):
                try:
                    answer, meta = client(stage, {"type": "object"}, provider="router", model="gemini-3.1-flash-lite")
                    result["calls"].append(dict(meta, stage=stage))
                    if answer.get("invalid"):
                        mark_review_incomplete(result, meta=meta, stage="context_review")
                except ModelError as exc:
                    if hard:
                        raise
                    mark_review_incomplete(result, exc, stage="context_review" if stage == "context" else "semantic_judge")
            return result

        def wait(client, url):
            for _ in range(100):
                job = client.get(url).json()
                if job["status"] not in ("queued", "running"):
                    return job
                time.sleep(.01)
            self.fail("worker did not finish")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic",
                                                                              "LLM_TIMEOUT_SECONDS": "1"}), \
                patch("app.analyze_document", side_effect=analyze), patch("model_client._request", side_effect=remote):
            with TestClient(app.create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                task = client.post("/api/analyses", json={"text": "Синтетический документ для проверки",
                                                          "provider": "router", "fallback": False}).json()
                url = "/api/analyses/" + task["id"]
                state = wait(client, url)
                initial_posts = ["extraction", "semantic-check"] if hard else ["extraction", "semantic-check", "context"]
                expected_status = "failed" if hard else "partial"
                self.assertEqual((state["status"], state["retry_action"]), (expected_status, "retry" if mixed else "resume"))
                self.assertEqual(posts, initial_posts)
                self.assertEqual(state["restart_available"], unknown_submission)
                if state["result"]:
                    self.assertNotIn("_pending_call_keys", state["result"])
                    self.assertNotIn("_retry_call_keys", state["result"])
                    self.assertNotIn("_checkpoint_key", str(state["result"]["calls"]))
                if not mixed:
                    self.assertEqual(client.post(url + "/retry").status_code, 409)
                if not unknown_submission:
                    self.assertEqual(client.post(url + "/retry", json={"confirm_new_request": True}).status_code, 409)
                invalid_answer = False
                self.assertEqual(client.post(url + ("/retry" if mixed else "/resume")).status_code, 202)
                second = wait(client, url)
                self.assertEqual(second["status"], expected_status)
                self.assertTrue(second["restart_available"])
                self.assertEqual(second["pending_attempts"], 2)
                expected_posts = initial_posts + (["context"] if mixed else [])
                self.assertEqual(posts, expected_posts)
                self.assertEqual(client.post(url + "/retry").status_code, 409)
                can_finish = True
                self.assertEqual(client.post(url + "/retry", json={"confirm_new_request": True}).status_code, 202)
                final = wait(client, url)
                self.assertEqual(final["status"], "done")
                self.assertFalse(final["restart_available"])
                expected_posts += [stalled_stage] + (["context"] if hard else [])
                self.assertEqual(posts, expected_posts)
                self.assertEqual([meta["stage"] for meta in final["result"]["calls"]],
                                 ["extraction", "semantic-check", "context"])
                self.assertEqual([bool(meta.get("resumed")) for meta in final["result"]["calls"]],
                                 [True, stalled_stage != "semantic-check", not hard and stalled_stage != "context"])

    def test_repeated_pending_requires_explicit_confirmation_to_replace_only_stalled_job(self):
        self.exercise()

    def test_unknown_submission_requires_conscious_new_request(self):
        self.exercise(unknown_submission=True)


    def test_context_review_pending_keeps_semantic_call(self):
        self.exercise(stalled_stage="context")

    def test_mixed_retry_preserves_pending_checkpoint(self):
        self.exercise(mixed=True)

    def test_required_stage_can_escape_pending_without_replaying_extraction(self):
        self.exercise(hard=True)

    def test_terminal_invalid_optional_output_is_explicitly_retried_without_replaying_success(self):
        posts = []
        bad = True
        def remote(url, key, body=None, **options):
            prompt = body["contents"][0]["parts"][0]["text"]
            posts.append(prompt)
            result = ["invalid terminal object"] if prompt == "context" and bad else {"text": "{}"}
            return {"id": "job_" + str(len(posts)), "status": "done", "result": result}

        def analyze(text, *args, client, **kwargs):
            result = dict(blocks=[], risks=[], calls=[])
            for stage in ("extraction", "context", "semantic-check"):
                try:
                    _, meta = client(stage, {"type": "object"}, provider="router", model="gemini-3.1-flash-lite")
                    result["calls"].append(dict(meta, stage=stage))
                except ModelError as exc:
                    mark_review_incomplete(result, exc, stage="context_review")
            return result

        def wait(client, url):
            for _ in range(100):
                job = client.get(url).json()
                if job["status"] not in ("queued", "running"):
                    return job
                time.sleep(.01)
            self.fail("worker did not finish")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}), \
                patch("app.analyze_document", side_effect=analyze), patch("model_client._request", side_effect=remote):
            with TestClient(app.create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                ident = client.post("/api/analyses", json={"text":"Синтетический текст для проверки",
                                                            "provider":"router", "fallback":False}).json()["id"]
                url = "/api/analyses/" + ident
                before = wait(client, url)
                self.assertEqual((before["status"], before["retry_action"]), ("partial", "retry"))
                self.assertEqual(before["result"]["review_failures"][0]["kind"], "provider_invalid_response")
                self.assertEqual(posts, ["extraction", "context", "semantic-check"])
                bad = False
                self.assertEqual(client.post(url + "/retry").status_code, 202)
                after = wait(client, url)
                self.assertEqual(after["status"], "done")
                self.assertEqual(posts, ["extraction", "context", "semantic-check", "context"])
