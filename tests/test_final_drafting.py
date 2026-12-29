"""Formatting checks should understand equivalent Russian drafting forms."""
import unittest

from validators import drafting_errors


class DraftingVariantsTests(unittest.TestCase):
    def test_equivalent_spellings_detect_actual_discrepancies(self):
        heading = "1. Предмет.\n1.1. Услуги.\n2. Оплата.\n"
        examples = (
            ("amount", "Цена 100 000 рублей (двести тысяч рублей)."),
            ("amount", "Цена 120 000 руб. (Двести тысяч рублей 00 копеек)."),
            ("dates", "Договор действует с 10 июня 2027 г. по 9 мая 2027 г."),
            ("dates", "Срок с «15» октября 2027 года до «01» сентября 2027 года."),
            ("dates", "Дата начала: 01.05.2026, дата окончания: 01.04.2026."),
            ("reference", "Согласно пунктам 1.1 и 9.9."),
            ("reference", "Оплата согласно п.п. 1.1, 9.9."),
            ("deadline", "После отзыва согласия данные уничтожаются в течение 90 дней."),
            ("deadline", "Оператор прекращает обработку в течение 90 дней со дня отзыва согласия."),
            ("deadline", "Данные обрабатываются до момента отзыва согласия. После этого Оператор удаляет их в течение 60 дней."),
            ("postal", "г. Москва, 1190019, ул. Арбат"),
            ("postal", "Адрес: 1190019, Москва"),
        )
        for expected, line in examples:
            with self.subTest(line=line):
                text = heading + line
                findings = drafting_errors(text)
                self.assertIn(expected, [f["kind"] for f in findings])
                for item in findings:
                    self.assertEqual(item["quote"], text[item["start"]:item["end"]])

    def test_matching_values_valid_order_existing_references_and_other_numbers(self):
        heading = "1. Предмет.\n1.1. Услуги.\n2. Оплата.\n"
        for line in (
            "Цена 21 000 рублей (двадцать одна тысяча рублей).",
            "Цена 120 000 руб. (Сто двадцать тысяч рублей 00 копеек).",
            "Количество 123 (ориентировочный объём).",
            "Срок с 1 мая 2026 г. по 15 июня 2026 г.",
            "Дата начала: 01.04.2026; дата окончания: 01.05.2026.",
            "Согласно пунктам 1.1 и 2.",
            "Согласно п.п. 9.9 и 9.10 ст. 401 ГК РФ.",
            "После отзыва согласия данные уничтожаются в течение 20 дней.",
            "Договор действует до отзыва согласия. Срок хранения отчётов 90 дней.",
            "Адрес: 119001, г. Москва, ул. Арбат",
            "г. Москва, 119001, ул. Арбат",
        ):
            with self.subTest(line=line):
                self.assertEqual(drafting_errors(heading + line), [])

    def test_validators_catch_mixed_country_kazan_and_cross_sentence_operator_deletion(self):
        from validators import check_requisites_and_postal_codes, check_statutory_deadlines_152fz

        b1 = [{"id": "b001", "start": 0, "end": 120,
               "text": "Оператор работает в России и Казахстане, адрес: 1420500, г. Казань, ул. Баумана, д. 1."}]
        risks, _ = check_requisites_and_postal_codes(b1)
        self.assertTrue(any("1420500" in r["quote"] and "Казань" in r["quote"] for r in risks))

        b2 = [{"id": "b001", "start": 0, "end": 140,
               "text": "Данные обрабатываются до момента отзыва согласия. После этого Оператор удаляет их в течение 60 дней."}]
        drisks = check_statutory_deadlines_152fz(b2, doc_type="consent")
        self.assertEqual(len(drisks), 1)
        self.assertEqual(drisks[0]["legal_source"], "152-ФЗ, ст. 21 (ч. 5)")
