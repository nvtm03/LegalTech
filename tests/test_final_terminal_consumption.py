"""Provider-reported terminal consumption is not a successful model verdict."""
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
from model_client import ModelError, generate_json
from tests.test_recheck_context import fake


MODEL="gemini-3.1-flash-lite"
USAGE={"input":100,"total":123,"unsafe_field":"must-not-be-exported","thoughts":True}


def wait(client,url):
    for _ in range(200):
        row=client.get(url).json()
        if row["status"] not in ("queued","running"):return row
        time.sleep(.01)
    raise AssertionError("worker did not finish")


def start(client,fallback=False):
    response=client.post("/api/analyses",json={"text":"Договор: стороны согласовали порядок предоставления услуг.",
                                                   "doc_type":"terms","provider":"router","fallback":fallback})
    assert response.status_code==202
    return "/api/analyses/"+response.json()["id"]


class TerminalConsumptionTests(unittest.TestCase):
    def test_bad_json_relation_preserves_separate_attempt_across_cached_replay(self):
        cache={}
        def checkpoint(key,value=None):
            if value is not None:cache[key]=value
            return cache.get(key)
        remote={"id":"job_paid_badjson","status":"done",
                "result":{"text":"not JSON","usage":USAGE,"finishReason":"STOP"}}
        block=dict(id="b001",text="Условия исполнения согласованы сторонами.",start=0,end=39,title="Условия",summary="Текст")
        def client(prompt,schema,**options):
            return generate_json(prompt,schema,**{**options,"provider":"router","model":MODEL,
                                                   "checkpoint":checkpoint,"stop_on_rate_limit":True})
        with patch("model_client.load_env"),patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("model_client._request",return_value=remote) as req:
            records=[]
            for _ in range(2):
                state={}
                with self.assertRaises(ModelError) as error:
                    pl.review_relations([block],client=client,product_review=True,partial_state=state)
                self.assertEqual(error.exception.error_code,"invalid_model_json")
                self.assertEqual(state["calls"],[])
                self.assertEqual(state["review_groups_completed"],0)
                attempt=state["reported_terminal_consumption"][0]
                self.assertEqual(attempt["job_id"],"job_paid_badjson")
                self.assertEqual(attempt["usage"],{"input":100,"total":123})
                self.assertEqual(attempt["outcome"],"invalid_model_json")
                self.assertFalse(attempt["counts_as_success"])
                self.assertNotIn("not JSON",str(attempt))
                self.assertNotIn("must-not-be-exported",str(attempt))
                records.append(attempt["attempt_id"])
            self.assertEqual(records[0],records[1])
            self.assertEqual(req.call_count,1)

    def test_router_nonstop_and_invalid_terminal_text_report_actual_usage_only(self):
        for result,code in (
            ({"text":"{}", "finishReason":"MAX_TOKENS","usage":USAGE},"model_output_incomplete"),
            ({"text":["invalid"], "finishReason":"STOP","usage":USAGE},"provider_invalid_response"),
            ({"text":"bad json","usage":USAGE},"invalid_model_json"),
        ):
            with self.subTest(code=code),patch("model_client.load_env"),patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                    patch("model_client._request",return_value={"id":"job_terminal","status":"done","result":result}):
                with self.assertRaises(ModelError) as error:
                    generate_json("fixture",{},provider="router",model=MODEL)
                record=error.exception.reported_terminal_consumption[0]
                self.assertEqual(record["usage"],{"input":100,"total":123})
                self.assertEqual(record["outcome"],code)
                self.assertFalse(record["counts_as_success"])
        with patch("model_client.load_env"),patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("model_client._request",return_value={"id":"job_missing","status":"done","result":{"text":"bad json"}}):
            with self.assertRaises(ModelError) as error:
                generate_json("fixture",{},provider="router",model=MODEL)
            self.assertFalse(getattr(error.exception,"reported_terminal_consumption",[]))

    def test_product_partial_retry_keeps_consumption_deduplicated_separate_from_success(self):
        calls=[]
        repaired=False
        def remote(url,key,body=None,**options):
            schema=body["config"]["responseSchema"]
            prompt=body["contents"][0]["parts"][0]["text"]
            stage="relations" if schema==pl.RELATION_SCHEMA else "other"
            calls.append(stage)
            if stage=="relations" and not repaired:
                return {"id":"job_paid_badjson","status":"done",
                        "result":{"text":"not json","usage":USAGE}}
            if stage=="relations":
                data={"relations":[]}
            elif "conflicts" in schema["properties"]:
                data={"conflicts":[]}
            else:
                data,_=fake([],[])(prompt,schema)
            return {"id":f"job_good_{len(calls)}","status":"done",
                    "result":{"text":json.dumps(data,ensure_ascii=False),"usage":{"total":5}}}
        def analyze(*args,**kwargs):
            return pl.analyze_document(*args,**{**kwargs,"segmentation":"paragraphs","enable_llm_judge":False})
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                url=start(client)
                first=wait(client,url)
                self.assertEqual((first["status"],first["retry_action"]),("partial","retry"))
                self.assertFalse([c for c in first["result"]["calls"] if c.get("stage")=="relations"])
                expected=first["reported_terminal_consumption"]
                self.assertEqual(len(expected),1)
                self.assertEqual(expected[0]["usage"]["total"],123)
                self.assertEqual(first["result"]["reported_terminal_consumption"],expected)
                repaired=True
                self.assertEqual(client.post(url+"/retry").status_code,202)
                second=wait(client,url)
                self.assertEqual(second["status"],"done")
                self.assertEqual([c["stage"] for c in second["result"]["calls"]].count("relations"),1)
                self.assertEqual(second["reported_terminal_consumption"],expected)
                self.assertEqual(second["result"]["reported_terminal_consumption"],expected)
                self.assertEqual(calls.count("relations"),2)

    def test_fallback_success_does_not_hide_reported_failed_terminal_attempt(self):
        posts=[]
        def remote(url,key,body=None,**options):
            posts.append(body["model"])
            if len(posts)==1:
                return {"id":"job_paid_badjson","status":"done",
                        "result":{"text":"not JSON","usage":{"total":123}}}
            return {"id":"job_good_fallback","status":"done","result":{"text":"{}","usage":{"total":10}}}
        def analyze(*args,client,**kwargs):
            _,meta=client("fixture",{"type":"object"},provider="router",model=MODEL)
            return dict(blocks=[],risks=[],calls=[meta])
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                job=wait(client,start(client,fallback=True))
                self.assertEqual(job["status"],"done")
                self.assertEqual(len(job["result"]["calls"]),1)
                self.assertEqual(job["result"]["calls"][0]["job_id"],"job_good_fallback")
                self.assertEqual(job["reported_terminal_consumption"][0]["job_id"],"job_paid_badjson")
                self.assertEqual(job["reported_terminal_consumption"][0]["usage"],{"total":123})
                self.assertEqual(len(posts),2)

    def test_hard_failure_reports_consumption_even_without_result(self):
        success=False
        def remote(url,key,body=None,**options):
            return {"id":"job_success" if success else "job_paid_badjson","status":"done",
                    "result":{"text":"{}" if success else "bad json","usage":{"total":123}}}
        def analyze(*args,client,**kwargs):
            _,meta=client("fixture",{"type":"object"},provider="router",model=MODEL)
            return dict(blocks=[],risks=[],calls=[meta])
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote):
            path=Path(tmp)/"job.db"
            with TestClient(app.create_app(path),base_url="http://localhost") as client:
                url=start(client)
                first=wait(client,url)
                self.assertEqual(first["status"],"failed")
                self.assertIsNone(first["result"])
                expected=first["reported_terminal_consumption"]
                self.assertEqual(expected[0]["usage"]["total"],123)
                cookies=client.cookies
            reopened=app.create_app(path)
            with TestClient(reopened,base_url="http://localhost",cookies=cookies) as client:
                # The per-analysis consumption ledger remains under the same
                # session ownership and is removed with its analysis.
                other=TestClient(reopened,base_url="http://localhost")
                try:
                    self.assertEqual(other.get(url).status_code,404)
                finally:
                    other.close()
                success=True
                self.assertEqual(client.post(url+"/retry").status_code,202)
                after=wait(client,url)
                self.assertEqual(after["status"],"done")
                self.assertEqual(after["reported_terminal_consumption"],expected)
                self.assertEqual(after["result"]["calls"][0]["job_id"],"job_success")
                self.assertEqual(client.delete(url).status_code,204)
                self.assertEqual(reopened.state.db.execute("SELECT COUNT(*) FROM reported_model_consumption").fetchone()[0],0)

    def test_google_nonstop_reported_usage_is_not_a_verdict(self):
        with patch("model_client.load_env"),patch.dict(os.environ,{"GEMINI_API_KEY":"synthetic"}), \
                patch("model_client._request",return_value={"responseId":"synthetic-response",
                    "candidates":[{"finishReason":"MAX_TOKENS"}],
                    "usageMetadata":{"promptTokenCount":40,"totalTokenCount":90,"unsafe":"secret"}}):
            with self.assertRaises(ModelError) as error:
                generate_json("fixture",{},provider="google",model=MODEL)
            attempt=error.exception.reported_terminal_consumption[0]
            self.assertEqual(attempt["provider"],"google")
            self.assertEqual(attempt["usage"],{"promptTokenCount":40,"totalTokenCount":90})
            self.assertEqual(attempt["outcome"],"model_output_incomplete")
            self.assertFalse(attempt["counts_as_success"])


    def test_fallback_consumption_deduplicates_when_same_analysis_resumes_cached_attempt(self):
        posts=[]
        get_ids=[]
        def remote(url,key,body=None,**options):
            if body is None:
                get_ids.append(url.rsplit("/",1)[-1])
                return {"id":"job_pending_review","status":"done","result":{"text":"{}","usage":{"total":8}}}
            prompt=body["contents"][0]["parts"][0]["text"]
            posts.append((prompt,body["model"]))
            if prompt=="extract":
                if body["model"]==MODEL:
                    return {"id":"job_bad_cached","status":"done","result":{"text":"not JSON","usage":{"total":123}}}
                return {"id":"job_ok_cached","status":"done","result":{"text":"{}","usage":{"total":6}}}
            return {"id":"job_pending_review","status":"queued"}
        def analyze(*args,client,**kwargs):
            from product_review import mark_review_incomplete
            result=dict(blocks=[],risks=[],calls=[])
            for stage in ("extract","review"):
                try:
                    _,meta=client(stage,{"type":"object"},provider="router",model=MODEL)
                    result["calls"].append(dict(meta,stage=stage))
                except ModelError as exc:
                    mark_review_incomplete(result,exc,stage="context_review")
            return result
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic","LLM_TIMEOUT_SECONDS":"1"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote), \
                patch("model_client.time.sleep"):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                url=start(client,fallback=True)
                first=wait(client,url)
                self.assertEqual(first["status"],"partial")
                expected=first["reported_terminal_consumption"]
                self.assertEqual(len(expected),1)
                self.assertEqual(expected[0]["job_id"],"job_bad_cached")
                self.assertEqual(len(posts),3)
                with patch.dict(os.environ,{"LLM_TIMEOUT_SECONDS":"60"}):
                    self.assertEqual(client.post(url+"/resume").status_code,202)
                    second=wait(client,url)
                self.assertEqual(second["status"],"done")
                self.assertEqual(second["reported_terminal_consumption"],expected)
                self.assertEqual(second["result"]["reported_terminal_consumption"],expected)
                self.assertEqual(len(posts),3)
                self.assertEqual(get_ids,["job_pending_review"])
                self.assertEqual(len(second["result"]["calls"]),2)
                self.assertTrue(all(c["resumed"] for c in second["result"]["calls"]))
                self.assertNotIn("_reported_terminal_consumption",str(second["result"]["calls"]))

    def test_invalid_usage_fields_and_unsafe_identity_do_not_fabricate_billing(self):
        with patch("model_client.load_env"),patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("model_client._request",return_value={
                    "id":"job_private\nsecret-response", "status":"done",
                    "fallback":{"served_by":["private"]},
                    "result":{"text":"bad json","usage":{"input":-1,"output":10**500,"total":float("nan"),
                                                          "cached":2.5,"thoughts":3}}}):
            with self.assertRaises(ModelError) as error:
                generate_json("fixture",{},provider="router",model=MODEL)
            attempt=error.exception.reported_terminal_consumption[0]
            self.assertEqual(attempt["usage"],{"thoughts":3})
            self.assertEqual(attempt["served_by"],"unknown")
            self.assertNotIn("job_id",attempt)
            self.assertNotIn("secret-response",str(attempt))
            self.assertFalse(attempt["counts_as_success"])
