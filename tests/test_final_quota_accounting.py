"""Offline regressions for accurate partial usage and one-detection quota stop."""
import email.message
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import urllib.error

from fastapi.testclient import TestClient

import app
import pipeline as pl
from model_client import ModelError, _request, model_error_details
from product_review import mark_review_incomplete
from tests.test_recheck_context import fake


def wait(client, url):
    for _ in range(300):
        row = client.get(url).json()
        if row["status"] not in ("queued", "running"):
            return row
        time.sleep(.01)
    raise AssertionError("worker did not finish")


def start(client, text, provider="router", fallback=False):
    response = client.post("/api/analyses", json={"text":text, "doc_type":"terms", "provider":provider,
                                                    "fallback":fallback})
    assert response.status_code == 202
    return "/api/analyses/" + response.json()["id"]


class QuotaAccountingTests(unittest.TestCase):
    def test_partial_relation_groups_report_successful_calls_and_resume_same_checkpoints(self):
        chunks = [f"{i+1}. " + ("Документы оформляются по согласованному шаблону. " * 65).strip()
                  for i in range(18)]
        text = "\n\n".join(chunks)
        blocks = []
        start_pos = 0
        for i, chunk in enumerate(chunks, 1):
            blocks.append(dict(id=f"b{i:03}", start=start_pos, end=start_pos+len(chunk), text=chunk,
                               title=f"Раздел {i}", summary="Условия"))
            start_pos += len(chunk)+2
        pairs = [dict(left_id=blocks[i]["id"], right_id=blocks[i+1]["id"]) for i in range(0, 18, 2)]
        rel_posts = []
        all_posts = []
        allow_resume = False

        def remote(url, key, body=None, **options):
            prompt = body["contents"][0]["parts"][0]["text"]
            schema = body["config"]["responseSchema"]
            all_posts.append(prompt)
            if schema == pl.RELATION_SCHEMA:
                rel_posts.append(prompt)
                if len(rel_posts) == 8 and not allow_resume:
                    raise ModelError("limited", http_status=429, transient=True)
                answer = {"relations":[]}
                usage = 100
            elif "conflicts" in schema["properties"]:
                answer, usage = {"conflicts":[]}, 10
            else:
                answer, _ = fake([], [])(prompt, schema)
                usage = 10
            return {"id":f"job_{len(all_posts)}", "status":"done",
                    "result":{"text":json.dumps(answer,ensure_ascii=False),"usage":{"total":usage}}}

        def analyze(*args, **kwargs):
            return pl.analyze_document(*args, **{**kwargs, "segmentation":"paragraphs", "enable_llm_judge":False,
                                                "relation_max_pairs":9})

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document", side_effect=analyze), patch("pipeline.split_blocks", return_value=blocks), \
                patch("pipeline._propose_candidate_pairs", return_value=pairs), patch("model_client._request",side_effect=remote):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                url = start(client,text)
                first = wait(client,url)
                self.assertEqual((first["status"],first["retry_action"]),("partial","resume"))
                self.assertEqual(first["progress"],{"stage":"relations","done":7,"total":9})
                self.assertEqual(len(rel_posts),8)
                relation_calls = [c for c in first["result"]["calls"] if c.get("stage")=="relations"]
                self.assertEqual(len(relation_calls),7)
                self.assertEqual(sum(c["usage"]["total"] for c in relation_calls),700)
                self.assertEqual(len({c["job_id"] for c in relation_calls}),7)
                self.assertEqual(first["result"]["relation_review"]["review_groups_completed"],7)
                self.assertEqual(first["result"]["relation_review"]["review_groups_total"],9)
                self.assertFalse(first["result"]["relation_review"]["exhaustive"])
                self.assertNotIn("_checkpoint_key",str(relation_calls))
                self.assertEqual(first["result"]["review_failures"][0]["http_status"],429)
                original_ids = [c["job_id"] for c in relation_calls]
                allow_resume = True
                self.assertEqual(client.post(url+"/resume").status_code,202)
                second = wait(client,url)
                self.assertEqual(second["status"],"done")
                relation_calls = [c for c in second["result"]["calls"] if c.get("stage")=="relations"]
                self.assertEqual(len(relation_calls),9)
                self.assertEqual(len({c["job_id"] for c in relation_calls}),9)
                self.assertEqual([c["job_id"] for c in relation_calls[:7]],original_ids)
                self.assertTrue(all(c["resumed"] for c in relation_calls[:7]))
                self.assertEqual(len(rel_posts),10)
                self.assertEqual(rel_posts[-2],rel_posts[7])
                self.assertEqual(second["result"]["relation_review"]["review_groups_completed"],9)
                self.assertFalse(second["result"].get("review_failures"))

    def test_explicit_429_stops_all_later_optional_calls_until_manual_resume(self):
        posts = []
        allow_resume = False
        def remote(url,key,body=None,**options):
            prompt=body["contents"][0]["parts"][0]["text"]
            posts.append(prompt)
            if prompt=="topic_scope" and not allow_resume:
                raise ModelError("limited",http_status=429,transient=True)
            return {"id":f"job_{len(posts)}","status":"done","result":{"text":"{}","usage":{"total":6}}}

        def analyze(*args,client,**kwargs):
            result=dict(blocks=[],risks=[],calls=[])
            for stage in ("extraction","topic_scope","context_review","exception_review","semantic_judge"):
                try:
                    _,meta=client(stage,{"type":"object"},provider="router",model="gemini-3.1-flash-lite")
                    result["calls"].append(dict(meta,stage=stage))
                except ModelError as exc:
                    mark_review_incomplete(result,exc,stage=stage)
            return result
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                url=start(client,"Синтетический текст для проверки остановки.")
                first=wait(client,url)
                self.assertEqual(first["status"],"partial")
                self.assertEqual(posts,["extraction","topic_scope"])
                failures=first["result"]["review_failures"]
                self.assertEqual([f["kind"] for f in failures],
                                 ["provider_http_error","quota_paused","quota_paused","quota_paused"])
                self.assertEqual(failures[0]["http_status"],429)
                self.assertTrue(all("http_status" not in f for f in failures[1:]))
                self.assertEqual(len(first["result"]["calls"]),1)
                self.assertEqual(first["retry_action"],"resume")
                self.assertFalse(first["restart_available"])
                allow_resume=True
                self.assertEqual(client.post(url+"/resume").status_code,202)
                second=wait(client,url)
                self.assertEqual(second["status"],"done")
                self.assertEqual(posts,["extraction","topic_scope","topic_scope","context_review","exception_review","semantic_judge"])
                self.assertEqual(len(second["result"]["calls"]),5)
                self.assertTrue(second["result"]["calls"][0]["resumed"])

    def test_known_router_get_429_stops_polling_on_first_limit_response(self):
        posts,gets=[],[]
        allowed=False
        def remote(url,key,body=None,**options):
            if body is not None:
                posts.append(body["model"])
                return {"id":"job_pending","status":"queued"}
            gets.append(url)
            if not allowed:
                raise ModelError("limited on poll",http_status=429,transient=True)
            return {"id":"job_pending","status":"done","result":{"text":"{}","usage":{"total":5}}}
        def analyze(*args,client,**kwargs):
            _,meta=client("fixture",{"type":"object"},provider="router",model="gemini-3.1-flash-lite")
            return dict(blocks=[],risks=[],calls=[meta])
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic","GEMINI_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote), \
                patch("model_client.time.sleep"):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                url=start(client,"Синтетический текст для проверки остановки.",fallback=True)
                first=wait(client,url)
                self.assertEqual((first["status"],first["retry_action"]),("failed","resume"))
                self.assertEqual(posts,["gemini-3.1-flash-lite"])
                self.assertEqual(len(gets),1)
                self.assertEqual(first["pending_attempts"],1)
                allowed=True
                self.assertEqual(client.post(url+"/resume").status_code,202)
                second=wait(client,url)
                self.assertEqual(second["status"],"done")
                self.assertEqual(posts,["gemini-3.1-flash-lite"])
                self.assertEqual(len(gets),2)
                self.assertEqual(gets[0],gets[1])
                self.assertTrue(second["result"]["calls"][0]["resumed"])

    def test_hosted_google_429_stops_retries_and_model_fallback(self):
        seen=[]
        def remote(url,key,body=None,**options):
            seen.append(url)
            raise ModelError("limited",http_status=429,transient=True)
        def analyze(*args,client,**kwargs):
            client("fixture",{"type":"object"},provider="google",model="gemini-3.1-flash-lite")
            return dict(blocks=[],risks=[])
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"GEMINI_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote), \
                patch("model_client.time.sleep"):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                url=start(client,"Синтетический текст для проверки остановки.",provider="google",fallback=True)
                first=wait(client,url)
                self.assertEqual((first["status"],first["retry_action"]),("failed","resume"))
                self.assertEqual(len(seen),1)



    def test_real_context_review_packet_loop_skips_later_packet_after_429(self):
        from product_review import review_risk_context
        posts = []
        allowed = False
        clauses = [f"{i+1}. Исполнитель не несет ответственности за убытки по обязательству {i+1}." for i in range(7)]
        text = "\n\n".join(clauses)
        def analyze(*args, client, **kwargs):
            result = dict(blocks=[], risks=[], calls=[], open_questions=[], relations=[],
                          risk_counts={"high":7,"medium":0,"low":0})
            offset = 0
            for i,clause in enumerate(clauses,1):
                bid=f"b{i:03}"
                result["blocks"].append(dict(id=bid,text=clause,start=offset,end=offset+len(clause),title="Ответственность"))
                result["risks"].append(dict(source="llm", block_id=bid, criterion_id="liability_intentional_excluded",
                                             severity="high", quote=clause, quote_start=offset, quote_end=offset+len(clause),
                                             reason="Риск", suggestion="Проверить"))
                offset += len(clause)+2
            review_risk_context(result,client=client,provider="router",model="gemini-3.1-flash-lite")
            return result
        def remote(url,key,body=None,**kwargs):
            prompt=body["contents"][0]["parts"][0]["text"]
            rows=json.loads(prompt)["risks"]
            posts.append([row["quote"] for row in rows])
            if not allowed:
                raise ModelError("limited",http_status=429,transient=True)
            data={"reviews":[dict(index=row["index"],decision="keep",reason="Подтверждена проверка",evidence=row["quote"])
                              for row in rows]}
            return {"id":f"job_{len(posts)}","status":"done","result":{"text":json.dumps(data,ensure_ascii=False),"usage":{"total":12}}}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("app.analyze_document",side_effect=analyze),patch("model_client._request",side_effect=remote):
            with TestClient(app.create_app(Path(tmp)/"job.db"),base_url="http://localhost") as client:
                url=start(client,text)
                first=wait(client,url)
                self.assertEqual(first["status"],"partial")
                self.assertEqual(len(posts),1)
                self.assertEqual(len(posts[0]),6)
                self.assertEqual([x["decision"] for x in first["result"]["context_reviews"]],["unchecked"]*7)
                self.assertEqual([f["kind"] for f in first["result"]["review_failures"]],
                                 ["provider_http_error","quota_paused"])
                allowed=True
                self.assertEqual(client.post(url+"/resume").status_code,202)
                second=wait(client,url)
                self.assertEqual(second["status"],"done")
                self.assertEqual(posts[0],posts[1])
                self.assertEqual(len(posts[2]),1)
                self.assertEqual([x["decision"] for x in second["result"]["context_reviews"]],["keep"]*7)

    def test_editor_operation_uses_same_quota_gate(self):
        from tests.test_block_editor_api import _seed_done_job, _REVISED
        posts=[]
        def remote(url,key,body=None,**kwargs):
            posts.append(body["contents"][0]["parts"][0]["text"])
            raise ModelError("limited",http_status=429,transient=True)
        def edit(result,text,block_id,new_text,*,client,**kwargs):
            for stage in ("context_review","exception_review"):
                try:
                    client(stage,{"type":"object"},provider="router",model="gemini-3.1-flash-lite")
                except ModelError as exc:
                    mark_review_incomplete(result,exc,stage=stage)
            return result,text,{"block_id":block_id,"old_text":text,"new_text":new_text}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"ROUTER_API_KEY":"synthetic"}), \
                patch("app.edit_block_and_recheck",side_effect=edit),patch("model_client._request",side_effect=remote):
            application=app.create_app(Path(tmp)/"job.db")
            with TestClient(application,base_url="http://localhost") as client:
                ident,_=_seed_done_job(client,application,"")
                url="/api/analyses/"+ident
                old=client.get(url).json()
                cfg=dict(old["input"],provider="router",fallback=False)
                with application.state.db as db:
                    db.execute("UPDATE jobs SET input=? WHERE id=?",(json.dumps(cfg),ident))
                state=client.get(url).json()
                updated=client.post(url+"/edit-block",json={"block_id":"b002","new_text":_REVISED,
                                                             "expected_version":state["edit_version"]})
                self.assertEqual(updated.status_code,200)
                self.assertEqual(updated.json()["status"],"partial")
                self.assertEqual(posts,["context_review"])
                self.assertEqual([f["kind"] for f in updated.json()["result"]["review_failures"]],
                                 ["provider_http_error","quota_paused"])

class RetryAfterTests(unittest.TestCase):
    def test_valid_retry_after_only_when_provider_actually_supplied_it(self):
        for status, header, expected in ((429,"120",120),(429,"0",0),(429,None,None),
                                          (429,"do not expose raw body",None),(429,"-1",None),
                                          (429,"99999999999999999999",None),(503,"120",None)):
            with self.subTest(status=status,header=header):
                headers=email.message.Message()
                if header is not None:headers["Retry-After"]=header
                fake_error=urllib.error.HTTPError("https://fixture.invalid",status,"private body",headers,None)
                with patch("model_client.authenticated_urlopen",side_effect=fake_error):
                    with self.assertRaises(ModelError) as error:
                        _request("https://fixture.invalid","synthetic",{"text":"fixture"})
                details=model_error_details(error.exception)
                self.assertEqual(details.get("retry_after_seconds"),expected)
                self.assertNotIn("private body",str(error.exception))
                self.assertNotIn("do not expose",str(details))

    def test_http_date_retry_after_valid_and_bounded(self):
        headers=email.message.Message();headers["Retry-After"]="Wed, 21 Oct 2015 07:28:00 GMT"
        fake_error=urllib.error.HTTPError("https://fixture.invalid",429,"private body",headers,None)
        with patch("model_client.authenticated_urlopen",side_effect=fake_error),patch("model_client.time.time",return_value=1445412360):
            with self.assertRaises(ModelError) as error:
                _request("https://fixture.invalid","synthetic",{"text":"fixture"})
        self.assertEqual(model_error_details(error.exception).get("retry_after_seconds"),120)
