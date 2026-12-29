"""Offline regressions for the independent Stage 4 review."""
import io
import json
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pipeline as pl
from docx_exporter import export_clean_docx
from tests.test_recheck_context import fake


class InlineScopeTests(unittest.TestCase):
    @staticmethod
    def record(text, quote):
        return dict(product_version="v9", blocks=[dict(id="b001", start=0, end=len(text), text=text)],
                    risks=[dict(block_id="b001", quote=quote)], relations=[], calls=[], open_questions=[])

    def test_preview_apply_and_docx_preserve_unpunctuated_neighbours(self):
        old = "4.1 Неустойка 5%  4.2 Срок оплаты 90 дней.  4.3 Уведомить  за  месяц."
        expected = old.replace("5%", "1%")
        result = self.record(old, "Неустойка 5%")
        sent = []

        def client(prompt, schema, **options):
            if "new_text" in schema["properties"]:
                sent.append(json.loads(prompt)["lines"])
                return dict(new_text="4.1 Неустойка 1%", changes_summary="Ставка"), {}
            return fake([], [])(prompt, schema, **options)

        saved, updated, edit, _ = pl.rewrite_block_safely(result, old, "b001", client=client)
        self.assertEqual(sent, [["4.1 Неустойка 5%"]])
        self.assertEqual(result["blocks"][0]["text"], old)
        self.assertEqual((updated, edit["new_text"]), (expected, expected))
        with ZipFile(io.BytesIO(export_clean_docx(saved))) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
            # Inspect the actual exported text; the PDF/DOCX importer normalises whitespace.
            self.assertEqual("".join(t.text or "" for t in root.findall(".//{*}t")).encode(), expected.encode())

    def test_target_in_middle_preserves_original_separators(self):
        old = "4.1 Запись  без изменений\t4.2 Неустойка 5%  4.3 Оплата позже."
        result = self.record(old, "Неустойка 5%")
        draft, _ = pl.suggest_block(result, "b001", client=lambda *a, **k: (
            dict(new_text="4.2 Неустойка 1%", changes_summary="Ставка"), {}))
        self.assertEqual(draft["new_text"].encode(), old.replace("5%", "1%").encode())

    def test_ambiguous_embedded_label_refuses_before_model_call(self):
        old = "4.1 Неустойка 5% 4.7 по договору перечисляется оплата."
        with self.assertRaises(pl.ModelError):
            pl.suggest_block(self.record(old, "Неустойка 5%"), "b001",
                             client=lambda *a, **k: self.fail("ambiguous neighbour sent to model"))

    def test_decimal_and_cross_references_are_not_headings(self):
        old = "4.1 Штраф 4.2 рубля по пп. 4.2 и 4.3 настоящего договора."

        def client(prompt, schema, **options):
            self.assertEqual(json.loads(prompt)["lines"], [old])
            return dict(new_text=old.replace("Штраф", "Платёж"), changes_summary="Уточнение"), {}
        draft, _ = pl.suggest_block(self.record(old, "Штраф"), "b001", client=client)
        self.assertEqual(draft["new_text"], old.replace("Штраф", "Платёж"))

    def test_older_saved_result_does_not_bypass_inline_scope(self):
        old = "4.1 Неустойка 5%  4.2 Срок оплаты 90 дней."
        result = self.record(old, "Неустойка 5%")
        del result["product_version"]
        draft, _ = pl.suggest_block(result, "b001", client=lambda *a, **k: (
            dict(new_text="4.1 Неустойка 1%", changes_summary="Ставка"), {}))
        self.assertEqual(draft["new_text"], old.replace("5%", "1%"))

    def test_number_with_both_quantity_and_heading_cues_is_not_rewritten(self):
        old = "4.1 Неустойка 5%  4.2 процента начисляются отдельно."
        with self.assertRaises(pl.ModelError):
            pl.suggest_block(self.record(old, "Неустойка 5%"), "b001",
                             client=lambda *a, **k: self.fail("ambiguous quantity/heading sent to model"))

    def test_punctuated_quantity_like_heading_refuses_without_mutating_source(self):
        for separator in (";", "."):
            for heading in ("4.2 процент", "4.7 процент", "4.2 рубль", "4.7 рубль"):
                with self.subTest(separator=separator, heading=heading):
                    old = f"4.1 неустойка составляет 5%{separator} {heading} рассчитывается за каждый день."
                    result = self.record(old, "неустойка составляет 5%")
                    with self.assertRaisesRegex(pl.ModelError, "Неоднозначная граница"):
                        pl.rewrite_block_safely(result, old, "b001",
                                                client=lambda *a, **k: self.fail("ambiguous neighbour sent to model"))
                    self.assertEqual(result["blocks"][0]["text"].encode(), old.encode())
                    self.assertEqual(result["risks"][0]["quote"], "неустойка составляет 5%")

    def test_punctuated_clear_heading_preserves_neighbor_and_decimal_references(self):
        for separator in (";", "."):
            with self.subTest(separator=separator):
                first = f"4.1 неустойка составляет 5% за каждые 4.2 рубля по пп. 4.2 и 4.3 договора{separator}"
                neighbor = " 4.2 Срок оплаты  90 дней."
                old = first + neighbor

                def client(prompt, schema, **options):
                    self.assertEqual(json.loads(prompt)["lines"], [first])
                    return dict(new_text=first.replace("5%", "1%"), changes_summary="Ставка"), {}

                draft, _ = pl.suggest_block(self.record(old, "неустойка составляет 5%"), "b001", client=client)
                self.assertEqual(draft["new_text"].encode(), old.replace("5%", "1%").encode())

    def test_bare_full_calendar_dates_do_not_block_inline_edit(self):
        for old in (
            "1. Договор заключён 15.05.2026 между Сторонами. Оплата в течение 90 дней.",
            "2. Период оказания услуг 01.01.2026 — 31.12.2026. Неустойка 5%.",
        ):
            with self.subTest(old=old):
                draft, _ = pl.suggest_block(
                    self.record(old, old.split(". ", 1)[1]),
                    "b001",
                    client=lambda prompt, schema, **k: (
                        dict(new_text=json.loads(prompt)["lines"][0].replace("5%", "1%").replace("90", "30"),
                             changes_summary="Уточнено"),
                        {},
                    ),
                )
                self.assertIn("Уточнено", draft["changes_summary"])

    def test_reference_list_cannot_swallow_possible_heading_after_semicolon(self):
        old = "4.1 неустойка составляет 5% по пп. 4.2 и 4.3; 4.2 Срок оплаты 90 дней."
        with self.assertRaisesRegex(pl.ModelError, "Неоднозначная граница"):
            pl.suggest_block(self.record(old, "неустойка составляет 5%"), "b001",
                             client=lambda *a, **k: self.fail("ambiguous neighbour sent to model"))

    def test_dates_times_versions_and_addresses_do_not_become_clauses(self):
        fragments = (
            "Договор действует до 31.12.2026 включительно.",
            "Договор действует с 01.02.2026 по 01.03.2027.",
            "Поддержка с 10.00 до 19.00 по будням.",
            "Применяется версия 2.0 протокола.",
            "Адрес: ул. Мира, д. 5, корп. 2.",
            "На основании ст. 782.", "По ч. 2 ст. 782 ГК РФ.",
            "Объём (Приложение 1) согласован.", "Лимит 1.5 млн запросов.",
            "Дата: 14.10.26 г.", "Утверждено 27.04.2016 г.",
            "Document dated 27.07.2006 по соглашению.",
            "Версия: 3.14 протокола.", "На основании статьи 429.4 ГК РФ.",
            "С учётом пп. 5.2. — 5.4. Договора.",
        )
        for fragment in fragments:
            with self.subTest(fragment=fragment):
                first = f"4.1. {fragment} Неустойка 5% в день."
                old = first + "\n4.2. Срок 90 дней."

                def client(prompt, schema, **options):
                    self.assertEqual(json.loads(prompt)["lines"], [first])
                    return dict(new_text=first.replace("5%", "1%"), changes_summary="Ставка"), {}

                draft, _ = pl.suggest_block(self.record(old, "Неустойка 5%"), "b001", client=client)
                self.assertEqual(draft["new_text"].encode(), old.replace("5%", "1%").encode())

    def test_model_may_add_date_or_reference_without_new_clause(self):
        old = "4.1. Неустойка 5% в день.  4.2. Срок 90 дней."
        for revised in ("4.1. Неустойка 1% в день с 01.02.2026 по 01.03.2026.",
                        "4.1. Неустойка 1% в день с учётом п. 4.7 договора."):
            with self.subTest(revised=revised):
                draft, _ = pl.suggest_block(self.record(old, "Неустойка 5%"), "b001",
                                             client=lambda *a, **k: (dict(new_text=revised, changes_summary="Уточнение"), {}))
                self.assertEqual(draft["new_text"].encode(), (revised + "  4.2. Срок 90 дней.").encode())
        with self.assertRaises(pl.ModelError):
            pl.suggest_block(self.record(old, "Неустойка 5%"), "b001",
                             client=lambda *a, **k: (dict(new_text="4.1. 4.2. Лишнее.", changes_summary="Ошибка"), {}))

    def test_enumerated_siblings_after_colon_comma_or_semicolon_are_preserved(self):
        for separator in (",", ";"):
            with self.subTest(separator=separator):
                old = (f"4.1. Исполнитель обязан: а) уведомить{separator} "
                       f"б) уплатить неустойку 5%{separator} в) вернуть деньги.  4.2. Срок 90 дней.")

                def client(prompt, schema, **options):
                    self.assertEqual(json.loads(prompt)["lines"], ["б) уплатить неустойку 5%" + separator])
                    return dict(new_text="б) уплатить неустойку 1%" + separator, changes_summary="Ставка"), {}

                draft, _ = pl.suggest_block(self.record(old, "неустойку 5%"), "b001", client=client)
                self.assertEqual(draft["new_text"].encode(), old.replace("5%", "1%").encode())
