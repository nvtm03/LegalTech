"""The existing API keeps model choices server-validated and immutable on resume."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import create_app
from model_client import ModelError


class ModelChoiceTests(unittest.TestCase):
    def test_selected_router_model_and_fallback_are_preserved_on_resume(self):
        seen = []
        def analyze(text, doc_type, **kwargs):
            client = kwargs['client']
            seen.append((kwargs['provider'], kwargs['model'], client.keywords['router_fallback'],
                         client.keywords['fallback_models'], client.keywords['cross_provider_fallback']))
            if len(seen) == 1:
                raise ModelError("temporary", retry_action="resume", transient=True)
            return {"blocks": [], "risks": [], "calls": []}

        def wait(client, url):
            for _ in range(100):
                job = client.get(url).json()
                if job["status"] not in ("queued", "running"):
                    return job
                time.sleep(.01)
            self.fail("worker did not finish")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document", side_effect=analyze):
            with TestClient(create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                health = client.get("/api/health").json()
                self.assertIn("gemini-3.5-flash-lite", health["models_by_provider"]["router"])
                payload = {"text":"Синтетический текст договора для теста", "doc_type":"terms", "provider":"router",
                           "model":"gemini-3.5-flash-lite", "fallback":False}
                invalid = client.post("/api/analyses", json={**payload, "model":"gemini-3.5-flash"})
                self.assertEqual(invalid.status_code, 422)
                self.assertEqual(seen, [])
                ident = client.post("/api/analyses", json=payload).json()["id"]
                url = "/api/analyses/" + ident
                self.assertEqual(wait(client, url)["status"], "failed")
                self.assertEqual(client.post(url + "/resume").status_code, 202)
                job = wait(client, url)
                self.assertEqual(job["status"], "done")
                self.assertEqual(job["input"], payload)
                self.assertEqual(seen, [("router", "gemini-3.5-flash-lite", False, None, False)] * 2)

