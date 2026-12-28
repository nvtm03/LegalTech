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
