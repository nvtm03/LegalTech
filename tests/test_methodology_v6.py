import io
import unittest
import zipfile

from fastapi.testclient import TestClient

from app import AnalysisRequest, _extract_docx_bytes
from model_client import ModelError, _parse_json_response
from pipeline import _evaluate_with_judge, _merge_adjacent_same_type_groups, _validate_relation_edges, review_relations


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


if __name__ == "__main__":
    unittest.main()
