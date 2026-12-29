"""Red->green tests for audit item 1 (61691f9): fallback=true on Router 429 and POST 503/network drop."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from model_client import ModelError


def _wait(client, url):
    for _ in range(300):
        row = client.get(url).json()
        if row["status"] not in ("queued", "running"):
            return row
        time.sleep(0.01)
    raise AssertionError("worker did not finish")


def _start(client, fallback=True, provider="router"):
    resp = client.post(
        "/api/analyses",
        json={
            "text": "1. Стороны согласовали условия оказания услуг.",
            "doc_type": "terms",
            "provider": provider,
            "model": "gemini-3.1-flash-lite",
            "fallback": fallback,
        },
    )
    assert resp.status_code == 202
    return "/api/analyses/" + resp.json()["id"]


class AuditItem1FallbackTests(unittest.TestCase):
    def test_fastapi_fallback_true_router_429_switches_to_next_model(self):
        posts = []

        def remote(url, key, body=None, **options):
            model = body.get("model", "google")
            posts.append(model)
            if model == "gemini-3.1-flash-lite":
                raise ModelError("rate limit", http_status=429, transient=True)
            return {
                "id": "job_fallback_ok",
                "status": "done",
                "result": {"text": "{}", "usage": {"total": 11}},
            }

        def analyze(*args, client, **kwargs):
            _, meta = client("fixture", {"type": "object"}, provider="router", model="gemini-3.1-flash-lite")
            return {"blocks": [], "risks": [], "calls": [meta]}

        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic", "GEMINI_API_KEY": "synthetic"}), \
                patch("app.analyze_document", side_effect=analyze), \
                patch("model_client._request", side_effect=remote), \
                patch("model_client.time.sleep"):
            with TestClient(app.create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                job = _wait(client, _start(client, fallback=True))
                self.assertEqual(job["status"], "done")
                self.assertEqual(posts, ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"])
                self.assertEqual(job["result"]["calls"][0]["served_by"], "gemini-3.5-flash-lite")

    def test_fastapi_fallback_true_stops_only_when_all_models_429(self):
        posts = []

        def remote(url, key, body=None, **options):
            posts.append(body.get("model", "google") if "model" in body else "google")
            raise ModelError("rate limit", http_status=429, transient=True)

        def analyze(*args, client, **kwargs):
            from product_review import mark_review_incomplete
            result = {"blocks": [], "risks": [], "calls": []}
            for stage in ("first", "second"):
                try:
                    _, meta = client(stage, {"type": "object"}, provider="router", model="gemini-3.1-flash-lite")
                    result["calls"].append(dict(meta, stage=stage))
                except ModelError as exc:
                    mark_review_incomplete(result, exc, stage=stage)
            return result

        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic", "GEMINI_API_KEY": "synthetic"}), \
                patch("app.analyze_document", side_effect=analyze), \
                patch("model_client._request", side_effect=remote), \
                patch("model_client.time.sleep"):
            with TestClient(app.create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                job = _wait(client, _start(client, fallback=True))
                self.assertEqual(job["status"], "partial")
                self.assertEqual(
                    posts,
                    [
                        "gemini-3.1-flash-lite",
                        "gemini-3.5-flash-lite",
                        "gemini-3.6-flash",
                        "gemini-3.8-flash",
                        "google",
                    ],
                )
                kinds = [f["kind"] for f in job["result"]["review_failures"]]
                self.assertEqual(kinds, ["provider_http_error", "quota_paused"])

    def test_fastapi_fallback_true_router_post_503_and_timeout_switch_and_record_duplicate(self):
        for exc in (
            ModelError("service unavailable", http_status=503, transient=True),
            ModelError("timeout", retry_action="resume", transient=True, error_code="provider_timeout"),
        ):
            with self.subTest(http=exc.http_status, code=exc.error_code):
                posts = []

                def remote(url, key, body=None, **options):
                    model = body.get("model", "google")
                    posts.append(model)
                    if model == "gemini-3.1-flash-lite":
                        raise exc
                    return {
                        "id": "job_fallback_after_503",
                        "status": "done",
                        "result": {"text": "{}", "usage": {"total": 7}},
                    }

                def analyze(*args, client, **kwargs):
                    _, meta = client("fixture", {"type": "object"}, provider="router", model="gemini-3.1-flash-lite")
                    return {"blocks": [], "risks": [], "calls": [meta]}

                with tempfile.TemporaryDirectory() as tmp, \
                        patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic", "GEMINI_API_KEY": "synthetic"}), \
                        patch("app.analyze_document", side_effect=analyze), \
                        patch("model_client._request", side_effect=remote), \
                        patch("model_client.time.sleep"):
                    with TestClient(app.create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                        job = _wait(client, _start(client, fallback=True))
                        self.assertEqual(job["status"], "done")
                        self.assertEqual(posts, ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"])
                        terminal = job["reported_terminal_consumption"]
                        self.assertTrue(any(r.get("possible_duplicate") for r in terminal))
                        self.assertTrue(any(r.get("outcome") == "possible_duplicate_submission" for r in terminal))

    def test_fastapi_fallback_true_resume_after_all_503_retries_once_and_records_duplicate(self):
        posts = []
        recover = False

        def remote(url, key, body=None, **options):
            model = body.get("model", "google")
            posts.append(model)
            if not recover:
                raise ModelError("service unavailable", http_status=503, transient=True)
            return {
                "id": "job_recovered_on_resume",
                "status": "done",
                "result": {"text": "{}", "usage": {"total": 9}},
            }

        def analyze(*args, client, **kwargs):
            _, meta = client("fixture", {"type": "object"}, provider="router", model="gemini-3.1-flash-lite")
            return {"blocks": [], "risks": [], "calls": [meta]}

        with tempfile.TemporaryDirectory() as tmp, \
                patch("app.load_env"), \
                patch("model_client.load_env"), \
                patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}, clear=False), \
                patch("app.analyze_document", side_effect=analyze), \
                patch("model_client._request", side_effect=remote), \
                patch("model_client.time.sleep"):
            os.environ.pop("GEMINI_API_KEY", None)
            with TestClient(app.create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                url = _start(client, fallback=True)
                first = _wait(client, url)
                self.assertEqual((first["status"], first["retry_action"]), ("failed", "resume"))
                self.assertEqual(
                    posts,
                    ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"],
                )
                recover = True
                self.assertEqual(client.post(url + "/resume").status_code, 202)
                second = _wait(client, url)
                self.assertEqual(second["status"], "done")
                self.assertEqual(posts[-1], "gemini-3.1-flash-lite")
                terminal = second["reported_terminal_consumption"]
                self.assertTrue(any(r.get("possible_duplicate") for r in terminal))

    def test_fastapi_fallback_false_keeps_old_no_switch_behavior(self):
        for exc, expected_code in (
            (ModelError("rate limit", http_status=429, transient=True), "provider_http_error"),
            (ModelError("service unavailable", http_status=503, transient=True), "router_submission_unknown"),
        ):
            with self.subTest(http=exc.http_status):
                posts = []

                def remote(url, key, body=None, **options):
                    posts.append(body.get("model", "google"))
                    raise exc

                def analyze(*args, client, **kwargs):
                    _, meta = client("fixture", {"type": "object"}, provider="router", model="gemini-3.1-flash-lite")
                    return {"blocks": [], "risks": [], "calls": [meta]}

                with tempfile.TemporaryDirectory() as tmp, \
                        patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic", "GEMINI_API_KEY": "synthetic"}), \
                        patch("app.analyze_document", side_effect=analyze), \
                        patch("model_client._request", side_effect=remote), \
                        patch("model_client.time.sleep"):
                    with TestClient(app.create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                        url = _start(client, fallback=False)
                        first = _wait(client, url)
                        self.assertEqual((first["status"], first["retry_action"]), ("failed", "resume"))
                        self.assertEqual(posts, ["gemini-3.1-flash-lite"])
                        if expected_code == "router_submission_unknown":
                            self.assertEqual(client.post(url + "/resume").status_code, 202)
                            second = _wait(client, url)
                            self.assertEqual(second["status"], "failed")
                            self.assertEqual(posts, ["gemini-3.1-flash-lite"])

    def test_fastapi_editor_suggest_block_fallback_true_switches_on_429_and_503(self):
        import json
        from tests.test_block_editor_api import _seed_done_job, _REVISED

        for exc, expect_dup in (
            (ModelError("rate limit", http_status=429, transient=True), False),
            (ModelError("service unavailable", http_status=503, transient=True), True),
        ):
            with self.subTest(http=exc.http_status):
                posts = []

                def remote(url, key, body=None, **options):
                    model = body.get("model", "google")
                    posts.append(model)
                    if model == "gemini-3.1-flash-lite":
                        raise exc
                    return {
                        "id": "job_editor_fallback",
                        "status": "done",
                        "result": {
                            "text": json.dumps({"new_text": _REVISED, "changes_summary": "Уточнено."}, ensure_ascii=False),
                            "usage": {"total": 10},
                        },
                    }

                with tempfile.TemporaryDirectory() as tmp, \
                        patch("app.load_env"), \
                        patch("model_client.load_env"), \
                        patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic", "GEMINI_API_KEY": "synthetic"}), \
                        patch("model_client._request", side_effect=remote), \
                        patch("model_client.time.sleep"):
                    application = app.create_app(Path(tmp) / "job.db")
                    with TestClient(application, base_url="http://localhost") as client:
                        ident, _ = _seed_done_job(client, application, "")
                        url = "/api/analyses/" + ident
                        old = client.get(url).json()
                        cfg = dict(old["input"], provider="router", model="gemini-3.1-flash-lite", fallback=True)
                        with application.state.db as db:
                            db.execute("UPDATE jobs SET input=? WHERE id=?", (json.dumps(cfg), ident))
                        state = client.get(url).json()
                        resp = client.post(
                            url + "/suggest-block",
                            json={"block_id": "b002", "expected_version": state["edit_version"]},
                        )
                        self.assertEqual(resp.status_code, 200)
                        self.assertEqual(posts, ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"])
                        if expect_dup:
                            after = client.get(url).json()
                            self.assertTrue(any(r.get("possible_duplicate") for r in after["reported_terminal_consumption"]))


if __name__ == "__main__":
    unittest.main()
