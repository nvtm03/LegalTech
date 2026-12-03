import json
import unittest

from pipeline import (
    CRITERION_IDS,
    METHODOLOGY_GROUP_SCHEMA,
    METHODOLOGY_SCHEMA,
    _propose_candidate_pairs,
    analyze_document,
    judge_stage_output,
    review_relations,
    semantic_blocks,
    split_blocks,
)
from risk_methodology import ALL_BLOCK_TYPES, BLOCK_TYPES_BY_DOC_TYPE, METHODOLOGY_VERSION, risk_instructions


class MethodologyV4Tests(unittest.TestCase):
    def test_v4_criteria_and_canonical_block_types(self):
        self.assertEqual(METHODOLOGY_VERSION, "risk-methodology-v4")
        self.assertIn("consumer_unfair_terms", CRITERION_IDS)
        self.assertEqual(
            set(METHODOLOGY_GROUP_SCHEMA["properties"]["groups"]["items"]["properties"]["block_type"]["enum"]),
            set(ALL_BLOCK_TYPES),
        )
        self.assertIn("operator_and_subject", BLOCK_TYPES_BY_DOC_TYPE["consent"])
        self.assertIn("retention_and_localization", BLOCK_TYPES_BY_DOC_TYPE["privacy"])
        self.assertIn("liability_and_warranties", BLOCK_TYPES_BY_DOC_TYPE["terms"])
        prompt = risk_instructions("terms")
        self.assertIn("consumer_unfair_terms", prompt)
        self.assertIn("30 calendar days", prompt)

    def test_judge_verdicts(self):
        self.assertEqual(judge_stage_output([], "risk_analysis")["verdict"], "CORRECT")
        self.assertEqual(
            judge_stage_output([{"code": "quote_too_fragmentary"}], "risk_analysis")["verdict"],
            "FIXABLE",
        )
        self.assertEqual(
            judge_stage_output([{"code": "relation_overlap"}], "relations")["verdict"],
            "FIXABLE",
        )
        self.assertEqual(
            judge_stage_output([{"code": "schema_invalid"}], "segmentation")["verdict"],
            "NONSENSE",
        )
        self.assertEqual(
            judge_stage_output([{"code": "segmentation_coverage"}], "segmentation")["verdict"],
            "NONSENSE",
        )

    def test_semantic_blocks_repairs_partition_with_block_type(self):
        text = "1. Общие положения.\nТекст раздела.\n\n2. Отзыв согласия.\nОтзыв в 30 дней."
        spans = split_blocks(text, sentences=True)
        self.assertGreaterEqual(len(spans), 2)
        calls = []
        judge_log = []

        def fake_client(prompt, schema, **kwargs):
            calls.append(kwargs.get("system", ""))
            blocks_in = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            if len(calls) == 1:
                # Gap: misses first span
                return {
                    "groups": [
                        {
                            "first_id": blocks_in[-1]["id"],
                            "last_id": blocks_in[-1]["id"],
                            "block_type": "withdrawal_procedure",
                            "title": "Отзыв согласия",
                        }
                    ]
                }, {"served_by": "fixture", "latency_s": 0.05}
            return {
                "groups": [
                    {
                        "first_id": blocks_in[0]["id"],
                        "last_id": blocks_in[-2]["id"],
                        "block_type": "operator_and_subject",
                        "title": "Общие положения",
                    },
                    {
                        "first_id": blocks_in[-1]["id"],
                        "last_id": blocks_in[-1]["id"],
                        "block_type": "withdrawal_procedure",
                        "title": "Отзыв согласия",
                    },
                ]
            }, {"served_by": "fixture", "latency_s": 0.05}

        groups, meta_calls = semantic_blocks(
            text,
            spans,
            doc_type="consent",
            include_block_type=True,
            max_repairs=1,
            client=fake_client,
            judge_log=judge_log,
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual([c["stage"] for c in meta_calls], ["segmentation", "segmentation_repair"])
        self.assertEqual([j["verdict"] for j in judge_log], ["NONSENSE", "CORRECT"])
        self.assertEqual(groups[0]["block_type"], "operator_and_subject")
        self.assertEqual(groups[1]["block_type"], "withdrawal_procedure")

    def test_deterministic_pair_proposal_catches_cross_references(self):
        blocks = [
            {
                "id": "b001",
                "title": "Изменение условий",
                "summary": "Изменения с правом отказа.",
                "text": "1.1. Оператор вправе менять условия. 1.2. Пользователь вправе отказаться по п. 4.1.4.",
            },
            {
                "id": "b002",
                "title": "Техническая поддержка",
                "summary": "График поддержки.",
                "text": "2.1. Поддержка работает ежедневно.",
            },
            {
                "id": "b003",
                "title": "Расторжение",
                "summary": "Штрафы и возврат.",
                "text": "4.1.4. При досрочном отказе по п. 1.2 остаток аванса удерживается в полном объёме.",
            },
        ]
        pairs = _propose_candidate_pairs(blocks, risk_block_ids={"b003"})
        pair_tuples = {tuple(sorted((p["left_id"], p["right_id"]))) for p in pairs}
        self.assertIn(("b001", "b003"), pair_tuples)

    def test_review_relations_repairs_and_quarantines_overlapping_edge(self):
        long_pad = "Дополнительное описание порядка предоставления облачной инфраструктуры. " * 90
        blocks = [
            {
                "id": "b001",
                "title": "Условия изменений",
                "summary": "Раздел об изменениях.",
                "text": f"1.1. Оператор вправе менять тарифы, за исключением уже оплаченных периодов. {long_pad}",
            },
            {
                "id": "b002",
                "title": "Расторжение",
                "summary": "Отказ по п. 1.1.",
                "text": "4.1.4. Пользователь может отказаться по п. 1.1 без удержаний. Отдельное правило о возврате в течение 10 дней.",
            },
        ]
        calls = []
        judge_log = []

        def fake_client(prompt, schema, **kwargs):
            calls.append(prompt)
            if "pairs" in schema["properties"]:
                return {"pairs": []}, {"served_by": "fixture", "latency_s": 0.05}
            # First relation call returns an overlapping edge inside b002; Fixer splits into non-overlapping clauses.
            if len(calls) == 2:
                return {
                    "relations": [
                        {
                            "left_id": "b002",
                            "right_id": "b002",
                            "kind": "exception",
                            "left_quote": "Пользователь может отказаться по п. 1.1 без удержаний",
                            "right_quote": "отказаться по п. 1.1 без удержаний. Отдельное правило",
                            "explanation": "Пересечение спанов.",
                        }
                    ]
                }, {"served_by": "fixture", "latency_s": 0.05}
            return {
                "relations": [
                    {
                        "left_id": "b001",
                        "right_id": "b002",
                        "kind": "dependency",
                        "left_quote": "Оператор вправе менять тарифы, за исключением уже оплаченных периодов.",
                        "right_quote": "Пользователь может отказаться по п. 1.1 без удержаний.",
                        "explanation": "Право отказа из п. 4.1.4 прямо ссылается на п. 1.1.",
                    }
                ]
            }, {"served_by": "fixture", "latency_s": 0.05}

        rels, rel_calls, meta = review_relations(
            blocks,
            client=fake_client,
            priority_block_ids={"b001"},
            deterministic_candidates=True,
            max_repairs=1,
            judge_log=judge_log,
        )
        self.assertEqual(meta["status"], "completed")
        self.assertEqual(meta["dropped_invalid_edges"], 0)
        self.assertEqual(len(rels), 1)
        self.assertEqual(rels[0]["left_id"], "b001")
        self.assertEqual(rels[0]["right_id"], "b002")
        self.assertEqual([j["verdict"] for j in judge_log], ["FIXABLE", "CORRECT"])
        self.assertEqual(rel_calls[-1]["stage"], "relations_repair")

    def test_analyze_document_v4_e2e_with_judge_summary(self):
        text = "1. Оператор вправе менять условия в Telegram немедленно.\n\n2. Отказ сопровождается удержанием остатка аванса."
        calls = 0

        def fake_client(prompt, schema, **kwargs):
            nonlocal calls
            calls += 1
            if "groups" in schema["properties"]:
                blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
                return {
                    "groups": [
                        {
                            "first_id": b["id"],
                            "last_id": b["id"],
                            "block_type": "changes_and_termination",
                            "title": "Условия изменения",
                        }
                        for b in blocks
                    ]
                }, {"served_by": "fixture", "latency_s": 0.05}
            if "relations" in schema["properties"]:
                return {"relations": []}, {"served_by": "fixture", "latency_s": 0.05}
            blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            return {
                "blocks": [{"id": b["id"], "title": b.get("semantic_title", "Блок"), "summary": "Кратко."} for b in blocks],
                "open_questions": [],
                "risks": [
                    {
                        "block_id": blocks[0]["id"],
                        "criterion_id": "changes_no_notice",
                        "category": "unilateral_changes",
                        "legal_source": "ГК РФ, ст. 310",
                        "decision_checks": {
                            "applies_to_block": True,
                            "explicit_adverse_trigger": True,
                            "not_mitigated_by_supplied_exception": True,
                            "context_sufficient": True,
                            "quote_includes_action_and_trigger": True,
                        },
                        "quote": blocks[0]["text"],
                        "severity": "high",
                        "reason": "Немедленное изменение через вторичный канал без уведомления.",
                        "suggestion": "Ввести уведомление за 15 дней.",
                        "related_block_ids": [blocks[-1]["id"]],
                    }
                ],
            }, {"served_by": "fixture", "latency_s": 0.05}

        res = analyze_document(
            text,
            "terms",
            variant="methodology",
            segmentation="semantic",
            check_relations=True,
            client=fake_client,
        )
        self.assertEqual(res["prompt_version"], "risk-methodology-v4")
        self.assertEqual(res["segmentation_version"], "semantic-typed-v2")
        self.assertEqual(res["blocks"][0]["block_type"], "changes_and_termination")
        self.assertTrue(all(j["verdict"] == "CORRECT" for j in res["verification_summary"]["judge_verdicts"]))
        self.assertEqual(len(res["risks"]), 1)
