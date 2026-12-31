"""Stage 4 tests: risk-methodology-v7, service_contract, auto-classifier, error codes, validators integration, block editor."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from model_client import ModelError, generate_json
from pipeline import (
    CATEGORIES,
    CRITERION_IDS,
    MAX_DOCUMENT_CHARS,
    _ensure_blocks_fit_budget,
    _extract_opposing_promise_sentences,
    _macro_chunk_source_blocks,
    _merge_subclauses_into_top_section,
    _propose_candidate_pairs,
    analyze_document,
    edit_block_and_recheck,
    locate_evidence,
    rewrite_block_safely,
    split_blocks,
)
from risk_methodology import (
    BLOCK_TYPES_BY_DOC_TYPE,
    METHODOLOGY_VERSION,
    classify_doc_type,
    criteria_for_doc_type,
    risk_instructions,
    segmentation_instructions,
)


class MethodologyV7Tests(unittest.TestCase):
    def test_v7_version_and_service_contract_taxonomy(self):
        self.assertEqual(METHODOLOGY_VERSION, "risk-methodology-v8")
        self.assertEqual(MAX_DOCUMENT_CHARS, 250_000)
        self.assertIn("service_contract", BLOCK_TYPES_BY_DOC_TYPE)
        self.assertEqual(len(BLOCK_TYPES_BY_DOC_TYPE["service_contract"]), 8)
        self.assertIn("unilateral_refusal_782", BLOCK_TYPES_BY_DOC_TYPE["service_contract"])
        self.assertIn("acceptance_procedure", BLOCK_TYPES_BY_DOC_TYPE["service_contract"])
        for cid in (
            "service_refusal_blocked_782",
            "service_acceptance_trap",
            "service_payment_penalty_imbalance",
            "requisites_or_postal_defect",
        ):
            self.assertIn(cid, CRITERION_IDS)
        self.assertIn("acceptance_and_quality", CATEGORIES)
        self.assertIn("payment_and_penalties", CATEGORIES)

        sc_criteria = {c["criterion_id"] for c in criteria_for_doc_type("service_contract")}
        self.assertIn("service_refusal_blocked_782", sc_criteria)
        self.assertIn("service_acceptance_trap", sc_criteria)
        self.assertIn("service_payment_penalty_imbalance", sc_criteria)
        self.assertIn("liability_intentional_excluded", sc_criteria)

        prompt = risk_instructions("service_contract")
        self.assertIn("service_refusal_blocked_782", prompt)
        self.assertIn("782", prompt)
        self.assertIn("720", prompt)
        seg = segmentation_instructions("consent")
        self.assertIn("4,500 chars", seg)

    def test_classify_doc_type_heuristics(self):
        consent = "Согласие на обработку персональных данных. Я, свободно, своей волей даю согласие ООО Тест на обработку ПДн согласно 152-ФЗ. Отзыв согласия возможен по email. Действует до отзыва."
        self.assertEqual(classify_doc_type(consent)["detected_doc_type"], "consent")

        privacy = "Политика конфиденциальности и обработки персональных данных. Мы используем cookie-файлы, обеспечиваем локализацию баз данных в РФ и защиту прав субъектов персональных данных."
        self.assertEqual(classify_doc_type(privacy)["detected_doc_type"], "privacy")

        terms = "Пользовательское соглашение сервиса. Акцепт соглашения означает регистрацию личного кабинета. Пользователь обязуется соблюдать правила платформы и не нарушать права на контент пользователя."
        self.assertEqual(classify_doc_type(terms)["detected_doc_type"], "terms")

        svc = "Договор-оферта возмездного оказания услуг. Исполнитель обязуется оказать услуги Заказчику. Порядок сдачи и приёмки оформляется Актом оказанных услуг. Стоимость услуг и фактически понесённые расходы по ст. 782 ГК РФ."
        self.assertEqual(classify_doc_type(svc)["detected_doc_type"], "service_contract")

    def test_locate_evidence_splits_not_found_and_ambiguous(self):
        block = {"id": "b001", "start": 10, "text": "Повтор фразы. Ещё один текст. Повтор фразы."}
        with self.assertRaises(ModelError) as cm_nf:
            locate_evidence(block, "Совсем другая строка")
        self.assertEqual(cm_nf.exception.error_code, "quote_not_found")

        with self.assertRaises(ModelError) as cm_amb:
            locate_evidence(block, "Повтор фразы")
        self.assertEqual(cm_amb.exception.error_code, "quote_ambiguous")
        self.assertIn("2 совпадений", str(cm_amb.exception))

        # PDF whitespace & soft hyphen bridging
        pdf_blk = {"id": "b002", "start": 0, "text": "Опера\u00adтор обязуется\nудалить данные\nв срок 30 дней."}
        ev = locate_evidence(pdf_blk, "Оператор обязуется удалить данные в срок 30 дней.", allow_pdf_whitespace=True)
        self.assertEqual(ev["quote_match"], "whitespace_restored")

    def test_hh_terms_fits_250k_and_macro_chunks(self):
        hh_path = Path("data/corpus/clean_v2/hh_terms.txt")
        if not hh_path.exists():
            self.skipTest("hh_terms.txt not available")
        text = hh_path.read_text(encoding="utf-8")
        self.assertGreater(len(text), 120_000)
        blocks = split_blocks(text, max_chars=2500)
        chunks = _macro_chunk_source_blocks(blocks)
        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual("".join(text.split()), "".join("".join(b["text"].split()) for b in blocks))

        # Oversized single synthetic block gets subdivided under UTF-8 JSON byte budget
        big_text = ("Абзац договора об оказании услуг. " * 40 + "\n\n") * 8
        oversized = [{"id": "b001", "start": 0, "end": len(big_text), "text": big_text, "semantic_title": "Большой раздел"}]
        fitted = _ensure_blocks_fit_budget(oversized, big_text, max_json_bytes=6000)
        self.assertGreater(len(fitted), 1)
        for fb in fitted:
            self.assertLessEqual(len(json.dumps([fb], ensure_ascii=False).encode()), 6500)
            self.assertEqual(big_text[fb["start"] : fb["end"]], fb["text"])

    def test_deterministic_validators_wired_and_inviolable_in_analyze_document(self):
        text = (
            "1. Оператор.\n"
            "ООО «Тест», адрес: 420500, Республика Татарстан, г. Иннополис, ул. Университетская, д. 7.\n\n"
            "2. Отзыв и трансграничная передача.\n"
            "Обращение на отзыв направляется по адресу: 1420500, Республика Татарстан, г. Иннополис, ул. Университетская, д. 7. "
            "Оператор рассматривает отзыв согласия в течение 45 календарных дней. "
            "Трансграничная передача осуществляется до либо после направления уведомления в Роскомнадзор."
        )

        def fake_client(prompt, schema, **kwargs):
            blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            return (
                {
                    "blocks": [{"id": b["id"], "title": "Раздел", "summary": "Описание раздела"} for b in blocks],
                    "open_questions": [],
                    "risks": [],
                },
                {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
            )

        res = analyze_document(
            text,
            "unknown",
            variant="methodology",
            segmentation="paragraphs",
            client=fake_client,
            check_relations=False,
            enable_llm_judge=False,
        )
        self.assertEqual(res["doc_type"], "unknown")
        self.assertEqual(res["detected_doc_type"], "consent")
        self.assertEqual(res["prompt_version"], "risk-methodology-v7")
        tool_risks = [r for r in res["risks"] if r.get("source") == "deterministic_tool"]
        crit_ids = {r["criterion_id"] for r in tool_risks}
        self.assertIn("requisites_or_postal_defect", crit_ids)
        self.assertIn("withdrawal_blocked_or_penalized", crit_ids)
        self.assertIn("cross_border_unbounded", crit_ids)
        for tr in tool_risks:
            self.assertEqual(text[tr["quote_start"] : tr["quote_end"]], tr["quote"])

    def test_cross_references_and_risk_anchors_prioritized(self):
        blocks = [
            {"id": "b001", "start": 0, "end": 80, "block_type": "parties_and_subject", "title": "Предмет", "summary": "", "text": "1. Предмет.\nЗаказчик вправе отказаться с учётом п. 3.1."},
            {"id": "b002", "start": 82, "end": 140, "block_type": "confidentiality_and_ip", "title": "Конф", "summary": "", "text": "2. Конфиденциальность.\nСтороны хранят тайну."},
            {"id": "b003", "start": 142, "end": 220, "block_type": "unilateral_refusal_782", "title": "Отказ", "summary": "", "text": "3.1. Отказ запрещён.\nАванс не возвращается."},
        ]
        risks = [{"block_id": "b003", "criterion_id": "service_refusal_blocked_782", "quote": "Аванс не возвращается."}]
        pairs = _propose_candidate_pairs(blocks, risks=risks, max_pairs=2, risk_anchored=True)
        self.assertTrue(pairs)
        self.assertEqual({pairs[0]["left_id"], pairs[0]["right_id"]}, {"b001", "b003"})

    def test_edit_block_and_rewrite_block_incremental_offsets(self):
        part1 = "1. Общие положения.\nОператор обеспечивает защиту данных.\n\n"
        part2 = "2. Отзыв.\nОператор рассматривает отзыв согласия в течение 45 календарных дней.\n\n"
        part3 = "3. Реквизиты.\nООО «Тест», ИНН 7707083893."
        full_text = part1 + part2 + part3
        b1_s, b1_e = 0, len(part1.rstrip())
        b2_s, b2_e = len(part1), len(part1) + len(part2.rstrip())
        b3_s, b3_e = len(part1) + len(part2), len(full_text)
        base_result = {
            "doc_type": "consent",
            "detected_doc_type": "consent",
            "input_origin": "text",
            "prompt_version": "risk-methodology-v7",
            "blocks": [
                {"id": "b001", "start": b1_s, "end": b1_e, "text": full_text[b1_s:b1_e], "title": "Общие", "summary": "s1"},
                {"id": "b002", "start": b2_s, "end": b2_e, "text": full_text[b2_s:b2_e], "title": "Отзыв", "summary": "s2"},
                {"id": "b003", "start": b3_s, "end": b3_e, "text": full_text[b3_s:b3_e], "title": "Реквизиты", "summary": "s3"},
            ],
            "risks": [
                {
                    "block_id": "b002",
                    "criterion_id": "withdrawal_blocked_or_penalized",
                    "category": "withdrawal",
                    "severity": "high",
                    "source": "deterministic_tool",
                    "quote": "45 календарных дней",
                    "quote_start": b2_s + full_text[b2_s:b2_e].find("45 календарных дней"),
                    "quote_end": b2_s + full_text[b2_s:b2_e].find("45 календарных дней") + len("45 календарных дней"),
                },
                {
                    "block_id": "b003",
                    "criterion_id": "other_drafting_risk",
                    "category": "other",
                    "severity": "low",
                    "source": "llm",
                    "quote": "ИНН 7707083893",
                    "quote_start": b3_s + full_text[b3_s:b3_e].find("ИНН 7707083893"),
                    "quote_end": b3_s + full_text[b3_s:b3_e].find("ИНН 7707083893") + len("ИНН 7707083893"),
                },
            ],
            "open_questions": [],
            "relations": [],
            "calls": [],
        }

        def fake_edit_client(prompt, schema, **kwargs):
            if "new_text" in schema.get("properties", {}):
                return (
                    {
                        "changes_summary": "Сокращён срок до 30 календарных дней (ч. 5 ст. 21 152-ФЗ).",
                        "new_text": "2. Отзыв.\nОператор рассматривает отзыв согласия в течение 30 календарных дней с даты получения.",
                    },
                    {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
                )
            if "relations" in schema.get("properties", {}):
                return {"relations": []}, {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01}
            return (
                {"blocks": [{"id": "b002", "title": "Отзыв (обн.)", "summary": "Срок 30 дней"}], "open_questions": [], "risks": []},
                {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
            )

        updated, new_full, entry, summary = rewrite_block_safely(
            base_result,
            full_text,
            "b002",
            client=fake_edit_client,
        )
        self.assertEqual(entry["risks_before"], 2)
        self.assertEqual(entry["risks_after"], 1)  # b002 deterministic 45-day risk cleared; b003 low risk kept
        self.assertIn("30 календарных дней", summary)
        # Verify shifted offset of b003 risk points exactly to "ИНН 7707083893"
        b3_risk = updated["risks"][0]
        self.assertEqual(new_full[b3_risk["quote_start"] : b3_risk["quote_end"]], "ИНН 7707083893")
        self.assertEqual(len(updated["edit_history"]), 1)

    def test_cross_provider_fallback_after_confirmed_router_failure(self):
        with patch.dict("os.environ", {"ROUTER_API_KEY": "r", "GEMINI_API_KEY": "g"}, clear=False):
            calls = []

            def fake_single(prompt, schema, *, provider, model, **kwargs):
                calls.append((provider, model))
                if provider == "router":
                    raise ModelError("Router завершил задачу отказом.", error_code="router_job_failed")
                return {"ok": True}, {"provider": "google", "model": model, "served_by": model, "latency_s": 0.1}

            with patch("model_client._call_single_model", side_effect=fake_single):
                parsed, meta = generate_json(
                    "test",
                    {"type": "object"},
                    provider="router",
                    model="gemini-3.1-flash-lite",
                    cross_provider_fallback=True,
                )
            self.assertEqual(parsed, {"ok": True})
            self.assertEqual(meta["served_by"], "google/gemini-3.1-flash-lite")
            self.assertEqual(calls, [("router", "gemini-3.1-flash-lite"), ("google", "gemini-3.1-flash-lite")])
            self.assertTrue(meta["fallback_trace"])

    def test_merge_subclauses_into_top_section(self):
        text = (
            "Преамбула документа.\n\n"
            "1. Общие положения.\nВводная.\n"
            "1.1. Подпункт один.\n"
            "2. Цели обработки.\nОсновной текст.\n"
            "2.1. Подпункт целей.\n"
            "3. Заключительные положения.\nФинал."
        )
        raw_parts = [
            "Преамбула документа.",
            "1. Общие положения.\nВводная.",
            "1.1. Подпункт один.",
            "2. Цели обработки.\nОсновной текст.",
            "2.1. Подпункт целей.",
            "3. Заключительные положения.\nФинал.",
        ]
        groups = []
        cursor = 0
        for i, p in enumerate(raw_parts, 1):
            s = text.index(p, cursor)
            e = s + len(p)
            cursor = e
            groups.append({"id": f"b{i:03}", "start": s, "end": e, "text": p, "source_ids": [f"s{i}"]})
        merged = _merge_subclauses_into_top_section(groups, text, max_json_bytes=9500)
        self.assertEqual(len(merged), 4)
        self.assertIn("1.1. Подпункт один.", merged[1]["text"])
        self.assertIn("2.1. Подпункт целей.", merged[2]["text"])

    def test_graceful_drop_ungrounded_risk_after_max_repairs(self):
        text = "1. Общие условия.\nОператор хранит данные для исполнения договора."

        def bad_quote_client(prompt, schema, **kwargs):
            blocks = json.loads(prompt.split("<document_blocks>\n")[1].split("\n</document_blocks>")[0])
            return (
                {
                    "blocks": [{"id": blocks[0]["id"], "title": "Условия", "summary": "Описание"}],
                    "open_questions": [],
                    "risks": [
                        {
                            "block_id": blocks[0]["id"],
                            "criterion_id": "retention_indefinite",
                            "category": "retention",
                            "legal_source": "152-ФЗ, ст. 5",
                            "decision_checks": {
                                "applies_to_block": True,
                                "explicit_adverse_trigger": True,
                                "not_mitigated_by_supplied_exception": True,
                                "context_sufficient": True,
                                "quote_includes_action_and_trigger": True,
                            },
                            "quote": "Совершенно выдуманная цитата которой нет в тексте",
                            "severity": "high",
                            "reason": "Тест",
                            "suggestion": "Тест",
                            "related_block_ids": [],
                        }
                    ],
                },
                {"provider": "google", "model": "gemini-3.1-flash-lite", "served_by": "gemini-3.1-flash-lite", "latency_s": 0.01},
            )

        res = analyze_document(
            text,
            "privacy",
            variant="methodology",
            segmentation="paragraphs",
            client=bad_quote_client,
            max_repairs=1,
            enable_llm_judge=False,
        )
        self.assertEqual(res["risks"], [])
        self.assertEqual(res["verification_summary"]["dropped_ungrounded_risks"], 1)

    def test_extract_opposing_promise_sentences(self):
        review_blocks = [
            {"id": "b001", "text": "Мы обрабатываем данные только для конкретных целей оказания сервиса. Контакты: info@example.ru."},
            {"id": "b002", "text": "Оператор вправе передавать данные любым партнёрам по закрытому внутреннему реестру."},
        ]
        anchors = [{"block_id": "b002", "category": "third_parties", "quote": "любым партнёрам"}]
        hints = _extract_opposing_promise_sentences(review_blocks, anchors)
        self.assertTrue(hints)
        self.assertEqual(hints[0]["block_id"], "b001")
        self.assertIn("только для конкретных целей", hints[0]["quote"])

    def test_truly_unseen_v1_frozen_sha256_and_zero_company_overlap(self):
        import hashlib

        root = Path(__file__).resolve().parent.parent
        tu_path = root / "data/evaluation/truly_unseen_v1.json"
        sha_path = root / "data/evaluation/truly_unseen_v1.sha256"
        expected_sha = sha_path.read_text(encoding="utf-8").strip().split()[0]
        actual_sha = hashlib.sha256(tu_path.read_bytes()).hexdigest()
        self.assertEqual(actual_sha, expected_sha)

        tu_cases = json.loads(tu_path.read_text(encoding="utf-8"))
        self.assertEqual(len(tu_cases), 44)
        tu_families = {c["family_id"].lower() for c in tu_cases}
        self.assertEqual(len(tu_families), 16)

        s3_manifest = json.loads((root / "data/corpus/clean/clean_manifest.json").read_text(encoding="utf-8"))
        s3_records = s3_manifest.get("records") or []
        s3_families = {(d.get("family_id") or d.get("company")).lower() for d in s3_records if d.get("family_id") or d.get("company")}
        dev_val = json.loads((root / "data/evaluation/stage4_dev_val.json").read_text(encoding="utf-8"))
        dev_families = {c["family_id"].lower() for c in dev_val}

        self.assertGreaterEqual(len(s3_families), 22)
        self.assertEqual(tu_families & s3_families, set())
        self.assertEqual(tu_families & dev_families, set())

    def test_block_edit_latency_separates_rewrite_from_recheck(self):
        from scripts.evaluate_stage4 import _edit_latencies

        calls = [{"stage": "relations", "latency_s": 1.15},
                 {"stage": "block_rewrite", "latency_s": 3.2},
                 {"stage": "risk_analysis", "latency_s": 0.9}]
        self.assertEqual(_edit_latencies(calls), (3.2, 2.05))
        self.assertEqual(_edit_latencies(calls + [{"stage": "relations"}]), (None, None))

    def test_stage4_report_is_self_contained_clean_and_accurate(self):
        import re
        from scripts.generate_stage4_report import build_report

        html = build_report()
        ext_urls = re.findall(r'(?:src|href)=["\'](https?://[^"\']+)["\']', html)
        self.assertEqual(ext_urls, [])
        for forbidden in ("router_job_id", "browser_subagent_id", "/Users/", "<td>None</td>", "<td>0.01 с</td>", "timeout 12/12"):
            self.assertNotIn(forbidden, html)
        for required in ("3/8 (37.5%)", "97.30%", "78.22%", "Результат по видам риска", "table-wrap", "Методика прошлого этапа", "53.33%", "7.32%"):
            self.assertIn(required, html)

    def test_stage4_experiment_table_and_sources(self):
        import re
        from scripts import generate_stage4_report as report
        html = report.build_report()
        self.assertEqual(re.search(r"<h2[^>]*>(.*?)</h2>", html)[1], "Что пробовали и что получилось")
        for value in ("сработало", "частично", "не сработало"):
            self.assertIn(f'data-status="{value}"', html)
        visible = re.sub(r"(?s)<(style|script).*?</\1>", "", html[:html.index('id="sources"')])
        self.assertEqual(re.findall(r"\bv\d+\b|v\d_|\w+_(?:consent|terms|privacy)\b|checklist_given", visible), [])
        for word in ("196006", "монотонн", "соседних блоках", "сбоев", "таймаут", "независимая постатейная",
                     "все значения рассчитаны", "localstorage", "http 429", "ошибки api"):
            self.assertNotIn(word, html.lower())

    def test_report_reads_metrics_from_json_on_each_build(self):
        from unittest.mock import patch
        from scripts import generate_stage4_report as report
        read = Path.read_text

        def changed(path, *args, **kwargs):
            raw = read(path, *args, **kwargs)
            if path.name == "segmentation-eval-v4.json":
                data = json.loads(raw)
                data["summary"]["macro_semantic_boundary_f1"] = 0.6123
                return json.dumps(data)
            return raw

        with patch.object(Path, "read_text", changed):
            html = report.build_report()
        self.assertIn("61.23%", html)
        self.assertNotIn("72.10%", html)

    def test_report_distinguishes_replayed_graph_from_fixed_model_edges(self):
        from scripts import generate_stage4_report as report

        load = report.load

        def changed(name, *args):
            data = load(name, *args)
            if name == "bad-full-docs-e2e-v4":
                data["comparison"]["replay"]["summary_all_v2"]["target_contradiction_f1"] = 0.2713
            if name == "clean-real-full-docs-e2e-v5":
                data["docs"][2]["post_t01"]["replay"]["contradictions_count"] = 101
            return data

        with patch.object(report, "load", changed):
            html = report.build_report()
        self.assertTrue("27.13%" in html)
        self.assertTrue("0 → 17 → 106" in html)
        self.assertIn("12.50%", html)

    def test_dockerfile_copies_stage4_modules_and_report(self):
        root = Path(__file__).resolve().parent.parent
        dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
        copy_lines = [line for line in dockerfile.splitlines() if line.strip().startswith("COPY ")]
        joined = "\n".join(copy_lines)
        for required in ("validators.py", "docx_exporter.py", "reports/LegalTech-stage4.html"):
            self.assertIn(required, joined)
        dockerignore = (root / ".dockerignore").read_text(encoding="utf-8")
        for required in ("!validators.py", "!docx_exporter.py", "!reports/LegalTech-stage4.html"):
            self.assertIn(required, dockerignore)

    def test_edit_block_rejects_total_document_above_max_chars(self):
        part1 = "1. Раздел.\n" + ("А" * 1000) + "\n\n"
        part2 = "2. Раздел.\nКороткий блок."
        full_text = part1 + part2
        base_res = {
            "doc_type": "service_contract",
            "detected_doc_type": "service_contract",
            "blocks": [
                {"id": "b001", "start": 0, "end": len(part1.rstrip()), "text": part1.rstrip(), "title": "1", "summary": ""},
                {"id": "b002", "start": len(part1), "end": len(full_text), "text": part2, "title": "2", "summary": ""},
            ],
            "risks": [],
            "open_questions": [],
            "relations": [],
        }
        with self.assertRaises(ValueError):
            edit_block_and_recheck(
                base_res,
                full_text,
                "b002",
                "Б" * (MAX_DOCUMENT_CHARS - 500),
                client=lambda *a, **kw: None,
            )


if __name__ == "__main__":
    unittest.main()
