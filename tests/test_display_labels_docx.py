"""Red->green tests for criterion-specific Russian display labels in Word export."""
import io
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import docx_exporter


def _paragraphs_text(docx_bytes):
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with ZipFile(io.BytesIO(docx_bytes)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    return ["".join(p.itertext()) for p in root.findall(".//w:p", ns)]


def _table_rows_text(docx_bytes):
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with ZipFile(io.BytesIO(docx_bytes)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    return [
        ["".join(tc.itertext()) for tc in tr.findall("./w:tc", ns)]
        for tr in root.findall(".//w:tr", ns)
    ]


class DisplayLabelsDocxTests(unittest.TestCase):
    def test_service_refusal_label_overrides_withdrawal_in_all_docx_sections(self):
        result = {
            "doc_type": "service_contract",
            "prompt_version": "risk-methodology-v8",
            "blocks": [
                {"id": "b001", "title": "Отказ от договора", "text": "Заказчик не вправе отказаться от договора без штрафа."},
                {"id": "b002", "title": "Персональные данные", "text": "Отзыв согласия допускается только нотариальным письмом."},
            ],
            "risks": [
                {
                    "block_id": "b001",
                    "criterion_id": "service_refusal_blocked_782",
                    "category": "withdrawal",
                    "severity": "high",
                    "source": "llm",
                    "legal_source": "ГК РФ, ст. 782",
                    "quote": "Заказчик не вправе отказаться от договора без штрафа.",
                    "reason": "Ограничение одностороннего отказа.",
                },
                {
                    "block_id": "b002",
                    "criterion_id": "withdrawal_blocked_or_penalized",
                    "category": "withdrawal",
                    "severity": "high",
                    "source": "llm",
                    "legal_source": "152-ФЗ, ст. 9",
                    "quote": "Отзыв согласия допускается только нотариальным письмом.",
                    "reason": "Усложнён отзыв согласия.",
                },
            ],
            "open_questions": [
                {
                    "block_id": "b001",
                    "criterion_id": "service_refusal_blocked_782",
                    "category": "withdrawal",
                    "quote": "без штрафа",
                    "missing_fact": "Размер фактических расходов.",
                    "question_for_lawyer": "Какова сумма расходов?",
                },
                {
                    "block_id": "b002",
                    "criterion_id": "withdrawal_blocked_or_penalized",
                    "category": "withdrawal",
                    "quote": "нотариальным письмом",
                    "missing_fact": "Есть ли иной канал отзыва.",
                    "question_for_lawyer": "Можно ли отозвать по email?",
                },
            ],
            "relations": [],
        }

        raw = docx_exporter.export_annotated_docx(result)
        rows = _table_rows_text(raw)
        paras = _paragraphs_text(raw)

        # 1. Risks summary table rows
        refusal_risk_row = next(r for r in rows if "ГК РФ, ст. 782" in " ".join(r))
        self.assertEqual(refusal_risk_row[1], "Отказ от договора")
        self.assertNotIn("Отзыв согласия", " ".join(refusal_risk_row))

        withdrawal_risk_row = next(r for r in rows if "152-ФЗ, ст. 9" in " ".join(r))
        self.assertEqual(withdrawal_risk_row[1], "Отзыв согласия")

        # 2. Open questions table rows
        refusal_q_row = next(r for r in rows if "Какова сумма расходов?" in " ".join(r))
        self.assertEqual(refusal_q_row[1], "Отказ от договора")
        self.assertNotIn("Отзыв согласия", " ".join(refusal_q_row))

        withdrawal_q_row = next(r for r in rows if "Можно ли отозвать по email?" in " ".join(r))
        self.assertEqual(withdrawal_q_row[1], "Отзыв согласия")

        # 3. Inline [Риск · ...] block markers
        refusal_risk_marker = next(p for p in paras if p.startswith("[Риск ·") and "ГК РФ, ст. 782" in p)
        self.assertIn("Отказ от договора", refusal_risk_marker)
        self.assertNotIn("Отзыв согласия", refusal_risk_marker)

        withdrawal_risk_marker = next(p for p in paras if p.startswith("[Риск ·") and "152-ФЗ, ст. 9" in p)
        self.assertIn("Отзыв согласия", withdrawal_risk_marker)

        # 4. Inline [Вопрос · ...] block markers
        refusal_q_marker = next(p for p in paras if p.startswith("[Вопрос ·") and "Какова сумма расходов?" in p)
        self.assertIn("Отказ от договора", refusal_q_marker)
        self.assertNotIn("Отзыв согласия", refusal_q_marker)

        withdrawal_q_marker = next(p for p in paras if p.startswith("[Вопрос ·") and "Можно ли отозвать по email?" in p)
        self.assertIn("Отзыв согласия", withdrawal_q_marker)


if __name__ == "__main__":
    unittest.main()
