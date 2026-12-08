import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
import zipfile

from fastapi.testclient import TestClient

from app import GOOGLE_MODELS, MODELS, ROUTER_MODELS, AnalysisRequest, _extract_docx_bytes, create_app
from model_client import ModelError, _parse_json_response
from pipeline import (
    CANONICAL_CONFLICT_PAIRS,
    JUDGE_SCHEMA,
    RELATION_SYSTEM,
    _evaluate_with_judge,
    _merge_adjacent_same_type_groups,
    _validate_relation_edges,
    review_relations,
)


class MethodologyV6Tests(unittest.TestCase):
    def test_parse_json_response_strips_markdown_fences_and_prose(self):
        self.assertEqual(_parse_json_response('```json\n{"ok": true}\n```'), {"ok": True})
        self.assertEqual(_parse_json_response('Вот ответ:\n```\n{"a": 1}\n```'), {"a": 1})
        with self.assertRaises(ModelError):
            _parse_json_response("не json вовсе")

    def test_extract_docx_bytes_preserves_tabs_and_line_breaks_without_gluing_words(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>г. Москва</w:t><w:tab/><w:t>ООО «Тест»</w:t><w:br/><w:t>ИНН 1234567890</w:t></w:r></w:p></w:body>"
                "</w:document>",
            )
        extracted = _extract_docx_bytes(buf.getvalue())
        self.assertIn("г. Москва ООО «Тест»", extracted)
        self.assertIn("ООО «Тест»\nИНН 1234567890", extracted)

    def test_analysis_request_rejects_mismatched_provider_model(self):
        with self.assertRaises(ValueError):
            AnalysisRequest(text="Достаточно длинный тестовый текст договора.", provider="google", model="gemini-4-hydrogen")
        req = AnalysisRequest(text="Достаточно длинный тестовый текст договора.", provider="router", model="gemini-4-hydrogen")
        self.assertEqual(req.model, "gemini-4-hydrogen")

    def test_evaluate_with_judge_enforces_tools_veto_when_llm_says_correct(self):
        jlog, calls = [], []
        verdict, _ = _evaluate_with_judge(
            [{"code": "quote_invalid", "message": "Цитата не найдена."}],
            {"blocks": [], "risks": [], "open_questions": []},
            [],
            stage="risk_analysis",
            client=lambda *a, **k: ({"verdict": "CORRECT", "issues": []}, {"served_by": "fixture", "latency_s": 0.01}),
            provider="router",
            model="fixture",
            enable_llm_judge=True,
            judge_log=jlog,
            calls=calls,
        )
        self.assertEqual(verdict, "FIXABLE")
        self.assertTrue(jlog[0].get("tools_veto"))
        self.assertEqual(jlog[0].get("effective_verdict"), "FIXABLE")

    def test_validate_relation_edges_flags_duplicate_clause_contradiction(self):
        lookup = {
            "b001": {"id": "b001", "start": 0, "text": "Аванс не возвращается при досрочном отказе."},
            "b002": {"id": "b002", "start": 100, "text": "При отказе пользователя оплаченные суммы не возвращаются."},
        }
        answer = {
            "relations": [
                {
                    "left_id": "b001",
                    "right_id": "b002",
                    "kind": "contradiction",
                    "left_quote": "Аванс не возвращается при досрочном отказе.",
                    "right_quote": "При отказе пользователя оплаченные суммы не возвращаются.",
                    "explanation": "Пункты взаимно дублируют и подтверждают правило о невозврате средств.",
                }
            ]
        }
        schema_issues, valid, edge_issues = _validate_relation_edges(answer, {"b001", "b002"}, lookup)
        self.assertEqual(schema_issues, [])
        self.assertEqual(valid, [])
        self.assertEqual(edge_issues[0]["code"], "relation_false_contradiction")

    def test_merge_adjacent_same_type_groups_stitches_cross_batch_seamlessly(self):
        text = "1. Цели обработки\nПервый абзац целей.\n\nВторой абзац тех же целей.\n\n2. Отзыв\nПорядок отзыва."
        p1_end = text.index("\n\nВторой")
        p2_start = text.index("Второй")
        p2_end = text.index("\n\n2. Отзыв")
        p3_start = text.index("2. Отзыв")
        groups = [
            {"id": "b001", "start": 0, "end": p1_end, "text": text[0:p1_end], "source_ids": ["s1"], "block_type": "purposes", "semantic_title": "Цели"},
            {"id": "b002", "start": p2_start, "end": p2_end, "text": text[p2_start:p2_end], "source_ids": ["s2"], "block_type": "purposes", "semantic_title": "Цели продолжение"},
            {"id": "b003", "start": p3_start, "end": len(text), "text": text[p3_start:], "source_ids": ["s3"], "block_type": "withdrawal_procedure", "semantic_title": "Отзыв"},
        ]
        merged = _merge_adjacent_same_type_groups(groups, text, batch_starts={1})
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["source_ids"], ["s1", "s2"])
        self.assertEqual(merged[0]["text"], text[:p2_end])
        self.assertEqual([m["id"] for m in merged], ["b001", "b002"])

    def test_review_relations_skips_invalid_selected_pair_when_repairs_enabled(self):
        blocks = [
            {"id": f"b{i:03}", "start": i * 2000, "title": f"Пункт {i}", "summary": "Описание", "text": f"Пункт {i}. " + ("Текст " * 400)}
            for i in range(1, 5)
        ]

        def fake_client(prompt, schema, **kwargs):
            if "Select up to six" in prompt:
                return {"pairs": [{"left_id": "b001", "right_id": "b001", "reason": "self"}, {"left_id": "b001", "right_id": "b002", "reason": "valid"}]}, {"served_by": "fixture", "latency_s": 0.01}
            return {"relations": []}, {"served_by": "fixture", "latency_s": 0.01}

        rels, calls, meta = review_relations(blocks, client=fake_client, max_repairs=2)
        self.assertEqual(rels, [])
        self.assertEqual(meta["status"], "completed")
        self.assertEqual(meta["candidate_pairs_reviewed"], 1)

    def test_judge_schema_property_ordering_has_issues_before_verdict(self):
        self.assertEqual(JUDGE_SCHEMA.get("propertyOrdering"), ["issues", "verdict"])

    def test_relation_system_has_no_benchmark_spoilers_and_has_statutory_rule(self):
        self.assertEqual(len(CANONICAL_CONFLICT_PAIRS), 10)
        self.assertIn("Art. 6(1)(2-11) or Art. 9(2) 152-FZ", RELATION_SYSTEM)
        self.assertIn("GROUNDING RULE", RELATION_SYSTEM)
        for spoiler in ("на момент оказания", "90 дней", "до момента блокировки", "платн"):
            self.assertNotIn(spoiler, RELATION_SYSTEM.lower())

    def test_app_models_match_provider_lists_and_exclude_decision_1(self):
        self.assertNotIn("gemini-decision-1", MODELS)
        self.assertNotIn("gemini-decision-1", GOOGLE_MODELS)
        self.assertNotIn("gemini-decision-1", ROUTER_MODELS)
        self.assertEqual(set(MODELS), set(GOOGLE_MODELS) | set(ROUTER_MODELS))
        req = AnalysisRequest(text="Достаточно длинный тестовый текст договора.")
        self.assertEqual(req.model, "gemini-3.1-flash-lite")
        with tempfile.TemporaryDirectory() as directory:
            with TestClient(create_app(Path(directory) / "health.db"), base_url="http://localhost") as client:
                health = client.get("/api/health").json()
                self.assertEqual(health["models"], MODELS)
                self.assertEqual(health["models_by_provider"]["google"], GOOGLE_MODELS)
                self.assertEqual(health["models_by_provider"]["router"], ROUTER_MODELS)

    def test_build_report_outputs_clean_html_with_valid_json_refs(self):
        from generate_stage3_revision_report import build_report

        html = build_report()
        self.assertIn("risk-methodology-v6", html)
        self.assertIn("blind_holdout_v1", html)
        self.assertEqual(re.findall(r"https?://", html), [])
        main_pos = html.index('<main class="wrap">')
        first_block = html[main_pos:main_pos + 320]
        self.assertIn('id="summary"', first_block)
        self.assertIn("Что пробовали и что получилось", first_block)
        self.assertIn('<details class="sec"', html)
        self.assertIn('<pre class="code">', html)
        self.assertIn('class="fbtn abtab"', html)
        self.assertIn('class="fbtn pbtn"', html)
        self.assertIn("data-tip", html)
        self.assertNotIn("localStorage", html)
        for forbidden in (
            r"\b429\b",
            r"\b404\b",
            "KeyError",
            "BROWSER_HOST_FACTS",
            "browser_subagent_id",
            "На валидацию юристу",
            "router_job_id",
            r"\bjob_id\b",
            "Google не вернул полный ответ",
            "42 чистых документов",
            "42 документа полных документа",
            "из 42 чистых документа",
            "34 связей",
            "ложных противоречий",
            "API-обрывов",
            "сбоев API",
            "100% посимвольном покрытии",
            "охвату опечаток",
            "юристом-экспертом",
            r"нетронут",
            r"5 новых компан",
            r"нулевое пересечен",
            r"0 в unseen_v2",
            r"в unseen_v2 — 0",
            r"полные ответы и оценки сохранены",
            r"деколонизац",
            r"44\.8 п\.п\.",
            r"клик по ребру",
            r"склейка колонок PDF",
            "стабильная по графу",
            "AI Lawyer 4/8",
            "на чистом Кейсе C",
            r"(?<!от )(?<!из )\b22 компаний\b",
            "3 рисков",
            "4 явных пересрабатываний",
            "32 кейсов",
        ):
            self.assertEqual(re.findall(forbidden, html), [], f"Unexpected token in HTML: {forbidden}")
        tldr_match = re.search(r'<div class="tldr">(.*?)</div>', html, re.S)
        self.assertIsNotNone(tldr_match)
        tldr_words = re.sub(r"<[^>]+>", " ", tldr_match.group(1)).split()
        self.assertLessEqual(len(tldr_words), 120, f"TL;DR too long: {len(tldr_words)} words")
        repo_root = Path(__file__).resolve().parent.parent
        ignored_dirs = {"node_modules", ".git", ".venv", "derived", "raw", "runtime", "private", "sites", "site-materials"}
        known_jsons = {p.name for p in repo_root.rglob("*.json") if not (ignored_dirs & set(p.relative_to(repo_root).parts))}
        for ref in set(re.findall(r"[a-zA-Z0-9_.-]+\.json", html)):
            self.assertIn(ref, known_jsons, f"Missing referenced JSON file: {ref}")
        ann_proto = (repo_root / "docs" / "annotation_protocol.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"юрист", ann_proto, flags=re.I), [])
        self.assertIn("Оговорка фактического состояния Этапа 3", ann_proto)
        comp_cases = json.loads((repo_root / "data" / "evaluation" / "competitor_benchmark_cases_v2.json").read_text(encoding="utf-8"))
        case_a = next(c for c in comp_cases["cases"] if c["case_id"] == "case_a_timeweb_consent")
        case_a_bio = next(f for f in case_a["expected_findings"] if f["id"] == "indefinite_term_with_biometrics")
        self.assertNotEqual(case_a_bio["category"], "retention")
        case_c = next(c for c in comp_cases["cases"] if c["case_id"] == "case_c_clean_control")
        self.assertNotEqual(case_c["expected_verdict"], "clean")
        comp_audit = (repo_root / "docs" / "competitor_audit.md").read_text(encoding="utf-8")
        self.assertNotIn("file://", comp_audit)
        self.assertIn("ч. 5.1 ст. 21", comp_audit)
        self.assertNotIn("на чистом Кейсе C", comp_audit)
        comp_res = (repo_root / "results" / "competitor-comparison-v2.json").read_text(encoding="utf-8")
        self.assertNotIn("/Users/", comp_res)
        demo_examples = json.loads((repo_root / "demo" / "src" / "data.json").read_text(encoding="utf-8"))
        demo_c = next(ex for ex in demo_examples if ex["id"] == "terms")
        self.assertIn("п. 2.3", demo_c.get("author_review_note", ""))
        self.assertNotIn("чистый контроль", demo_c.get("source_label", ""))
        kit = (repo_root / "docs" / "portal_submission_kit.md").read_text(encoding="utf-8")
        self.assertNotIn("Judge -->|CORRECT| Out", kit)
        self.assertIn("Подключение → Google напрямую", kit)
        self.assertIn("JSON массива blocks <= 11 000 байт", kit)
        for bad_kit_phrase in ("деколонизац", "клик по ребру", "ребро в графе", "исправленный 2-колоночный PDF"):
            self.assertNotIn(bad_kit_phrase, kit)
        for mermaid in re.findall(r"```mermaid\n(.*?)```", kit, re.S):
            self.assertNotIn("&", mermaid)

    def test_blind_holdout_v1_source_provenance_and_results_integrity(self):
        repo_root = Path(__file__).resolve().parent.parent
        eval_dir = repo_root / "data" / "evaluation"
        clean_dir = repo_root / "data" / "corpus" / "clean"
        blind = json.loads((eval_dir / "blind_holdout_v1.json").read_text(encoding="utf-8"))

        self.assertEqual(len(blind), 12)
        self.assertEqual(len({c["pair_id"] for c in blind}), 6)
        self.assertEqual(
            {c["family_id"] for c in blind},
            {"kaspersky", "sbertech", "selectel", "twogis", "vk"},
        )
        orig_doc_types = [c["doc_type"] for c in blind if c["origin"] == "original"]
        self.assertEqual(
            {dt: orig_doc_types.count(dt) for dt in ("consent", "privacy", "terms")},
            {"consent": 2, "privacy": 2, "terms": 2},
        )

        for case in blind:
            src_path = clean_dir / f"{case['source_id']}.txt"
            self.assertTrue(src_path.exists(), f"Missing clean corpus file: {src_path}")
            src_text = src_path.read_text(encoding="utf-8")
            self.assertEqual(
                hashlib.sha256(src_text.encode("utf-8")).hexdigest(),
                case["source_text_sha256"],
            )
            if case["origin"] == "original":
                self.assertIn(case["text"], src_text)
            else:
                self.assertGreaterEqual(case["target_start"], 0)
                self.assertLess(case["target_start"], case["target_end"])
                self.assertLessEqual(case["target_end"], len(case["text"]))

        res_path = repo_root / "results" / "blind-holdout-v1-ab.json"
        res_raw = res_path.read_text(encoding="utf-8")
        for leaked in ("router_job_id", "browser_subagent_id", '"job_id"'):
            self.assertNotIn(leaked, res_raw)
        res = json.loads(res_raw)
        for variant in ("checklist", "risk-methodology-v6"):
            summary = res["variants"][variant]["summary"]
            self.assertEqual(summary["completed_ok"], 12)
            self.assertEqual(summary["errors"], 0)

        blind_v6_judge = sum(c.get("llm_judge_calls", 0) for c in res["variants"]["risk-methodology-v6"]["cases"])
        self.assertEqual(blind_v6_judge, 2)
        unseen_res = json.loads((repo_root / "results" / "unseen-honest-v2-ab.json").read_text(encoding="utf-8"))
        unseen_v6_judge = sum(c.get("llm_judge_calls", 0) for c in unseen_res["variants"]["risk-methodology-v6"]["cases"])
        self.assertEqual(unseen_v6_judge, 3)

    def test_match_relation_rejects_wrong_kind_and_same_side_quotes(self):
        from evaluate_phase4 import _match_relation

        expected = {
            "kind": "contradiction",
            "left_needle": "4.1.4. Отказаться от использования",
            "right_needle": "остаток аванса удерживается полностью",
        }
        wrong_kind = {
            "kind": "dependency",
            "left_quote": "4.1.4. Отказаться от использования Программного продукта",
            "right_quote": "остаток аванса удерживается полностью.",
        }
        self.assertEqual(_match_relation(wrong_kind, expected), {"verbatim_hit": False, "block_pair_hit": False, "hit": False})

        same_side = {
            "kind": "contradiction",
            "left_quote": "4.1.4. Отказаться от использования Программного продукта ... и остаток аванса удерживается полностью",
            "right_quote": "Посторонний пункт о сроках уведомления и порядке оплаты.",
        }
        self.assertEqual(_match_relation(same_side, expected), {"verbatim_hit": False, "block_pair_hit": False, "hit": False})

        valid_swapped = {
            "kind": "contradiction",
            "left_quote": "остаток аванса удерживается полностью.",
            "right_quote": "4.1.4. Отказаться от использования Программного продукта.",
        }
        self.assertEqual(_match_relation(valid_swapped, expected), {"verbatim_hit": True, "block_pair_hit": False, "hit": True})

        repo_root = Path(__file__).resolve().parent.parent
        bad_src = {
            d["id"]: d
            for d in json.loads((repo_root / "data" / "evaluation" / "bad_full_docs_v1.json").read_text(encoding="utf-8"))["docs"]
        }
        bad_res = json.loads((repo_root / "results" / "bad-full-docs-e2e-v3.json").read_text(encoding="utf-8"))["docs"]
        verbatim_hits, pair_hits = [], []
        for doc in bad_res:
            src = bad_src[doc["id"]]
            exp = src["expected_relations"][0]
            matches = [_match_relation(rel, exp, src["text"], doc["blocks"]) for rel in doc["relations"]]
            if any(m["verbatim_hit"] for m in matches):
                verbatim_hits.append(doc["id"])
            if any(m["block_pair_hit"] for m in matches):
                pair_hits.append(doc["id"])
        self.assertEqual(verbatim_hits, ["bad_cloudru_terms"])
        self.assertEqual(len(pair_hits), 3)

    def test_comp_v6_preserves_rubric_on_unchanged_outputs_and_marks_unscored_on_change(self):
        import shutil
        from unittest import mock
        import evaluate_phase4
        import generate_stage3_revision_report

        repo_root = Path(__file__).resolve().parent.parent
        orig_comp = json.loads((repo_root / "results" / "competitor-comparison-v2.json").read_text(encoding="utf-8"))
        saved_v6 = orig_comp["systems"]["legaltech_v6"]["cases"]
        cases_meta = json.loads((repo_root / "data" / "evaluation" / "competitor_benchmark_cases_v2.json").read_text(encoding="utf-8"))["cases"]
        by_text = {c["text"]: c["case_id"] for c in cases_meta}

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            for name in ("data", "docs", "tests", "risk_methodology.py", "pipeline.py"):
                (tmp_root / name).symlink_to(repo_root / name)
            shutil.copytree(repo_root / "results", tmp_root / "results")

            def fake_analyze(text, **kwargs):
                cid = by_text[text]
                src = saved_v6[cid]
                return {
                    "blocks": src["blocks"],
                    "risks": src["risks"],
                    "open_questions": src["open_questions"],
                    "relations": src["relations"],
                    "verification_summary": src["verification_summary"],
                }

            with mock.patch.object(evaluate_phase4, "ROOT", tmp_root), mock.patch.object(
                evaluate_phase4, "analyze_document", side_effect=fake_analyze
            ):
                evaluate_phase4.run_competitor_v6_cases("google", "gemini-3.1-flash-lite")

            after_same = json.loads((tmp_root / "results" / "competitor-comparison-v2.json").read_text(encoding="utf-8"))
            for cid, prev_case in saved_v6.items():
                self.assertEqual(after_same["systems"]["legaltech_v6"]["cases"][cid]["rubric"], prev_case["rubric"])

            def fake_changed(text, **kwargs):
                res = fake_analyze(text, **kwargs)
                if by_text[text] == "case_b_subtle_contradiction":
                    res = dict(res, risks=[])
                return res

            with mock.patch.object(evaluate_phase4, "ROOT", tmp_root), mock.patch.object(
                evaluate_phase4, "analyze_document", side_effect=fake_changed
            ):
                evaluate_phase4.run_competitor_v6_cases("google", "gemini-3.1-flash-lite")

            after_chg = json.loads((tmp_root / "results" / "competitor-comparison-v2.json").read_text(encoding="utf-8"))
            chg_cases = after_chg["systems"]["legaltech_v6"]["cases"]
            self.assertEqual(chg_cases["case_a_timeweb_consent"]["rubric"], saved_v6["case_a_timeweb_consent"]["rubric"])
            self.assertIsNone(chg_cases["case_b_subtle_contradiction"]["rubric"])
            self.assertEqual(chg_cases["case_b_subtle_contradiction"]["rubric_status"], "needs_re_evaluation")

            with mock.patch.object(generate_stage3_revision_report, "ROOT", tmp_root), mock.patch.object(
                generate_stage3_revision_report.unittest.defaultTestLoader,
                "discover",
                return_value=mock.Mock(countTestCases=lambda: 93),
            ):
                html = generate_stage3_revision_report.build_report()
            self.assertIn("не оценено (ответ обновился, нужна ручная разметка)", html)
            self.assertNotIn('"0% по 3 целям', html)
            self.assertNotIn('"0% исх. (4)', html)


if __name__ == "__main__":
    unittest.main()
