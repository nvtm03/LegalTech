"""Red->green tests for audit item 2 (61691f9): unknown titles must ask LLM (with 'other') in v9."""
import unittest

import pipeline as pl
from risk_methodology import classify_doc_type


UNSUPPORTED_EXAMPLES = [
    (
        "Трудовой контракт",
        "ТРУДОВОЙ КОНТРАКТ № 12\n\n"
        "Я, работник, даю согласие на обработку персональных данных работодателем в соответствии с 152-ФЗ. "
        "Отзыв согласия оформляется письменным заявлением. Документ действует до момента отзыва.",
    ),
    (
        "Договор цессии",
        "ДОГОВОР ЦЕССИИ № 5\n\n"
        "Исполнитель и Заказчик согласовали уступку права требования оплаты по ранее подписанным актам оказанных услуг. "
        "Стороны ссылаются на акт сдачи-приёмки и порядок расчётов.",
    ),
    (
        "Претензия",
        "ПРЕТЕНЗИЯ № 7\n\n"
        "Заказчик направляет претензию в адрес Исполнителя в связи с нарушением условий договора оказания услуг. "
        "Просим подписать акт сдачи-приёмки и возместить фактически понесённые расходы по ст. 782 ГК РФ.",
    ),
    (
        "Акт выполненных работ",
        "АКТ ВЫПОЛНЕННЫХ РАБОТ № 9\n\n"
        "Заказчик и Исполнитель составили настоящий акт сдачи-приёмки оказанных услуг. "
        "Стоимость услуг оплачена полностью, мотивированный отказ не поступил.",
    ),
    (
        "Дополнительное соглашение",
        "ДОПОЛНИТЕЛЬНОЕ СОГЛАШЕНИЕ № 2\n\n"
        "Заказчик и Исполнитель изменили стоимость услуг и порядок сдачи и приёмки. "
        "Настоящее дополнительное соглашение регулирует акт сдачи-приёмки и фактически понесённые расходы.",
    ),
    (
        "Публичная оферта проката автомобиля",
        "ПУБЛИЧНАЯ ОФЕРТА ПРОКАТА АВТОМОБИЛЯ\n\n"
        "Пользователь обязуется бережно использовать арендованный автомобиль. "
        "Акцепт настоящего соглашения выполняется через личный кабинет и учётную запись. Администрация сервиса вправе менять тарифы.",
    ),
]


class AuditItem2ClassificationTests(unittest.TestCase):
    def test_unsupported_examples_without_confirming_title_always_ask_model(self):
        for label, text in UNSUPPORTED_EXAMPLES:
            with self.subTest(example=label):
                called = []

                def client(prompt, schema, **options):
                    called.append(schema)
                    self.assertIn("other", schema["properties"]["doc_type"]["enum"])
                    return {"doc_type": "other", "reasoning": "Неподдерживаемый тип документа", "confidence": 0.95}, {}

                res = classify_doc_type(text, client=client, product_review=True)
                self.assertEqual(len(called), 1, f"{label} was classified without asking the model: {res}")
                self.assertEqual(res["detected_doc_type"], "unsupported")
                self.assertEqual(res["doc_type_source"], "auto_llm")

    def test_analyze_document_routes_unconfirmed_other_to_rules_only(self):
        _, text = UNSUPPORTED_EXAMPLES[0]

        def client(prompt, schema, **options):
            self.assertIn("other", schema["properties"]["doc_type"]["enum"])
            return {"doc_type": "other", "reasoning": "Трудовые отношения", "confidence": 0.92}, {}

        result = pl.analyze_document(
            text, "unknown", variant="methodology", segmentation="paragraphs",
            client=client, product_review=True, enable_llm_judge=False,
        )
        self.assertEqual(result["detected_doc_type"], "unsupported")
        self.assertTrue(result.get("rules_only"))

    def test_v8_product_review_false_keeps_heuristic_behavior(self):
        _, text = UNSUPPORTED_EXAMPLES[0]
        res = classify_doc_type(
            text,
            client=lambda *a, **k: self.fail("v8 path must not be changed"),
            product_review=False,
        )
        self.assertEqual(res["detected_doc_type"], "consent")
        self.assertEqual(res["doc_type_source"], "auto_heuristic")

    def test_ambiguous_false_supported_and_mixed_titles_ask_model(self):
        titles = [
            "Договор уступки прав требования по договору оказания услуг",
            "Договор поручительства по договору оказания услуг",
            "Договор о расторжении договора оказания услуг",
            "Согласие супруга на обработку земельного участка",
            "Договор на аренду серверов и оказание услуг",
            "Договор хранения данных и оказания услуг хостинга",
        ]
        for title in titles:
            with self.subTest(title=title):
                called = []

                def client(prompt, schema, **options):
                    called.append(1)
                    return {"doc_type": "other", "reasoning": "Спорный заголовок", "confidence": 0.9}, {}

                res = classify_doc_type(title + "\n\n1. Стороны согласовали условия.", client=client, product_review=True)
                self.assertEqual(len(called), 1, f"{title} did not ask model: {res}")
                self.assertEqual(res["doc_type_source"], "auto_llm")

    def test_15_new_unseen_headings_ask_model(self):
        new_headings = [
            "Договор мены оборудования и обслуживания",
            "Соглашение о новации обязательств по договору оказания услуг",
            "Договор факторинга по договору оказания услуг",
            "Договор дарения исключительных прав",
            "Согласие родителя на выезд ребёнка за границу",
            "Договор коммерческой концессии",
            "Договор простого товарищества",
            "Соглашение о задатке по договору оказания услуг",
            "Мировое соглашение по спору о договоре оказания услуг",
            "Договор доверительного управления имуществом",
            "Договор энергоснабжения",
            "Договор контрактации сельскохозяйственной продукции",
            "Договор аренды оборудования и оказания технической поддержки",
            "Договор подряда и оказания пусконаладочных услуг",
            "Согласие собственника на обработку фасада здания",
        ]
        for title in new_headings:
            with self.subTest(title=title):
                called = []

                def client(prompt, schema, **options):
                    called.append(1)
                    return {"doc_type": "other", "reasoning": "Новый заголовок", "confidence": 0.9}, {}

                res = classify_doc_type(title + "\n\n1. Стороны согласовали условия.", client=client, product_review=True)
                self.assertEqual(len(called), 1, f"{title} did not ask model: {res}")
                self.assertEqual(res["doc_type_source"], "auto_llm")


if __name__ == "__main__":
    unittest.main()
