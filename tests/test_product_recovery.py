import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app
from model_client import ModelError
from pipeline import review_relations


class RecoveryTests(unittest.TestCase):
    def test_google_resume_uses_completed_calls_and_explicit_retry(self):
        for status in (429, 503):
            attempts = []

            def analyze(*args, client, **kwargs):
                for part in ("first", "second"):
                    client(part, {"type": "object"}, provider="google", model="gemini-3.1-flash-lite")
                return dict(blocks=[], risks=[])

            def remote(url, key, body=None, **kwargs):
                prompt = body["contents"][0]["parts"][0]["text"]
                attempts.append(prompt)
                if prompt == "second" and attempts.count(prompt) == 1:
                    raise ModelError("temporary", http_status=status, transient=True)
                return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}

            with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                    patch("app.analyze_document", side_effect=analyze), patch("model_client._request", side_effect=remote):
                with TestClient(create_app(Path(directory)/"retry.db"), base_url="http://localhost") as client:
                    task = client.post("/api/analyses", json={"provider": "google", "fallback": False,
                                       "text": "Документ для проверки продолжения анализа"}).json()
                    url = "/api/analyses/" + task["id"]
                    for state in ("failed", "done"):
                        for _ in range(100):
                            job = client.get(url).json()
                            if job["status"] == state:
                                break
                            time.sleep(.01)
                        self.assertEqual(job["status"], state)
                        if state == "failed":
                            self.assertEqual(client.post(url + "/" + job["retry_action"]).status_code, 202)
                    self.assertEqual(attempts, ["first", "second", "second"])

    def test_no_paid_selection_for_full_candidate_budget(self):
        blocks = [dict(id=f"b{i}", title="Оплата", summary="Сумма", text="Оплата услуг. " * 120) for i in range(6)]
        def client(prompt, schema, **kwargs):
            self.assertIn("relations", schema["properties"])
            return {"relations": []}, {}
        _, calls, _ = review_relations(blocks, client=client, max_pairs=2, deterministic_candidates=True,
                                      priority_block_ids=["b0", "b1", "b2"], product_review=True)
        self.assertEqual(len(calls), 1)

    def test_application_changes_provider_model_on_nonquota_provider_failure(self):
        for status in (503,):
            seen = []

            def analyze(*args, client, **kwargs):
                _, meta = client("test", {"type": "object"}, provider="google", model="gemini-3.1-flash-lite")
                return dict(blocks=[], risks=[], calls=[meta])

            def remote(url, *args, **kwargs):
                seen.append(url.split("/models/")[1].split(":")[0])
                if seen[-1] == "gemini-3.1-flash-lite":
                    raise ModelError("temporary", http_status=status, transient=True)
                return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}

            with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                    patch("app.analyze_document", side_effect=analyze), patch("model_client._request", side_effect=remote), \
                    patch("model_client.time.sleep", return_value=None):
                with TestClient(create_app(Path(directory)/"retry.db"), base_url="http://localhost") as client:
                    task = client.post("/api/analyses", json={"provider": "google",
                                       "text": "Документ для проверки резервной модели"}).json()
                    for _ in range(100):
                        job = client.get("/api/analyses/" + task["id"]).json()
                        if job["status"] == "done":
                            break
                    self.assertEqual(job["status"], "done")
                    self.assertNotEqual(seen[0], seen[-1])
                    self.assertEqual(job["result"]["calls"][0]["served_by"], seen[-1])

    def test_optional_transport_failure_offers_resume(self):
        from tests.test_recheck_context import T, Q1, fake, risk
        from pipeline import analyze_document
        def client(prompt, schema, **options):
            if "reviews" in schema["properties"]:
                raise ModelError("temporary", http_status=503, transient=True)
            return fake([risk(Q1)], [])(prompt, schema, **options)
        result = analyze_document(T, "terms", variant="methodology", client=client, segmentation="paragraphs",
                                  product_review=True)
        self.assertTrue(result.get("partial"))
        self.assertEqual(result["risks"][0]["context_review"], "unchecked")
        self.assertEqual(result["relation_review"]["retry_action"], "resume")

    def test_classifier_outage_is_retryable_and_not_a_successful_empty_report(self):
        for status in (429, 503):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory, \
                    patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                    patch("model_client._request") as remote:
                remote.side_effect = [
                    ModelError("temporary", http_status=status, transient=True),
                    {"candidates": [{"content": {"parts": [{"text": '{"doc_type":"terms","confidence":0.2}'}]}}]},
                ]
                with TestClient(create_app(Path(directory)/"type.db"), base_url="http://localhost") as client:
                    task = client.post("/api/analyses", json={"provider": "google", "fallback": False,
                                       "text": "Стороны определяют дальнейший порядок работы."}).json()
                    url = "/api/analyses/" + task["id"]
                    for state in ("failed", "done"):
                        for _ in range(100):
                            job = client.get(url).json()
                            if job["status"] not in ("queued", "running"):
                                break
                            time.sleep(.01)
                        self.assertEqual(job["status"], state)
                        if state == "failed":
                            self.assertIsNone(job.get("result"))
                            self.assertEqual(client.post(url + "/" + job["retry_action"]).status_code, 202)
                    self.assertTrue(job["result"]["rules_only"])
                    self.assertEqual(job["result"]["calls"][0]["stage"], "classification")
                    self.assertEqual(remote.call_count, 2)
