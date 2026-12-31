"""Red->green tests for v9 context review preservation and contradiction recall/precision.

All Russian contract examples below are brand-new synthetic clauses that must NOT
be copied into any model prompt.
"""
import json
import unittest

import docx_exporter
import pipeline as pl
import product_review as pr
from tests.test_final_export import visible


class ContextReviewPreservationTests(unittest.TestCase):
    def _base_result(self, blocks, quote, *, block_id="b001", criterion_id="liability_intentional_excluded",
                     severity="high", category="liability", reason="Одностороннее невыгодное условие."):
        block = next(b for b in blocks if b["id"] == block_id)
        q_start = block["start"] + block["text"].index(quote)
        return {
            "blocks": blocks,
            "risks": [
                {
                    "block_id": block_id,
                    "criterion_id": criterion_id,
                    "category": category,
                    "severity": severity,
                    "source": "llm",
                    "quote": quote,
                    "quote_start": q_start,
                    "quote_end": q_start + len(quote),
                    "reason": reason,
                }
            ],
            "risk_counts": {s: int(s == severity) for s in ("low", "medium", "high", "critical")},
            "open_questions": [],
            "relations": [],
            "calls": [],
        }

    def test_reclassify_preserves_adverse_risk_under_correct_criterion(self):
        text = "3.4. Тарифный план может быть повышен Поставщиком с текущего дня без уведомления и права отказа."
        quote = "Тарифный план может быть повышен Поставщиком с текущего дня без уведомления и права отказа."
        blocks = [{"id": "b001", "title": "3. Оплата", "start": 0, "end": len(text), "text": text}]
        result = self._base_result(blocks, quote, criterion_id="liability_intentional_excluded", category="liability")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "reclassify",
                            "suggested_criterion_id": "changes_no_exit",
                            "evidence": "",
                            "reason": "Условие относится к одностороннему изменению тарифа без выхода, а не к ответственности.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(len(result["risks"]), 1)
        kept = result["risks"][0]
        self.assertEqual(kept["criterion_id"], "changes_no_exit")
        self.assertEqual(kept["original_criterion_id"], "liability_intentional_excluded")
        self.assertEqual(kept["context_review"], "reclassified")
        self.assertEqual(kept["category"], "unilateral_changes")
        self.assertTrue(kept.get("legal_source"))

    def test_reclassify_without_suggested_id_keeps_under_original_criterion(self):
        text = "6.2. Оператор удерживает гарантийный депозит в полном объёме при любом расторжении договора."
        quote = "Оператор удерживает гарантийный депозит в полном объёме при любом расторжении договора."
        blocks = [{"id": "b001", "title": "6. Расчёты", "start": 0, "end": len(text), "text": text}]
        result = self._base_result(blocks, quote, criterion_id="liability_intentional_excluded", category="liability")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "reclassify",
                            "evidence": "",
                            "reason": "Формулировка невыгодная, но не точно попадает в исходный критерий.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(len(result["risks"]), 1)
        self.assertEqual(result["risks"][0]["criterion_id"], "liability_intentional_excluded")
        self.assertEqual(result["risks"][0]["context_review"], "keep")

    def test_conflict_decision_keeps_risk_and_shows_both_clauses(self):
        b1 = "4.2. Платформа вправе передавать анкетные сведения партнёрским сетям для прямого продвижения."
        b2 = "8.1. Платформа обязуется не раскрывать анкетные сведения каким-либо третьим лицам без согласия пользователя."
        blocks = [
            {"id": "b001", "title": "4. Использование данных", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "title": "8. Тайна сведений", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        result = self._base_result(blocks, b1, criterion_id="third_party_no_purpose", category="third_parties", severity="high")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "conflict",
                            "evidence": b2,
                            "reason": "Пункт 8.1 прямо запрещает раскрытие, противореча пункту 4.2.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(len(result["risks"]), 1)
        kept = result["risks"][0]
        self.assertEqual(kept["context_status"], "conflict_with_other_clause")
        self.assertEqual(kept["context_review"], "conflict")
        self.assertIn("Проверьте вместе с", kept["context_note"])
        self.assertEqual(kept["related_clause_quote"], b2)

        # _refresh_risk_context must preserve conflict_with_other_clause
        pl._refresh_risk_context(result["risks"], result["relations"])
        self.assertEqual(result["risks"][0]["context_status"], "conflict_with_other_clause")
        self.assertIn("Проверьте вместе с", result["risks"][0]["context_note"])

        # Word export must display both clauses and the note
        doc_text = visible(docx_exporter.export_annotated_docx(result))
        self.assertIn("Проверьте вместе с", doc_text)
        self.assertIn("партнёрским сетям", doc_text)
        self.assertIn("обязуется не раскрывать", doc_text)

    def test_exception_review_contradicts_quote_keeps_risk_with_both_clauses(self):
        b1 = "2.3. Оплаченные абонементы не подлежат возврату ни при каких обстоятельствах, согласно разделу 9."
        b2 = "9.1. При досрочном отказе Клиента возвращается стоимость неиспользованных месяцев."
        blocks = [
            {"id": "b001", "title": "2. Абонемент", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "title": "9. Возврат и расторжение", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        result = self._base_result(blocks, b1, criterion_id="service_unilateral_refusal_penalty", category="payment_and_penalties", severity="critical")
        calls = {"n": 0}

        def client(prompt, schema, **options):
            calls["n"] += 1
            if "reviews" in schema.get("properties", {}):
                return (
                    {
                        "reviews": [
                            {
                                "index": 0,
                                "decision": "keep",
                                "evidence": "При досрочном отказе Клиента согласно п. 9.1 возвращается стоимость неиспользованных месяцев.",
                                "reason": "Ссылка на раздел 9 содержит встречное правило возврата.",
                            }
                        ]
                    },
                    {},
                )
            return (
                {
                    "reason": "Пункт 9.1 противоречит запрету возврата в пункте 2.3.",
                    "evidence": b2,
                    "contradicts_quote": True,
                    "resolved": True,
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(calls["n"], 2)
        self.assertEqual(len(result["risks"]), 1)
        kept = result["risks"][0]
        self.assertEqual(kept["context_status"], "conflict_with_other_clause")
        self.assertIn("Проверьте вместе с", kept["context_note"])
        self.assertEqual(kept["related_clause_quote"], b2)

    def test_high_and_critical_removed_risk_recorded_with_severity_and_shown_in_docx(self):
        b1 = "5.1. Исполнитель ограничивает ответственность суммой вознаграждения за квартал."
        b2 = "5.2. Ограничение ответственности не распространяется на потребителей."
        blocks = [
            {"id": "b001", "title": "5. Ответственность", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "title": "5. Исключение", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        result = self._base_result(blocks, b1, severity="critical")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "remove",
                            "evidence": b2,
                            "reason": "Для потребителей ограничение прямо исключено пунктом 5.2.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(result["risks"], [])
        self.assertEqual(result["context_reviews"][0]["severity"], "critical")
        self.assertEqual(result["context_reviews"][0]["category"], "liability")
        doc_text = visible(docx_exporter.export_annotated_docx(result))
        self.assertIn("Снятые замечания по контексту", doc_text)
        self.assertIn("Критический", doc_text)
        self.assertIn(b2, doc_text)


class ContradictionRecallAndPrecisionTests(unittest.TestCase):
    def _make_blocks(self, pairs):
        out = []
        cursor = 0
        for idx, (btype, title, text) in enumerate(pairs, start=1):
            out.append({
                "id": f"b{idx:03d}",
                "block_type": btype,
                "title": title,
                "summary": text[:100],
                "start": cursor,
                "end": cursor + len(text),
                "text": text,
            })
            cursor += len(text) + 1
        return out

    def test_passages_and_find_conflicts_cover_adjacent_cancelled_obligation(self):
        blocks = self._make_blocks([
            ("parties_and_subject", "1. Предмет", "1.1. Подрядчик обязуется оказывать услуги по аналитике продаж и веб-метрикам для Заказчика."),
            ("service_scope_and_sla", "2. Регламент", "2.1. Заявки направляются через личный кабинет в рабочие дни с 09:00 до 18:00 по московскому времени."),
            ("price_and_payment", "3. Стоимость", "3.1. Ежемесячное вознаграждение составляет 85 000 рублей и перечисляется безналично."),
            ("acceptance_procedure", "4.1. Отчётность", "4.1. Подрядчик обязуется формировать и направлять Заказчику ежемесячную аналитическую сводку не позднее пятого рабочего дня."),
            ("acceptance_procedure", "4.2. Отказ от отчётов", "4.2. Подрядчик не обязан формировать и направлять Заказчику какие-либо сводки или регулярные отчёты."),
            ("force_majeure_and_disputes", "5. Споры", "5.1. Споры решаются путём переговоров, а при недостижении согласия — в суде по месту нахождения ответчика."),
        ])
        passages = pr._passages(blocks)
        li = next((i for i, p in enumerate(passages) if "ежемесячную аналитическую сводку" in p[3]), None)
        ri = next((i for i, p in enumerate(passages) if "не обязан формировать" in p[3]), None)
        self.assertIsNotNone(li)
        self.assertIsNotNone(ri)

        proposed = pl._propose_candidate_pairs(blocks, max_pairs=10, risk_anchored=True, product_review=True)
        pair_set = {frozenset((p["left_id"], p["right_id"])) for p in proposed}
        self.assertIn(frozenset(("b004", "b005")), pair_set)

        result = {"blocks": blocks, "relations": [], "calls": []}

        def client(prompt, schema, **options):
            if "conflicts" in schema.get("properties", {}):
                return (
                    {
                        "conflicts": [
                            {
                                "left": li,
                                "right": ri,
                                "same_scope": True,
                                "no_exception": True,
                                "incompatible": True,
                                "reason": "Пункт 4.2 прямо отменяет обязанность по отчётности из пункта 4.1.",
                            }
                        ]
                    },
                    {},
                )
            return ({"reason": "Оба пункта про одну отчётность.", "same_obligation": True}, {})

        pr.find_conflicts(result, client=client)
        self.assertEqual(len(result["relations"]), 1)
        self.assertEqual(result["relations"][0]["kind"], "contradiction")

    def test_passages_and_pairs_cover_confidentiality_vs_disclosure(self):
        blocks = self._make_blocks([
            ("parties_and_subject", "1. Предмет", "1.1. Студия разрабатывает дизайн-систему и фирменный стиль по заказу Клиента."),
            ("service_scope_and_sla", "2. График", "2.1. Работы выполняются этапами согласно утверждённому графику проекта."),
            ("price_and_payment", "3. Оплата", "3.1. Оплата производится поэтапно по выставленным счетам."),
            ("acceptance_procedure", "4. Приёмка", "4.1. Передача результатов фиксируется двусторонним актом сдачи-приёмки."),
            ("confidentiality_and_ip", "5. Конфиденциальность", "5.1. Студия обязуется сохранять конфиденциальность всех полученных от Клиента бизнес-материалов и не передавать их третьим лицам."),
            ("liability_and_penalties", "6. Ответственность", "6.1. Стороны несут ответственность в соответствии с действующим законодательством РФ."),
            ("unilateral_refusal_782", "7. Прекращение", "7.1. Договор может быть прекращён по письменному уведомлению любой из сторон."),
            ("force_majeure_and_disputes", "8. Форс-мажор", "8.1. Обстоятельства непреодолимой силы освобождают стороны от ответственности на период их действия."),
            ("rights_and_obligations", "9. Публикация", "9.2. Студия вправе свободно публиковать полученные от Клиента бизнес-материалы в открытом портфолио и рекламных кейсах без согласования."),
        ])
        passages = pr._passages(blocks)
        lp = next((p for p in passages if "сохранять конфиденциальность" in p[3]), None)
        rp = next((p for p in passages if "свободно публиковать" in p[3]), None)
        self.assertIsNotNone(lp)
        self.assertIsNotNone(rp)
        self.assertTrue(lp[0].intersection(rp[0]))

        proposed = pl._propose_candidate_pairs(blocks, max_pairs=10, risk_anchored=True, product_review=True)
        pair_set = {frozenset((p["left_id"], p["right_id"])) for p in proposed}
        self.assertIn(frozenset(("b005", "b009")), pair_set)

    def test_passages_and_pairs_cover_single_purpose_vs_other_use(self):
        blocks = self._make_blocks([
            ("parties_and_subject", "1. Общие положения", "1.1. Типография выполняет допечатную подготовку и печать каталогов по заказу Заказчика."),
            ("data_and_purposes", "2. Целевое использование", "2.1. Переданные Заказчиком исходные макеты используются Типографией исключительно для печати согласованного тиража."),
            ("service_scope_and_sla", "3. Сроки", "3.1. Изготовление тиража занимает семь рабочих дней с даты подтверждения цветопробы."),
            ("price_and_payment", "4. Цена", "4.1. Цена заказа согласуется в спецификации."),
            ("acceptance_procedure", "5. Упаковка", "5.1. Готовый тираж упаковывается в влагозащитную плёнку и короба."),
            ("liability_and_penalties", "6. Брак", "6.1. При выявлении производственного брака экземпляры подлежат замене."),
            ("force_majeure_and_disputes", "7. Претензии", "7.1. Претензионный порядок рассмотрения споров является обязательным."),
            ("rights_and_obligations", "8. Прочие права", "8.3. Типография вправе использовать исходные макеты Заказчика в собственных рекламных кампаниях и рассылках."),
        ])
        passages = pr._passages(blocks)
        lp = next((p for p in passages if "исключительно для печати" in p[3]), None)
        rp = next((p for p in passages if "рекламных кампаниях" in p[3]), None)
        self.assertIsNotNone(lp)
        self.assertIsNotNone(rp)
        self.assertTrue(lp[0].intersection(rp[0]))

        proposed = pl._propose_candidate_pairs(blocks, max_pairs=10, risk_anchored=True, product_review=True)
        pair_set = {frozenset((p["left_id"], p["right_id"])) for p in proposed}
        self.assertIn(frozenset(("b002", "b008")), pair_set)

    def test_different_deadlines_for_different_data_not_contradiction(self):
        blocks = self._make_blocks([
            ("retention_and_localization", "1. Бухгалтерские документы", "1.1. Первичные бухгалтерские документы и счета-фактуры хранятся в течение 5 (пяти) лет согласно требованиям налогового законодательства."),
            ("retention_and_localization", "2. Технические журналы", "2.1. Технические журналы обращений к службе поддержки хранятся в течение 90 календарных дней и затем автоматически удаляются."),
        ])
        edge = {
            "id": "topic-0-1",
            "kind": "contradiction",
            "source": "llm",
            "left_id": "b001",
            "right_id": "b002",
            "left_quote": blocks[0]["text"],
            "right_quote": blocks[1]["text"],
            "left_start": blocks[0]["start"],
            "left_end": blocks[0]["end"],
            "right_start": blocks[1]["start"],
            "right_end": blocks[1]["end"],
            "explanation": "Разные сроки хранения.",
        }
        seen_systems = []

        def judge(prompt, schema, **options):
            seen_systems.append(options.get("system", ""))
            return (
                {
                    "reviews": [
                        {
                            "id": "topic-0-1",
                            "same_party": True,
                            "same_subject": False,
                            "incompatible": False,
                            "no_exception": False,
                            "reason": "Разные сроки относятся к разным категориям данных.",
                        }
                    ]
                },
                {},
            )

        kept, reviews = pl.review_contradictions([edge], client=judge, calls=[], product_result={"blocks": blocks})
        self.assertEqual(kept, [])
        self.assertEqual(reviews[0]["decision"], "not_related")
        self.assertIn("different categories", seen_systems[0].lower())
        self.assertIn("different categories", pr._CONFLICT_SYSTEM.lower())
        self.assertIn("different categories", pr._SCOPE_SYSTEM.lower())

        # Ensure none of our brand-new test examples were leaked into any prompt
        combined_prompts = "\n".join([
            pr._CONTEXT_SYSTEM, pr._EXCEPTION_SYSTEM, pr._CONFLICT_SYSTEM,
            pr._SCOPE_SYSTEM, pl.RELATION_SYSTEM, pl.SEMANTIC_SYSTEM, seen_systems[0],
        ]).lower()
        for forbidden in (
            "аналитическую сводку", "дизайн-систему", "бизнес-материалы",
            "печати согласованного тиража", "цветопробы", "влагозащитную плёнку",
            "первичные бухгалтерские документы", "абонементы не подлежат возврату",
        ):
            self.assertNotIn(forbidden, combined_prompts)

    def test_v8_product_review_false_unchanged(self):
        blocks = self._make_blocks([
            ("parties_and_subject", "1. Предмет", "1.1. Подрядчик обязуется оказывать услуги по аналитике."),
            ("service_scope_and_sla", "2. Регламент", "2.1. Заявки направляются через личный кабинет."),
            ("price_and_payment", "3. Стоимость", "3.1. Ежемесячное вознаграждение составляет 85 000 рублей."),
            ("acceptance_procedure", "4.1. Отчётность", "4.1. Подрядчик обязуется формировать и направлять ежемесячную аналитическую сводку."),
            ("acceptance_procedure", "4.2. Отказ", "4.2. Подрядчик не обязан формировать и направлять какие-либо сводки."),
            ("force_majeure_and_disputes", "5. Споры", "5.1. Споры решаются путём переговоров."),
        ])
        v8_pairs = pl._propose_candidate_pairs(blocks, max_pairs=10, risk_anchored=True)
        pair_set = {frozenset((p["left_id"], p["right_id"])) for p in v8_pairs}
        self.assertNotIn(frozenset(("b004", "b005")), pair_set)


class ReviewFeedbackB893a8cTests(unittest.TestCase):
    def _base_result(self, blocks, quote, *, doc_type="terms", block_id="b001",
                     criterion_id="liability_intentional_excluded",
                     severity="high", category="liability",
                     reason="Одностороннее невыгодное условие."):
        block = next(b for b in blocks if b["id"] == block_id)
        q_start = block["start"] + block["text"].index(quote)
        return {
            "doc_type": doc_type,
            "detected_doc_type": doc_type,
            "blocks": blocks,
            "risks": [
                {
                    "block_id": block_id,
                    "criterion_id": criterion_id,
                    "category": category,
                    "severity": severity,
                    "source": "llm",
                    "quote": quote,
                    "quote_start": q_start,
                    "quote_end": q_start + len(quote),
                    "reason": reason,
                }
            ],
            "risk_counts": {s: int(s == severity) for s in ("low", "medium", "high", "critical")},
            "open_questions": [],
            "relations": [],
            "calls": [],
        }

    # --- Item 1: pipeline.py review_contradictions with current_blocks + product_result ---

    def test_v9_edited_context_semantic_judge_gets_context_instruction_and_v9_addendum(self):
        b1 = "1.1. Оператор хранит контактную почту в течение 30 дней, кроме случаев исполнения налоговых обязанностей."
        b2 = "2.1. Оператор удаляет контактную почту по запросу пользователя в течение 10 рабочих дней."
        blocks = [
            {"id": "b001", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        edge = {
            "id": "rel-1",
            "kind": "contradiction",
            "source": "llm",
            "left_id": "b001",
            "right_id": "b002",
            "left_quote": "Оператор хранит контактную почту в течение 30 дней",
            "right_quote": b2,
            "left_start": 5,
            "left_end": 5 + len("Оператор хранит контактную почту в течение 30 дней"),
            "right_start": blocks[1]["start"],
            "right_end": blocks[1]["end"],
            "explanation": "Разные сроки хранения.",
        }
        seen = {}

        def judge(prompt, schema, **options):
            seen["system"] = options.get("system", "")
            seen["payload"] = json.loads(prompt)
            return (
                {
                    "reviews": [
                        {
                            "id": "rel-1",
                            "same_party": True,
                            "same_subject": True,
                            "incompatible": False,
                            "no_exception": False,
                            "reason": "Добавлено исключение для налоговых обязанностей.",
                        }
                    ]
                },
                {},
            )

        kept, _ = pl.review_contradictions(
            [edge], client=judge, calls=[], changed="b001",
            current_blocks=blocks, product_result={"blocks": blocks},
        )
        self.assertIn("left_context", seen["payload"][0])
        self.assertIn("Use the supplied quotes and any current clause context.", seen["system"])
        self.assertNotIn("Use only the two supplied quotes.", seen["system"])
        self.assertIn("<v9_conflict_guidance>", seen["system"])
        self.assertEqual(kept, [])

    def test_v9_resume_edited_semantic_gets_context_instruction_and_v9_addendum(self):
        b1 = "1.1. Подрядчик направляет отчёт раз в месяц, если стороны не согласовали иной график в заказе."
        b2 = "2.1. Подрядчик не направляет регулярные отчёты по стандартному тарифу."
        blocks = [
            {"id": "b001", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        result = {
            "blocks": blocks,
            "risks": [],
            "relations": [
                {
                    "id": "rel-1",
                    "kind": "contradiction",
                    "source": "llm",
                    "left_id": "b001",
                    "right_id": "b002",
                    "left_quote": "Подрядчик направляет отчёт раз в месяц",
                    "right_quote": b2,
                    "left_start": 5,
                    "left_end": 5 + len("Подрядчик направляет отчёт раз в месяц"),
                    "right_start": blocks[1]["start"],
                    "right_end": blocks[1]["end"],
                    "explanation": "Расхождение по отчётности.",
                    "semantic_status": "unchecked",
                }
            ],
            "calls": [],
            "partial": True,
            "semantic_review_edit_block": "b001",
            "review_failures": [{"stage": "semantic_judge", "retry_action": "resume"}],
            "relation_review": {"status": "completed", "retry_action": "resume"},
            "verification_summary": {"semantic_reviews": []},
        }
        seen = {}

        def judge(prompt, schema, **options):
            seen["system"] = options.get("system", "")
            seen["payload"] = json.loads(prompt)
            return (
                {
                    "reviews": [
                        {
                            "id": "rel-1",
                            "same_party": True,
                            "same_subject": True,
                            "incompatible": False,
                            "no_exception": False,
                            "reason": "Есть оговорка про иной график в заказе.",
                        }
                    ]
                },
                {},
            )

        updated = pl.resume_edited_semantic(result, client=judge)
        self.assertIn("left_context", seen["payload"][0])
        self.assertIn("Use the supplied quotes and any current clause context.", seen["system"])
        self.assertNotIn("Use only the two supplied quotes.", seen["system"])
        self.assertIn("<v9_conflict_guidance>", seen["system"])
        self.assertEqual(updated["relations"], [])
        self.assertFalse(updated.get("partial", False))

    def test_v9_edit_block_and_recheck_added_exception_clears_contradiction(self):
        old_b1 = "1.1. Компания публикует отзывы клиентов на сайте."
        new_b1 = "1.1. Компания публикует отзывы клиентов на сайте, за исключением случаев письменного отказа клиента."
        b2 = "2.1. Компания не вправе публиковать отзывы без согласия клиента."
        full_text = f"{old_b1}\n{b2}"
        blocks = [
            {"id": "b001", "title": "1. Публикация", "summary": old_b1, "start": 0, "end": len(old_b1), "text": old_b1},
            {"id": "b002", "title": "2. Согласие", "summary": b2, "start": len(old_b1) + 1, "end": len(full_text), "text": b2},
        ]
        result = {
            "product_version": "v9",
            "doc_type": "terms",
            "detected_doc_type": "terms",
            "input_origin": "text",
            "prompt_version": "risk-methodology-v8",
            "blocks": blocks,
            "risks": [],
            "risk_counts": {"low": 0, "medium": 0, "high": 0, "critical": 0},
            "open_questions": [],
            "relations": [
                {
                    "id": "rel-1",
                    "kind": "contradiction",
                    "source": "llm",
                    "left_id": "b001",
                    "right_id": "b002",
                    "left_quote": old_b1.rstrip("."),
                    "right_quote": b2,
                    "left_start": 0,
                    "left_end": len(old_b1.rstrip(".")),
                    "right_start": blocks[1]["start"],
                    "right_end": blocks[1]["end"],
                    "explanation": "Публикация отзывов без согласия.",
                    "semantic_status": "contradiction",
                }
            ],
            "relation_review": {"status": "completed"},
            "calls": [],
            "verification_summary": {"semantic_reviews": []},
        }
        seen_judge = {}

        def fake_client(prompt, schema, **options):
            props = schema.get("properties", {})
            if "reviews" in props and "reviews" in schema.get("required", []):
                # Distinguish semantic_judge vs context_review by item schema fields
                item_props = props["reviews"]["items"]["properties"]
                if "same_party" in item_props:
                    seen_judge["system"] = options.get("system", "")
                    seen_judge["payload"] = json.loads(prompt)
                    return (
                        {
                            "reviews": [
                                {
                                    "id": p["id"],
                                    "same_party": True,
                                    "same_subject": True,
                                    "incompatible": False,
                                    "no_exception": False,
                                    "reason": "Добавленное исключение о письменном отказе снимает противоречие.",
                                }
                                for p in seen_judge["payload"]
                            ]
                        },
                        {},
                    )
                return ({"reviews": []}, {})
            if "relations" in props:
                return ({"relations": []}, {})
            if "conflicts" in props:
                return ({"conflicts": []}, {})
            if "risks" in props:
                return (
                    {
                        "blocks": [{"id": "b001", "title": "1. Публикация", "summary": new_b1}],
                        "risks": [],
                        "open_questions": [],
                    },
                    {},
                )
            return ({}, {})

        updated, updated_text, _ = pl.edit_block_and_recheck(
            result, full_text, "b001", new_b1,
            client=fake_client, product_review=True,
        )
        self.assertIn(new_b1, updated_text)
        self.assertIn("left_context", seen_judge["payload"][0])
        self.assertIn("письменного отказа клиента", seen_judge["payload"][0]["left_context"])
        self.assertIn("Use the supplied quotes and any current clause context.", seen_judge["system"])
        self.assertNotIn("Use only the two supplied quotes.", seen_judge["system"])
        self.assertIn("<v9_conflict_guidance>", seen_judge["system"])
        self.assertEqual(updated["relations"], [])

    # --- Item 2: product_review.py review_risk_context reclassify guard ---

    def test_remove_with_same_criterion_id_still_removes_risk(self):
        b1 = "5.1. Исполнитель ограничивает ответственность суммой вознаграждения за квартал."
        b2 = "5.2. Ограничение ответственности не распространяется на потребителей и случаи умысла."
        blocks = [
            {"id": "b001", "title": "5. Ответственность", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "title": "5. Исключение", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        result = self._base_result(blocks, b1, doc_type="terms", criterion_id="liability_intentional_excluded", category="liability")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "remove",
                            "suggested_criterion_id": "liability_intentional_excluded",
                            "evidence": b2,
                            "reason": "Ограничение прямо не действует для потребителей и умысла.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(result["risks"], [])
        self.assertEqual(result["context_reviews"][0]["decision"], "remove")

    def test_remove_with_same_category_criterion_still_removes_risk(self):
        b1 = "5.1. Платформа ограничивает ответственность суммой месячной подписки."
        b2 = "5.2. Ограничение ответственности не распространяется на потребителей."
        blocks = [
            {"id": "b001", "title": "5. Ответственность", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "title": "5. Исключение", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        result = self._base_result(blocks, b1, doc_type="terms", criterion_id="liability_intentional_excluded", category="liability")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "remove",
                            "suggested_criterion_id": "consumer_unfair_terms",
                            "evidence": b2,
                            "reason": "Потребители прямо выведены из-под ограничения.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(result["risks"], [])
        self.assertEqual(result["context_reviews"][0]["decision"], "remove")

    def test_remove_with_wrong_doc_type_criterion_still_removes_risk(self):
        b1 = "2.1. Оператор обрабатывает данные для доставки заказа и обратной связи."
        b2 = "2.2. Обработка осуществляется строго в объёме, указанном субъектом в форме заказа."
        blocks = [
            {"id": "b001", "title": "2. Цели", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "title": "2. Ограничение", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        result = self._base_result(blocks, b1, doc_type="consent", criterion_id="purpose_open_ended", category="purpose_and_scope")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "remove",
                            "suggested_criterion_id": "service_acceptance_trap",
                            "evidence": b2,
                            "reason": "Цель конкретизирована пунктом 2.2.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(result["risks"], [])
        self.assertEqual(result["context_reviews"][0]["decision"], "remove")

    def test_remove_with_other_category_matching_doc_type_reclassifies(self):
        b1 = "4.3. Услуги считаются принятыми автоматически через один рабочий день при отсутствии письменного отказа."
        b2 = "4.4. При наличии мотивированных возражений составляется протокол расхождений."
        blocks = [
            {"id": "b001", "title": "4. Приёмка", "start": 0, "end": len(b1), "text": b1},
            {"id": "b002", "title": "4. Возражения", "start": len(b1) + 1, "end": len(b1) + 1 + len(b2), "text": b2},
        ]
        result = self._base_result(
            blocks, b1, doc_type="service_contract",
            criterion_id="liability_intentional_excluded", category="liability",
        )

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "remove",
                            "suggested_criterion_id": "service_acceptance_trap",
                            "evidence": b2,
                            "reason": "Не относится к ответственности, но создаёт риск автоматической приёмки.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(len(result["risks"]), 1)
        self.assertEqual(result["risks"][0]["criterion_id"], "service_acceptance_trap")
        self.assertEqual(result["risks"][0]["category"], "acceptance_and_quality")
        self.assertEqual(result["risks"][0]["context_review"], "reclassified")

    def test_reclassify_ignores_criterion_for_other_doc_type_and_keeps_original(self):
        b1 = "2.1. Оператор вправе использовать данные для собственных проектов."
        blocks = [{"id": "b001", "title": "2. Цели", "start": 0, "end": len(b1), "text": b1}]
        result = self._base_result(blocks, b1, doc_type="consent", criterion_id="purpose_open_ended", category="purpose_and_scope")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "reclassify",
                            "suggested_criterion_id": "service_acceptance_trap",
                            "evidence": "",
                            "reason": "Некорректно предложен критерий другого типа документа.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(len(result["risks"]), 1)
        self.assertEqual(result["risks"][0]["criterion_id"], "purpose_open_ended")
        self.assertEqual(result["risks"][0]["context_review"], "keep")

    # --- Item 3: product_review.py ungrounded decision="conflict" ---

    def test_conflict_with_ungrounded_quote_keeps_risk_as_unconfirmed(self):
        b1 = "4.2. Платформа вправе передавать сведения о заказах внешним рекламным партнёрам."
        fabricated = "9.9. Платформа гарантирует абсолютную тайну и никогда не передаёт сведения партнёрам."
        blocks = [{"id": "b001", "title": "4. Данные", "start": 0, "end": len(b1), "text": b1}]
        result = self._base_result(blocks, b1, doc_type="privacy", criterion_id="third_parties_unrestricted", category="third_parties")

        def client(prompt, schema, **options):
            return (
                {
                    "reviews": [
                        {
                            "index": 0,
                            "decision": "conflict",
                            "evidence": fabricated,
                            "reason": "Предположительно противоречит другому пункту.",
                        }
                    ]
                },
                {},
            )

        pr.review_risk_context(result, client=client)
        self.assertEqual(len(result["risks"]), 1)
        kept = result["risks"][0]
        self.assertNotIn("related_clause_quote", kept)
        self.assertIn("не подтверждён", kept["context_note"])
        self.assertNotIn("противоречат друг другу", kept["context_note"])
        self.assertIs(result["context_reviews"][0]["related_clause_verified"], False)

        doc_text = visible(docx_exporter.export_annotated_docx(result))
        self.assertIn("не подтверждён", doc_text)
        self.assertNotIn("противоречат друг другу", doc_text)
        self.assertNotIn(fabricated, doc_text)

    def test_all_model_schemas_forbid_empty_enum_lists_and_empty_enum_strings(self):
        import risk_methodology as rm

        def walk(node, path, found):
            if isinstance(node, dict):
                if "enum" in node:
                    values = node["enum"]
                    found.append((path, values))
                    self.assertIsInstance(values, (list, tuple), f"{path}.enum must be list/tuple")
                    self.assertGreater(len(values), 0, f"{path}.enum must not be empty")
                    for item in values:
                        if isinstance(item, str):
                            self.assertTrue(item.strip(), f"{path}.enum contains empty string: {values!r}")
                for key, val in node.items():
                    walk(val, f"{path}.{key}", found)
            elif isinstance(node, (list, tuple)):
                for idx, val in enumerate(node):
                    walk(val, f"{path}[{idx}]", found)

        found = []
        visited = []
        for mod in (pr, pl, rm):
            for name, obj in sorted(vars(mod).items()):
                if name.isupper() and "SCHEMA" in name and isinstance(obj, dict):
                    visited.append(f"{mod.__name__}.{name}")
                    walk(obj, f"{mod.__name__}.{name}", found)
        self.assertIn("product_review._CONTEXT_SCHEMA", visited)
        self.assertGreater(len(found), 0)
        self.assertNotIn("", pr._FIELDS["suggested_criterion_id"]["enum"])
        self.assertNotIn("suggested_criterion_id", pr._CONTEXT_ITEM["required"])


if __name__ == "__main__":
    unittest.main()
