"""Known-document and synthetic classification regressions, without live models."""
from pathlib import Path
import unittest

import pipeline as pl
from risk_methodology import classify_doc_type
from tests.test_recheck_context import fake


# Labels are based on the operative document: a consent is the subject's grant,
# a policy regulates processing, terms govern access/use, service contracts
# specify provision of a paid service. This is a task taxonomy, not legal advice.
EXPECTED = {
    "consent": """bitrix24_consent bitrix24_partners_consent cloudru_consent
        cloudru_events_consent hse_consent kontur_cookie_consent mts_ai_consent
        rostelecom_hr_consent sbertech_consent selectel_consent skillbox_consent
        timeweb_cloud_consent vsk_uni_consent""".split(),
    "privacy": """cloudru_privacy habr_career_privacy hh_privacy kaspersky_privacy
        kaspersky_web_privacy kontur_privacy mts_privacy rambler_privacy
        rostelecom_gaming_privacy selectel_privacy stepik_privacy
        timeweb_cloud_privacy twogis_privacy vk_ads_privacy
        yandex_pay_privacy yandex_privacy""".split(),
    "terms": """cloudru_marketplace_terms habr_career_terms hh_terms mts_terms
        rambler_terms selectel_terms stepik_terms twogis_terms vk_shift_terms
        vkplay_terms yandex_id_terms yandex_terms""".split(),
    "service_contract": """adminvps_service beget_service callibri_service
        dashamail_service firstvds_service hexlet_service hostland_service
        htmlacademy_service mango_service marquiz_service megagroup_service
        mindbox_service ruvds_service sweb_sla_service unisender_agency_service
        yandex_paid_offer""".split(),
}
# Mixed agreements may include licences or access terms; preferred label
# follows their operative service obligations, not the filename or offer form.
BORDERLINE = {"yandex_paid_offer", "beget_service", "marquiz_service", "mango_service"}


class ClassificationTests(unittest.TestCase):
    def test_all_57_clean_documents_by_operating_text(self):
        corpus = Path(__file__).resolve().parents[1] / "data/corpus"
        files = {f.stem: f for d in ("clean_v2", "service_clean") for f in (corpus / d).glob("*.txt")}
        labels = {name: kind for kind, names in EXPECTED.items() for name in names}
        self.assertEqual(len(labels), 57)
        self.assertEqual(set(files), set(labels))
        for name, kind in labels.items():
            with self.subTest(document=name, borderline=name in BORDERLINE):
                sent = []

                def client(prompt, schema, **options):
                    sent.append(prompt)
                    # Only simulate a valid answer when the classifier defers.
                    return dict(doc_type=kind, reasoning="Предмет документа", confidence=.9), {}

                text = files[name].read_text(encoding="utf-8")
                result = classify_doc_type(text, client=client, product_review=True)
                self.assertEqual(result["detected_doc_type"], kind)
                self.assertGreaterEqual(result["confidence"], .45)
                self.assertLessEqual(len(sent), 1)
                if sent:
                    self.assertEqual(result["doc_type_source"], "auto_llm")

    def test_explicit_titles_override_words_in_the_body(self):
        docs = [
            ("Пользовательское соглашение", "terms", "договор оказания услуг"),
            ("Политика общества в отношении обработки персональных данных", "privacy",
             "согласие на обработку персональных данных"),
            ("Правила оказания услуги", "service_contract", "пользовательское соглашение"),
            ("Согласие пользователя на обработку персональных данных", "consent",
             "политика конфиденциальности"),
        ]
        for heading, expected, other in docs:
            with self.subTest(heading=heading):
                text = heading + "\n\n" + ((other + " применяется. ") * 20)
                result = classify_doc_type(text, client=lambda *a, **k: self.fail("explicit title ignored"))
                self.assertEqual(result["detected_doc_type"], expected)
                self.assertGreaterEqual(result["confidence"], .45)

    def test_weak_heuristic_defers_and_analysis_proceeds(self):
        text = ("1. Субъект персональных данных. Cookie-файлы. 152-ФЗ.\n"
                "2. Пользователь обязуется прочесть договор оказания услуг.\n"
                "3. Личный кабинет; публичная оферта.")
        calls = []

        def client(prompt, schema, **options):
            if "doc_type" in schema["properties"]:
                calls.append("classification")
                return dict(doc_type="privacy", reasoning="В тексте описана обработка данных", confidence=.95), {}
            calls.append("analysis")
            return fake([], [])(prompt, schema, **options)

        result = pl.analyze_document(text, "unknown", variant="methodology", segmentation="paragraphs",
                                     client=client, product_review=True, enable_llm_judge=False)
        self.assertEqual(result["detected_doc_type"], "privacy")
        self.assertEqual(calls[0], "classification")
        self.assertIn("analysis", calls)
        self.assertFalse(result.get("rules_only", False))

    def test_out_of_scope_titles_are_detected_after_front_matter(self):
        titles = (
            "Договор на поставку оборудования", "Договор комиссии", "Кредитный договор",
            "Договор поручения", "Лицензионный договор", "Договор страхования",
            "Договор перевозки груза", "Договор хранения", "Агентское соглашение",
            "Договор безвозмездного пользования", "Договор субподряда", "Рамочный договор поставки",
            "Договор лизинга", "Договор об аренде", "Генеральный договор поставки",
            "Договор краткосрочной аренды", "Договор долевого участия",
            "Дополнительное соглашение к договору аренды",
            "УТВЕРЖДАЮ\nДОГОВОР АРЕНДЫ", "Приложение № 1 к приказу\nДОГОВОР АРЕНДЫ",
            "ООО «Ромашка»\nДОГОВОР ПОСТАВКИ", "Устав общества", "Доверенность",
            "Договор денежного займа", "Контракт на поставку",
        )
        for title in titles:
            with self.subTest(title=title):
                result = pl.analyze_document(title + "\nСтороны согласовали порядок обработки персональных данных.",
                                             variant="methodology", product_review=True,
                                             client=lambda *a, **k: self.fail("unsupported heading sent to model"))
                self.assertEqual(result["detected_doc_type"], "unsupported")
                self.assertTrue(result["rules_only"])

    def test_v9_classifier_can_return_other_without_changing_v8_enum(self):
        def client(prompt, schema, **options):
            self.assertIn("other", schema["properties"]["doc_type"]["enum"])
            return dict(doc_type="other", confidence=.95, reasoning="Не поддерживается"), {}

        result = pl.analyze_document("Стороны определяют дальнейший порядок работы.", variant="methodology",
                                     product_review=True, client=client)
        self.assertEqual(result["detected_doc_type"], "unsupported")
        self.assertTrue(result["rules_only"])

        def legacy_client(prompt, schema, **options):
            self.assertNotIn("other", schema["properties"]["doc_type"]["enum"])
            return dict(doc_type="terms", confidence=.9), {}

        self.assertEqual(classify_doc_type("Стороны определяют порядок работы.", client=legacy_client,
                                          product_review=False)["detected_doc_type"], "terms")

    def test_explicit_user_choice_is_respected_with_scope_warning(self):
        text = ("Соглашение о конфиденциальности\n\n"
                "Настоящая политика обработки персональных данных. Оператор обрабатывает данные.")
        result = pl.analyze_document(text, "privacy", variant="methodology", segmentation="paragraphs",
                                     product_review=True, client=fake([], []), enable_llm_judge=False)
        self.assertEqual(result["detected_doc_type"], "privacy")
        self.assertEqual(result["doc_type_source"], "user_selected")
        self.assertFalse(result.get("rules_only", False))
        self.assertIn("scope_notice", result)
        self.assertTrue(result["calls"])
