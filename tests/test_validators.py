"""Unit tests for pure-Python deterministic legal validators (validators.py)."""
from __future__ import annotations

import unittest

from validators import (
    check_cross_border_notice_152fz,
    check_requisites_and_postal_codes,
    check_statutory_deadlines_152fz,
    extract_cross_references,
    run_deterministic_validators,
    validate_inn,
    validate_ogrn,
)


def _build_blocks(texts: list[str], titles: list[str] | None = None) -> tuple[str, list[dict]]:
    full_parts: list[str] = []
    blocks: list[dict] = []
    offset = 0
    for i, text in enumerate(texts, 1):
        sep = "\n\n" if i > 1 else ""
        full_parts.append(sep)
        offset += len(sep)
        block = {
            "id": f"b{i:03}",
            "start": offset,
            "end": offset + len(text),
            "text": text,
        }
        if titles and i - 1 < len(titles):
            block["semantic_title"] = titles[i - 1]
        blocks.append(block)
        full_parts.append(text)
        offset += len(text)
    return "".join(full_parts), blocks


def _assert_risk_offsets(tc: unittest.TestCase, full_text: str, risks: list[dict]) -> None:
    for risk in risks:
        tc.assertEqual(risk["source"], "deterministic_tool")
        tc.assertEqual(risk["review_status"], "verified_by_tool")
        tc.assertEqual(full_text[risk["quote_start"] : risk["quote_end"]], risk["quote"])
        tc.assertEqual(full_text[risk["context_start"] : risk["context_end"]], risk["context"])
        tc.assertEqual(risk["quote_match"], "exact")
        tc.assertEqual(len(risk["decision_checks"]), 5)
        tc.assertTrue(all(risk["decision_checks"].values()))


def _assert_relation_offsets(tc: unittest.TestCase, full_text: str, relations: list[dict]) -> None:
    for rel in relations:
        tc.assertEqual(rel["source"], "deterministic_tool")
        tc.assertEqual(rel["review_status"], "verified_by_tool")
        tc.assertEqual(rel["kind"], "contradiction")
        tc.assertEqual(full_text[rel["left_start"] : rel["left_end"]], rel["left_quote"])
        tc.assertEqual(full_text[rel["right_start"] : rel["right_end"]], rel["right_quote"])


class TestInnAndOgrn(unittest.TestCase):
    def test_valid_inn_10_and_12(self) -> None:
        self.assertTrue(validate_inn("7707083893"))  # Sberbank 10-digit
        self.assertTrue(validate_inn("7736207543"))  # Yandex 10-digit
        self.assertTrue(validate_inn("500100732259"))  # valid 12-digit example

    def test_invalid_inn(self) -> None:
        self.assertFalse(validate_inn("7707083894"))  # bad check digit
        self.assertFalse(validate_inn("500100732258"))  # bad 12th digit
        self.assertFalse(validate_inn("500100732249"))  # bad 11th digit
        self.assertFalse(validate_inn("0000000000"))
        self.assertFalse(validate_inn("000000000000"))
        self.assertFalse(validate_inn("123456789"))
        self.assertFalse(validate_inn("12345678901"))
        self.assertFalse(validate_inn("770708389A"))
        self.assertFalse(validate_inn(""))

    def test_valid_ogrn_13_and_15(self) -> None:
        self.assertTrue(validate_ogrn("1027700132195"))  # Sberbank 13-digit
        self.assertTrue(validate_ogrn("1027700229193"))  # valid 13-digit
        self.assertTrue(validate_ogrn("317774600123458"))  # (31777460012345 % 13) % 10 == 8

    def test_invalid_ogrn(self) -> None:
        self.assertFalse(validate_ogrn("1027700132196"))  # bad check digit
        self.assertFalse(validate_ogrn("317774600123451"))  # bad 15th digit
        self.assertFalse(validate_ogrn("0000000000000"))
        self.assertFalse(validate_ogrn("000000000000000"))
        self.assertFalse(validate_ogrn("102770013219"))
        self.assertFalse(validate_ogrn("10277001321950"))
        self.assertFalse(validate_ogrn("102770013219X"))

    def test_labeled_inn_ogrn_detection_and_clean(self) -> None:
        full_text, blocks = _build_blocks([
            "ООО «Пример», ИНН: 7707083893, ОГРН 1027700132195.",
            "ООО «Ошибка», ИНН: 7707083894, ОГРН № 1027700132196.",
            "ИП Иванов, ОГРНИП: 317774600123459, ИНН 123456789.",
        ])
        risks, relations = check_requisites_and_postal_codes(blocks)
        self.assertEqual(len(risks), 4)
        self.assertEqual(relations, [])
        _assert_risk_offsets(self, full_text, risks)
        for risk in risks:
            self.assertEqual(risk["criterion_id"], "requisites_or_postal_defect")
            self.assertEqual(risk["severity"], "medium")
            self.assertEqual(risk["category"], "other")


class TestPostalCodes(unittest.TestCase):
    def test_case_a_postal_typo_and_cross_block_mismatch(self) -> None:
        full_text, blocks = _build_blocks([
            "Оператор: ООО «Сервис», ИНН 7707083893, 420500, Республика Татарстан, г. Иннополис, ул. Университетская, д. 1.",
            "Письменный отзыв согласия направляется по почтовому адресу: 1420500, г. Иннополис, ул. Университетская, д. 1.",
        ])
        risks, relations = check_requisites_and_postal_codes(blocks)
        self.assertEqual(len(risks), 1)
        self.assertIn("1420500", risks[0]["quote"])
        self.assertEqual(risks[0]["criterion_id"], "requisites_or_postal_defect")
        self.assertEqual(risks[0]["severity"], "medium")
        self.assertEqual(risks[0]["related_block_ids"], ["b001"])
        _assert_risk_offsets(self, full_text, risks)

        self.assertEqual(len(relations), 1)
        self.assertIn("420500", relations[0]["left_quote"])
        self.assertIn("1420500", relations[0]["right_quote"])
        _assert_relation_offsets(self, full_text, relations)

    def test_five_digit_postal_typo_flagged(self) -> None:
        full_text, blocks = _build_blocks([
            "Почтовый адрес для корреспонденции: 10100, г. Москва, ул. Тверская, д. 1, офис 5."
        ])
        risks, _ = check_requisites_and_postal_codes(blocks)
        self.assertEqual(len(risks), 1)
        self.assertIn("10100", risks[0]["quote"])
        _assert_risk_offsets(self, full_text, risks)

    def test_no_false_positives_on_valid_postal_phone_money_requisites_dates(self) -> None:
        _, blocks = _build_blocks([
            (
                "Оператор: ООО «Тест», ИНН 7707083893, ОГРН 1027700132195, КПП 773601001, "
                "БИК 044525225, р/с 40702810400000000001, ОКПО 00032537. "
                "Адрес: 117312, г. Москва, ул. Вавилова, д. 19. "
                "Телефон: +7 (495) 500-55-50, факс: 8 (495) 1234567. "
                "Лимит ответственности составляет 100000 руб. (или 150000 ₽). "
                "Дата редакции: 20.12.2026. Закон № 152-ФЗ."
            )
        ])
        risks, relations = check_requisites_and_postal_codes(blocks)
        self.assertEqual(risks, [])
        self.assertEqual(relations, [])

    def test_distinct_bilateral_parties_not_flagged_as_contradiction(self) -> None:
        _, blocks = _build_blocks([
            "Исполнитель: ООО «Исполнитель», ИНН 7707083893, адрес: 101000, г. Москва, ул. Мясницкая, д. 10.",
            "Заказчик: ООО «Заказчик», ИНН 7736207543, адрес: 190000, г. Санкт-Петербург, Невский просп., д. 1.",
        ])
        risks, relations = check_requisites_and_postal_codes(blocks)
        self.assertEqual(risks, [])
        self.assertEqual(relations, [])


class TestStatutoryDeadlines152Fz(unittest.TestCase):
    def test_art_21_5_withdrawal_45_days_flagged_and_30_days_clean(self) -> None:
        full_text, blocks = _build_blocks([
            "После получения отзыва согласия Оператор прекращает обработку ПДн в течение 45 календарных дней.",
            "После получения отзыва настоящего согласия Оператор прекращает обработку и уничтожает ПДн в течение 30 календарных дней.",
            "При отзыве согласия обработка прекращается в течение 2 месяцев.",
            "При отзыве согласия данные удаляются в течение 30 рабочих дней.",
        ])
        risks = check_statutory_deadlines_152fz(blocks, doc_type="consent")
        self.assertEqual(len(risks), 3)
        self.assertEqual([r["block_id"] for r in risks], ["b001", "b003", "b004"])
        for risk in risks:
            self.assertEqual(risk["criterion_id"], "withdrawal_blocked_or_penalized")
            self.assertEqual(risk["legal_source"], "152-ФЗ, ст. 21 (ч. 5)")
            self.assertEqual(risk["severity"], "high")
        _assert_risk_offsets(self, full_text, risks)

    def test_art_21_5_1_cease_processing_15_business_days_flagged(self) -> None:
        full_text, blocks = _build_blocks([
            "По требованию о прекращении обработки Оператор прекращает обработку в течение 15 рабочих дней с даты получения.",
            "По требованию о прекращении обработки Оператор прекращает обработку в течение 30 календарных дней.",
        ])
        risks = check_statutory_deadlines_152fz(blocks, doc_type="privacy")
        self.assertEqual(len(risks), 2)
        for risk in risks:
            self.assertEqual(risk["criterion_id"], "withdrawal_blocked_or_penalized")
            self.assertEqual(risk["legal_source"], "152-ФЗ, ст. 21 (ч. 5.1)")
            self.assertEqual(risk["severity"], "high")
        _assert_risk_offsets(self, full_text, risks)

    def test_art_21_5_1_ten_days_plus_five_extension_clean(self) -> None:
        _, blocks = _build_blocks([
            "По требованию о прекращении обработки Оператор обязан прекратить обработку в срок, не превышающий 10 рабочих дней. "
            "Указанный срок может быть продлён не более чем на 5 рабочих дней при условии направления субъекту мотивированного уведомления.",
            "По требованию о прекращении обработки срок составляет 10 (десять) рабочих дней, но может быть продлён на 5 рабочих дней с мотивированным уведомлением.",
            "Оператор обязан прекратить обработку ПДн в течение 30 дней с даты отзыва согласия.",
        ])
        risks = check_statutory_deadlines_152fz(blocks, doc_type="unknown")
        self.assertEqual(risks, [])


class TestAddressAndDeadlineRegressions(unittest.TestCase):
    def test_retention_until_withdrawal_followed_by_late_destruction(self):
        for days, expected in [(45, 1), (30, 0)]:
            _, blocks = _build_blocks([
                f"Данные хранятся до отзыва согласия, после чего уничтожаются в течение {days} календарных дней."
            ])
            self.assertEqual(len(check_statutory_deadlines_152fz(blocks, "consent")), expected)

    def test_address_scope_and_inflected_places(self):
        for place in ("Республика Татарстан, г. Иннополис", "офис в Москве", "офис в Санкт-Петербурге", "офис в России"):
            _, blocks = _build_blocks([f"Оператор работает в России и Казахстане, адрес: 1420500, {place}"])
            self.assertEqual(len(check_requisites_and_postal_codes(blocks)[0]), 1, place)
        _, blocks = _build_blocks(["Оператор работает в России, адрес: Республика Казахстан, 050026, г. Алматы."])
        self.assertEqual(check_requisites_and_postal_codes(blocks)[0], [])

    def test_deletion_in_next_sentence_after_consent_ends(self):
        prefix = "Данные обрабатываются до момента отзыва согласия. "
        for ending, count in (("После этого удаляются в течение 60 дней", 1),
                              ("После этого удаляются в течение 30 дней", 0),
                              ("После этого договор действует 60 дней", 0),
                              ("Копия счёта действует 60 дней", 0)):
            text, blocks = _build_blocks([prefix + ending])
            risks = check_statutory_deadlines_152fz(blocks, "consent")
            self.assertEqual(len(risks), count, ending)
            if risks:
                self.assertIn("отзыва согласия", risks[0]["quote"])
                _assert_risk_offsets(self, text, risks)

    def test_domestic_address_is_not_masked_by_unrelated_country(self):
        _, blocks = _build_blocks([
            "Партнёр из Казахстана, адрес оператора: 1420500, Республика Татарстан, г. Иннополис.",
            "Также работаем в России, представительство: Республика Казахстан, 050026, г. Алматы."
        ])
        risks, _ = check_requisites_and_postal_codes(blocks)
        self.assertEqual([r["block_id"] for r in risks], ["b001"])


    def test_addresses_of_different_companies_are_not_contradictions(self):
        _, b = _build_blocks(["Оператор: ООО «Облако», адрес: 123100, г. Москва, ул. Первая, д. 1.",
                              "Получатели: ПАО «Сбербанк», ИНН 7707083893, место нахождения: 117997, г. Москва, ул. Вавилова, д. 19."])
        self.assertEqual(run_deterministic_validators(b, doc_type="consent")["relations"], [])

    def test_foreign_postal_code_is_not_rf_defect(self):
        _, b = _build_blocks(["Представительство: Республика Казахстан, 050026, г. Алматы, ул. Первая, д. 1."])
        self.assertEqual(run_deterministic_validators(b, doc_type="privacy")["risks"], [])

    def test_consent_term_with_withdrawal_is_not_a_deadline(self):
        _, b = _build_blocks(["Согласие действует 12 месяцев с возможностью отзыва согласия в любое время."])
        self.assertEqual(run_deterministic_validators(b, doc_type="consent")["risks"], [])

    def test_postal_typo_still_detected(self):
        _, b = _build_blocks(["Исполнитель: адрес: 420500, г. Иннополис, ул. Первая, д. 7.",
                              "Почтовый адрес Исполнителя: 1420500, г. Иннополис, ул. Первая, д. 7."])
        self.assertEqual(len(run_deterministic_validators(b, doc_type="service_contract")["relations"]), 1)

    def test_foreign_address_is_scoped_and_registration_number_is_not_a_postcode(self):
        _, blocks = _build_blocks([
            "Регистрационный номер – 21964638, адрес: ул. Примерная.",
            "Адрес: Республика Казахстан, 050026, Алматы. Почтовый адрес: 1420500, г. Иннополис.",
            "Данные обрабатываются до отзыва согласия. Согласие действует в течение 12 месяцев.",
            "Согласие действует 12 месяцев с возможностью отзыва согласия, после отзыва согласия данные хранятся ещё 45 дней.",
        ])
        flags = run_deterministic_validators(blocks, doc_type="privacy")["risks"]
        self.assertCountEqual([flag["block_id"] for flag in flags], ["b002", "b004"])


class TestCrossBorderNotice(unittest.TestCase):
    def test_notice_conditional_on_destination_keeps_explicit_early_transfer_risk(self):
        _, blocks = _build_blocks([
            "Передача начинается после рассмотрения уведомления Роскомнадзором либо после направления уведомления, если государство обеспечивает адекватную защиту персональных данных при трансграничной передаче.",
            "Передача начинается после рассмотрения уведомления либо после направления уведомления в страны, включённые в перечень Роскомнадзора.",
            "Трансграничная передача в страны из перечня Роскомнадзора осуществляется до либо после направления уведомления.",
            "Трансграничная передача начинается после рассмотрения либо после направления уведомления в страны, не включённые в перечень.",
            "Оператор уведомляет Роскомнадзор в течение 10 дней после начала трансграничной передачи персональных данных.",
        ])
        flags = check_cross_border_notice_152fz(blocks, doc_type="consent")
        self.assertEqual([r["block_id"] for r in flags], ["b003", "b004", "b005"])

    def test_case_c_non_prior_notice_flagged(self) -> None:
        full_text, blocks = _build_blocks([
            "Оператор направляет уведомление в Роскомнадзор до начала либо после направления уведомления о трансграничной передаче.",
            "Уведомление в Роскомнадзор направляется в течение 10 дней после начала трансграничной передачи ПДн.",
            "Оператор информирует Роскомнадзор после фактической передачи данных уведомлением в электронной форме.",
        ])
        risks = check_cross_border_notice_152fz(blocks, doc_type="privacy")
        self.assertEqual(len(risks), 3)
        for risk in risks:
            self.assertEqual(risk["criterion_id"], "cross_border_unbounded")
            self.assertEqual(risk["category"], "cross_border")
            self.assertEqual(risk["legal_source"], "152-ФЗ, ст. 12 (ч. 3, ч. 8–10)")
            self.assertEqual(risk["severity"], "high")
        _assert_risk_offsets(self, full_text, risks)

    def test_lawful_prior_notice_clean(self) -> None:
        _, blocks = _build_blocks([
            "До начала осуществления трансграничной передачи Оператор направляет уведомление в Роскомнадзор в соответствии со ст. 12 152-ФЗ.",
            "Трансграничная передача осуществляется только после направления уведомления в РКН до начала передачи.",
            "Направление уведомления после начала осуществления трансграничной передачи не допускается.",
        ])
        risks = check_cross_border_notice_152fz(blocks, doc_type="consent")
        self.assertEqual(risks, [])


class TestCrossReferences(unittest.TestCase):
    def test_internal_refs_resolved_and_external_statutes_excluded(self) -> None:
        full_text, blocks = _build_blocks([
            "Раздел 1. Общие положения.\nВ соответствии с п. 2.3 и раздел 4 настоящего договора применяются правила обработки.",
            "2.3. Порядок расчётов. Ответственность ограничена по ст. 401 ГК РФ и ст. 16 ЗоЗПП.",
            "Раздел 4. Персональные данные.\nОбработка ведётся с учётом ст. 21 152-ФЗ, ч. 5 ст. 21 152-ФЗ, п. 1 ст. 401 ГК РФ и п. 2.3 настоящего договора.",
        ])
        refs = extract_cross_references(blocks)
        resolved = {(r["left_id"], r["right_id"], r["ref_label"]) for r in refs}
        self.assertEqual(
            resolved,
            {
                ("b001", "b002", "п. 2.3"),
                ("b001", "b003", "раздел 4"),
                ("b003", "b002", "п. 2.3"),
            },
        )
        for ref in refs:
            self.assertEqual(full_text[ref["left_start"] : ref["left_end"]], ref["ref_label"])
            self.assertTrue(full_text[ref["right_start"] : ref["right_end"]])


class TestRunDeterministicValidatorsEndToEnd(unittest.TestCase):
    def test_end_to_end_exact_offsets_and_structure(self) -> None:
        full_text, blocks = _build_blocks([
            "Раздел 1. Оператор.\nООО «Альфа», ИНН 7707083894, адрес: 420500, г. Иннополис, ул. Университетская, д. 1.",
            "2.1. Отзыв и передача.\nПри отзыве согласия данные удаляются в течение 45 календарных дней; уведомление направляется либо после направления уведомления. Почтовый адрес: 1420500, г. Иннополис. См. раздел 1 и ст. 21 152-ФЗ.",
        ])
        out = run_deterministic_validators(blocks, doc_type="unknown")
        self.assertIn("risks", out)
        self.assertIn("relations", out)
        self.assertIn("cross_references", out)

        _assert_risk_offsets(self, full_text, out["risks"])
        _assert_relation_offsets(self, full_text, out["relations"])

        criteria = {r["criterion_id"] for r in out["risks"]}
        self.assertEqual(
            criteria,
            {
                "requisites_or_postal_defect",
                "withdrawal_blocked_or_penalized",
                "cross_border_unbounded",
            },
        )
        self.assertEqual(len(out["risks"]), 4)
        self.assertEqual(len(out["relations"]), 1)
        self.assertEqual(len(out["cross_references"]), 1)
        ref = out["cross_references"][0]
        self.assertEqual(ref["left_id"], "b002")
        self.assertEqual(ref["right_id"], "b001")
        self.assertEqual(full_text[ref["left_start"] : ref["left_end"]], "раздел 1")
        self.assertEqual(full_text[ref["right_start"] : ref["right_end"]], "Раздел 1")

    def test_demo_samples_deterministic_coverage(self) -> None:
        from app import DEMO_SAMPLES
        from pipeline import split_blocks

        by_id = {s["id"]: s for s in DEMO_SAMPLES}

        svc = run_deterministic_validators(split_blocks(by_id["sample_service_contract"]["text"], max_chars=2500), doc_type="service_contract")
        self.assertTrue(any("1420500" in r["quote"] for r in svc["risks"]))
        self.assertGreaterEqual(len(svc["relations"]), 1)

        consent = run_deterministic_validators(split_blocks(by_id["sample_consent"]["text"], max_chars=2500), doc_type="consent")
        consent_crits = {r["criterion_id"] for r in consent["risks"]}
        self.assertIn("withdrawal_blocked_or_penalized", consent_crits)
        self.assertIn("cross_border_unbounded", consent_crits)

        privacy = run_deterministic_validators(split_blocks(by_id["sample_privacy"]["text"], max_chars=2500), doc_type="privacy")
        self.assertTrue(any(r["criterion_id"] == "withdrawal_blocked_or_penalized" and "20 рабочих дней" in r["quote"] for r in privacy["risks"]))

    def test_customer_feedback_review_not_flagged_as_consent_withdrawal(self) -> None:
        examples = [
            "Оператор прекращает обработку обращений в течение 45 дней после публикации отзыва о товаре.",
            "Оператор уничтожает данные через 45 календарных дней после получения отзыва клиента о качестве обслуживания.",
            "Оператор уничтожает данные через 45 дней с даты получения отзыва.",
            "После получения отзыва о качестве обслуживания компания хранит обращение в течение 45 календарных дней.",
            "В течение 45 дней после получения отзыва клиента мы публикуем ответ на сайте.",
        ]
        for txt in examples:
            _, blocks = _build_blocks([txt])
            for dt in ("consent", "privacy", "terms", "unknown"):
                risks = check_statutory_deadlines_152fz(blocks, doc_type=dt)
                self.assertEqual(risks, [], f"False positive for doc_type={dt}: {txt}")

    def test_short_reference_to_previous_consent_withdrawal(self) -> None:
        _, blocks = _build_blocks([
            "Согласие может быть отозвано письменно. Оператор уничтожает данные через 45 дней после получения отзыва.",
            "Оператор уничтожает данные в течение 45 дней после отзыва клиентом согласия.",
            "По требованию субъекта о прекращении обработки срок составляет 20 рабочих дней.",
        ])
        flags = check_statutory_deadlines_152fz(blocks, doc_type="privacy")
        self.assertEqual([r["block_id"] for r in flags], [b["id"] for b in blocks])


if __name__ == "__main__":
    unittest.main()
