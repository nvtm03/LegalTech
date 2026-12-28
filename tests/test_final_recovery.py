"""Incomplete v9 optional reviews must be recoverable without losing earlier work."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
import pipeline as pl
from tests.test_recheck_context import Q1, fake, risk


class ReviewRecoveryTests(unittest.TestCase):
    text = (f"1. {Q1}\n\n"
            "2. Заказчик перечисляет оплату в течение 30 дней.\n\n"
            "3. Заказчик перечисляет оплату в течение 10 дней.")

    def exercise(self, edit):
        log = []
        bad = True

        def remote(url, key, body=None, **options):
            prompt = body["contents"][0]["parts"][0]["text"]
            schema = body["generationConfig"]["responseSchema"]
            props = schema["properties"]
            if "conflicts" in props:
                log.append("topic")
                answer = {"bad": 1} if bad else {"conflicts": []}
            elif "reviews" in props:
                log.append("context")
                answer = {"reviews": [dict(index=r["index"], decision="keep", reason="Проверено", evidence=r["quote"])
                                      for r in json.loads(prompt)["risks"]]}
            else:
                log.append("extraction")
                answer, _ = fake([risk(Q1)], [])(prompt, schema)
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(answer, ensure_ascii=False)}]}}]}

        def analyze(*args, **kwargs):
            kwargs.update(segmentation="paragraphs", enable_llm_judge=False)
            return pl.analyze_document(*args, **kwargs)

        def wait(client, url):
            for _ in range(100):
                job = client.get(url).json()
                if job["status"] not in ("queued", "running"):
                    return job
                time.sleep(.01)
            self.fail("worker did not finish")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"GEMINI_API_KEY": "offline"}), \
                patch("app.analyze_document", side_effect=analyze), patch("model_client._request", side_effect=remote):
            with TestClient(app.create_app(Path(tmp) / "job.db"), base_url="http://localhost") as client:
                task = client.post("/api/analyses", json=dict(doc_type="terms", provider="google", fallback=False,
                                                              text=self.text)).json()
                url = "/api/analyses/" + task["id"]
                state = wait(client, url)
                self.assertEqual(state["status"], "partial")
                self.assertEqual(state["retry_action"], "retry")
                self.assertEqual(state["result"]["topic_review"], "unchecked")
                failure = state["result"]["review_failures"][0]
                self.assertEqual((failure["stage"], failure["kind"]), ("topic_conflicts", "invalid_review_response"))
                self.assertEqual(state["result"]["risks"][0]["context_review"], "keep")
                self.assertEqual(log[-2:], ["topic", "context"])
                initial_log = list(log)
                bad = False
                if edit:
                    block = state["result"]["blocks"][-1]
                    response = client.post(url + "/edit-block", json=dict(block_id=block["id"],
                                                                          new_text=block["text"].replace("10", "15"), expected_version=state["edit_version"]))
                    self.assertEqual(response.status_code, 200)
                else:
                    response = client.post(url + "/retry")
                    self.assertEqual(response.status_code, 202)
                final = wait(client, url)
                self.assertEqual(final["status"], "done")
                self.assertFalse(final["result"].get("partial", False))
                self.assertFalse(final["result"].get("review_failures"))
                self.assertEqual(final["result"]["topic_review"], "completed")
                if not edit:
                    self.assertEqual(log[len(initial_log):], ["topic"])
                else:
                    self.assertEqual(len(final["result"]["edit_history"]), 1)

    def test_bad_topic_packet_retries_only_the_failed_cached_call(self):
        self.exercise(edit=False)

    def test_successful_full_recheck_clears_previous_partial_state(self):
        self.exercise(edit=True)
