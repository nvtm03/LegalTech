"""Red->green tests for audit item 5 (61691f9): 6 missed drafting_errors forms."""
import unittest

from validators import drafting_errors


class AuditItem5DraftingErrorsTests(unittest.TestCase):
    def test_six_missed_forms_are_detected(self):
        heading = "1. Предмет.\n1.1. Услуги.\n2. Сроки.\n"
        cases = (
            ("dates", "Договор вступает в силу 01.05.2026 и действует до 01.04.2026."),
            ("dates", "Период: 01.05.2026 – 01.04.2026"),
            ("amount", "Стоимость составляет 300 000 ₽ (двести тысяч рублей)."),
            ("reference", "Порядок оплаты указан в подпункт 9.1.2."),
            ("deadline", "Удаление производится не позднее 45 дней после отзыва согласия."),
            ("deadline", "Прекращение обработки в срок 60 дней с момента отзыва."),
            ("deadline", "в срок 60 дней с момента отзыва"),
        )
        for expected, line in cases:
            with self.subTest(line=line):
                text = heading + line
                findings = drafting_errors(text)
                self.assertIn(expected, [f["kind"] for f in findings], f"Missed {expected} in: {line}")
                for item in findings:
                    self.assertEqual(item["quote"], text[item["start"]:item["end"]])

    def test_valid_counterparts_are_not_flagged(self):
        heading = "1. Предмет.\n1.1. Услуги.\n2. Сроки.\n"
        for line in (
            "Договор вступает в силу 01.04.2026 и действует до 01.05.2026.",
            "Период: 01.04.2026 – 01.05.2026",
            "Стоимость составляет 300 000 ₽ (триста тысяч рублей).",
            "Порядок оплаты указан в подпункт 1.1.",
            "Удаление производится не позднее 30 дней после отзыва согласия.",
            "Возврат задатка в срок 60 дней с момента отзыва оферты.",
            "Согласно подпункту 2 п. 1 ст. 6 Федерального закона № 152-ФЗ.",
        ):
            with self.subTest(line=line):
                self.assertEqual(drafting_errors(heading + line), [], f"False positive in: {line}")


if __name__ == "__main__":
    unittest.main()
