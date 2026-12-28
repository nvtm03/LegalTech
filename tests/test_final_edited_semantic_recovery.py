"""Resuming edited-context semantic review must not drop its exact pending evidence."""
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
from model_client import ModelError
from tests.test_recheck_context import fake, risk


class EditedSemanticRecoveryTests(unittest.TestCase):
    def exercise(self, mixed=False):
        text = ("1. Подписка продлевается только по заявлению.\n\n"
                "2. Подписка автоматически продлевается без заявления.")
        editing = False
        allow_success = False
        allow_context = False
        context_posts = []
        semantic_posts = []
        all_posts = []

        def remote(url, key, body=None, **options):
            prompt = body["contents"][0]["parts"][0]["text"]
            schema = body["config"]["responseSchema"]
            all_posts.append(prompt)
            if schema == pl.SEMANTIC_SCHEMA:
                semantic_posts.append(prompt)
                if editing and not allow_success:
                    raise ModelError("lost model response", retry_action="resume", transient=True,
                                     error_code="provider_timeout")
                content = {"reviews":[dict(id=row["id"], same_party=True, same_subject=True,
                                            incompatible=not editing, no_exception=not editing,
                                            reason="Проверены условия продления") for row in json.loads(prompt)]}
            elif "conflicts" in schema["properties"]:
                content = {"conflicts":[dict(left=0, right=1, same_scope=True, incompatible=True,
                                             no_exception=True, reason="Разный порядок продления")]}
            elif "reviews" in schema["properties"]:
                context_posts.append(prompt)
                if mixed and editing and not allow_context:
                    raise ModelError("lost context response", retry_action="resume", transient=True,
                                     error_code="provider_timeout")
                content = {"reviews":[dict(index=row["index"], decision="keep", reason="Проверено", evidence=row["quote"])
                                       for row in json.loads(prompt)["risks"]]}
            else:
                content, _ = fake([risk("Подписка продлевается только по заявлению.")] if mixed else [], [])(prompt, schema)
            return {"id":"job_" + str(len(all_posts)), "status":"done",
                    "result":{"text":json.dumps(content, ensure_ascii=False)}}

        def analyze(*args, **kwargs):
            return pl.analyze_document(*args, **{**kwargs, "segmentation":"paragraphs", "enable_llm_judge":False})

        def wait(client, url):
            for _ in range(100):
                job = client.get(url).json()
                if job["status"] not in ("queued","running"):
                    return job
                time.sleep(.01)
            self.fail("worker did not finish")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document", side_effect=analyze), patch("model_client._request",side_effect=remote):
            application = app.create_app(Path(tmp)/"job.db")
            with TestClient(application, base_url="http://localhost") as client:
                ident = client.post("/api/analyses", json={"text":text,"doc_type":"terms","provider":"router","fallback":False}).json()["id"]
                url = "/api/analyses/" + ident
                before = wait(client, url)
                self.assertEqual(before["status"], "done")
                self.assertTrue(before["result"]["verification_summary"]["semantic_reviews"])
                editing = True
                block = before["result"]["blocks"][0]
                data = {"block_id":block["id"],"new_text":block["text"]+" Подтверждение направляется по почте.",
                        "expected_version":before["edit_version"]}
                edited = client.post(url+"/edit-block", json=data)
                self.assertEqual(edited.status_code, 200)
                after = client.get(url).json()
                self.assertEqual(after["status"], "partial")
                self.assertEqual(after["result"]["review_failures"][0]["stage"], "semantic_judge")
                self.assertEqual(after["result"]["relations"][0]["semantic_status"], "unchecked")
                original_prompt = semantic_posts[-1]
                all_count = len(all_posts)
                self.assertIn("Подтверждение направляется по почте.", original_prompt)
                self.assertEqual(client.post(url+"/resume").status_code, 202)
                second = wait(client, url)
                self.assertEqual(second["status"], "partial")
                self.assertEqual(second["result"]["relations"][0]["semantic_status"], "unchecked")
                self.assertEqual(second["pending_attempts"], 2)
                self.assertEqual(len(all_posts), all_count)
                if mixed:
                    raw = application.state.db.execute("SELECT failed_call_key FROM jobs WHERE id=?", (ident,)).fetchone()[0]
                    self.assertEqual({value["stage"]:value["count"] for value in json.loads(raw)["pending"].values()},
                                     {"context_review":1, "semantic_judge":2})
                allow_success = True
                self.assertEqual(client.post(url+"/retry", json={"confirm_new_request":True}).status_code,202)
                final = wait(client, url)
                if mixed:
                    self.assertEqual(final["status"], "partial")
                    self.assertEqual(final["result"]["relations"], [])
                    self.assertEqual([f["stage"] for f in final["result"]["review_failures"]], ["context_review"])
                    self.assertEqual(len(all_posts), all_count+1)
                    original_context = context_posts[-1]
                    allow_context = True
                    self.assertEqual(client.post(url+"/resume").status_code, 202)
                    final = wait(client, url)
                    self.assertEqual(context_posts[-1], original_context)
                self.assertEqual(final["status"], "done")
                self.assertEqual(final["result"]["relations"], [])
                self.assertEqual(final["result"]["verification_summary"]["semantic_reviews"][0]["decision"], "tension")
                self.assertFalse(final["result"].get("review_failures"))
                self.assertEqual(semantic_posts[-1], original_prompt)
                self.assertEqual(len(all_posts), all_count+1+int(mixed))
                self.assertEqual(len(final["result"]["edit_history"]), 1)


    def test_exact_edited_semantic_request_remains_pending_until_confirmed_retry(self):
        self.exercise()

    def test_mixed_context_pending_preserved_and_resolved_separately(self):
        self.exercise(mixed=True)
