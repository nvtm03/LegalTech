"""Editor retries must reuse unresolved Router work rather than silently pay twice."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app
from model_client import ModelError
from tests.test_block_editor_api import _seed_done_job, _REVISED


class EditorRouterRecoveryTests(unittest.TestCase):
    def exercise(self, route, pending=False):
        posts, gets = [], []

        def legal_state(state):
            # Usage observations may grow even when a suggestion is not
            # applied. The actual document/version/history must not change.
            state = dict(state)
            state["result"] = dict(state["result"])
            for name in ("reported_terminal_consumption", "reported_successful_consumption", "observed_completed_calls"):
                state.pop(name, None)
                state["result"].pop(name, None)
            return state

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic",
                                                                                "LLM_TIMEOUT_SECONDS": "1"}):
            app = create_app(Path(directory) / "job.db")
            with TestClient(app, base_url="http://localhost") as client:
                ident, _ = _seed_done_job(client, app, "")
                url = "/api/analyses/" + ident
                original = client.get(url).json()
                saved_input = dict(original["input"], provider="router", fallback=False)
                with app.state.db as db:
                    db.execute("UPDATE jobs SET input=? WHERE id=?", (json.dumps(saved_input), ident))
                before = client.get(url).json()
                payload = {"block_id": "b002", "expected_version": before["edit_version"]}
                if route == "edit":
                    payload["new_text"] = _REVISED
                end = url + "/" + route + "-block"

                def remote(url, key, body=None, **options):
                    answer = json.dumps({"new_text": _REVISED, "changes_summary": "Уточнено."}, ensure_ascii=False)
                    if body is None:
                        gets.append(url.rsplit("/", 1)[-1])
                        return {"id": "job_pending", "status": "done", "result": {"text": answer}}
                    prompt = body["contents"][0]["parts"][0]["text"]
                    posts.append(prompt)
                    if route == "rewrite" and "<current_block>" in prompt:
                        return {"id": "job_suggestion", "status": "done", "result": {"text": answer}}
                    if pending:
                        return {"id": "job_pending", "status": "queued"}
                    raise ModelError("lost submission response", retry_action="resume", transient=True,
                                     error_code="provider_timeout")

                with patch("model_client._request", side_effect=remote), patch("model_client.time.sleep"):
                    for _ in range(2):
                        response = client.post(end, json=payload)
                        self.assertEqual(response.status_code, 502)
                        current = client.get(url).json()
                        self.assertEqual(legal_state(current), legal_state(before))
                        self.assertEqual(current["observed_completed_calls"], 1 if route == "rewrite" else 0)
                    expected_posts = 2 if route == "rewrite" else 1
                    self.assertEqual(len(posts), expected_posts)
                    if pending:
                        self.assertEqual(gets, [])
                        with patch.dict(os.environ, {"LLM_TIMEOUT_SECONDS": "60"}):
                            response = client.post(end, json=payload)
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.json()["new_text"], _REVISED)
                        self.assertEqual(len(posts), expected_posts)
                        self.assertEqual(gets, ["job_pending"])
                        current = client.get(url).json()
                        self.assertEqual(legal_state(current), legal_state(before))
                        self.assertEqual(current["observed_completed_calls"], 1)
                        self.assertEqual(current["reported_successful_consumption"][0]["job_id"], "job_pending")

    def test_suggest_retries_unknown_submission_without_model_duplication(self):
        self.exercise("suggest")

    def test_manual_edit_retries_unknown_risk_review_without_model_duplication(self):
        self.exercise("edit")

    def test_rewrite_reuses_completed_suggestion_and_unknown_risk_review(self):
        self.exercise("rewrite")

    def test_suggest_polls_original_pending_job_and_returns_success(self):
        self.exercise("suggest", pending=True)


    def test_partial_context_after_edit_keeps_private_pending_state(self):
        import time
        import pipeline as pl
        from tests.test_recheck_context import Q1, fake, risk

        text = f"1. {Q1}\n\n2. Стороны обмениваются актами по электронной почте.\n\n3. Оплата производится в течение 10 дней."
        altered = Q1.replace("любые убытки", "все убытки")
        changed = False
        posts = []

        def remote(url, key, body=None, **options):
            prompt = body["contents"][0]["parts"][0]["text"]
            schema = body["config"]["responseSchema"]
            props = schema["properties"]
            posts.append(prompt)
            if "reviews" in props:
                if changed:
                    raise ModelError("lost context submission", retry_action="resume", transient=True,
                                     error_code="provider_timeout")
                content = {"reviews": [dict(index=r["index"], decision="keep", reason="Проверено", evidence=r["quote"])
                                       for r in json.loads(prompt)["risks"]]}
            elif "conflicts" in props:
                content = {"conflicts": []}
            else:
                content, _ = fake([risk(altered if changed else Q1)], [])(prompt, schema)
            return {"id": "job_" + str(len(posts)), "status": "done",
                    "result": {"text": json.dumps(content, ensure_ascii=False)}}

        def analyze(*args, **kwargs):
            kwargs.update(segmentation="paragraphs", enable_llm_judge=False)
            return pl.analyze_document(*args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}), \
                patch("app.analyze_document", side_effect=analyze), patch("model_client._request", side_effect=remote):
            application = create_app(Path(directory) / "job.db")
            with TestClient(application, base_url="http://localhost") as client:
                ident = client.post("/api/analyses", json={"text":text, "doc_type":"terms", "provider":"router",
                                                            "fallback":False}).json()["id"]
                url = "/api/analyses/" + ident
                for _ in range(100):
                    before = client.get(url).json()
                    if before["status"] != "queued" and before["status"] != "running":
                        break
                    time.sleep(.01)
                self.assertEqual(before["status"], "done")
                changed = True
                block = before["result"]["blocks"][0]
                response = client.post(url + "/edit-block", json={"block_id":block["id"], "new_text":block["text"].replace(Q1, altered),
                                                                   "expected_version":before["edit_version"]})
                self.assertEqual(response.status_code, 200)
                after = client.get(url).json()
                self.assertEqual(after["status"], "partial")
                self.assertEqual(after["retry_action"], "resume")
                self.assertTrue(after["restart_available"])
                self.assertEqual(after["pending_attempts"], 1)
                self.assertEqual(response.json()["restart_available"], True)
                self.assertEqual(after["result"]["review_failures"][0]["stage"], "context_review")
                self.assertFalse(any("_checkpoint_key" in call for call in after["result"]["calls"]))
                self.assertNotIn("_pending_call_keys", after["result"])
                self.assertIn(altered, after["input"]["text"])
                self.assertEqual(len(after["result"]["edit_history"]), 1)
                context_prompt = posts[-1]
                self.assertEqual(client.post(url + "/resume").status_code, 202)
                for _ in range(100):
                    resumed = client.get(url).json()
                    if resumed["status"] not in ("queued", "running"):
                        break
                    time.sleep(.01)
                self.assertEqual(resumed["status"], "partial")
                self.assertEqual(resumed["pending_attempts"], 2)
                self.assertEqual(posts.count(context_prompt), 1)
                self.assertEqual(len(resumed["result"]["edit_history"]), 1)

    def test_editor_with_fallback_disabled_does_not_retry_transient_google_errors(self):
        attempts = []

        def remote(url, key, body=None, **options):
            attempts.append(url)
            raise ModelError("temporary outage", http_status=503, transient=True)

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic",
                                                                                "LLM_TIMEOUT_SECONDS": "60"}):
            app = create_app(Path(directory) / "job.db")
            with TestClient(app, base_url="http://localhost") as client:
                ident, _ = _seed_done_job(client, app, "")
                url = "/api/analyses/" + ident
                original = client.get(url).json()
                saved_input = dict(original["input"], provider="google", fallback=False)
                with app.state.db as db:
                    db.execute("UPDATE jobs SET input=? WHERE id=?", (json.dumps(saved_input), ident))
                before = client.get(url).json()
                with patch("model_client._request", side_effect=remote), patch("model_client.time.sleep"):
                    response = client.post(url + "/suggest-block",
                                           json={"block_id": "b002", "expected_version": before["edit_version"]})
                self.assertEqual(response.status_code, 502)
                self.assertEqual(len(attempts), 1)
