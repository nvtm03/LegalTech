"""Polish regressions, without Microsoft Word or network model calls."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

import pipeline as pl
from app import create_app
from docx_importer import extract
from docx_exporter import export_annotated_docx
from tests.test_block_editor_api import _seed_done_job, _model_reply, _REVISED
from tests.test_final_export import visible
from tests.test_recheck_context import Q1, Q2, fake, risk, run


class PolishTests(unittest.TestCase):
    def test_docx_preserves_symbols_numbers_and_visible_text(self):
        ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        p = ('<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
             '<w:r><w:t>152</w:t><w:noBreakHyphen/><w:t>ФЗ 5 </w:t><w:sym w:font="Symbol" w:char="F025"/></w:r>'
             '<w:r><w:rPr><w:vanish/></w:rPr><w:t>секрет</w:t></w:r>'
             '<w:r><w:rPr><w:rStyle w:val="Hidden"/></w:rPr><w:t>скрытый стиль</w:t></w:r>'
             '<w:r><w:t> видимый</w:t></w:r></w:p>')
        raw = io.BytesIO()
        with ZipFile(raw, "w") as archive:
            archive.writestr("word/document.xml", f"<w:document {ns}><w:body>{p}{p}</w:body></w:document>")
            archive.writestr("word/numbering.xml", f'<w:numbering {ns}><w:abstractNum w:abstractNumId="7">'
                             '<w:lvl w:ilvl="0"><w:start w:val="4"/><w:numFmt w:val="upperRoman"/>'
                             '<w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
                             '<w:num w:numId="1"><w:abstractNumId w:val="7"/></w:num></w:numbering>')
            archive.writestr("word/styles.xml", f'<w:styles {ns}><w:style w:type="character" w:styleId="Hidden">'
                             '<w:rPr><w:vanish/></w:rPr></w:style></w:styles>')
            archive.writestr("word/header1.xml", f"<w:hdr {ns}><w:p><w:r><w:t>Условия в шапке</w:t></w:r></w:p></w:hdr>")
        warnings = []
        text = extract(raw.getvalue(), warnings)
        self.assertIn("IV. 152‑ФЗ 5 % видимый", text)
        self.assertIn("V. 152‑ФЗ 5 % видимый", text)
        self.assertNotIn("секрет", text)
        self.assertNotIn("скрытый стиль", text)
        self.assertTrue(any("колонтитул" in w.lower() for w in warnings))
        self.assertTrue(any("скрыт" in w.lower() for w in warnings))

    def test_reports_use_readable_source_level_and_block_labels(self):
        result = dict(blocks=[dict(id="b001", title="Оплата", text="Текст"), dict(id="b002", text="Срок")],
                      risks=[dict(block_id="b001", severity="high", source="llm", reason="Риск", quote="Текст")],
                      relations=[dict(left_id="b001", right_id="b002", kind="dependency", source="deterministic_tool")])
        report = visible(export_annotated_docx(result))
        for raw in ("b001", "b002", "(high)", "(Tools)", "(LLM)"):
            self.assertNotIn(raw, report)
        self.assertIn("Блок 1", report)
        self.assertIn("Высокий", report)

    def test_risk_cannot_be_removed_on_its_own_adverse_evidence(self):
        for quote in (Q1, Q1.rstrip(".")):
            with self.subTest(quote=quote):
                base = run(fake([risk(Q1)], []))
                base["risks"][0]["quote"] = quote

                def client(prompt, schema, **options):
                    return dict(reviews=[dict(index=0, decision="remove", reason="Снять", evidence=Q1)]), {}

                pl.review_risk_context(base, client=client)
                self.assertEqual(len(base["risks"]), 1)
                self.assertEqual(base["risks"][0]["context_review"], "unchecked")

    def test_inline_statutory_carveout_allows_narrowed_removal(self):
        quote = (
            "В случае невозможности достичь согласия спор передаётся в суд по месту нахождения Компании, "
            "если иное не предусмотрено применимым законодательством Российской Федерации."
        )
        carveout = (
            "спор передаётся в суд по месту нахождения Компании, "
            "если иное не предусмотрено применимым законодательством Российской Федерации."
        )
        base = {
            "blocks": [{"id": "b001", "start": 0, "end": len(quote), "text": quote}],
            "risks": [dict(block_id="b001", criterion_id="consumer_unfair_terms", severity="medium",
                           source="llm", quote=quote, quote_start=0, quote_end=len(quote), reason="Подсудность")],
            "risk_counts": {"low": 0, "medium": 1, "high": 0, "critical": 0},
            "open_questions": [],
            "calls": [],
        }

        def client(prompt, schema, **options):
            return dict(reviews=[dict(
                index=0, decision="remove",
                reason="Оговорка сохраняет императивные правила подсудности для потребителей.",
                evidence=carveout,
            )]), {}

        pl.review_risk_context(base, client=client)
        self.assertEqual(len(base["risks"]), 1)
        self.assertFalse(base.get("partial", False))
        self.assertEqual(base["context_reviews"][0]["decision"], "keep")
        self.assertTrue(base["context_reviews"][0].get("inline_carveout_retained"))
        self.assertEqual(base["risks"][0]["context_status"], "inline_caveat")
        self.assertTrue(base["risks"][0].get("context_note"))

    def test_suggestion_includes_actual_conflicts_and_can_target_an_unflagged_block(self):
        old = "4.1. Срок 90 дней.  4.2. Канал связи не меняется."
        edge = dict(kind="contradiction", left_id="b001", right_id="b002",
                    left_quote="Срок 90 дней.", right_quote="Срок 10 дней.", explanation="Разные сроки")
        result = dict(product_version="v9", blocks=[dict(id="b001", start=0, end=len(old), text=old)],
                      risks=[], relations=[edge])

        def client(prompt, schema, **options):
            payload = json.loads(prompt)
            self.assertEqual(payload["lines"], ["4.1. Срок 90 дней."])
            self.assertIn("Разные сроки", prompt)
            self.assertIn("Срок 10 дней.", prompt)
            return dict(new_text="4.1. Срок 10 дней.", changes_summary="Срок"), {}

        draft, _ = pl.suggest_block(result, "b001", client=client)
        self.assertEqual(draft["new_text"], old.replace("90", "10"))
        result["relations"] = []
        result["blocks"][0]["text"] = "4.1. Срок 90 дней."
        draft, _ = pl.suggest_block(result, "b001", "Сократить срок", client=lambda *a, **k: (
            dict(new_text="4.1. Срок 10 дней.", changes_summary="Срок"), {}))
        self.assertEqual(draft["new_text"], "4.1. Срок 10 дней.")

    def test_stale_edit_token_rejected_before_model_call(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"GEMINI_API_KEY": "offline"}):
            application = create_app(Path(tmp) / "job.db")
            with TestClient(application, base_url="http://localhost") as client:
                job_id, _ = _seed_done_job(client, application, "")
                url = "/api/analyses/" + job_id
                old = client.get(url).json()
                version = old["edit_version"]
                with patch("app.generate_json", side_effect=_model_reply) as model:
                    update = client.post(url + "/edit-block", json=dict(block_id="b002", new_text=_REVISED,
                                                                        expected_version=version))
                    self.assertEqual(update.status_code, 200)
                    self.assertNotEqual(update.json()["edit_version"], version)
                    count = model.call_count
                    missing_version = client.post(url + "/edit-block", json=dict(block_id="b002", new_text="Без версии"))
                    self.assertEqual(missing_version.status_code, 428)
                    self.assertEqual(model.call_count, count)
                    stale = client.post(url + "/edit-block", json=dict(block_id="b002", new_text="Старая правка",
                                                                       expected_version=version))
                    self.assertEqual(stale.status_code, 409)
                    self.assertEqual(model.call_count, count)
                    self.assertEqual(client.get(url).json()["input"]["text"], update.json()["input"]["text"])
