import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app
from model_client import ModelError, generate_json
from pipeline import METHODOLOGY_SCHEMA, analyze_document, is_quote_too_fragmentary
from risk_methodology import METHODOLOGY_VERSION, risk_instructions


def _methodology_answer(blocks, *, risks=None, open_questions=None):
    return {
        "blocks": [{"id": b["id"], "title": "Раздел", "summary": "Описание блока"} for b in blocks],
        "open_questions": open_questions or [],
        "risks": risks or [],
    }


class MethodologyV3Tests(unittest.TestCase):
    def test_prompt_and_schema_have_harness_guide_properties(self):
        self.assertEqual(METHODOLOGY_VERSION, "risk-methodology-v8")
        self.assertIn("propertyOrdering", METHODOLOGY_SCHEMA)
        self.assertEqual(METHODOLOGY_SCHEMA["propertyOrdering"], ["blocks", "open_questions", "risks"])
        risk_props = METHODOLOGY_SCHEMA["properties"]["risks"]["items"]["propertyOrdering"]
        self.assertLess(risk_props.index("decision_checks"), risk_props.index("severity"))
        prompt = risk_instructions("terms")
        self.assertIn("<decision_tree>", prompt)
        self.assertIn("changes_no_notice != changes_no_exit", prompt)
        self.assertIn("open_questions", prompt)

    def test_fragmentary_quote_is_flagged_and_repaired_by_fixer_loop(self):
        text = "2. Сервис может передавать все данные в любые зарубежные страны любым лицам для неопределённых целей."
        calls = []

        def fake_client(prompt, schema, **kwargs):
            calls.append(kwargs.get("system", ""))
            blocks_json = prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0]
            blocks = json.loads(blocks_json)
            quote = (
                "в любые зарубежные страны"
                if len(calls) == 1
                else "Сервис может передавать все данные в любые зарубежные страны любым лицам для неопределённых целей."
            )
            return _methodology_answer(
                blocks,
                risks=[
                    {
                        "block_id": blocks[0]["id"],
                        "criterion_id": "cross_border_unbounded",
                        "category": "cross_border",
                        "legal_source": "152-ФЗ, ст. 12",
                        "decision_checks": {
                            "applies_to_block": True,
                            "explicit_adverse_trigger": True,
                            "not_mitigated_by_supplied_exception": True,
                            "context_sufficient": True,
                            "quote_includes_action_and_trigger": True,
                        },
                        "quote": quote,
                        "severity": "high",
                        "reason": "Передача без ограничений по целям и получателям.",
                        "suggestion": "Ограничить перечень получателей и целей.",
                        "related_block_ids": [],
                    }
                ],
            ), {"served_by": "fixture", "latency_s": 0.1}

        result = analyze_document(text, "privacy", variant="methodology", segmentation="paragraphs", enable_llm_judge=False, client=fake_client)
        self.assertEqual(len(calls), 2)
        self.assertEqual(result["verification_summary"]["initial_issues"], 1)
        self.assertEqual(result["verification_summary"]["repair_attempts"], 1)
        self.assertTrue(result["verification_summary"]["resolved_by_repair"])
        self.assertEqual(
            result["risks"][0]["quote"],
            "Сервис может передавать все данные в любые зарубежные страны любым лицам для неопределённых целей.",
        )

    def test_unresolvable_fixer_stops_after_max_repairs(self):
        text = "2. Сервис может передавать все данные в любые зарубежные страны любым лицам для неопределённых целей."
        calls = 0

        def broken_client(prompt, schema, **kwargs):
            nonlocal calls
            calls += 1
            blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            return _methodology_answer(
                blocks,
                risks=[
                    {
                        "block_id": blocks[0]["id"],
                        "criterion_id": "cross_border_unbounded",
                        "category": "cross_border",
                        "legal_source": "152-ФЗ, ст. 12",
                        "decision_checks": {
                            "applies_to_block": True,
                            "explicit_adverse_trigger": True,
                            "not_mitigated_by_supplied_exception": True,
                            "context_sufficient": True,
                            "quote_includes_action_and_trigger": True,
                        },
                        "quote": "в любые зарубежные страны",
                        "severity": "high",
                        "reason": "Короткая цитата.",
                        "suggestion": "Исправить.",
                        "related_block_ids": [],
                    }
                ],
            ), {"served_by": "fixture", "latency_s": 0.1}

        result = analyze_document(text, "privacy", variant="methodology", segmentation="paragraphs",
                                  enable_llm_judge=False, client=broken_client, max_repairs=2)
        self.assertEqual(calls, 3)
        self.assertEqual(result["risks"], [])
        self.assertIn("quote_too_fragmentary", result["verification_summary"]["dropped_issue_codes"])

    def test_lost_block_still_fails_after_max_repairs(self):
        text = "Сервис передаёт сведения и определяет условия обработки в приложении."
        calls = 0

        def broken_client(prompt, schema, **kwargs):
            nonlocal calls
            calls += 1
            return {"blocks": [], "risks": [], "open_questions": []}, {"served_by": "fixture"}

        with self.assertRaises(ModelError):
            analyze_document(text, "privacy", variant="methodology", segmentation="paragraphs", enable_llm_judge=False, client=broken_client, max_repairs=2)
        self.assertEqual(calls, 3)

    def test_fragmentary_heuristic_allows_complete_clause_and_catches_short_phrase(self):
        self.assertTrue(
            is_quote_too_fragmentary(
                {
                    "quote": "в любые зарубежные страны",
                    "context": "Сервис может передавать все данные в любые зарубежные страны любым лицам для неопределённых целей.",
                }
            )
        )
        self.assertFalse(
            is_quote_too_fragmentary(
                {
                    "quote": "Сервис может передавать все данные в любые зарубежные страны любым лицам",
                    "context": "Сервис может передавать все данные в любые зарубежные страны любым лицам для неопределённых целей.",
                }
            )
        )

    @patch.dict("os.environ", {"ROUTER_API_KEY": "test-key"})
    @patch("model_client.time.sleep")
    @patch("model_client._request")
    def test_transient_retry_and_fallback_models(self, remote, sleep):
        remote.side_effect = [
            ModelError("API: достигнут лимит запросов (HTTP 429)", http_status=429, transient=True),
            ModelError("API: достигнут лимит запросов (HTTP 429)", http_status=429, transient=True),
            {"id": "job_backup", "status": "done", "result": {"text": '{"ok":true}', "finishReason": "STOP"}},
        ]
        res, meta = generate_json(
            "test",
            {"type": "object"},
            provider="router",
            model="gemini-3.5-flash-lite",
            retries=1,
            fallback_models=["gemini-3.6-flash"],
        )
        self.assertTrue(res["ok"])
        self.assertEqual(meta["served_by"], "gemini-3.6-flash")
        self.assertEqual(len(meta["fallback_trace"]), 1)

    def test_app_defaults_to_methodology_variant(self):
        seen = {}

        def fake_analyze(text, doc_type, **kwargs):
            seen.update(kwargs)
            return {"blocks": [], "risks": [], "open_questions": [], "calls": [], "relation_review": {"status": "completed"}, "limitations": []}

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}), patch("app.analyze_document", side_effect=fake_analyze):
            with TestClient(create_app(Path(directory) / "app.db"), base_url="http://localhost") as client:
                job_id = client.post("/api/analyses", json={"text": "Тестовый текст согласия на обработку данных."}).json()["id"]
                for _ in range(100):
                    st = client.get("/api/analyses/" + job_id).json()
                    if st["status"] == "done":
                        break
        self.assertEqual(seen.get("variant"), "methodology")

    def test_fragmented_pdf_spans_are_coalesced_losslessly(self):
        from pipeline import split_blocks

        words = "Я даю согласие на обработку моих персональных данных для регистрации на сайте и получения услуг."
        fragmented = "\n \n".join(words.split()) + "\n \n" + "\n \n".join("Отзыв согласия допускается в любое время по заявлению.".split())
        blocks = split_blocks(fragmented, sentences=True)
        self.assertLessEqual(len(blocks), 4)
        self.assertTrue(all(fragmented[b["start"] : b["end"]] == b["text"] for b in blocks))
        self.assertEqual("".join(fragmented.split()), "".join("".join(b["text"].split()) for b in blocks))

    def test_stage3_revision_report_is_self_contained(self):
        from generate_stage3_revision_report import build_report

        html = build_report()
        self.assertIn("risk-methodology-v6", html)
        self.assertIn("heldout-hard-v1", html)
        self.assertNotIn("fonts.googleapis.com", html)
        self.assertNotIn("<script src=", html)


if __name__ == "__main__":
    unittest.main()
