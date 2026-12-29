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

    def test_topic_scope_cap_marks_result_partial_with_review_failure(self):
        import product_review as pr

        blocks = [
            {"id": f"b{i:03d}", "start": i * 200, "end": i * 200 + 120,
             "text": f"{i}.1. Срок оплаты услуг составляет {i + 10} календарных дней.\n"
                     f"{i}.2. Срок оплаты услуг составляет {i + 30} календарных дней."}
            for i in range(1, 9)
        ]
        result = {"blocks": blocks, "relations": [], "calls": [], "open_questions": []}

        def client(prompt, schema, **options):
            props = schema["properties"]
            if "conflicts" in props:
                return {"conflicts": [
                    {"left": idx * 2, "right": idx * 2 + 1,
                     "same_scope": True, "no_exception": True, "incompatible": True,
                     "reason": "Разные сроки оплаты."}
                    for idx in range(7)
                ]}, {"provider": "router", "model": "test", "served_by": "test"}
            return {"reason": "Разные разделы.", "same_obligation": True}, {"provider": "router", "model": "test", "served_by": "test"}

        # Give each clause a distinct parent heading so parent_scope differs.
        for idx, b in enumerate(blocks, 1):
            b["text"] = f"{idx}. Раздел {idx}\n{idx}.1. Срок оплаты составляет {idx + 10} дней.\n{idx + 10}. Раздел B\n{idx + 10}.1. Срок оплаты составляет {idx + 30} дней."
            b["start"] = idx * 300
            b["end"] = b["start"] + len(b["text"])

        pr.find_conflicts(result, client=client)
        self.assertEqual(result["topic_review"], "unchecked")
        self.assertTrue(result.get("partial"))
        self.assertTrue(any(f.get("stage") == "topic_scope" for f in result.get("review_failures", [])))

    def test_open_question_citing_existing_clause_is_annotated(self):
        import product_review as pr

        result = {
            "blocks": [
                {"id": "b001", "start": 0, "end": 80, "text": "4.4 В случае расторжения договора по инициативе Заказчика средства возвращаются."},
                {"id": "b002", "start": 90, "end": 160, "text": "8.6.3 по инициативе Заказчика в порядке п. 4.4. настоящего Договора."},
            ],
            "open_questions": [
                {
                    "block_id": "b002",
                    "quote": "8.6.3 по инициативе Заказчика в порядке п. 4.4. настоящего Договора.",
                    "missing_fact": "Пункт 4.4 не представлен в предоставленном тексте, условия отказа неизвестны.",
                    "question_for_lawyer": "Предусматривает ли пункт 4.4 право на отказ?",
                }
            ],
        }
        pr.annotate_open_question_refs(result)
        q = result["open_questions"][0]
        self.assertEqual(q.get("resolved_block_ids"), ["b001"])
        self.assertTrue(q.get("internal_clause_present"))
