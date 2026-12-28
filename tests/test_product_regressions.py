"""Additional adversarial cases for the product checks."""
import json
import unittest

import pipeline as pl
from tests.test_recheck_context import fake


class PaymentConflictTests(unittest.TestCase):
    def test_shorter_extraction_cannot_replace_the_original_evidence(self):
        left = "Заказчик перечисляет всю сумму в течение пяти дней после приёмки."
        right = "Заказчик перечисляет всю сумму до начала оказания услуг."
        text = f"1. {left}\n\n2. {right}"
        edge = dict(left_id="b001", right_id="b002", kind="contradiction", left_quote=left,
                    right_quote=right, explanation="Разные сроки оплаты.")
        initial = pl.analyze_document(text, "service_contract", client=fake([], [edge]),
                                      variant="methodology", segmentation="paragraphs", check_relations=True)
        initial["verification_summary"]["semantic_reviews"] = []
        initial["risk_candidates"] = []
        seen = []

        def client(prompt, schema, **options):
            if schema == pl.SEMANTIC_SCHEMA:
                reviews = []
                for item in json.loads(prompt):
                    seen.append(item["left_quote"])
                    reviews.append(dict(id=item["id"], same_party=True, same_subject=True,
                                        incompatible=item["left_quote"] == left, no_exception=True,
                                        reason="Сверка сроков оплаты"))
                return dict(reviews=reviews), {}
            if "conflicts" in schema["properties"]:
                return dict(conflicts=[]), {}
            return fake([], [dict(edge, left_quote="Заказчик перечисляет всю сумму")])(prompt, schema)

        result, updated, history = pl.edit_block_and_recheck(
            initial, text, "b001", "1. " + left + " Уведомление по почте.", client=client)
        self.assertEqual(history["contradictions_after"], 1)
        self.assertEqual(seen, [left])
        saved = result["relations"][0]
        self.assertEqual(updated[saved["left_start"]:saved["left_end"]], left)


class ContractTitleTests(unittest.TestCase):
    def test_title_variants_preempt_consent_in_body(self):
        for heading in ("Проект\nТРУДОВОЙ ДОГОВОР", "Договор № 7 аренды офиса",
                        "ДОГОВОР № 5-А/27\nпоставки оборудования", "ПРОЕКТ: Договор подряда",
                        "Договор найма жилого помещения", "Договор №42 купли-продажи"):
            with self.subTest(heading=heading):
                r = pl.analyze_document(heading + "\nРаботник даёт согласие на обработку персональных данных.",
                                        variant="methodology", product_review=True,
                                        client=lambda *a, **k: self.fail("unsupported document sent to model"))
                self.assertEqual(r["detected_doc_type"], "unsupported")
                self.assertEqual(r["calls"], [])

    def test_contract_mentioned_in_body_does_not_change_type(self):
        self.assertFalse(pl.unsupported_title("Договор № 12 оказания услуг\nДоговор аренды не заключается."))
        self.assertFalse(pl.unsupported_title("Согласие на обработку данных\nТрудовой договор № 3"))


class ContextEvidenceTests(unittest.TestCase):
    def test_explicit_references_have_priority_over_general_termination_terms(self):
        from product_review import _context
        quote = "Условия определены пунктом 8 и разделом 12."
        text = ("1.1. " + quote + "\n" + "2. Расторжение договора.\n" * 550
                + "8. Клиент разрешает действие.\nРАЗДЕЛ 12. Порядок расчётов\n12.1. Выплата не производится.")
        context = _context([{"text": text}], [{"quote": quote}])
        for item in (quote, "Клиент разрешает действие", "Порядок расчётов", "Выплата не производится"):
            self.assertIn(item, context[:9800], item)

    def test_same_quote_in_two_blocks_survives_failure(self):
        from tests.test_recheck_context import Q1, risk, run
        r = run(fake([risk(Q1)], []))
        r["risks"].append(dict(r["risks"][0], block_id="b003"))
        pl.review_risk_context(r, client=lambda *a, **k: ({}, {}))
        self.assertEqual([x["block_id"] for x in r["risks"]], ["b001", "b003"])
        self.assertTrue(all(x["context_review"] == "unchecked" for x in r["risks"]))


class DepartmentScopeTests(unittest.TestCase):
    def test_compare_parent_provisions_before_reporting_a_cross_section_conflict(self):
        blocks = pl.split_blocks("5.1. Отдел доставки.\n5.1.1. Заявки исполняются в течение пяти дней.\n\n"
                                 "5.2. Отдел монтажа.\n5.2.1. Заявки исполняются в течение семи дней.")
        for same in (False, True, None):
            with self.subTest(same=same):
                result = dict(blocks=blocks, relations=[], calls=[])

                def client(prompt, schema, **options):
                    if "conflicts" in schema["properties"]:
                        return dict(conflicts=[dict(left=0, right=1, same_scope=True, incompatible=True,
                                                    no_exception=True, reason="Разные сроки")]), {}
                    self.assertIn("Отдел доставки", prompt)
                    self.assertIn("Отдел монтажа", prompt)
                    if same is None:
                        raise TimeoutError
                    return dict(same_obligation=same, reason="Сравнили исполнителей по разделам"), {}

                pl.find_conflicts(result, client=client)
                self.assertEqual(len(result["relations"]), int(same is True))
                self.assertEqual(result["topic_review"], "unchecked" if same is None else "completed")
                self.assertEqual(len(result["calls"]), 1 if same is None else 2)


class InlineEditTests(unittest.TestCase):
    def test_only_the_flagged_item_reaches_model(self):
        for first, second in [("1.", "2."), ("4.1", "4.2"), ("1)", "2)"), ("а)", "б)")]:
            with self.subTest(first=first):
                old = f"{first} Неустойка 5%.  {second} Срок 90 дней.\r\nСчёт в банке."
                result = dict(product_version="v9", blocks=[dict(id="b001", start=0, text=old)],
                              risks=[dict(block_id="b001", quote="Неустойка 5%.")])

                def client(prompt, schema, **options):
                    self.assertEqual(json.loads(prompt)["lines"], [first + " Неустойка 5%."])
                    return dict(new_text=first + " Неустойка 1%.", changes_summary="Ставка"), {}

                draft, _ = pl.suggest_block(result, "b001", client=client)
                self.assertEqual(draft["new_text"], old.replace("5%", "1%"))
                with self.assertRaises(pl.ModelError):
                    pl.suggest_block(result, "b001", client=lambda *a, **k: (
                        dict(new_text=first + " Ставка 1%. " + second + " Лишнее.", changes_summary="Правка"), {}))


class ExceptionReviewTests(unittest.TestCase):
    def test_keep_despite_explicit_link_requires_independent_evidence(self):
        from tests.test_recheck_context import Q1, Q2, risk, run
        for evidence, expected in ((Q2, "remove"), ("Пункт отсутствует в тексте", "unchecked")):
            r = run(fake([risk(Q1)], []))

            def client(prompt, schema, **options):
                if "reviews" in schema["properties"]:
                    return dict(reviews=[dict(index=0, decision="keep", reason="Есть оговорка",
                                              evidence=f"См. пункт 2. {Q2}")]), {}
                self.assertIn(Q2, prompt)
                return dict(resolved=True, evidence=evidence, reason="Исключение применимо"), {}

            pl.review_risk_context(r, client=client)
            self.assertEqual(r["context_reviews"][0]["decision"], expected)
            self.assertEqual(len(r["risks"]), int(expected == "unchecked"))


class DisputedScopeTests(unittest.TestCase):
    def test_disagreement_is_inspectable_and_replaced_on_next_check(self):
        blocks = pl.split_blocks("4.1. Погрузка.\n4.1.1. Заявки исполняются в течение пяти дней.\n\n"
                                 "4.2. Разгрузка.\n4.2.1. Заявки исполняются в течение семи дней.")
        result = dict(blocks=blocks, relations=[], calls=[])

        def client(prompt, schema, **options):
            if "conflicts" in schema["properties"]:
                return dict(conflicts=[dict(left=0, right=1, same_scope=True, incompatible=True,
                                            no_exception=True, reason="Разные сроки")]), {}
            return dict(same_obligation=False, reason="Разные этапы доставки"), {}

        pl.find_conflicts(result, client=client)
        self.assertEqual(result["relations"], [])
        item = result["topic_scope_reviews"][0]
        self.assertIn("пяти дней", item["left_quote"])
        self.assertIn("семи дней", item["right_quote"])
        self.assertEqual(item["explanation"], "Разные сроки")
        self.assertEqual(item["reason"], "Разные этапы доставки")
        result["blocks"] = pl.split_blocks("1. Заявки принимаются по почте.")
        pl.find_conflicts(result, client=client)
        self.assertEqual(result["topic_scope_reviews"], [])


class ReferenceListTests(unittest.TestCase):
    def test_explicit_list_beats_descendants_of_a_large_section(self):
        from product_review import _context
        quote = "См. раздел 4 и исключения в пунктах 5.2, 7.4, 8.3 и 11.10."
        text = ("1. Условия.\n1.2. " + quote + "\n4. Оплата.\n" +
                "".join(f"4.{n}. " + "Порядок расчёта оплаты. " * 25 + "\n" for n in range(1, 25)) +
                "5.2. Выбор способа.\n7.4. Письменное уведомление.\n"
                "8.3. Основание выплаты.\n11.10. Особые обстоятельства.")
        context = _context([{"text": text}], [{"quote": quote}])
        for item in ("Выбор способа", "Письменное уведомление", "Основание выплаты", "Особые обстоятельства"):
            self.assertTrue(item in context, item)
        self.assertLessEqual(len(context), 9800)


class IncompleteReviewTests(unittest.TestCase):
    def test_only_omitted_decisions_are_requested_again_once(self):
        from tests.test_recheck_context import Q1, Q2, risk, run
        for answered in (True, False):
            result = run(fake([risk(Q1)], []))
            result["risks"].append(dict(result["risks"][0], block_id="b002", quote=Q2))
            seen = []

            def client(prompt, schema, **options):
                items = json.loads(prompt)["risks"]
                seen.append([item["quote"] for item in items])
                if len(seen) == 2 and not answered:
                    return {"reviews": []}, {}
                return {"reviews": [{"index": items[0]["index"], "decision": "keep",
                                      "reason": "Проверено", "evidence": items[0]["quote"]}]}, {}

            pl.review_risk_context(result, client=client)
            self.assertEqual(seen, [[Q1, Q2], [Q2]])
            self.assertEqual([x["decision"] for x in result["context_reviews"]],
                             ["keep", "keep" if answered else "unchecked"])
            self.assertEqual(len(result["risks"]), 2)

    def test_partial_reply_maps_local_indices_back_to_their_original_risks(self):
        from tests.test_recheck_context import Q1, risk, run
        result = run(fake([risk(Q1)], []))
        seed = result["risks"][0]
        quotes = [Q1, "Отмена доступа без уведомления.", "Возврат средств исключён."]
        result["risks"] = [dict(seed, quote=q) for q in quotes]
        requests = []

        def client(prompt, schema, **options):
            items = json.loads(prompt)["risks"]
            requests.append([item["quote"] for item in items])
            # JSON Schema accepts integral JSON numbers, including 1.0.
            ordered = [items[1]] if len(requests) == 1 else list(reversed(items))
            return {"reviews": [dict(index=float(item["index"]), decision="keep",
                                     reason=item["quote"], evidence=item["quote"])
                                for item in ordered]}, {}

        pl.review_risk_context(result, client=client)
        self.assertEqual(requests, [quotes, [quotes[0], quotes[2]]])
        self.assertEqual([row["reason"] for row in result["context_reviews"]], quotes)

    def test_illegal_and_duplicate_context_indices_do_not_discard_unique_verdicts(self):
        from tests.test_recheck_context import Q1, risk, run
        result = run(fake([risk(Q1)], []))
        seed = result["risks"][0]
        quotes = [Q1, "Отмена доступа без уведомления.", "Возврат средств исключён."]
        result["risks"] = [dict(seed, quote=q) for q in quotes]
        requests = []

        def verdict(index, decision, evidence):
            return dict(index=index, decision=decision, reason="Проверено", evidence=evidence)

        def client(prompt, schema, **options):
            items = json.loads(prompt)["risks"]
            requests.append([item["quote"] for item in items])
            if len(requests) == 1:
                return {"reviews": [
                    verdict(1, "keep", quotes[1]),
                    verdict(0, "keep", quotes[0]),
                    verdict(0, "remove", quotes[0]),
                    verdict(99, "remove", quotes[2]),
                    verdict(-1, "remove", quotes[2]),
                ]}, {}
            return {"reviews": [verdict(0, "keep", items[0]["quote"])]}, {}

        pl.review_risk_context(result, client=client)
        self.assertEqual(requests, [quotes, [quotes[0], quotes[2]]])
        self.assertEqual([x["decision"] for x in result["context_reviews"]],
                         ["keep", "keep", "unchecked"])
        self.assertEqual([x["quote"] for x in result["risks"]], quotes)

    def test_empty_context_response_is_never_treated_as_clean(self):
        from tests.test_recheck_context import Q1, risk, run
        result = run(fake([risk(Q1)], []))
        count = []

        def client(prompt, schema, **options):
            count.append(1)
            return {"reviews": []}, {}

        pl.review_risk_context(result, client=client)
        self.assertEqual(len(count), 1)
        self.assertEqual(result["context_reviews"][0]["decision"], "unchecked")
        self.assertEqual(result["risks"][0]["quote"], Q1)
