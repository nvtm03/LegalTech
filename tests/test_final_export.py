"""Regression: the annotated report must retain the review status of findings."""
import io
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from docx_exporter import export_annotated_docx, export_clean_docx


def visible(raw):
    with ZipFile(io.BytesIO(raw)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
        return "\n".join(t.text or "" for t in root.findall(".//{*}t"))


class ReportCoverageTests(unittest.TestCase):
    def test_partial_review_and_drafting_findings_are_not_hidden(self):
        result = dict(product_version="v9", blocks=[dict(id="b001", text="Текст договора", title="Условия")],
                      risks=[dict(block_id="b001", quote="Риск", severity="high", source="llm",
                                  reason="Риск сохранён", context_review="unchecked")],
                      drafting_errors=[dict(kind=k, quote=q, reason=r) for k, q, r in (
                          ("amount", "100000 (двести тысяч)", "Суммы различаются"),
                          ("dates", "Начало и окончание", "Дата окончания раньше начала"),
                          ("reference", "п. 9.9", "Адресат отсутствует"))],
                      context_reviews=[dict(decision="remove", quote="Снятая цитата",
                                            reason="Основание снятия", evidence="Применимая оговорка")],
                      topic_scope_reviews=[dict(same_obligation=False, left_quote="Разные обязанности A",
                                                right_quote="Разные обязанности B", explanation="Различные сроки",
                                                reason="Различные исполнители")],
                      verification_summary=dict(semantic_reviews=[dict(decision="tension", left_quote="Спор A",
                                                                        right_quote="Спор B", reason="Уточнение области")]),
                      topic_review="unchecked", partial=True)
        report = visible(export_annotated_docx(result))
        for expected in ("Суммы различаются", "Дата окончания раньше начала", "Адресат отсутствует",
                         "Снятая цитата", "Основание снятия", "Применимая оговорка",
                         "Разные обязанности A", "Различные исполнители", "Спор A", "Уточнение области",
                         "Оговорки не проверены", "Дополнительная проверка противоречий не завершена"):
            with self.subTest(expected=expected):
                self.assertIn(expected, report)
        self.assertEqual(visible(export_clean_docx(result)), "Текст договора")
