import unittest
import validators


class DraftingTests(unittest.TestCase):
    def test_findings_separate_from_risks(self):
        text = ("1. Предмет.\n1.1. См. п. 9.9 и раздел 7, Приложение № 4.\n"
                "2. Оплата.\n2.1. Цена 100 000 (двести тысяч) рублей.\n"
                "2.2. Срок с 01.02.2026 по 31.01.2025.\n"
                "Оператор работает в России и Казахстане, адрес: 1420500, г. Казань.\n"
                "Данные обрабатываются до момента отзыва согласия. После этого Оператор удаляет их в течение 60 дней.")
        findings = validators.drafting_errors(text)
        self.assertCountEqual([e["kind"] for e in findings],
                              ["reference"] * 3 + ["amount", "dates", "postal", "deadline"])
        for e in findings:
            self.assertEqual(e["quote"], text[e["start"]:e["end"]])

    def test_unparsed_numbering_and_external_law(self):
        for text in ("См. п. 2.4 и приложение № 7.", "1. Срок.\n2. См. п. 4 ст. 401 ГК РФ.",
                     "1. Стоимость 200 000 (двести тысяч) рублей.\n2. См. п. 1."):
            self.assertEqual(validators.drafting_errors(text), [])

    def test_multi_digit_clause_without_trailing_dot_is_a_real_target(self):
        text = "1. Цена.\n1.10 Срок оплаты.\n2. Срок указан в п. 1.10, см. п. 1.11."
        self.assertEqual([x["quote"] for x in validators.drafting_errors(text)], ["п. 1.11"])

    def test_currency_decimals_and_date_year_suffixes(self):
        for price in ("100 000,00", "100 000.50", "100000,5"):
            with self.subTest(price=price):
                self.assertEqual([e["kind"] for e in validators.drafting_errors(
                    f"Цена {price} (двести тысяч) рублей.")], ["amount"])
                self.assertFalse(validators.drafting_errors(f"Цена {price} (сто тысяч) рублей."))
        for suffix in (" г.", "г.", " года"):
            with self.subTest(suffix=suffix):
                self.assertEqual([e["kind"] for e in validators.drafting_errors(
                    f"Договор действует с 01.02.2027{suffix} по 10.01.2026{suffix}")], ["dates"])
