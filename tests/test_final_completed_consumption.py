"""Observed parsed model responses survive failed legal results without double accounting."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from model_client import ModelError, generate_json
from product_review import mark_review_incomplete

MODEL="gemini-3.1-flash-lite"


def wait(client,url):
    for _ in range(200):
        row=client.get(url).json()
        if row["status"] not in ("queued","running"):return row
        time.sleep(.01)
    raise AssertionError("worker did not finish")


def start(client,provider="router",fallback=False):
    response=client.post("/api/analyses",json={"text":"Договор: стороны согласовали порядок предоставления услуг.",
                            "doc_type":"terms","provider":provider,"model":MODEL,"fallback":fallback})
    assert response.status_code==202
    return "/api/analyses/"+response.json()["id"]


class CompletedConsumptionTests(unittest.TestCase):
    def exercise_hard_failure(self,provider):
        posts=[]
        allowed=False
        def remote(url,key,body=None,**options):
            prompt=body["contents"][0]["parts"][0]["text"]
            posts.append(prompt)
            if prompt=="mandatory-B" and not allowed:
                raise ModelError("limited",http_status=429,transient=True)
            usage=77 if prompt=="mandatory-A" else 12
            if provider=="router":
                return {"id":"job_done_first" if prompt=="mandatory-A" else "job_done_second","status":"done",
                        "result":{"text":"{}","usage":{"total":usage}}}
            return {"candidates":[{"content":{"parts":[{"text":"{}"}]}}],
                    "usageMetadata":{"totalTokenCount":usage}}
        def analyze(*args,client,**kwargs):
            calls=[]
            for stage in ("mandatory-A","mandatory-B"):
                _,meta=client(stage,{"type":"object"},provider=provider,model=MODEL)
                calls.append(dict(meta,stage=stage))
            return dict(blocks=[],risks=[],calls=calls)
        key="ROUTER_API_KEY" if provider=="router" else "GEMINI_API_KEY"
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{key:"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote):
            path=Path(tmp)/"job.db"
            with TestClient(app.create_app(path),base_url="http://localhost") as client:
                url=start(client,provider)
                first=wait(client,url)
                self.assertEqual((first["status"],first["retry_action"]),("failed","resume"))
                self.assertIsNone(first["result"])
                self.assertIn("observed_completed_calls",first)
                self.assertEqual(first["observed_completed_calls"],1)
                before=first["reported_successful_consumption"]
                self.assertEqual(len(before),1)
                self.assertEqual(before[0]["usage"],{"total":77} if provider=="router" else {"totalTokenCount":77})
                self.assertTrue(before[0]["usage_reported"])
                self.assertEqual(before[0]["outcome"],"parsed_response")
                self.assertTrue(before[0]["counts_as_success"])
                self.assertEqual(first["reported_terminal_consumption"],[])
                if provider=="router":self.assertEqual(before[0]["job_id"],"job_done_first")
                cookies=client.cookies
            reopened=app.create_app(path)
            with TestClient(reopened,base_url="http://localhost",cookies=cookies) as client:
                self.assertEqual(client.get(url).json()["reported_successful_consumption"],before)
                allowed=True
                self.assertEqual(client.post(url+"/resume").status_code,202)
                second=wait(client,url)
                self.assertEqual(second["status"],"done")
                self.assertEqual(second["observed_completed_calls"],2)
                self.assertEqual(len(second["result"]["calls"]),2)
                self.assertEqual(second["reported_successful_consumption"][0],before[0])
                self.assertEqual(second["result"]["reported_successful_consumption"],second["reported_successful_consumption"])
                self.assertEqual(len({x["attempt_id"] for x in second["reported_successful_consumption"]}),2)
                self.assertEqual(posts,["mandatory-A","mandatory-B","mandatory-B"])
                self.assertTrue(second["result"]["calls"][0]["resumed"])
                self.assertFalse(any("_reported_successful_consumption" in c for c in second["result"]["calls"]))
                other=TestClient(reopened,base_url="http://localhost")
                try:self.assertEqual(other.get(url).status_code,404)
                finally:other.close()
                self.assertEqual(client.delete(url).status_code,204)
                self.assertEqual(reopened.state.db.execute("SELECT COUNT(*) FROM reported_model_consumption").fetchone()[0],0)

    def test_router_hard_failure_then_restart_and_resume_preserves_completed_usage_once(self):
        self.exercise_hard_failure("router")

    def test_google_direct_response_without_provider_id_has_stable_cached_attempt_identity(self):
        self.exercise_hard_failure("google")

    def test_partial_with_successful_fallback_and_bad_terminal_attempt_does_not_double_count(self):
        posts=[]
        allowed=False
        def remote(url,key,body=None,**options):
            prompt=body["contents"][0]["parts"][0]["text"]
            model=body.get("model","google")
            posts.append((prompt,model))
            if prompt=="extract":
                if model==MODEL:
                    return {"id":"job_bad","status":"done","result":{"text":"bad json","usage":{"total":123}}}
                return {"id":"job_fallback","status":"done","result":{"text":"{}","usage":{"total":10}}}
            if not allowed:raise ModelError("limited",http_status=429,transient=True)
            return {"id":"job_review","status":"done","result":{"text":"{}","usage":{"total":7}}}
        def analyze(*args,client,**kwargs):
            result=dict(blocks=[],risks=[],calls=[])
            for stage in ("extract","review"):
                try:
                    _,meta=client(stage,{"type":"object"},provider="router",model=MODEL)
                    result["calls"].append(dict(meta,stage=stage))
                except ModelError as exc:
                    mark_review_incomplete(result,exc,stage="context_review")
            return result
        with tempfile.TemporaryDirectory() as tmp,patch("app.load_env"),patch("model_client.load_env"), \
                patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                url=start(client,fallback=True)
                first=wait(client,url)
                self.assertEqual(first["status"],"partial")
                self.assertIn("observed_completed_calls",first)
                self.assertEqual(first["observed_completed_calls"],1)
                self.assertEqual(len(first["result"]["calls"]),1)
                self.assertEqual(first["reported_successful_consumption"][0]["job_id"],"job_fallback")
                self.assertEqual(first["reported_terminal_consumption"][0]["job_id"],"job_bad")
                allowed=True
                self.assertEqual(client.post(url+"/resume").status_code,202)
                after=wait(client,url)
                self.assertEqual(after["status"],"done")
                self.assertEqual(after["observed_completed_calls"],2)
                self.assertEqual(len(after["result"]["calls"]),2)
                self.assertEqual(len(after["reported_terminal_consumption"]),1)
                ids=[r["attempt_id"] for r in after["reported_successful_consumption"]+after["reported_terminal_consumption"]]
                self.assertEqual(len(set(ids)),3)
                self.assertEqual(sum(p[0]=="extract" for p in posts),2)

    def test_successful_usage_scrub_and_missing_usage_is_not_fabricated(self):
        seen=[]
        def remote(url,key,body=None,**options):
            prompt=body["contents"][0]["parts"][0]["text"]
            seen.append(prompt)
            if prompt=="unsafe":
                return {"id":"job_private\nsecret","status":"done","fallback":{"served_by":["bad"]},
                        "result":{"text":"{}","usage":{"total":-1,"input":10,"unsafe":"secret","output":True}}}
            return {"id":"job_no_usage","status":"done","result":{"text":"{}"}}
        def analyze(*args,client,**kwargs):
            calls=[]
            for stage in ("unsafe","no_usage"):
                _,meta=client(stage,{"type":"object"},provider="router",model=MODEL)
                calls.append(dict(meta,stage=stage))
            return dict(blocks=[],risks=[],calls=calls)
        with tempfile.TemporaryDirectory() as tmp,patch("app.load_env"),patch("model_client.load_env"), \
                patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                row=wait(client,start(client))
                self.assertEqual(row["status"],"done")
                self.assertIn("observed_completed_calls",row)
                self.assertEqual(row["observed_completed_calls"],2)
                a,b=row["reported_successful_consumption"]
                self.assertEqual(a["usage"],{"input":10})
                self.assertEqual(a["served_by"],"unknown")
                self.assertNotIn("job_id",a)
                self.assertNotIn("secret",json.dumps(a))
                self.assertEqual(b["usage"],{})
                self.assertFalse(b["usage_reported"])
                self.assertNotIn("secret",str(row["result"]["calls"]))

    def test_legacy_direct_cache_without_attempt_id_is_not_promoted_to_new_observation(self):
        cache={}
        def checkpoint(key,value=None):
            if value is not None:cache[key]=value
            return cache.get(key)
        remote={"candidates":[{"content":{"parts":[{"text":"{}"}]}}],
                "usageMetadata":{"totalTokenCount":15}}
        with patch("model_client.load_env"),patch.dict(os.environ,{"GEMINI_API_KEY":"synthetic"}), \
                patch("model_client._request",return_value=remote) as req:
            _,old=generate_json("fixture",{},provider="google",model=MODEL,checkpoint=checkpoint)
            self.assertNotIn("_reported_successful_consumption",old)
            _,cached=generate_json("fixture",{},provider="google",model=MODEL,checkpoint=checkpoint,
                                   report_successful_consumption=True)
            self.assertTrue(cached["resumed"])
            self.assertNotIn("_reported_successful_consumption",cached)
            self.assertEqual(req.call_count,1)

