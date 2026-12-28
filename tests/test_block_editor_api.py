"""Tests for Stage 4 modular block constructor API endpoints (/api/samples, /edit-block, /rewrite-block, /export.docx)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import tempfile
from threading import Event
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import _extract_docx_bytes, create_app
from pipeline import MAX_DOCUMENT_CHARS


def _seed_done_job(client: TestClient, app, owner_text: str):
    """Create a synthetic finished analysis owned by this TestClient session."""
    # Trigger session cookie creation
    r = client.get("/api/health")
    assert r.status_code == 200
    session_cookie = client.cookies.get("legaltech-session") or ""
    if not session_cookie:
        client.get("/api/analyses")
        session_cookie = client.cookies.get("legaltech-session") or ""
    owner = hashlib.sha256(session_cookie.encode()).hexdigest()

    part1 = "1. Общие положения.\nОператор обеспечивает защиту ПДн.\n\n"
    part2 = "2. Отзыв.\nОператор рассматривает отзыв согласия в течение 45 календарных дней.\n\n"
    part3 = "3. Реквизиты.\nООО «Тест», ИНН 7707083893."
    text = owner_text or (part1 + part2 + part3)
    b1_s, b1_e = 0, len(part1.rstrip())
    b2_s, b2_e = len(part1), len(part1) + len(part2.rstrip())
    b3_s, b3_e = len(part1) + len(part2), len(text)
    result = {
        "doc_type": "consent",
        "detected_doc_type": "consent",
        "doc_type_source": "auto_heuristic",
        "input_origin": "text",
        "prompt_version": "risk-methodology-v7",
        "blocks": [
            {"id": "b001", "start": b1_s, "end": b1_e, "text": text[b1_s:b1_e], "title": "Общие положения", "summary": "Базовые гарантии"},
            {"id": "b002", "start": b2_s, "end": b2_e, "text": text[b2_s:b2_e], "title": "Отзыв согласия", "summary": "Срок 45 дней"},
            {"id": "b003", "start": b3_s, "end": b3_e, "text": text[b3_s:b3_e], "title": "Реквизиты", "summary": "Реквизиты оператора"},
        ],
        "risks": [
            {
                "block_id": "b002",
                "criterion_id": "withdrawal_blocked_or_penalized",
                "category": "withdrawal",
                "severity": "high",
                "source": "deterministic_tool",
                "legal_source": "152-ФЗ, ст. 21 (ч. 5)",
                "quote": "45 календарных дней",
                "quote_start": b2_s + text[b2_s:b2_e].find("45 календарных дней"),
                "quote_end": b2_s + text[b2_s:b2_e].find("45 календарных дней") + len("45 календарных дней"),
                "reason": "Срок превышает 30 календарных дней.",
                "suggestion": "Сократить до 30 календарных дней.",
            }
        ],
        "open_questions": [],
        "relations": [],
        "calls": [],
    }
    saved_input = {"text": text, "doc_type": "consent", "input_origin": "text", "provider": "google", "model": "gemini-3.1-flash-lite"}
    job_id = "testjobstage40001"
    app.state.db.execute(
        "INSERT INTO jobs (id, status, created_at, progress, result, error, owner, input) VALUES (?, 'done', ?, '{}', ?, NULL, ?, ?)",
        (job_id, datetime.now(timezone.utc).isoformat(), json.dumps(result, ensure_ascii=False), owner, json.dumps(saved_input, ensure_ascii=False)),
    )
    app.state.db.commit()
    return job_id, text


@contextmanager
def _partial_analysis(action):
    with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"GEMINI_API_KEY": "offline"}):
        app = create_app(Path(tmp) / "jobs.sqlite3")
        with TestClient(app, base_url="http://127.0.0.1") as client:
            job_id, _ = _seed_done_job(client, app, "")
            url = f"/api/analyses/{job_id}"
            result = client.get(url).json()["result"]
            result.update(partial=True, relation_review={"status": "failed", "retry_action": action})
            with app.state.db as db:
                db.execute("UPDATE jobs SET status='partial', retry_action=?, result=? WHERE id=?",
                           (action, json.dumps(result), job_id))
            yield client, app, url


_REVISED = "2. Отзыв согласия можно направить по электронной почте."


def _model_reply(prompt, schema, **options):
    if "new_text" in schema["properties"]:
        return {"new_text": _REVISED, "changes_summary": "Уточнён канал связи."}, {}
    if "relations" in schema["properties"]:
        return {"relations": []}, {}
    return {"blocks": [{"id": "b002", "title": "Отзыв", "summary": "Порядок отзыва"}],
            "risks": [], "open_questions": []}, {}


class BlockEditorApiTests(unittest.TestCase):
    def test_suggest_preserves_document_history_and_partial_status(self):
        with _partial_analysis("resume") as (client, app, url):
            before = client.get(url).json()
            with patch("app.generate_json", side_effect=_model_reply) as model:
                response = client.post(url + "/suggest-block", json={"block_id": "b002", "expected_version": before["edit_version"]})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["new_text"], _REVISED)
                model.assert_called_once()
            self.assertEqual(client.get(url).json(), before)
            with patch("app.generate_json", return_value=({}, {})):
                response = client.post(url + "/suggest-block", json={"block_id": "b002", "expected_version": before["edit_version"]})
                self.assertEqual(response.status_code, 502)
            self.assertEqual(client.get(url).json(), before)

    def test_partial_restart_conflicts_with_active_manual_and_ai_edits(self):
        for kind, action in (("edit", "retry"), ("rewrite", "resume")):
            with self.subTest(kind=kind), _partial_analysis(action) as (client, app, url):
                entered, release = Event(), Event()

                def delayed_reply(*args, **kwargs):
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError("Edit was not released")
                    return _model_reply(*args, **kwargs)

                data = {"block_id": "b002", "expected_version": client.get(url).json()["edit_version"]}
                if kind == "edit":
                    data["new_text"] = _REVISED
                with patch("app.generate_json", side_effect=delayed_reply), ThreadPoolExecutor(1) as pool:
                    future = pool.submit(client.post, url + "/" + kind + "-block", json=data)
                    try:
                        self.assertTrue(entered.wait(5))
                        with patch.object(app.state.pool, "submit"):
                            response = client.post(url + "/" + action)
                    finally:
                        release.set()
                    self.assertEqual(future.result().status_code, 200)
                self.assertEqual(response.status_code, 409)
                state = client.get(url).json()
                self.assertEqual((state["status"], state["retry_action"]), ("partial", action))
                text, result = state["input"]["text"], state["result"]
                self.assertIn(_REVISED, text)
                self.assertEqual(result["blocks"][1]["text"], _REVISED)
                self.assertEqual(result["document_sha256"], hashlib.sha256(text.encode()).hexdigest())
                self.assertEqual(result["edit_history"][-1]["new_text"], _REVISED)

    def test_partial_edit_returns_action_and_restart_preserves_history(self):
        for kind, action in (("edit", "retry"), ("rewrite", "resume")):
            with self.subTest(kind=kind), _partial_analysis(action) as (client, app, url):
                data = {"block_id": "b002", "expected_version": client.get(url).json()["edit_version"]}
                if kind == "edit":
                    data["new_text"] = _REVISED
                with patch("app.generate_json", side_effect=_model_reply):
                    response = client.post(url + "/" + kind + "-block", json=data)
                self.assertEqual(response.status_code, 200)
                edited = response.json()
                self.assertEqual(edited.get("retry_action"), action)
                with patch.object(app.state.pool, "submit", side_effect=lambda fn, *args: fn(*args)), \
                        patch("app.analyze_document", side_effect=lambda text, *a, **kw: {
                            "document_sha256": hashlib.sha256(text.encode()).hexdigest(),
                            "blocks": edited["result"]["blocks"],
                        }):
                    self.assertEqual(client.post(url + "/" + edited["retry_action"]).status_code, 202)
                state = client.get(url).json()
                self.assertEqual(state["status"], "done")
                self.assertEqual(state["result"]["document_sha256"], edited["result"]["document_sha256"])
                self.assertEqual(state["result"].get("edit_history"), edited["result"]["edit_history"])

    def test_worker_does_not_overwrite_newer_document_or_progress(self):
        with _partial_analysis("retry") as (client, app, url):
            newer = client.get(url).json()
            newer["input"]["text"] += " Новое условие."
            newer["result"]["document_sha256"] = hashlib.sha256(newer["input"]["text"].encode()).hexdigest()

            def finish_late(text, *args, stage_progress, **kwargs):
                with app.state.db as db:
                    db.execute("UPDATE jobs SET input=?, result=?, progress=? WHERE id=?",
                               (json.dumps(newer["input"]), json.dumps(newer["result"]), '{"done":1}', newer["id"]))
                stage_progress("relations", 2, 3)
                return {"document_sha256": hashlib.sha256(text.encode()).hexdigest()}

            with patch.object(app.state.pool, "submit", side_effect=lambda fn, *args: fn(*args)), \
                    patch("app.analyze_document", side_effect=finish_late):
                self.assertEqual(client.post(url + "/retry").status_code, 202)
            state = client.get(url).json()
            self.assertEqual(state["result"], newer["result"])
            self.assertEqual(state["progress"], {"done": 1})

    def test_samples_and_health_expose_250k_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp) / "jobs.sqlite3")
            with TestClient(app, base_url="http://127.0.0.1") as client:
                h = client.get("/api/health").json()
                self.assertEqual(h["max_document_chars"], MAX_DOCUMENT_CHARS)
                samples = client.get("/api/samples").json()["samples"]
                self.assertEqual(len(samples), 4)
                self.assertEqual({s["doc_type"] for s in samples}, {"consent", "privacy", "terms", "service_contract"})

    def test_edit_rewrite_and_docx_export_with_owner_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp) / "jobs.sqlite3")
            with TestClient(app, base_url="http://127.0.0.1") as client, TestClient(app, base_url="http://127.0.0.1") as other_client:
                job_id, orig_text = _seed_done_job(client, app, "")

                def fake_gen(prompt, schema, **kwargs):
                    if "new_text" in schema.get("properties", {}):
                        return (
                            {
                                "changes_summary": "Срок приведён к 30 календарным дням.",
                                "new_text": "2. Отзыв.\nОператор рассматривает отзыв согласия в течение 30 календарных дней.",
                            },
                            {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
                        )
                    if "relations" in schema.get("properties", {}):
                        return {"relations": []}, {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01}
                    return (
                        {"blocks": [{"id": "b002", "title": "Отзыв согласия", "summary": "Срок 30 дней"}], "open_questions": [], "risks": []},
                        {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
                    )

                with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}, clear=False), patch("app.generate_json", side_effect=fake_gen):
                    # Owner isolation: another session gets 404
                    self.assertEqual(
                        other_client.post(f"/api/analyses/{job_id}/edit-block", json={"block_id": "b002", "new_text": "test"}).status_code,
                        404,
                    )
                    self.assertEqual(other_client.get(f"/api/analyses/{job_id}/export.docx?mode=clean").status_code, 404)

                    # Rewrite block clears the 45-day deterministic risk
                    rw = client.post(f"/api/analyses/{job_id}/rewrite-block", json={"block_id": "b002",
                                     "expected_version": client.get(f"/api/analyses/{job_id}").json()["edit_version"]})
                    self.assertEqual(rw.status_code, 200)
                    rw_data = rw.json()
                    self.assertEqual(rw_data["edit"]["risks_before"], 1)
                    self.assertEqual(rw_data["edit"]["risks_after"], 0)
                    self.assertIn("30 календарных дней", rw_data["input"]["text"])

                    # Direct edit re-introduces 60-day risk via deterministic tool
                    ed = client.post(
                        f"/api/analyses/{job_id}/edit-block",
                        json={"block_id": "b002", "new_text": "2. Отзыв.\nОператор рассматривает отзыв согласия в течение 60 календарных дней.",
                              "expected_version": rw_data["edit_version"]},
                    )
                    self.assertEqual(ed.status_code, 200)
                    self.assertEqual(ed.json()["edit"]["risks_after"], 1)
                    self.assertEqual(len(ed.json()["result"]["edit_history"]), 2)

                # Clean DOCX export round-trip
                clean_resp = client.get(f"/api/analyses/{job_id}/export.docx?mode=clean")
                self.assertEqual(clean_resp.status_code, 200)
                self.assertIn("wordprocessingml.document", clean_resp.headers["content-type"])
                extracted = _extract_docx_bytes(clean_resp.content)
                self.assertIn("60 календарных дней", extracted)
                self.assertEqual("".join(extracted.split()), "".join(ed.json()["input"]["text"].split()))

                # Annotated DOCX export
                ann_resp = client.get(f"/api/analyses/{job_id}/export.docx?mode=annotated")
                self.assertEqual(ann_resp.status_code, 200)
                ann_text = _extract_docx_bytes(ann_resp.content)
                self.assertIn("Отчёт анализа договора", ann_text)
                self.assertIn("Проверка кодом", ann_text)
                self.assertIn("Было → Стало", ann_text)

    def test_edit_block_invalid_model_output_preserves_risks_and_returns_502(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp) / "jobs.sqlite3")
            with TestClient(app, base_url="http://127.0.0.1") as client:
                job_id, orig_text = _seed_done_job(client, app, "")
                # Replace seeded risk with an LLM risk and forbidden-withdrawal text
                unchanged_block = "2. Отзыв.\nОператор не допускает отзыв согласия ни при каких обстоятельствах."
                row = app.state.db.execute("SELECT input, result FROM jobs WHERE id=?", (job_id,)).fetchone()
                inp = json.loads(row["input"])
                res = json.loads(row["result"])
                old_b2 = res["blocks"][1]
                new_full = inp["text"][: old_b2["start"]] + unchanged_block + inp["text"][old_b2["end"] :]
                delta = len(unchanged_block) - len(old_b2["text"])
                old_b2["text"] = unchanged_block
                old_b2["end"] = old_b2["start"] + len(unchanged_block)
                res["blocks"][2]["start"] += delta
                res["blocks"][2]["end"] += delta
                res["blocks"][2]["text"] = new_full[res["blocks"][2]["start"] : res["blocks"][2]["end"]]
                res["risks"] = [
                    {
                        "block_id": "b002",
                        "criterion_id": "withdrawal_blocked_or_penalized",
                        "category": "withdrawal",
                        "severity": "high",
                        "source": "llm",
                        "quote": "Оператор не допускает отзыв согласия ни при каких обстоятельствах.",
                        "quote_start": old_b2["start"],
                        "quote_end": old_b2["end"],
                    }
                ]
                inp["text"] = new_full
                app.state.db.execute(
                    "UPDATE jobs SET input=?, result=? WHERE id=?",
                    (json.dumps(inp, ensure_ascii=False), json.dumps(res, ensure_ascii=False), job_id),
                )
                app.state.db.commit()

                def bad_gen(prompt, schema, **kwargs):
                    return (
                        {
                            "blocks": [{"id": "b002", "title": "Отзыв", "summary": "s"}],
                            "open_questions": [],
                            "risks": [
                                {
                                    "block_id": "b002",
                                    "criterion_id": "withdrawal_blocked_or_penalized",
                                    "category": "withdrawal",
                                    "legal_source": "152-ФЗ, ст. 21",
                                    "decision_checks": {
                                        "applies_to_block": True,
                                        "explicit_adverse_trigger": True,
                                        "not_mitigated_by_supplied_exception": True,
                                        "context_sufficient": True,
                                        "quote_includes_action_and_trigger": True,
                                    },
                                    "quote": "ВЫДУМАННАЯ ЦИТАТА КОТОРОЙ НЕТ",
                                    "severity": "high",
                                    "reason": "test",
                                    "suggestion": "test",
                                    "related_block_ids": [],
                                }
                            ],
                        },
                        {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
                    )

                with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}, clear=False), patch("app.generate_json", side_effect=bad_gen):
                    resp = client.post(f"/api/analyses/{job_id}/edit-block", json={"block_id": "b002", "new_text": unchanged_block,
                                       "expected_version": client.get(f"/api/analyses/{job_id}").json()["edit_version"]})
                self.assertEqual(resp.status_code, 502)

                after = app.state.db.execute("SELECT status, result FROM jobs WHERE id=?", (job_id,)).fetchone()
                self.assertEqual(after["status"], "done")
                self.assertEqual(len(json.loads(after["result"])["risks"]), 1)

    def test_edit_block_respects_saved_fallback_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp) / "jobs.sqlite3")
            with TestClient(app, base_url="http://127.0.0.1") as client:
                job_id, _ = _seed_done_job(client, app, "")
                row = app.state.db.execute("SELECT input FROM jobs WHERE id=?", (job_id,)).fetchone()
                inp = json.loads(row["input"])
                inp["provider"] = "router"
                inp["fallback"] = False
                app.state.db.execute("UPDATE jobs SET input=? WHERE id=?", (json.dumps(inp, ensure_ascii=False), job_id))
                app.state.db.commit()

                seen_kwargs = []

                def capture_gen(prompt, schema, **kwargs):
                    seen_kwargs.append(kwargs)
                    if "relations" in schema.get("properties", {}):
                        return {"relations": []}, {"provider": "router", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01}
                    return (
                        {"blocks": [{"id": "b002", "title": "Отзыв", "summary": "ok"}], "open_questions": [], "risks": []},
                        {"provider": "router", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
                    )

                with patch.dict("os.environ", {"ROUTER_API_KEY": "r-key", "GEMINI_API_KEY": "g-key"}, clear=False), patch("app.generate_json", side_effect=capture_gen):
                    resp = client.post(
                        f"/api/analyses/{job_id}/edit-block",
                        json={"block_id": "b002", "new_text": "2. Отзыв.\nОператор рассматривает отзыв согласия в течение 30 календарных дней.",
                              "expected_version": client.get(f"/api/analyses/{job_id}").json()["edit_version"]},
                    )
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(seen_kwargs)
                for kw in seen_kwargs:
                    self.assertFalse(kw.get("cross_provider_fallback"))
                    self.assertFalse(kw.get("router_fallback"))
                    self.assertIsNone(kw.get("fallback_models"))

    def test_request_accepts_service_contract_and_rejects_above_250k(self):
        from app import AnalysisRequest
        from pydantic import ValidationError

        ok = AnalysisRequest(text="Д" * 200, doc_type="service_contract")
        self.assertEqual(ok.doc_type, "service_contract")
        with self.assertRaises(ValidationError):
            AnalysisRequest(text="Д" * (MAX_DOCUMENT_CHARS + 1), doc_type="service_contract")

    def test_edit_block_preserves_partial_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp) / "jobs.sqlite3")
            with TestClient(app, base_url="http://127.0.0.1") as client:
                job_id, _ = _seed_done_job(client, app, "")
                row = app.state.db.execute("SELECT result FROM jobs WHERE id=?", (job_id,)).fetchone()
                res = json.loads(row["result"])
                res["partial"] = True
                app.state.db.execute(
                    "UPDATE jobs SET status='partial', result=? WHERE id=?",
                    (json.dumps(res, ensure_ascii=False), job_id),
                )
                app.state.db.commit()

                def fake_gen(prompt, schema, **kwargs):
                    if "relations" in schema.get("properties", {}):
                        return {"relations": []}, {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01}
                    return (
                        {"blocks": [{"id": "b002", "title": "Отзыв", "summary": "ok"}], "open_questions": [], "risks": []},
                        {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
                    )

                with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}, clear=False), patch("app.generate_json", side_effect=fake_gen):
                    resp = client.post(
                        f"/api/analyses/{job_id}/edit-block",
                        json={"block_id": "b002", "new_text": "2. Отзыв.\nОператор рассматривает отзыв согласия в течение 30 календарных дней.",
                              "expected_version": client.get(f"/api/analyses/{job_id}").json()["edit_version"]},
                    )
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json()["status"], "partial")
                after = app.state.db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
                self.assertEqual(after["status"], "partial")

    def test_delete_during_active_edit_returns_409(self):
        import threading

        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp) / "jobs.sqlite3")
            with TestClient(app, base_url="http://127.0.0.1") as client:
                job_id, _ = _seed_done_job(client, app, "")
                entered = threading.Event()
                release = threading.Event()
                edit_out = {}

                def blocking_gen(prompt, schema, **kwargs):
                    entered.set()
                    release.wait(timeout=5)
                    if "relations" in schema.get("properties", {}):
                        return {"relations": []}, {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01}
                    return (
                        {"blocks": [{"id": "b002", "title": "Отзыв", "summary": "ok"}], "open_questions": [], "risks": []},
                        {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
                    )

                def run_edit():
                    edit_out["resp"] = client.post(
                        f"/api/analyses/{job_id}/edit-block",
                        json={"block_id": "b002", "new_text": "2. Отзыв.\nОператор рассматривает отзыв согласия в течение 30 календарных дней.",
                              "expected_version": client.get(f"/api/analyses/{job_id}").json()["edit_version"]},
                    )

                with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}, clear=False), patch("app.generate_json", side_effect=blocking_gen):
                    t = threading.Thread(target=run_edit)
                    t.start()
                    self.assertTrue(entered.wait(timeout=3))
                    del_resp = client.delete(f"/api/analyses/{job_id}")
                    self.assertEqual(del_resp.status_code, 409)
                    release.set()
                    t.join(timeout=5)
                self.assertEqual(edit_out["resp"].status_code, 200)


if __name__ == "__main__":
    unittest.main()
