import json
import unittest

from model_client import ModelError
from pipeline import (
    CRITERION_IDS,
    METHODOLOGY_GROUP_SCHEMA,
    METHODOLOGY_SCHEMA,
    _propose_candidate_pairs,
    analyze_document,
    judge_stage_output,
    review_relations,
    semantic_blocks,
    split_blocks,
)
from risk_methodology import ALL_BLOCK_TYPES, BLOCK_TYPES_BY_DOC_TYPE, METHODOLOGY_VERSION, risk_instructions


class MethodologyV4Tests(unittest.TestCase):
    def test_v4_criteria_and_canonical_block_types(self):
        self.assertEqual(METHODOLOGY_VERSION, "risk-methodology-v6")
        self.assertIn("consumer_unfair_terms", CRITERION_IDS)
        self.assertEqual(
            set(METHODOLOGY_GROUP_SCHEMA["properties"]["groups"]["items"]["properties"]["block_type"]["enum"]),
            set(ALL_BLOCK_TYPES),
        )
        self.assertIn("operator_and_subject", BLOCK_TYPES_BY_DOC_TYPE["consent"])
        self.assertIn("retention_and_localization", BLOCK_TYPES_BY_DOC_TYPE["privacy"])
        self.assertIn("liability_and_warranties", BLOCK_TYPES_BY_DOC_TYPE["terms"])
        prompt = risk_instructions("terms")
        self.assertIn("consumer_unfair_terms", prompt)
        self.assertIn("30 calendar days", prompt)

    def test_judge_verdicts(self):
        self.assertEqual(judge_stage_output([], "risk_analysis")["verdict"], "CORRECT")
        self.assertEqual(
            judge_stage_output([{"code": "quote_too_fragmentary"}], "risk_analysis")["verdict"],
            "FIXABLE",
        )
        self.assertEqual(
            judge_stage_output([{"code": "relation_overlap"}], "relations")["verdict"],
            "FIXABLE",
        )
        self.assertEqual(
            judge_stage_output([{"code": "schema_invalid"}], "segmentation")["verdict"],
            "NONSENSE",
        )
        self.assertEqual(
            judge_stage_output([{"code": "segmentation_coverage"}], "segmentation")["verdict"],
            "FIXABLE",
        )

    def test_semantic_blocks_repairs_partition_with_block_type(self):
        text = "1. Общие положения.\nТекст раздела.\n\n2. Отзыв согласия.\nОтзыв в 30 дней."
        spans = split_blocks(text, sentences=True)
        self.assertGreaterEqual(len(spans), 2)
        calls = []
        judge_log = []

        def fake_client(prompt, schema, **kwargs):
            calls.append(kwargs.get("system", ""))
            blocks_in = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            if len(calls) == 1:
                # Gap: misses first span
                return {
                    "groups": [
                        {
                            "first_id": blocks_in[-1]["id"],
                            "last_id": blocks_in[-1]["id"],
                            "block_type": "withdrawal_procedure",
                            "title": "Отзыв согласия",
                        }
                    ]
                }, {"served_by": "fixture", "latency_s": 0.05}
            return {
                "groups": [
                    {
                        "first_id": blocks_in[0]["id"],
                        "last_id": blocks_in[-2]["id"],
                        "block_type": "operator_and_subject",
                        "title": "Общие положения",
                    },
                    {
                        "first_id": blocks_in[-1]["id"],
                        "last_id": blocks_in[-1]["id"],
                        "block_type": "withdrawal_procedure",
                        "title": "Отзыв согласия",
                    },
                ]
            }, {"served_by": "fixture", "latency_s": 0.05}

        groups, meta_calls = semantic_blocks(
            text,
            spans,
            doc_type="consent",
            include_block_type=True,
            max_repairs=1,
            client=fake_client,
            judge_log=judge_log,
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual([c["stage"] for c in meta_calls], ["segmentation", "segmentation_repair"])
        self.assertEqual([j["verdict"] for j in judge_log], ["FIXABLE", "CORRECT"])
        self.assertEqual(groups[0]["block_type"], "operator_and_subject")
        self.assertEqual(groups[1]["block_type"], "withdrawal_procedure")

    def test_deterministic_pair_proposal_catches_cross_references(self):
        blocks = [
            {
                "id": "b001",
                "title": "Изменение условий",
                "summary": "Изменения с правом отказа.",
                "text": "1.1. Оператор вправе менять условия. 1.2. Пользователь вправе отказаться по п. 4.1.4.",
            },
            {
                "id": "b002",
                "title": "Техническая поддержка",
                "summary": "График поддержки.",
                "text": "2.1. Поддержка работает ежедневно.",
            },
            {
                "id": "b003",
                "title": "Расторжение",
                "summary": "Штрафы и возврат.",
                "text": "4.1.4. При досрочном отказе по п. 1.2 остаток аванса удерживается в полном объёме.",
            },
        ]
        pairs = _propose_candidate_pairs(blocks, risk_block_ids={"b003"})
        pair_tuples = {tuple(sorted((p["left_id"], p["right_id"]))) for p in pairs}
        self.assertIn(("b001", "b003"), pair_tuples)

    def test_review_relations_repairs_and_quarantines_overlapping_edge(self):
        long_pad = "Дополнительное описание порядка предоставления облачной инфраструктуры. " * 90
        blocks = [
            {
                "id": "b001",
                "title": "Условия изменений",
                "summary": "Раздел об изменениях.",
                "text": f"1.1. Оператор вправе менять тарифы, за исключением уже оплаченных периодов. {long_pad}",
            },
            {
                "id": "b002",
                "title": "Расторжение",
                "summary": "Отказ по п. 1.1.",
                "text": "4.1.4. Пользователь может отказаться по п. 1.1 без удержаний. Отдельное правило о возврате в течение 10 дней.",
            },
        ]
        calls = []
        judge_log = []

        def fake_client(prompt, schema, **kwargs):
            calls.append(prompt)
            if "pairs" in schema["properties"]:
                return {"pairs": []}, {"served_by": "fixture", "latency_s": 0.05}
            # First relation call returns an overlapping edge inside b002; Fixer splits into non-overlapping clauses.
            if len(calls) == 2:
                return {
                    "relations": [
                        {
                            "left_id": "b002",
                            "right_id": "b002",
                            "kind": "exception",
                            "left_quote": "Пользователь может отказаться по п. 1.1 без удержаний",
                            "right_quote": "отказаться по п. 1.1 без удержаний. Отдельное правило",
                            "explanation": "Пересечение спанов.",
                        }
                    ]
                }, {"served_by": "fixture", "latency_s": 0.05}
            return {
                "relations": [
                    {
                        "left_id": "b001",
                        "right_id": "b002",
                        "kind": "dependency",
                        "left_quote": "Оператор вправе менять тарифы, за исключением уже оплаченных периодов.",
                        "right_quote": "Пользователь может отказаться по п. 1.1 без удержаний.",
                        "explanation": "Право отказа из п. 4.1.4 прямо ссылается на п. 1.1.",
                    }
                ]
            }, {"served_by": "fixture", "latency_s": 0.05}

        rels, rel_calls, meta = review_relations(
            blocks,
            client=fake_client,
            priority_block_ids={"b001"},
            deterministic_candidates=True,
            max_repairs=1,
            judge_log=judge_log,
        )
        self.assertEqual(meta["status"], "completed")
        self.assertEqual(meta["dropped_invalid_edges"], 0)
        self.assertEqual(len(rels), 1)
        self.assertEqual(rels[0]["left_id"], "b001")
        self.assertEqual(rels[0]["right_id"], "b002")
        self.assertEqual([j["verdict"] for j in judge_log], ["FIXABLE", "CORRECT"])
        self.assertEqual(rel_calls[-1]["stage"], "relations_repair")

    def test_analyze_document_v4_e2e_with_judge_summary(self):
        text = "1. Оператор вправе менять условия в Telegram немедленно.\n\n2. Отказ сопровождается удержанием остатка аванса."
        calls = 0

        def fake_client(prompt, schema, **kwargs):
            nonlocal calls
            calls += 1
            if "groups" in schema["properties"]:
                blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
                return {
                    "groups": [
                        {
                            "first_id": b["id"],
                            "last_id": b["id"],
                            "block_type": "changes_and_termination",
                            "title": "Условия изменения",
                        }
                        for b in blocks
                    ]
                }, {"served_by": "fixture", "latency_s": 0.05}
            if "relations" in schema["properties"]:
                return {"relations": []}, {"served_by": "fixture", "latency_s": 0.05}
            blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            return {
                "blocks": [{"id": b["id"], "title": b.get("semantic_title", "Блок"), "summary": "Кратко."} for b in blocks],
                "open_questions": [],
                "risks": [
                    {
                        "block_id": blocks[0]["id"],
                        "criterion_id": "changes_no_notice",
                        "category": "unilateral_changes",
                        "legal_source": "ГК РФ, ст. 310",
                        "decision_checks": {
                            "applies_to_block": True,
                            "explicit_adverse_trigger": True,
                            "not_mitigated_by_supplied_exception": True,
                            "context_sufficient": True,
                            "quote_includes_action_and_trigger": True,
                        },
                        "quote": blocks[0]["text"],
                        "severity": "high",
                        "reason": "Немедленное изменение через вторичный канал без уведомления.",
                        "suggestion": "Ввести уведомление за 15 дней.",
                        "related_block_ids": [blocks[-1]["id"]],
                    }
                ],
            }, {"served_by": "fixture", "latency_s": 0.05}

        res = analyze_document(
            text,
            "terms",
            variant="methodology",
            segmentation="semantic",
            check_relations=True,
            client=fake_client,
        )
        self.assertEqual(res["prompt_version"], "risk-methodology-v6")
        self.assertEqual(res["segmentation_version"], "semantic-typed-v2")
        self.assertEqual(res["blocks"][0]["block_type"], "changes_and_termination")
        self.assertTrue(all(j["verdict"] == "CORRECT" for j in res["verification_summary"]["judge_verdicts"]))
        self.assertEqual(len(res["risks"]), 1)

    def test_llm_judge_fixable_guides_fixer_and_nonsense_exits_early(self):
        from risk_methodology import risk_instructions_compact
        from pipeline import SYSTEM

        # 1. Verify compact Gemma prompt fits safely under 24KB limit
        for dt in ("consent", "privacy", "terms"):
            comp = risk_instructions_compact(dt)
            req_bytes = len(json.dumps([[{"role": "user", "parts": [{"text": comp}]}], {"parts": [{"text": SYSTEM}]}], ensure_ascii=False).encode())
            self.assertLess(req_bytes, 14000)

        # 2. LLM Judge FIXABLE -> Fixer repairs quote and counts llm_judge_calls + repair_attempts
        text = "1. Оператор вправе передавать данные в любые зарубежные страны без ограничений."
        stages_called = []

        def fixable_judge_client(prompt, schema, **kwargs):
            if "verdict" in schema["properties"]:
                stages_called.append("judge")
                return {
                    "verdict": "FIXABLE",
                    "issues": [{"ref": "b001", "what": "Короткая цитата", "how_to_fix": "Взять всё предложение"}],
                }, {"served_by": "fixture", "latency_s": 0.05}
            if "groups" in schema["properties"]:
                stages_called.append("seg")
                blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
                return {"groups": [{"first_id": b["id"], "last_id": b["id"], "block_type": "third_parties_and_cross_border", "title": "Передача"} for b in blocks]}, {"served_by": "fixture", "latency_s": 0.05}
            stages_called.append("risk")
            blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            quote = "любые зарубежные страны" if stages_called.count("risk") == 1 else blocks[0]["text"]
            return {
                "blocks": [{"id": b["id"], "title": "Передача", "summary": "Передача за рубеж."} for b in blocks],
                "open_questions": [],
                "risks": [{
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
                    "reason": "Трансграничная передача без ограничений.",
                    "suggestion": "Уточнить страны и уведомление РКН.",
                    "related_block_ids": [],
                }],
            }, {"served_by": "fixture", "latency_s": 0.05}

        res = analyze_document(
            text, "privacy", variant="methodology", segmentation="semantic",
            check_relations=False, enable_llm_judge=True, client=fixable_judge_client,
        )
        self.assertEqual(stages_called, ["seg", "risk", "judge", "risk"])
        self.assertEqual(res["verification_summary"]["llm_judge_calls"], 1)
        self.assertEqual(res["verification_summary"]["repair_attempts"], 1)
        self.assertTrue(res["verification_summary"]["resolved_by_repair"])

        # 3. LLM Judge NONSENSE -> early exit with ZERO Fixer calls
        nonsense_calls = []

        def nonsense_judge_client(prompt, schema, **kwargs):
            if "verdict" in schema["properties"]:
                nonsense_calls.append("judge")
                return {
                    "verdict": "NONSENSE",
                    "issues": [{"ref": "b001", "what": "Ответ не про этот документ", "how_to_fix": "Не чинить"}],
                }, {"served_by": "fixture", "latency_s": 0.05}
            nonsense_calls.append("risk")
            blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            return {
                "blocks": [{"id": b["id"], "title": "Передача", "summary": "Передача за рубеж."} for b in blocks],
                "open_questions": [],
                "risks": [{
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
                    "quote": "несуществующая цитата",
                    "severity": "high",
                    "reason": "Галлюцинация.",
                    "suggestion": "Отбросить.",
                    "related_block_ids": [],
                }],
            }, {"served_by": "fixture", "latency_s": 0.05}

        with self.assertRaises(ModelError):
            analyze_document(
                text, "privacy", variant="methodology", segmentation="paragraphs",
                check_relations=False, enable_llm_judge=True, max_repairs=2, client=nonsense_judge_client,
            )
        self.assertEqual(nonsense_calls, ["risk", "judge"])

    def test_canonical_conflict_pairs_proposed_without_explicit_numbers(self):
        blocks = [
            {"id": "b001", "block_type": "purposes", "title": "Цели", "summary": "Цели.", "text": "Данные собираются только для заказа."},
            {"id": "b002", "block_type": "security_measures", "title": "Защита", "summary": "Шифрование.", "text": "Используется TLS."},
            {"id": "b003", "block_type": "third_parties_and_cross_border", "title": "Партнёры", "summary": "Передача.", "text": "Данные передаются партнёрам."},
        ]
        pairs = _propose_candidate_pairs(blocks, risk_block_ids=set())
        tuples = {tuple(sorted((p["left_id"], p["right_id"]))) for p in pairs}
        self.assertIn(("b001", "b003"), tuples)

    def test_clean_corpus_42_hygiene_and_decolumnized_timeweb(self):
        from pathlib import Path
        cm = json.loads(Path("data/corpus/clean/clean_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(cm["count"], 42)
        for rec in cm["records"]:
            txt = Path(f"data/corpus/clean/{rec['id']}.txt").read_text(encoding="utf-8")
            self.assertGreaterEqual(len(txt), 1500, rec["id"])
            for junk in ("Ищу работу", "Вакансии", "Мессенджер", "Видеозвонки", "В старых версиях браузеров", "Шрифты HSE", "Перейти в профиль"):
                self.assertNotIn(junk, txt, f"{rec['id']} contains {junk}")
        tw = Path("data/corpus/clean/timeweb_cloud_privacy.txt").read_text(encoding="utf-8")
        self.assertNotIn("Политика обработки Приложение", tw)

    def test_extract_file_endpoint_supports_txt_docx_pdf_and_limits(self):
        import base64
        import io
        import tempfile
        import zipfile
        from pathlib import Path
        from fastapi.testclient import TestClient
        from app import create_app

        with tempfile.TemporaryDirectory() as directory:
            with TestClient(create_app(Path(directory) / "app.db"), base_url="http://localhost") as client:
                # 1. TXT extraction
                txt_b64 = base64.b64encode("Настоящее согласие регулирует обработку персональных данных субъекта.".encode("utf-8")).decode("ascii")
                r_txt = client.post("/api/extract-file", json={"filename": "sample.txt", "content_base64": txt_b64})
                self.assertEqual(r_txt.status_code, 200)
                self.assertEqual(r_txt.json()["origin"], "text")
                self.assertIn("персональных данных", r_txt.json()["text"])

                # 2. In-memory DOCX extraction via zipfile + word/document.xml
                docx_buf = io.BytesIO()
                with zipfile.ZipFile(docx_buf, "w") as zf:
                    zf.writestr(
                        "word/document.xml",
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                        "<w:body><w:p><w:r><w:t>1. Цели обработки персональных данных</w:t></w:r></w:p>"
                        "<w:p><w:r><w:t>Оператор хранит данные 3 года после прекращения договора.</w:t></w:r></w:p></w:body>"
                        "</w:document>",
                    )
                docx_b64 = base64.b64encode(docx_buf.getvalue()).decode("ascii")
                r_docx = client.post("/api/extract-file", json={"filename": "contract.docx", "content_base64": docx_b64})
                self.assertEqual(r_docx.status_code, 200)
                self.assertEqual(r_docx.json()["origin"], "docx_extracted")
                self.assertIn("Оператор хранит данные 3 года", r_docx.json()["text"])

                # 3. Real PDF extraction via clean_pdf
                pdf_path = Path("data/corpus/raw/skillbox_consent.pdf")
                if pdf_path.exists():
                    pdf_b64 = base64.b64encode(pdf_path.read_bytes()).decode("ascii")
                    r_pdf = client.post("/api/extract-file", json={"filename": "skillbox.pdf", "content_base64": pdf_b64})
                    self.assertEqual(r_pdf.status_code, 200)
                    self.assertEqual(r_pdf.json()["origin"], "pdf_extracted")
                    self.assertGreater(len(r_pdf.json()["text"]), 500)

                # 4. Unsupported extension & oversized payload
                r_bad = client.post("/api/extract-file", json={"filename": "bad.exe", "content_base64": txt_b64})
                self.assertEqual(r_bad.status_code, 400)
                big_b64 = base64.b64encode(b"A" * 5_000_001).decode("ascii")
                r_big = client.post("/api/extract-file", json={"filename": "big.txt", "content_base64": big_b64})
                self.assertEqual(r_big.status_code, 413)

                # 5. /report-draft serves LegalTech-stage3-revision.html if present
                r_draft = client.get("/report-draft")
                self.assertIn(r_draft.status_code, (200, 404))

                # 6. /api/health returns models_by_provider
                r_health = client.get("/api/health").json()
                self.assertIn("models_by_provider", r_health)
                self.assertIn("gemini-flash-lite-latest", r_health["models_by_provider"]["google"])
                self.assertIn("gemini-3.6-flash", r_health["models_by_provider"]["router"])

    def test_input_origin_and_early_exits_nonsense_across_stages(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app import create_app

        seen = {}

        def fake_analyze(text, doc_type, **kwargs):
            seen.update(kwargs)
            return {"blocks": [], "risks": [], "open_questions": [], "calls": [], "relation_review": {"status": "completed"}, "limitations": []}

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}), patch("app.analyze_document", side_effect=fake_analyze):
            with TestClient(create_app(Path(directory) / "origin.db"), base_url="http://localhost") as client:
                started = client.post(
                    "/api/analyses",
                    json={"text": "Тестовый текст из PDF для проверки передачи флага input_origin.", "input_origin": "pdf_extracted"},
                ).json()
                for _ in range(100):
                    st = client.get("/api/analyses/" + started["id"]).json()
                    if st["status"] == "done":
                        break
        self.assertEqual(seen.get("input_origin"), "pdf_extracted")

        # Also check NONSENSE on segmentation sets early_exits_nonsense via _evaluate_with_judge
        from pipeline import _evaluate_with_judge

        jlog, calls = [], []
        verdict, _ = _evaluate_with_judge(
            [{"code": "schema_invalid", "message": "bad"}],
            {},
            [],
            stage="segmentation",
            client=lambda *a, **k: ({}, {}),
            provider=None,
            model=None,
            enable_llm_judge=True,
            judge_log=jlog,
            calls=calls,
        )
        self.assertEqual(verdict, "NONSENSE")
        self.assertTrue(jlog[0].get("early_exit_nonsense"))
