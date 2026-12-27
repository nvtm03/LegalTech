"""Unit tests for pure-stdlib OpenXML exporter (docx_exporter.py)."""
from __future__ import annotations

import io
import unittest
import xml.etree.ElementTree as ET
import zipfile

from app import _extract_docx_bytes
from docx_exporter import export_annotated_docx, export_clean_docx

REQUIRED_PARTS = {
    "[Content_Types].xml",
    "_rels/.rels",
    "word/_rels/document.xml.rels",
    "word/document.xml",
    "word/styles.xml",
}


def _open_and_validate_docx(raw_bytes: bytes) -> dict[str, bytes]:
    assert isinstance(raw_bytes, (bytes, bytearray))
    assert len(raw_bytes) > 0
    contents: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r") as zf:
        bad = zf.testzip()
        assert bad is None, f"Corrupt ZIP entry: {bad}"
        names = set(zf.namelist())
        missing = REQUIRED_PARTS - names
        assert not missing, f"Missing OpenXML parts: {missing}"
        for name in names:
            data = zf.read(name)
            contents[name] = data
            if name.endswith(".xml") or name.endswith(".rels"):
                ET.fromstring(data)
    return contents


def _all_text(xml_bytes: bytes) -> str:
    root = ET.fromstring(xml_bytes)
    return "".join(node.text for node in root.iter() if node.tag.endswith("}t") and node.text)


class DocxExporterTests(unittest.TestCase):
    def _sample_result(self) -> dict:
        return {
            "doc_type": "consent",
            "detected_doc_type": "consent",
            "prompt_version": "risk-methodology-v7",
            "blocks": [
                {
                    "id": "block-1",
                    "block_type": "operator_and_subject",
                    "title": "Оператор и реквизиты",
                    "summary": "Реквизиты оператора ПДн.",
                    "text": (
                        "1. СОГЛАСИЕ НА ОБРАБОТКУ ПЕРСОНАЛЬНЫХ ДАННЫХ\n"
                        "ООО «Ромашка» <ИНН 7701234567 & ОГРН \"1027700132195\">\n"
                        "Адрес: 1420500, г. Москва, ул. Тестовая, д. 1."
                    ),
                },
                {
                    "id": "block-2",
                    "block_type": "withdrawal_procedure",
                    "title": "Отзыв согласия",
                    "summary": "Порядок и сроки прекращения обработки.",
                    "text": (
                        "2. ПОРЯДОК ОТЗЫВА СОГЛАСИЯ\n"
                        "  Субъект вправе отозвать согласие направлением заявления.  \n"
                        "Обработка прекращается в срок до 45 дней после отзыва.\n"
                        "Символы управления: тест\x00\x07\x0b\x0c\x1fконец."
                    ),
                },
            ],
            "risks": [
                {
                    "block_id": "block-1",
                    "category": "requisites",
                    "severity": "medium",
                    "source": "tools",
                    "legal_source": "Проверка реквизитов (Tools)",
                    "quote": "Адрес: 1420500, г. Москва",
                    "reason": "Неверный формат почтового индекса (7 цифр вместо 6).",
                    "suggestion": "Исправить индекс на 6-значный.",
                },
                {
                    "block_id": "block-2",
                    "category": "withdrawal",
                    "severity": "high",
                    "source": "llm",
                    "legal_source": "152-ФЗ, ст. 21 (ч. 5)",
                    "quote": "Обработка прекращается в срок до 45 дней после отзыва.",
                    "reason": "Срок превышает установленные 30 дней.",
                    "suggestion": "Сократить срок прекращения обработки до 30 дней.",
                },
                {
                    "block_id": "block-2",
                    "category": "liability",
                    "severity": "critical",
                    "quote": "<script>&\"bad\x00char",
                    "reason": "Проверка экранирования <tag> & \"quote\"\x0b.",
                    "suggestion": "Удалить некорректную формулировку & проверить > знак.",
                },
                {
                    "block_id": "block-1",
                    "category": "other",
                    "severity": "low",
                    "quote": "ООО «Ромашка»",
                    "reason": "Незначительное редакционное замечание.",
                    "suggestion": "Уточнить полное наименование.",
                },
            ],
            "relations": [
                {
                    "id": "relation-1",
                    "kind": "contradiction",
                    "source": "llm",
                    "left_id": "block-1",
                    "right_id": "block-2",
                    "left_quote": "ООО «Ромашка»",
                    "right_quote": "в срок до 45 дней после отзыва",
                    "explanation": "Тестовое противоречие между сроком и заявленной гарантией.",
                },
                {
                    "id": "tool-rel-1",
                    "kind": "dependency",
                    "source": "tools",
                    "left_id": "block-2",
                    "right_id": "block-1",
                    "left_quote": "направлением заявления",
                    "right_quote": "Адрес: 1420500",
                    "explanation": "Явная перекрёстная ссылка на адрес оператора.",
                },
            ],
            "open_questions": [
                {
                    "block_id": "block-1",
                    "category": "requisites",
                    "missing_fact": "Актуальный почтовый индекс.",
                    "question_for_lawyer": "Подтвердите фактический адрес регистрации оператора.",
                    "quote": "1420500, г. Москва",
                }
            ],
            "edit_history": [
                {
                    "block_id": "block-2",
                    "risks_before": 2,
                    "risks_after": 1,
                    "contradictions_before": 1,
                    "contradictions_after": 0,
                    "old_text": "Обработка прекращается в срок до 45 дней после отзыва.",
                    "new_text": "Обработка прекращается в срок до 30 дней после отзыва.",
                }
            ],
        }

    def test_clean_docx_valid_package_and_lossless_roundtrip(self) -> None:
        result = self._sample_result()
        raw = export_clean_docx(result, title="Тестовый договор")
        parts = _open_and_validate_docx(raw)

        # Title should live in core metadata, NOT pollute word/document.xml body.
        core_xml = parts["docProps/core.xml"].decode("utf-8")
        self.assertIn("Тестовый договор", core_xml)
        doc_text = _all_text(parts["word/document.xml"])
        self.assertNotIn("Тестовый договор", doc_text)

        # Leading/trailing spaces should preserve xml:space="preserve".
        doc_xml_str = parts["word/document.xml"].decode("utf-8")
        self.assertIn('xml:space="preserve"', doc_xml_str)

        extracted = _extract_docx_bytes(raw)
        # Strip XML-illegal control chars from expected text to match XML 1.0 rules.
        import re

        expected_raw = "".join(b["text"] for b in result["blocks"])
        expected_sanitized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", expected_raw)
        self.assertEqual("".join(extracted.split()), "".join(expected_sanitized.split()))

    def test_annotated_docx_sections_labels_and_escaping(self) -> None:
        result = self._sample_result()
        raw = export_annotated_docx(result, title="Отчёт <анализа> & \"проверки\"")
        parts = _open_and_validate_docx(raw)
        doc_xml_str = parts["word/document.xml"].decode("utf-8")
        text = _all_text(parts["word/document.xml"])

        # Metadata and headings
        self.assertIn('Отчёт <анализа> & "проверки"', text)
        self.assertIn("risk-methodology-v7", text)
        self.assertIn("Сводная таблица рисков", text)
        self.assertIn("Связи и противоречия между блоками", text)
        self.assertIn("Вопросы для уточнения", text)
        self.assertIn("Журнал правок (Было → Стало)", text)
        self.assertIn("Полный текст по смысловым блокам", text)

        # Russian source badges
        self.assertIn("Код (Tools)", text)
        self.assertIn("Модель (LLM)", text)

        # Risks content & severity colors
        self.assertIn("Критический (critical)", text)
        self.assertIn("Высокий (high)", text)
        self.assertIn("Средний (medium)", text)
        self.assertIn("Низкий (low)", text)
        self.assertIn("152-ФЗ, ст. 21 (ч. 5)", text)
        self.assertIn("Сократить срок прекращения обработки до 30 дней.", text)
        self.assertIn('w:fill="FADBD8"', doc_xml_str)
        self.assertIn('w:fill="FDEBD0"', doc_xml_str)
        self.assertIn('w:fill="FCF3CF"', doc_xml_str)
        self.assertIn('w:fill="D5F5E3"', doc_xml_str)

        # Special XML payload survived cleanly
        self.assertIn('<script>&"badchar', text)
        self.assertIn('Проверка экранирования <tag> & "quote".', text)

        # Relations, open_questions, edit_history
        self.assertIn("Противоречие", text)
        self.assertIn("Зависимость", text)
        self.assertIn("block-1 ↔ block-2", text)
        self.assertIn("Подтвердите фактический адрес регистрации оператора.", text)
        self.assertIn("Риски: 2 → 1", text)
        self.assertIn("Противоречия: 1 → 0", text)
        self.assertIn("Обработка прекращается в срок до 45 дней после отзыва.", text)
        self.assertIn("Обработка прекращается в срок до 30 дней после отзыва.", text)

        # Tables exist in document.xml (risks + relations + questions + edit diff = 4)
        root = ET.fromstring(parts["word/document.xml"])
        tables = [n for n in root.iter() if n.tag.endswith("}tbl")]
        self.assertEqual(len(tables), 4)

    def test_empty_inputs_do_not_crash(self) -> None:
        empty_result = {"blocks": [], "risks": [], "relations": []}
        clean_raw = export_clean_docx(empty_result)
        _open_and_validate_docx(clean_raw)

        ann_raw = export_annotated_docx(empty_result)
        parts = _open_and_validate_docx(ann_raw)
        text = _all_text(parts["word/document.xml"])
        self.assertIn("Выявленные риски отсутствуют.", text)
        self.assertIn("Связи и противоречия не зафиксированы.", text)
        self.assertIn("Блоки документа отсутствуют.", text)
        self.assertNotIn("Вопросы для уточнения", text)
        self.assertNotIn("Журнал правок (Было → Стало)", text)

    def test_all_pipeline_categories_have_russian_labels(self) -> None:
        from docx_exporter import _CATEGORY_LABELS
        from pipeline import CATEGORIES

        missing = set(CATEGORIES) - set(_CATEGORY_LABELS)
        self.assertEqual(missing, set(), f"Missing Russian DOCX labels for categories: {missing}")


if __name__ == "__main__":
    unittest.main()
