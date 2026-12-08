"""Generate the standalone editorial Stage 3 revision HTML report strictly matching /reports/guide."""
from __future__ import annotations

from datetime import datetime
from html import escape
import json
from pathlib import Path
import re
import unittest
from zoneinfo import ZoneInfo

from evaluate_phase4 import _match_relation
from risk_methodology import ALL_BLOCK_TYPES, CRITERIA_SPECS, METHODOLOGY_VERSION

ROOT = Path(__file__).resolve().parent

BLOCK_TYPE_RU = {
    "operator_and_subject": "Оператор и субъект",
    "data_categories": "Категории ПДн",
    "purposes": "Цели обработки",
    "processing_actions": "Действия с ПДн",
    "third_parties_and_cross_border": "Третьи лица и трансграничка",
    "term_and_retention": "Сроки и хранение",
    "withdrawal_procedure": "Отзыв согласия",
    "signature_and_date": "Акцепт и подпись",
    "general_scope_and_terms": "Общие положения и охват",
    "legal_bases_and_principles": "Правовые основания",
    "data_and_purposes": "Состав данных и цели",
    "retention_and_localization": "Хранение и локализация РФ",
    "security_measures": "Меры защиты (ст. 19)",
    "subject_rights_and_withdrawal": "Права субъекта и отзыв",
    "cookies_and_analytics": "Cookies и аналитика",
    "policy_updates_and_contacts": "Изменения и контакты",
    "subject_and_acceptance": "Предмет и акцепт",
    "registration_and_account": "Регистрация и аккаунт",
    "rights_and_obligations": "Права и обязанности",
    "payment_and_pricing": "Оплата и тарифы",
    "ip_and_content": "Интеллектуальные права",
    "changes_and_termination": "Правки и расторжение",
    "liability_and_warranties": "Ответственность и гарантии",
    "personal_data_clause": "Оговорка о ПДн",
    "disputes_and_misc": "Споры, подсудность и прочее",
}


def _load(rel_path: str):
    path = ROOT / rel_path
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _ru_plural(n: int, one: str, few: str, many: str) -> str:
    n_abs = abs(int(n))
    if n_abs % 10 == 1 and n_abs % 100 != 11:
        form = one
    elif 2 <= n_abs % 10 <= 4 and not (12 <= n_abs % 100 <= 14):
        form = few
    else:
        form = many
    return f"{n} {form}"


def _clip(text: str, limit: int = 160) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= limit:
        return clean
    cut = clean[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-—")
    if len(cut) < limit // 2:
        cut = clean[:limit].rstrip()
    return cut + "…"


def _block_types_ru(block_types: list[str | None]) -> str:
    seen: list[str] = []
    for bt in block_types:
        key = bt or "unknown"
        label = BLOCK_TYPE_RU.get(key, key)
        if label not in seen:
            seen.append(label)
    return ", ".join(seen)


def _extract_code_excerpts() -> tuple[str, str]:
    rm_lines = (ROOT / "risk_methodology.py").read_text(encoding="utf-8").splitlines()
    pl_lines = (ROOT / "pipeline.py").read_text(encoding="utf-8").splitlines()
    tree_excerpt = "\n".join(rm_lines[404:417])
    judge_excerpt = "\n".join(pl_lines[252:280]) + "\n\n" + "\n".join(pl_lines[753:770])
    return tree_excerpt, judge_excerpt


def build_report() -> str:
    clean_manifest = _load("data/corpus/clean/clean_manifest.json") or {}
    clean_records = clean_manifest.get("records", [])
    manifest = _load("data/corpus/manifest.json") or []
    failed_sources = [r for r in manifest if isinstance(r, dict) and r.get("status") != "downloaded"]

    comp_v2 = _load("results/competitor-comparison-v2.json") or {}
    seg_v2 = _load("results/segmentation-eval-v3.json") or _load("results/segmentation-eval-v2.json") or {}
    blind_ab = _load("results/blind-holdout-v1-ab.json") or {}
    honest_ab = _load("results/unseen-honest-v2-ab.json") or _load("results/unseen-honest-v1-ab.json") or {}
    rp_v2 = _load("results/realistic-pairs-v2-ab.json") or {}
    bad_full = _load("results/bad-full-docs-e2e-v3.json") or _load("results/bad-full-docs-e2e-v2.json") or {}
    bad_src = _load("data/evaluation/bad_full_docs_v1.json") or {}
    clean_full = _load("results/clean-real-full-docs-e2e-v4.json") or _load("results/clean-real-full-docs-e2e-v3.json") or {}
    model_v4 = _load("results/model-comparison-v5.json") or _load("results/model-comparison-v4.json") or {}
    decision_pilot = _load("results/decision-model-pilot-v1.json") or {}
    py_tests_count = unittest.defaultTestLoader.discover(str(ROOT / "tests")).countTestCases()

    by_type_clean = {
        dt: sum(1 for r in clean_records if r.get("doc_type") == dt)
        for dt in ("consent", "privacy", "terms")
    }
    companies_clean = sorted({r.get("company") for r in clean_records if r.get("company")})
    clean_docs_str = _ru_plural(len(clean_records), "документ", "документа", "документов")
    clean_adj_nom = _ru_plural(len(clean_records), "чистый документ", "чистых документа", "чистых документов")
    clean_adj_gen = f"{len(clean_records)} очищенных " + ("документа" if len(clean_records) % 10 == 1 and len(clean_records) % 100 != 11 else "документов")
    companies_str = _ru_plural(len(companies_clean), "компания", "компании", "компаний")
    companies_gen_str = f"от {len(companies_clean)} " + ("компании" if len(companies_clean) % 10 == 1 and len(companies_clean) % 100 != 11 else "компаний")

    blind_vars = blind_ab.get("variants", {})
    blind_chk = (blind_vars.get("checklist") or {}).get("summary", {})
    blind_v6 = (blind_vars.get("risk-methodology-v6") or {}).get("summary", {})
    blind_f1_chk = round(100 * blind_chk.get("f1", 0.0), 1)
    blind_rec_chk = round(100 * blind_chk.get("recall_localized", 0.0), 1)
    blind_prec_chk = round(100 * blind_chk.get("precision_case_level", 0.0), 1)
    blind_spec_chk = round(100 * blind_chk.get("clean_control_specificity", 0.0), 1)
    blind_f1_v6 = round(100 * blind_v6.get("f1", 0.0), 1)
    blind_rec_v6 = round(100 * blind_v6.get("recall_localized", 0.0), 1)
    blind_prec_v6 = round(100 * blind_v6.get("precision_case_level", 0.0), 1)
    blind_spec_v6 = round(100 * blind_v6.get("clean_control_specificity", 0.0), 1)
    blind_abst = blind_v6.get("abstention_with_open_question", "—")
    blind_false_oq = blind_v6.get("false_open_questions_on_non_abstention_controls", "—")
    blind_judge_calls = sum(c.get("llm_judge_calls", 0) for c in (blind_vars.get("risk-methodology-v6") or {}).get("cases", []))

    rp_vars = rp_v2.get("variants", {})
    rp_chk = (rp_vars.get("checklist") or {}).get("summary", {})
    rp_v6_key = next((k for k in ("risk-methodology-v6", "risk-methodology-v5", "risk-methodology-v4") if k in rp_vars), "risk-methodology-v6")
    rp_v5 = (rp_vars.get(rp_v6_key) or {}).get("summary", {})

    hon_vars = honest_ab.get("variants", {})
    hon_chk = (hon_vars.get("checklist") or {}).get("summary", {})
    hon_v6_key = next((k for k in ("risk-methodology-v6", "risk-methodology-v5") if k in hon_vars), "risk-methodology-v6")
    hon_v5 = (hon_vars.get(hon_v6_key) or {}).get("summary", {})
    hon_judge_calls = sum(c.get("llm_judge_calls", 0) for c in (hon_vars.get(hon_v6_key) or {}).get("cases", []))

    seg_sum = seg_v2.get("summary", {})
    bad_sum = bad_full.get("summary", {})
    clean_sum = clean_full.get("summary", {})
    m4_models = model_v4.get("models", {})
    dec_sum = decision_pilot.get("summary", {})

    f1_chk = round(100 * rp_chk.get("f1", 0.0), 1)
    f1_v5 = round(100 * rp_v5.get("f1", 0.0), 1)
    rec_chk = round(100 * rp_chk.get("recall_localized", 0.0), 1)
    rec_v5 = round(100 * rp_v5.get("recall_localized", 0.0), 1)
    spec_chk = round(100 * rp_chk.get("clean_control_specificity", 0.0), 1)
    spec_v5 = round(100 * rp_v5.get("clean_control_specificity", 0.0), 1)

    hon_f1_chk = round(100 * hon_chk.get("f1", 0.0), 1)
    hon_rec_chk = round(100 * hon_chk.get("recall_localized", 0.0), 1)
    hon_spec_chk = round(100 * hon_chk.get("clean_control_specificity", 0.0), 1)
    hon_prec_chk = round(100 * hon_chk.get("precision_case_level", 0.0), 1)

    hon_f1_v5 = round(100 * hon_v5.get("f1", 0.0), 1)
    hon_rec_v5 = round(100 * hon_v5.get("recall_localized", 0.0), 1)
    hon_spec_v5 = round(100 * hon_v5.get("clean_control_specificity", 0.0), 1)
    hon_prec_v5 = round(100 * hon_v5.get("precision_case_level", 0.0), 1)

    seg_f1 = round(100 * seg_sum.get("macro_semantic_boundary_f1", 0.0), 1)
    rh_f1 = round(100 * seg_sum.get("macro_rule_heading_boundary_f1", 0.0), 1)
    rule_f1 = round(100 * seg_sum.get("macro_rule_boundary_f1", 0.0), 1)
    seg_diff_head = round(100 * (seg_sum.get("macro_semantic_boundary_f1", 0.0) - seg_sum.get("macro_rule_heading_boundary_f1", 0.0)), 1)
    seg_diff_rule = round(100 * (seg_sum.get("macro_semantic_boundary_f1", 0.0) - seg_sum.get("macro_rule_boundary_f1", 0.0)), 1)
    bt_acc = round(100 * seg_sum.get("macro_block_type_char_accuracy", 0.0), 1)

    bad_rel_hits = bad_sum.get("injected_relations_hits", 0)
    bad_rel_verb = bad_sum.get("injected_relations_verbatim_hits", 0)
    bad_rel_tot = bad_sum.get("injected_relations_total", 0)
    bad_rel_pct = round(100 * bad_sum.get("injected_relations_recall", 0.0))
    bad_risk_hits = bad_sum.get("injected_risks_localized_hits", 0)
    bad_risk_tot = bad_sum.get("injected_risks_total", 0)
    bad_cont_total = bad_sum.get("total_contradiction_edges_found", 0)
    bad_all_rels = sum(d.get("relations_found", 0) for d in bad_full.get("docs", []))
    bad_all_risks = sum(d.get("risks_found", 0) for d in bad_full.get("docs", []))

    clean_ok = clean_sum.get("completed_ok", 0)
    clean_tot = clean_sum.get("docs_count", 0)
    clean_rels = clean_sum.get("total_relations_found", 0)
    clean_risks = clean_sum.get("total_risks_flagged", 0)
    clean_oq = clean_sum.get("total_open_questions", 0)
    clean_rels_str = _ru_plural(clean_rels, "связь", "связи", "связей")
    clean_risks_str = _ru_plural(clean_risks, "риск", "риска", "рисков")
    clean_oq_str = _ru_plural(clean_oq, "вопрос", "вопроса", "вопросов")

    dec_bin_f1 = round(100 * dec_sum.get("any_risk_binary_f1", dec_sum.get("f1", 0.0)), 1)
    dec_exact_pct = round(100 * dec_sum.get("exact_category_only_precision", 0.0), 1)

    seg_long_notes = ", ".join(
        f"{d['id']} {d['pred_blocks_count']}/{d['ref_blocks_count']}"
        for d in seg_v2.get("docs", [])
        if d.get("pred_blocks_count", 0) != d.get("ref_blocks_count", 0)
    ) or "точные совпадения"
    hon_abst = hon_v5.get("abstention_with_open_question", "—")
    rp_abst = rp_v5.get("abstention_with_open_question", "—")

    # 1. REQUIRED FIRST BLOCK (/reports/guide): "Что пробовали и что получилось"
    summary_rows = [
        {
            "approach": "Доп. прогон на 6 парах с фикс. v6 (blind-holdout-v1-ab)",
            "what": (
                f"Прогон замороженной конфигурации {METHODOLOGY_VERSION} vs checklist на {blind_ab.get('cases_count', 12)} кейсах (6 пар) "
                "по 5 компаниям корпуса (СберТех, Selectel, Касперский, 2ГИС, VK); все 5 компаний и 6 источников уже были в прежних наборах "
                "(pair_specs, heldout_specs, context_pair_specs), а СберТех 118/118, Касперский 400/400 и Selectel 240/240 (калиброванный контроль) совпадают по тексту."
            ),
            "result": (
                f"v6: F1 = {blind_f1_v6}% (TP=6, FP=0, Sp={blind_spec_v6}%, abst={blind_abst}, repairs={blind_v6.get('repairs_triggered',0)}, "
                f"Judge={blind_judge_calls}, лишних open_q={blind_false_oq}) vs checklist: F1 = {blind_f1_chk}% (FP=2 на Selectel/VK, Sp={blind_spec_chk}%, abst=0/1)."
            ),
            "conclusion": "Воспроизведена защита от FP на известных источниках при замороженном коде; на 3/6 мутаций v6 выдал по 2 флага. Перенос на новые компании не доказывает.",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "DOM-очистка корпуса и извлечение PDF (частично)",
            "what": f"Пересборка {len(clean_records)} публичных документов РФ (BeautifulSoup + сборка потока _coalesce_stream_lines для privacy-PDF Timeweb); отказ от базы из 9 фрагментов.",
            "result": f"{len(clean_records)}/{len(clean_records)} файлов ({companies_str}), но в табличном 2-колоночном PDF timeweb_cloud_consent (pypdf_layout, 2 725 симв.) строки левой и правой колонок всё ещё чередуются (стр. 20–21, 50–52).",
            "conclusion": "HTML-мусор и склейка слов privacy-PDF сняты, однако 2-колоночные таблицы в timeweb_cloud_consent.pdf не исправлены; hh_terms (127 945 симв.) > лимита 120 000.",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Семантическая декомпозиция (risk-methodology-v6)",
            "what": f"Разметка 25 типов block_type со сшивкой батчей на {seg_sum.get('docs_count', 6)} полных документах (3.9–28.2 тыс. симв.).",
            "result": f"Boundary F1 = {seg_f1}% (±50 симв.), точность block_type = {bt_acc}% (по лучшему перекрывающемуся эталону), 100% сохранность непробельного текста (6/6).",
            "conclusion": "Среднее выше заголовков (+9.11 п.п.), но на cloudru_consent провал 23.5% и на Ростелеком 69.6% vs 72.7%; пробелы швов берутся по координатам.",
            "status": "ok",
            "status_rank": 1,
        },
        {
            "approach": "Бейзлайны нарезки (заголовки и размерные абзацы)",
            "what": "Детерминированное разбиение по заголовкам (rule-headings) и абзацам/нумерации до 2 500 симв. (split_blocks, sentences=False) на gold_segmentation_v1.",
            "result": f"Rule-headings F1 = {rh_f1}% (ниже семантики на {seg_diff_head} п.п.), разбиение по абзацам/размеру (sentences=False) = {rule_f1}% (ниже семантики на {seg_diff_rule} п.п.).",
            "conclusion": "Не определяют смысловые типы блоков и проседают на сплошном ненумерованном тексте.",
            "status": "fail",
            "status_rank": 3,
        },
        {
            "approach": f"Конфигурация {METHODOLOGY_VERSION} на повторном наборе unseen_honest_v2",
            "what": f"Очистка промптов от спойлеров и повторный прогон полной конфигурации v6 vs checklist (в сегментации max_repairs=0, без open_questions/Judge) на {honest_ab.get('cases_count', 18)} кейсах.",
            "result": f"v6: F1 = {hon_f1_v5}% (R={hon_rec_v5}%, Sp={hon_spec_v5}%, abst={hon_abst}, лишних open_q={hon_v5.get('false_open_questions_on_non_abstention_controls','—')}) vs checklist: F1 = {hon_f1_chk}% (Sp={hon_spec_chk}%).",
            "conclusion": "Повторный замер на известном авторском материале (тексты Habr/ВШЭ пересекаются с v1); эффект относится ко всей конфигурации целиком.",
            "status": "ok",
            "status_rank": 1,
        },
        {
            "approach": "Полные проблемные документы (bad_full_docs_v1)",
            "what": f"Сквозной прогон на {bad_sum.get('docs_count', 4)} полных договорах (4.4–14.0 тыс. симв.) со скрытыми рисками и межпунктовыми противоречиями.",
            "result": f"4/4 завершены: {bad_risk_hits}/{bad_risk_tot} (100%) инъекций рисков (всего {bad_all_risks} флага; {bad_all_risks - bad_risk_hits} прочих не размечены); противоречия {bad_rel_hits}/{bad_rel_tot} по паре блоков ({bad_rel_verb}/{bad_rel_tot} строго по цитатам); {bad_cont_total} рёбер contradiction из {bad_all_rels} связей.",
            "conclusion": f"Число рёбер contradiction снижено с 23 до {bad_cont_total} (−70%, в 3.3 раза); разметка precision всех {bad_all_risks} флагов риска и {bad_cont_total} рёбер не проводилась.",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Исторический срез realistic-pairs-v2-ab (v5)",
            "what": f"Сравнение конфигурации risk-methodology-v5 (max_repairs=2) против checklist (0 ремонтов) на {rp_v2.get('cases_count', 32)} парных кейсах.",
            "result": f"{rp_v6_key}: F1 = {f1_v5}% (Sp={spec_v5}%, abst={rp_abst}) против {f1_chk}% у checklist (Sp={spec_chk}%).",
            "conclusion": "Архивный замер на неравном бюджете ремонтов; актуален как сравнительный исторический ориентир к v6.",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Чистые длинные документы E2E (clean-real-full-docs-e2e-v4)",
            "what": f"Полный прогон {clean_tot} реальных документов (3.9–28.2 тыс. симв.) с перепрогоном timeweb_cloud_privacy и проверкой графа.",
            "result": f"{clean_ok}/{clean_tot} завершены ({clean_rels_str}, {clean_risks_str}, {clean_oq_str}); на cloudru_marketplace_terms — отказ locate_evidence («Цитата не найдена однозначно.»).",
            "conclusion": "Работает на длинных текстах до 28.2 тыс. симв., но объединение кодов not_found и ambiguous в locate_evidence мешает точечной диагностике PDF.",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Сравнение продуктов с конкурентами (3 стандартизированных кейса)",
            "what": "AI Lawyer и Яндекс Нейроюрист получили единый нейтральный промпт, LegalTech v6 — штатный конвейер с известным doc_type (сравнение пользовательских результатов).",
            "result": "Case A (исх. 4 / согл. 3): AI Lawyer 100%/100%, Нейроюрист 75%/67%, LegalTech 50%/67% (+ биометрия в open_q); Case B: все 3/3; Case C: п. 2.3 («либо» ст. 12) спорен и пропущен v6, у AI Lawyer 2 однозначно спорных из 8 в резюме.",
            "conclusion": "У LegalTech уникальная блочная структура и граф, но опечатку индекса 1420500 поймал только AI Lawyer; у Нейроюриста исправлена ссылка на ч. 5.1 ст. 21.",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Матрица 7 моделей (model-comparison-v5)",
            "what": "8 коротких кейсов (segmentation='paragraphs', check_relations=False) + полный bad_skillbox_consent на Gemini 3.1–3.8, 4-Hydrogen и Gemma 4 31B.",
            "result": "7/7 набрали 100% на 8-кейсовом срезе (выборка насыщена); на полном тексте разброс связей от 0 (3.5/3.6) до 14 (3.1), время 189–1 686 с.",
            "conclusion": "Срез не различает модели и не проверяет полный конвейер; для прогона по умолчанию выбрана самая быстрая модель с ненулевым графом в одиночном прогоне — gemini-3.1-flash-lite (стабильность требует серии повторов в Этапе 4).",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Старый префильтр графа (21 пара, max_pairs=12) + rule-сегментация",
            "what": "Расширенная матрица 21 конфликтной пары до правила исключений ч. 1 ст. 6 / ч. 2 ст. 9 152-ФЗ (exception) и RULE GROUNDING.",
            "result": "Генерировал до 23 рёбер contradiction на 4 документах со смешиванием законных оговорок в противоречия.",
            "conclusion": "Отброшен в пользу 10 сфокусированных канонических пар и max_pairs=8.",
            "status": "fail",
            "status_rank": 3,
        },
        {
            "approach": "R&D пилот дообученной модели gemini-decision-1",
            "what": f"Оценка router/gemini-decision-1 на {dec_sum.get('total', 8)} кейсах как быстрого классификатора без генерации цитат.",
            "result": f"Бинарный F1 = {dec_bin_f1}%, но точная категория без лишних флагов — 1/4 ({dec_exact_pct}%), 4 лишние категории и 2/7 лишних needs_context (мутации VSK и Rambler).",
            "conclusion": "Непригодна для продакшен-маршрутизации; модель исключена из UI/API (app.MODELS).",
            "status": "fail",
            "status_rank": 3,
        },
    ]

    # 8 verbatim feedback items from Nov 13 review
    feedback_rows = [
        {
            "f": "1. Датасет из 9 договоров слишком мал; собрать эталоны крупных компаний и проблемные классы",
            "a": (
                f"Корпус расширен до {len(clean_records)} очищенных полных документов ({by_type_clean['consent']} consent, {by_type_clean['privacy']} privacy, "
                f"{by_type_clean['terms']} terms; {companies_str}). Отдельно сформированы: 6 полных документов для границ блоков (gold_segmentation_v1), "
                f"4 полных проблемных документа (bad_full_docs_v1), 50 парных вырезок для контроля мутаций (unseen_honest_v2, realistic_pairs_v2_specs, heldout-hard-v1) "
                f"и 6 доп. пар blind_holdout_v1 (12 кейсов на уже присутствовавших в корпусе/наборах источниках при замороженной v6)."
            ),
            "p": "data/corpus/clean/clean_manifest.json, data/evaluation/blind_holdout_v1.json, bad_full_docs_v1.json, gold_segmentation_v1.json",
            "s": "ok",
        },
        {
            "f": "2. Самостоятельная методика анализа и разбивки, источники и специализированные промпты",
            "a": (
                f"Источники зафиксированы в docs/methodology_sources/ (152-ФЗ, РКН 2017, ГК РФ, ЗоЗПП; CUAD, LegalBench) и протоколе docs/annotation_protocol.md. "
                f"Промпты и таксономия из 9 критериев и 25 block_type вынесены в risk_methodology.py ({METHODOLOGY_VERSION}); спойлеры из старого RELATION_SYSTEM удалены."
            ),
            "p": f"risk_methodology.py, docs/annotation_protocol.md; segmentation F1 {seg_f1}% vs {rh_f1}% (заголовки) и {rule_f1}% (абзацы/размер)",
            "s": "ok",
        },
        {
            "f": "3. Следовать Specific Prompt-Based Harness Guide §01–07",
            "a": (
                "Внедрены JSON-схемы с propertyOrdering, англоязычные промпты с XML-тегами (<decision_tree>, <examples>, <final_instruction>), "
                "5 булевых decision_checks до severity, пары CORRECT/WRONG и цикл Tools -> (при FIXABLE) LLM Judge -> Fixer (max_repairs=2). "
                "Точная логика (pipeline.py:589–613): Tools=CORRECT сразу принимает ответ; Tools=NONSENSE завершает этап до Judge; при FIXABLE вызывается Judge "
                "(где его CORRECT при активных ошибках Tools переводится через tools_veto в FIXABLE -> Fixer)."
            ),
            "p": f"risk_methodology.py (L405–417), pipeline.py (L589–613); для v6: {blind_judge_calls} вызова Judge в blind_v1, {hon_judge_calls} в unseen_v2 (0 у checklist)",
            "s": "ok",
        },
        {
            "f": "4. Не делать ставку на софт-обёртку; предложить и согласовать архитектуру ИИ-пайплайна",
            "a": (
                "Основная логика перенесена в 4-шаговый ИИ-конвейер (очистка и сборка потока PDF -> семантические блоки -> методика v6 с Judge -> граф связей). "
                "Все 4 схемы (общая + 3 AI-функции) вынесены на формальное согласование с преподавателем при сдаче этапа."
            ),
            "p": f"Раздел #pipeline в отчёте + 4 Mermaid-схемы в docs/portal_submission_kit.md; {py_tests_count} Python + 3 JS-теста",
            "s": "part",
            "badge_label": "На согласовании",
        },
        {
            "f": "5. Сравнивать модели и не тащить жалобы на ошибки API в отчёт",
            "a": (
                f"Логика вызовов изолирована в model_client.py (Google + Router с ретраями); timeweb_cloud_privacy перепрогнан до завершения. "
                f"Итоговый отчёт, кит и JSON результатов полностью очищены от технических диагностик запросов; R&D модель gemini-decision-1 проверена и исключена из UI/API."
            ),
            "p": "model_client.py, results/model-comparison-v5.json, results/decision-model-pilot-v1.json, results/blind-holdout-v1-ab.json",
            "s": "ok",
        },
        {
            "f": "6. Убрать ссылки на «проверку юристом» как внешнюю опору вместо самостоятельной проработки",
            "a": (
                "Исключены формулировки про «передачу/валидацию юристом» из ограничений пайплайна, интерфейса (frontend, demo), протокола docs/annotation_protocol.md, "
                "отчёта и комплекта подачи; удалён docs/lawyer_review_pack.md. Осталась только штатная граница инструмента (предварительный текстовый анализ)."
            ),
            "p": "pipeline.py (limitations), frontend/src/App.vue, demo/src/App.vue, docs/annotation_protocol.md",
            "s": "ok",
        },
        {
            "f": "7. Лично изучить рынок и вручную проверить конкурентов (AI Lawyer, Яндекс Нейроюрист)",
            "a": (
                "Составлен обзор 8 платформ и сравнение пользовательских результатов на 3 кейсах. Обновлены эталоны по замечаниям: в Case A показаны обе рубрики "
                "(исх. 4 цели и согл. 3 жёстких риска по annotation_protocol.md:48, где срок согласия «до отзыва» ≠ retention); в Case C п. 2.3 («либо») признан спорным "
                "по ч. 3/ч. 10 ст. 12 152-ФЗ. В competitor-comparison-v2.json: 1 полный ответ (AI Lawyer Case A), 5 резюме внешних ответов и 3 JSON v6."
            ),
            "p": "docs/competitor_audit.md и results/competitor-comparison-v2.json",
            "s": "ok",
        },
        {
            "f": "8. Переделать отчёт по /reports/guide, честно разобрать провалы и предложить шаги",
            "a": (
                "Отчёт перестроен под стандарт /reports/guide: таблица «Что пробовали и что получилось» на первом экране с фильтром/сортировкой и вердиктом, "
                "доп. прогон на 6 парах (12 кейсов), интерактивные графики, блоки кода, айсберг, детальная таблица 4 противоречий и честный разбор ограничений."
            ),
            "p": "reports/LegalTech-stage3-revision.html, docs/portal_submission_kit.md",
            "s": "ok",
        },
    ]

    criteria_rows = [
        {
            "id": c["criterion_id"],
            "cat": c["category"],
            "types": ", ".join(c["doc_types"]),
            "title": c["title_ru"],
            "law": c["legal_source"],
            "gap": c["insufficient_context_ru"],
        }
        for c in CRITERIA_SPECS
    ]

    comp_rows = []
    sys_map = comp_v2.get("systems", {})
    own_key = "legaltech_v6" if "legaltech_v6" in sys_map else "legaltech_v5"
    for skey, sname in [
        ("ai_lawyer", "AI Lawyer (Free)"),
        ("yandex_neurolegal", "Яндекс Нейроюрист"),
        (own_key, f"LegalTech ({METHODOLOGY_VERSION})"),
    ]:
        sdata = sys_map.get(skey, {})
        cases_d = sdata.get("cases", {})
        ca = cases_d.get("case_a_timeweb_consent", {})
        cb = cases_d.get("case_b_subtle_contradiction", {})
        cc = cases_d.get("case_c_clean_control", {})
        if skey == own_key:
            ca_rub = ca.get("rubric")
            cb_rub = cb.get("rubric")
            cc_rub = cc.get("rubric")
            if isinstance(ca_rub, dict) and ca_rub.get("recall") is not None:
                ca_missed = ", ".join(ca_rub.get("expected_findings_missed") or []) or "нет"
                ca_3_pct = round(100 * (ca_rub.get("protocol_aligned_3_hard_targets_recall") or 0))
                a_str = f"{round(100*ca_rub['recall'])}% исх. (4) / {ca_3_pct}% по протоколу (3) + биометрия в open_q ({_ru_plural(ca.get('risks_count',0), 'риск', 'риска', 'рисков')}, пропущено: {ca_missed})"
            else:
                a_str = "не оценено (ответ обновился, нужна ручная разметка)"
            if isinstance(cb_rub, dict) and cb_rub.get("recall") is not None:
                b_str = f"{round(100*cb_rub['recall'])}% по 3 целям ({_ru_plural(cb.get('risks_count',0), 'риск', 'риска', 'рисков')} + {_ru_plural(cb.get('relations_count',0), 'связь', 'связи', 'связей')}, b002↔b005)"
            else:
                b_str = "не оценено (ответ обновился, нужна ручная разметка)"
            if isinstance(cc_rub, dict) and "clean_control_overflags" in cc_rub:
                c_str = f"{_ru_plural(cc_rub.get('clean_control_overflags') or 0, 'ложный риск', 'ложных риска', 'ложных рисков')} на корректных норм.; пропустила спорный п. 2.3 «либо» ст. 12 ({cc.get('open_questions_count',0)} open_q)"
            else:
                c_str = "не оценено (ответ обновился, нужна ручная разметка)"
            comp_rows.append({
                "sys": sname,
                "a": a_str,
                "b": b_str,
                "c": c_str,
                "struct": f"Да ({len(ALL_BLOCK_TYPES)} типов block_type + offsets + SVG-граф + JSON)",
            })
        else:
            ca_rub = ca.get("rubric") or {}
            cb_rub = cb.get("rubric") or {}
            cc_rub = cc.get("rubric") or {}
            if ca_rub.get("recall") is None:
                a_ext = "не оценено"
            else:
                ca_missed = ca_rub.get("expected_findings_missed") or []
                ca_note = "все цели + индекс 1420500" if not ca_missed else "пропустил " + ", ".join(ca_missed)
                ca_cnt = _ru_plural(ca.get("findings_count", 0), "замечание", "замечания", "замечаний")
                ca_3_pct = round(100 * (ca_rub.get("protocol_aligned_3_hard_targets_recall") or 0))
                a_ext = f"{round(100*ca_rub['recall'])}% (4) / {ca_3_pct}% (3) ({ca_cnt}; {ca_note})"
            if cb_rub.get("recall") is None:
                b_ext = "не оценено"
            else:
                cb_cnt = _ru_plural(cb.get("findings_count", 0), "замечание", "замечания", "замечаний")
                cb_note = "противоречие п. 2.2 ↔ 5.1 (не назвал лимит 30 дн.)" if skey == "ai_lawyer" else "противоречия найдены; неточно сослался на ч. 1 вместо ч. 5.1 ст. 21 для 10 р. дн."
                b_ext = f"{round(100*cb_rub['recall'])}% по 3 целям ({cb_cnt}; {cb_note})"
            cc_tot = _ru_plural(cc.get("findings_count", 0), "замечание", "замечания", "замечаний")
            if skey == "ai_lawyer":
                clear_over = cc_rub.get("verifiable_clear_overflags_in_summary", 2)
                cc_str = f"{clear_over} однозначно спорных в резюме (п. 3.2, 401 ГК) + ст. 12 по п. 2.3 ({cc_tot} всего; полн. текст не сохр.)"
            else:
                cc_str = f"0 ложных на контроле + B2C-нюанс п. 4.1 и напряжение п. 2.2/2.3 ({cc_tot} всего)"
            comp_rows.append({
                "sys": sname,
                "a": a_ext,
                "b": b_ext,
                "c": cc_str,
                "struct": "Нет (чат-проза" + (" + таблица/Гарант)" if skey == "yandex_neurolegal" else ")"),
            })

    corpus_rows = [
        {
            "company": r.get("company", ""),
            "id": r.get("id", ""),
            "doc_type": r.get("doc_type", ""),
            "format": f"{r.get('format','')} ({r.get('method','')})",
            "chars": r.get("characters") or 0,
            "avg_line": r.get("avg_line_len") or 0,
            "status": "ok",
            "note": (
                f"Очищен (шумовых узлов: {len(r.get('removed_noise', []))})"
                + ("; > 120 000 симв. лимита пайплайна" if (r.get("characters") or 0) > 120000 else "")
            ),
        }
        for r in clean_records
    ]
    seen_clean = {r.get("id") for r in clean_records}
    for r in failed_sources:
        if r.get("id") not in seen_clean:
            corpus_rows.append({
                "company": r.get("company", ""),
                "id": r.get("id", ""),
                "doc_type": r.get("doc_type", ""),
                "format": r.get("format", ""),
                "chars": 0,
                "avg_line": 0,
                "status": "fail",
                "note": _clip(r.get("error") or "Ошибка доступа / антибот / TLS", 95),
            })

    seg_rows = [
        {
            "id": d["id"],
            "doc_type": d["doc_type"],
            "chars": d["text_len"],
            "blocks": f"{d['pred_blocks_count']} / {d['ref_blocks_count']}",
            "rule_sent_f1": round(100 * d["rule_boundary_metrics"]["f1"], 1),
            "rule_head_f1": round(100 * d.get("rule_heading_boundary_metrics", {}).get("f1", 0), 1),
            "sem_f1": round(100 * d["semantic_boundary_metrics"]["f1"], 1),
            "bt_acc": round(100 * d["block_type_accuracy"]["char_weighted_accuracy"], 1),
        }
        for d in seg_v2.get("docs", [])
    ]

    model_rows = []
    for mlabel, mdata in m4_models.items():
        ps = (mdata.get("pairs_subset") or {}).get("summary", {})
        bd = mdata.get("full_bad_doc_skillbox", {})
        model_rows.append({
            "model": mlabel,
            "ok": f"{ps.get('completed_ok',0)} / {ps.get('total',0)}",
            "f1": round(100 * ps.get("f1", 0), 1) if ps.get("completed_ok") else 0.0,
            "spec": round(100 * ps.get("clean_control_specificity", 0), 1) if ps.get("completed_ok") else 0.0,
            "abst": ps.get("abstention_with_open_question", "—"),
            "rels": bd.get("relations_found", 0) if bd.get("status") == "ok" else -1,
            "lat": bd.get("latency_s", 0.0) if bd.get("status") == "ok" else 0.0,
            "bad": f"{bd.get('localized_risks_hit')} · {bd.get('latency_s')} с · связей: {bd.get('relations_found',0)}" if bd.get("status") == "ok" else _clip(bd.get("error", "сбой"), 80),
        })

    # Borderline cases across blind_holdout_v1, unseen_honest_v2, realistic-pairs-v2 — COMPLETE notes (no mid-sentence clipping)
    ab_detail_rows = []
    for suite_lbl, vdict, vkey in [
        ("blind_v1 (6 доп. пар v6)", blind_vars, "risk-methodology-v6"),
        (f"unseen_v2 (повтор {hon_v6_key.rsplit('-',1)[-1]})", hon_vars, hon_v6_key),
        (f"pairs_v2 ({rp_v6_key.rsplit('-',1)[-1]})", rp_vars, rp_v6_key),
    ]:
        vcases = (vdict.get(vkey) or {}).get("cases", [])
        cc_map = {c["id"]: c for c in (vdict.get("checklist") or {}).get("cases", [])}
        for c in vcases:
            cc = cc_map.get(c["id"], {})
            is_interesting = (
                (not c["expected_target_present"] and c.get("risks_count", 0) > 0)
                or not cc.get("score", {}).get("matches_expected")
                or c.get("expect_open_question")
                or (not c["expected_target_present"] and c.get("open_questions_count", 0) > 0)
            )
            if is_interesting:
                full_note = (
                    (c.get("risks") or [{}])[0].get("reason")
                    or (c.get("open_questions") or [{}])[0].get("missing_fact")
                    or "Корректный чистый контроль / отказ от домысливания"
                )
                ab_detail_rows.append({
                    "suite": suite_lbl,
                    "id": c["id"],
                    "kind": c.get("kind", ""),
                    "chk": f"hit={cc.get('score',{}).get('target_found')} · r={cc.get('risks_count')} · oq={cc.get('open_questions_count')}",
                    "v_res": f"hit={c.get('score',{}).get('target_found')} · r={c.get('risks_count')} · oq={c.get('open_questions_count')}",
                    "note": re.sub(r"\s+", " ", str(full_note)).strip(),
                })

    # 4-row Contradiction transparency table built directly from results/bad-full-docs-e2e-v3.json + data/evaluation/bad_full_docs_v1.json
    bad_src_by_id = {d["id"]: d for d in bad_src.get("docs", [])}
    cont_rows = []
    for d in bad_full.get("docs", []):
        src = bad_src_by_id.get(d["id"], {})
        exps = d.get("expected_relations_eval") or []
        exp = exps[0] if exps else {}
        blocks = d.get("blocks") or []
        matched_rel = None
        for r in d.get("relations") or []:
            res_m = _match_relation(r, exp, src.get("text", ""), blocks) if exp and src.get("text") else {"verbatim_hit": False, "block_pair_hit": False, "hit": False}
            if res_m["verbatim_hit"]:
                matched_rel = (r, "Строгое (префиксы обеих цитат)", "1/1")
                break
            if res_m["hit"] and matched_rel is None:
                matched_rel = (r, "Блочное (совпала пара блоков + якорь одной стороны)", "блок-зачёт")
        if matched_rel is None:
            fallback_rel = next((r for r in (d.get("relations") or []) if r.get("kind") == "contradiction"), None)
            if fallback_rel:
                matched_rel = (fallback_rel, "Пропуск (выдано другое противоречие)", "пропуск")
            else:
                matched_rel = ({}, "Пропуск (рёбер contradiction нет)", "пропуск")
        rel_obj, match_kind, _ = matched_rel
        l_anchor = exp.get("left_needle", "—")
        r_anchor = exp.get("right_needle", "—")
        actual_txt = (
            f"{rel_obj.get('kind')} ({rel_obj.get('left_id')} ↔ {rel_obj.get('right_id')}): "
            f"«{_clip(rel_obj.get('left_quote',''), 75)}» ↔ «{_clip(rel_obj.get('right_quote',''), 75)}»"
            if rel_obj else "нет"
        )
        verdict_txt = (
            "Строгий 1/4: Да · Блочный 3/4: Да"
            if exp.get("verbatim_hit")
            else ("Строгий 1/4: Нет · Блочный 3/4: Да" if exp.get("hit") else "Строгий 1/4: Нет · Блочный 3/4: Нет")
        )
        cont_rows.append({
            "doc": d["id"],
            "anchors": f"L: «{l_anchor}» ↔ R: «{r_anchor}»",
            "actual": actual_txt,
            "match": match_kind,
            "verdict": verdict_txt,
        })

    e2e_cards = []
    for d in clean_full.get("docs", []):
        st = d.get("status")
        if st in ("ok", "partial"):
            rr = d.get("relation_review") or {}
            bar_col = "var(--teal)" if st == "ok" else "var(--amber)"
            badge_html = '<span class="badge ok">OK</span>' if st == "ok" else '<span class="badge part">Частично</span>'
            bt_label = _clip(_block_types_ru(d.get("block_types", [])), 145)
            err_note = f'<p class="small muted" style="margin:4px 0 0">Ограничение этапа связей: {escape(rr.get("error",""))}</p>' if st == "partial" and rr.get("error") else ""
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:{bar_col}"></div>'
                f'<h4>[Clean] {escape(d["id"])} <span class="chip">{escape(d["doc_type"])}</span> {badge_html}</h4>'
                f'<p class="small muted">{d.get("text_len",0):,} симв. · {_ru_plural(d.get("blocks_count",0), "блок", "блока", "блоков")} · '
                f'рисков: {d.get("risks_count",0)} · open_q: {d.get("open_questions_count",0)} · '
                f'связей: {d.get("relations_count",0)} (отсеяно: {rr.get("dropped_invalid_edges",0)}) · {d.get("latency_s",0)} с</p>'
                f'<p class="small" style="margin:0"><b>Блоки:</b> {escape(bt_label)}</p>{err_note}</div>'
            )
        else:
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:var(--red)"></div>'
                f'<h4>[Clean] {escape(d["id"])} <span class="badge fail">Отказ локатора</span></h4>'
                f'<p class="small" style="margin:0">{escape(d.get("error",""))} (в locate_evidence смешаны причины not_found / ambiguous после сжатия PDF-пробелов)</p></div>'
            )

    for d in bad_full.get("docs", []):
        if d.get("status") == "ok":
            hits = sum(1 for x in d.get("expected_risks_eval", []) if x.get("localized_hit"))
            tot = len(d.get("expected_risks_eval", []))
            rel_hits = sum(1 for x in d.get("expected_relations_eval", []) if x.get("hit"))
            rel_verb = sum(1 for x in d.get("expected_relations_eval", []) if x.get("verbatim_hit"))
            rel_tot = len(d.get("expected_relations_eval", []))
            jt = (d.get("verification_summary") or {}).get("judge_totals") or {}
            rel_txt = "; ".join(
                f"{r.get('kind')} ({r.get('left_id')}↔{r.get('right_id')}): «{_clip(r.get('left_quote',''), 44)}»"
                for r in d.get("relations", [])[:2]
            ) or "связей не выделено"
            risk_cls = "chip t" if hits == tot else "chip r"
            rel_cls = "chip t" if rel_verb == rel_tot else ("chip a" if rel_hits == rel_tot else "chip r")
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:var(--amber)"></div>'
                f'<h4>[Bad] {escape(d["id"])} <span class="{risk_cls}">{hits}/{tot} рисков</span> <span class="{rel_cls}">блок: {rel_hits}/{rel_tot} · строг: {rel_verb}/{rel_tot}</span></h4>'
                f'<p class="small muted">{d.get("text_len",0):,} симв. · {_ru_plural(d.get("blocks_count",0), "блок", "блока", "блоков")} · '
                f'флагов риска: {d.get("risks_found",0)} · всего связей: {d.get("relations_found",0)} (contradiction: {sum(1 for r in d.get("relations",[]) if r.get("kind")=="contradiction")}) · Judge/Fixer: {jt.get("llm_judge_calls",0)}/{jt.get("repaired",0)} · {d.get("latency_s",0)} с</p>'
                f'<p class="small" style="margin:0"><b>Примеры связей:</b> {escape(rel_txt)}</p></div>'
            )
        else:
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:var(--red)"></div>'
                f'<h4>[Bad] {escape(d["id"])} <span class="badge fail">Ошибка</span></h4>'
                f'<p class="small" style="margin:0">{escape(_clip(d.get("error",""), 160))}</p></div>'
            )

    tree_excerpt, judge_excerpt = _extract_code_excerpts()
    stamp = datetime.now(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M МСК")

    ab_charts = {
        "blind": {
            "title": f"blind-holdout-v1-ab (n = {blind_ab.get('cases_count', 12)} кейсов · 6 пар на источниках корпуса · {blind_ab.get('model', 'gemini-3.1-flash-lite')})",
            "source": "results/blind-holdout-v1-ab.json",
            "chkLabel": "checklist (max_repairs=0 в сегм.)",
            "vLabel": f"{METHODOLOGY_VERSION} (полная конфиг.)",
            "metrics": [
                {"name": "Локализация (Recall)", "chk": blind_rec_chk, "v": blind_rec_v6},
                {"name": "Точность (Precision)", "chk": blind_prec_chk, "v": blind_prec_v6},
                {"name": "F1 (кейсовый)", "chk": blind_f1_chk, "v": blind_f1_v6},
                {"name": "Чистые контроли (Sp.)", "chk": blind_spec_chk, "v": blind_spec_v6},
            ],
        },
        "unseen": {
            "title": f"unseen-honest-v2-ab (n = {honest_ab.get('cases_count', 18)} кейсов · повторный прогон · {honest_ab.get('model', 'gemini-3.1-flash-lite')})",
            "source": "results/unseen-honest-v2-ab.json",
            "chkLabel": "checklist (max_repairs=0 в сегм.)",
            "vLabel": f"{METHODOLOGY_VERSION} (полная конфиг.)",
            "metrics": [
                {"name": "Локализация (Recall)", "chk": hon_rec_chk, "v": hon_rec_v5},
                {"name": "Точность (Precision)", "chk": hon_prec_chk, "v": hon_prec_v5},
                {"name": "F1 (кейсовый)", "chk": hon_f1_chk, "v": hon_f1_v5},
                {"name": "Чистые контроли (Sp.)", "chk": hon_spec_chk, "v": hon_spec_v5},
            ],
        },
        "pairs": {
            "title": f"realistic-pairs-v2-ab (n = {rp_v2.get('cases_count', 32)} кейса · архивный срез {rp_v6_key})",
            "source": "results/realistic-pairs-v2-ab.json",
            "chkLabel": "checklist (0 ремонтов)",
            "vLabel": f"{rp_v6_key} (2 ремонта)",
            "metrics": [
                {"name": "Локализация (Recall)", "chk": rec_chk, "v": rec_v5},
                {"name": "Precision (кейсы)", "chk": round(100 * rp_chk.get("precision_case_level", 0), 1), "v": round(100 * rp_v5.get("precision_case_level", 0), 1)},
                {"name": "F1 (кейсовый)", "chk": f1_chk, "v": f1_v5},
                {"name": "Чистые контроли (Sp.)", "chk": spec_chk, "v": spec_v5},
            ],
        },
    }

    data_payload = json.dumps(
        {
            "summary": summary_rows,
            "feedback": feedback_rows,
            "comp": comp_rows,
            "criteria": criteria_rows,
            "seg": seg_rows,
            "ab_charts": ab_charts,
            "ab_details": ab_detail_rows,
            "cont": cont_rows,
            "models": model_rows,
            "corpus": corpus_rows,
        },
        ensure_ascii=False,
    )

    css = """
:root{--black:#050504;--ink:#16140F;--text:#2B2924;--muted:#6E6A60;--line:#E4E0D6;--paper:#fff;--soft:#F6F4EF;--bg:#EDEAE3;
--amber:#E2A12B;--amber-deep:#B67A0E;--amber-wash:#FCF3E1;--amber-text:#7A5208;
--teal:#1F8A7A;--teal-wash:#E6F4F1;--teal-text:#155F54;
--slate:#3D4B63;--slate-wash:#EBEEF4;--red:#B3261E;--red-wash:#FBEAE8;--red-text:#8C1D17;
--sans:"Instrument Sans",system-ui,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;
--disp:"Bricolage Grotesque","Instrument Sans",system-ui,-apple-system,"Segoe UI",sans-serif;
--mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:68px;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;background:var(--bg);color:var(--text);font:400 15.5px/1.6 var(--sans);overflow-wrap:break-word}
h1,h2,h3,h4{color:var(--ink);margin:0;font-family:var(--disp);letter-spacing:-.015em}
h2{font-size:clamp(21px,3vw,27px);line-height:1.15;font-weight:800}
h3{font-size:17px;line-height:1.25;font-weight:700;margin:18px 0 8px}
h4{font-size:15px;font-weight:700;margin-bottom:4px}
p{margin:0 0 10px}a{color:var(--amber-text)}ul,ol{margin:0 0 10px;padding-left:20px}li{margin-bottom:5px}
code,.mono{font-family:var(--mono);font-size:.86em}
code{background:var(--soft);padding:1px 6px;border-radius:5px}
.muted{color:var(--muted)}.small{font-size:13px}
.wrap{max-width:1180px;margin:0 auto;padding:0 16px}
.hero{background:var(--black);color:#EDE9DF;padding:38px 0 32px}
.hero .wrap{display:flex;flex-direction:column;gap:14px}
.hero h1{color:#fff;font-size:clamp(25px,4.3vw,41px);line-height:1.08;font-weight:800;letter-spacing:-.025em;max-width:980px}
.hero .sub{font-size:15.5px;color:#D6D1C4;max-width:940px;margin:0}
.hero .meta{display:flex;gap:8px;flex-wrap:wrap;font-size:12.5px;color:#C9C3B5}
.hero .meta span{border:1px solid #3a372e;border-radius:999px;padding:3px 11px}
.eyebrow{display:inline-flex;align-items:center;gap:10px;font-size:12.5px;font-weight:700;color:var(--amber)}
.eyebrow::before{content:"";width:28px;height:2px;background:var(--amber)}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:4px}
.stat{border-top:3px solid var(--amber);padding-top:10px}
.stat b{display:block;font:800 clamp(22px,3.2vw,32px)/1.08 var(--disp);color:#fff;letter-spacing:-.025em}
.stat span{font-size:12.8px;color:#D0CABC}
.tldr{background:#12110D;border:1px solid #2E2B23;border-left:3px solid var(--amber);border-radius:10px;padding:12px 15px;font-size:14.2px;color:#E6E1D5;line-height:1.55}
.tldr b{color:var(--amber)}
.topnav{position:sticky;top:0;z-index:30;background:rgba(255,255,255,.97);border-bottom:1px solid var(--line)}
.topnav .wrap{display:flex;gap:5px;align-items:center;overflow-x:auto;padding-top:8px;padding-bottom:8px}
.topnav a{white-space:nowrap;text-decoration:none;color:var(--muted);font-size:12.8px;font-weight:600;padding:5px 10px;border-radius:999px}
.topnav a:hover{color:var(--ink)}.topnav a[aria-current=true]{background:var(--ink);color:#fff}
.topnav .sp{flex:1}
.btn{font:600 12.5px var(--sans);border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:999px;padding:5px 12px;cursor:pointer;white-space:nowrap}
.btn.pri{border-color:var(--ink)}
.btn:hover{background:var(--ink);color:#fff;border-color:var(--ink)}
main{padding:20px 0 48px}
section.sec,details.sec{background:var(--paper);border:1px solid var(--line);border-radius:14px;margin-bottom:16px;padding:20px 22px 22px}
details.sec>summary{list-style:none;cursor:pointer;display:flex;align-items:flex-start;justify-content:space-between;gap:12px;margin-bottom:12px}
details.sec>summary::-webkit-details-marker{display:none}
details.sec:not([open])>summary{margin-bottom:0}
details.sec>summary .chev{flex-shrink:0;font-size:12px;font-weight:700;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:3px 10px;margin-top:4px;background:var(--soft)}
details.sec[open]>summary .chev::after{content:"Свернуть ▲"}
details.sec:not([open])>summary .chev::after{content:"Развернуть ▼"}
.stag{display:flex;align-items:center;gap:8px;font-size:12px;font-weight:700;color:var(--amber-text);margin-bottom:4px}
.stag::before{content:"";width:20px;height:2px;background:var(--amber)}
.take{background:var(--amber-wash);border-left:3px solid var(--amber);border-radius:0 10px 10px 0;padding:10px 14px;margin:0 0 14px;font-size:14.5px}
.take b{color:#6b4a07}
.verdict{background:var(--teal-wash);border-left:3px solid var(--teal);border-radius:0 10px 10px 0;padding:10px 14px;margin:8px 0 0;font-size:14.2px;color:#12453D}
.lab{display:inline-block;font:700 10.5px var(--mono);letter-spacing:.04em;text-transform:uppercase;border-radius:5px;padding:1px 7px;margin-right:6px;vertical-align:1px}
.lab.fact{background:var(--teal-wash);color:var(--teal-text)}.lab.interp{background:var(--slate-wash);color:var(--slate)}.lab.hyp{background:var(--amber-wash);color:var(--amber-text)}
.grid{display:grid;gap:14px}.grid>*{min-width:0}.g2{grid-template-columns:repeat(2,1fr)}.g3{grid-template-columns:repeat(3,1fr)}
.card{border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:#fff}
.card .bar{height:3px;width:34px;background:var(--amber);border-radius:2px;margin-bottom:8px}
.panel{background:var(--soft);border-radius:12px;padding:15px}
.chip{display:inline-block;font-size:11.5px;font-weight:600;padding:2px 9px;border-radius:999px;background:#fff;border:1px solid var(--line);white-space:nowrap}
.chip.a{background:var(--amber-wash);border-color:#F1D9A6;color:var(--amber-text)}.chip.s{background:var(--slate-wash);border-color:#CBD3E2;color:var(--slate)}.chip.t{background:var(--teal-wash);border-color:#BFE3DC;color:var(--teal-text)}.chip.r{background:var(--red-wash);border-color:#F0C5C1;color:var(--red-text)}
.badge{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:700;padding:2px 10px;border-radius:999px;white-space:nowrap}
.badge::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.badge.ok{background:var(--teal-wash);color:var(--teal-text)}.badge.part{background:var(--amber-wash);color:var(--amber-text)}.badge.fail{background:var(--red-wash);color:var(--red-text)}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px;align-items:center}
.fbtn{font:600 12.5px var(--sans);border:1px solid var(--line);background:#fff;border-radius:999px;padding:4px 12px;cursor:pointer;color:var(--text)}
.fbtn[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:#fff}
.tscroll{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin-bottom:12px}
table.t{width:100%;border-collapse:collapse;font-size:13.2px;min-width:640px}
table.t caption{text-align:left;font-weight:700;color:var(--ink);padding:10px 12px;caption-side:top}
table.t th{text-align:left;background:var(--soft);font-weight:700;color:var(--ink);padding:9px 12px;border-bottom:2px solid var(--ink);cursor:pointer;user-select:none;white-space:nowrap}
table.t th:hover{background:#EAE6DB}
table.t th .si{font-size:10px;margin-left:5px;color:var(--muted)}
table.t td{padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}
table.t tr:last-child td{border-bottom:0}
.codewrap{background:var(--black);color:#EAE6DC;border-radius:12px;overflow:hidden;border:1px solid #2A2720;margin-bottom:12px}
.codehead{display:flex;align-items:center;justify-content:space-between;padding:8px 13px;background:#11100C;border-bottom:1px solid #28251E;font:600 12px var(--mono);color:#C9C3B5}
.copy-btn{font:600 11.5px var(--sans);border:1px solid #4A4539;background:#1A1812;color:#EDE9DF;border-radius:999px;padding:3px 10px;cursor:pointer}
.copy-btn:hover{background:var(--amber);color:var(--black);border-color:var(--amber)}
pre.code{margin:0;padding:12px 14px;overflow-x:auto;font:400 12.2px/1.55 var(--mono);color:#ECE8DF;white-space:pre}
.tk-tag{color:#F2B84B}.tk-key{color:#6ED3C0}.tk-str{color:#D5C9A8}.tk-num{color:#9BB6E6}.tk-kw{color:#E2A12B;font-weight:700}
.svgbox{position:relative;border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:#fff;margin-bottom:12px}
.tip{position:absolute;pointer-events:none;background:var(--ink);color:#fff;padding:6px 10px;border-radius:8px;font-size:12px;line-height:1.4;box-shadow:0 6px 20px rgba(0,0,0,.22);opacity:0;transition:opacity .12s;z-index:20;max-width:260px}
.node{cursor:pointer;outline:none}.node rect{transition:stroke-width .12s,opacity .12s}.node:hover rect,.node:focus rect,.node.act rect{stroke-width:2.8}
.legbtn{font:600 12px var(--sans);border:1px solid var(--line);background:#fff;border-radius:999px;padding:3px 10px;cursor:pointer;display:inline-flex;align-items:center;gap:6px}
.legbtn[aria-pressed=false]{opacity:.45;text-decoration:line-through}
.legdot{width:10px;height:10px;border-radius:3px;display:inline-block}
.chklist{list-style:none;padding:0;margin:0}.chklist li{display:flex;gap:10px;align-items:flex-start;padding:9px 12px;border:1px solid var(--line);border-radius:10px;margin-bottom:8px;background:#fff}
.chklist input{margin-top:4px;accent-color:var(--teal);flex-shrink:0}
.iceberg{border:1px solid var(--line);border-radius:12px;overflow:hidden}
.ice-top{background:#fff;padding:14px 16px;border-bottom:2px dashed var(--teal)}
.ice-sub{background:var(--slate-wash);padding:14px 16px}
figure{margin:12px 0}figcaption{font-size:12.5px;color:var(--muted);margin-top:6px}
svg{max-width:100%;height:auto;display:block}
.foot{font-size:12.5px;color:var(--muted);padding:18px 0 36px;border-top:1px solid var(--line)}
@media(max-width:860px){.stats{grid-template-columns:repeat(2,1fr)}.g2,.g3{grid-template-columns:1fr}}
@media(max-width:440px){section.sec,details.sec{padding:15px 14px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;scroll-behavior:auto!important}}
@media print{.topnav,.filters,.copy-btn,.chev{display:none!important}body{background:#fff}section.sec,details.sec{border:1px solid #ccc;break-inside:avoid}.card,figure,.tscroll{break-inside:avoid}}
"""

    js = r"""
(function(){
const D=__DATA_JSON__;
const $=s=>document.querySelector(s),$$=s=>Array.from(document.querySelectorAll(s));
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ST={ok:['ok','Сработало'],part:['part','Частично'],fail:['fail','Не сработало']};
const badge=(s,lbl)=>{const m=ST[s]||['part',s];return `<span class="badge ${m[0]}">${esc(lbl||m[1])}</span>`;};

function valFor(row,k){const v=row[k];return typeof v==='number'?v:String(v??'').toLowerCase();}
function renderTable(host,cols,rows,cap,sortKey){
  if(!host)return;
  let sk=sortKey||null,dir=1;
  function draw(){
    const data=sk?[...rows].sort((a,b)=>{
      const va=valFor(a,sk),vb=valFor(b,sk);
      return (va<vb?-1:va>vb?1:0)*dir;
    }):rows;
    host.innerHTML=`<div class="tscroll"><table class="t">${cap?`<caption>${esc(cap)}</caption>`:''}<thead><tr>${cols.map(c=>{
      const k=c.sk||c.k||'';
      const ind=sk===k?(dir>0?'▲':'▼'):'⇅';
      return `<th tabindex="0" data-k="${esc(k)}">${esc(c.l)}<span class="si">${ind}</span></th>`;
    }).join('')}</tr></thead><tbody>${data.map(r=>`<tr>${cols.map(c=>`<td>${c.r?c.r(r):esc(r[c.k]??'')}</td>`).join('')}</tr>`).join('')||'<tr><td colspan="'+cols.length+'" class="muted">Нет записей</td></tr>'}</tbody></table></div>`;
    host.querySelectorAll('th').forEach(th=>{
      const act=()=>{const k=th.dataset.k;if(!k)return;if(sk===k)dir*=-1;else{sk=k;dir=1;}draw();};
      th.onclick=act;
      th.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();act();}};
    });
  }
  draw();
}

const sumCols=[
  {l:'Подход / гипотеза',k:'approach',r:x=>`<b>${esc(x.approach)}</b>`},
  {l:'Что делали',k:'what'},
  {l:'Результат (с цифрами)',k:'result',r:x=>`<span class="small">${esc(x.result)}</span>`},
  {l:'Вывод',k:'conclusion'},
  {l:'Статус',k:'status_rank',sk:'status_rank',r:x=>badge(x.status)}
];
renderTable($('#sumTable'),sumCols,D.summary,'Сводка всех проверенных экспериментов (клик по заголовку сортирует столбцы)');
$$('#summary .fbtn').forEach(b=>b.onclick=()=>{
  $$('#summary .fbtn').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  renderTable($('#sumTable'),sumCols,D.summary.filter(r=>b.dataset.f==='all'||r.status===b.dataset.f),'Сводка всех проверенных экспериментов');
});

const fbCols=[
  {l:'Пункт отзыва от 13.11.2026',k:'f',r:x=>`<b>${esc(x.f)}</b>`},
  {l:'Что сделано по сути',k:'a'},
  {l:'Где доказательства',k:'p',r:x=>`<code>${esc(x.p)}</code>`},
  {l:'Статус',k:'s',r:x=>badge(x.s,x.badge_label)}
];
renderTable($('#fbTable'),fbCols,D.feedback);
$$('#feedback .fbtn').forEach(b=>b.onclick=()=>{
  $$('#feedback .fbtn').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  renderTable($('#fbTable'),fbCols,D.feedback.filter(r=>b.dataset.f==='all'||r.s===b.dataset.f));
});

renderTable($('#compTable'),[
  {l:'Система',k:'sys',r:x=>`<b>${esc(x.sys)}</b>`},
  {l:'Case A (Timeweb 2-col PDF)',k:'a'},
  {l:'Case B (Скрытые + противоречие)',k:'b'},
  {l:'Case C (Чистый контроль)',k:'c'},
  {l:'Структура / JSON / граф',k:'struct'}
],D.comp,'Сравнение пользовательских результатов на 3 стандартизированных кейсах');

renderTable($('#critTable'),[
  {l:'ID и категория',k:'id',r:x=>`<code>${esc(x.id)}</code><br><span class="chip">${esc(x.cat)}</span> <span class="small muted">${esc(x.types)}</span>`},
  {l:'Критерий',k:'title'},
  {l:'Источник права',k:'law',r:x=>`<b>${esc(x.law)}</b>`},
  {l:'Когда уходит в open_questions',k:'gap'}
],D.criteria,'9 критериев risk-methodology-v6 (docs/annotation_protocol.md)');

renderTable($('#segTable'),[
  {l:'Документ',k:'id',r:x=>`<code>${esc(x.id)}</code> <span class="chip">${esc(x.doc_type)}</span>`},
  {l:'Символов',k:'chars',r:x=>x.chars.toLocaleString('ru-RU')},
  {l:'Блоки (пред/эт)',k:'blocks'},
  {l:'Абзацы/размер F1',k:'rule_sent_f1',r:x=>`${x.rule_sent_f1}%`},
  {l:'Заголовки F1',k:'rule_head_f1',r:x=>`${x.rule_head_f1}%`},
  {l:'Semantic F1',k:'sem_f1',r:x=>`<b>${x.sem_f1}%</b>`},
  {l:'block_type (перекр.)',k:'bt_acc',r:x=>`${x.bt_acc}%`}
],D.seg);

renderTable($('#abTable'),[
  {l:'Набор',k:'suite',r:x=>`<span class="chip s">${esc(x.suite)}</span>`},
  {l:'Кейс и вид',k:'id',r:x=>`<code>${esc(x.id)}</code><br><span class="chip">${esc(x.kind)}</span>`},
  {l:'checklist',k:'chk',r:x=>`<code>${esc(x.chk)}</code>`},
  {l:'Методика',k:'v_res',r:x=>`<code>${esc(x.v_res)}</code>`},
  {l:'Полное обоснование / пропущенный факт',k:'note'}
],D.ab_details,'Пограничные кейсы и контроли (полные формулировки без усечения)');

renderTable($('#contTable'),[
  {l:'Документ',k:'doc',r:x=>`<code>${esc(x.doc)}</code>`},
  {l:'Эталонные якоря',k:'anchors',r:x=>`<span class="small">${esc(x.anchors)}</span>`},
  {l:'Фактическая пара цитат (v6)',k:'actual',r:x=>`<span class="small">${esc(x.actual)}</span>`},
  {l:'Тип совпадения',k:'match',r:x=>`<span class="small">${esc(x.match)}</span>`},
  {l:'Зачёт (1/4 vs 3/4)',k:'verdict',r:x=>`<b>${esc(x.verdict)}</b>`}
],D.cont,'Расшифровка целевых противоречий (bad-full-docs-e2e-v3.json: 1/4 строгий и 3/4 блочный)');

renderTable($('#modTable'),[
  {l:'Модель (provider/model)',k:'model',r:x=>`<code>${esc(x.model)}</code>`},
  {l:'Срез (8 к.)',k:'ok'},
  {l:'F1 (8 к.)',k:'f1',r:x=>`${x.f1}%`},
  {l:'Контроли (Sp.)',k:'spec',r:x=>`${x.spec}%`},
  {l:'Abstention',k:'abst'},
  {l:'Связи (полный док)',k:'rels',r:x=>x.rels>=0?String(x.rels):'—'},
  {l:'Время (полный док)',k:'lat',r:x=>`${x.lat} с`}
],D.models,'Сравнение 7 моделей: срез 8 кейсов (paragraphs, без графа) + полный bad_skillbox_consent');

const manCols=[
  {l:'Компания',k:'company',r:x=>`<b>${esc(x.company)}</b>`},
  {l:'ID',k:'id',r:x=>`<code>${esc(x.id)}</code>`},
  {l:'Класс',k:'doc_type',r:x=>`<span class="chip">${esc(x.doc_type)}</span>`},
  {l:'Источник',k:'format',r:x=>`<span class="small muted">${esc(x.format)}</span>`},
  {l:'Символов',k:'chars',r:x=>x.chars?x.chars.toLocaleString('ru-RU'):'—'},
  {l:'Статус',k:'status',r:x=>badge(x.status,x.status==='ok'?'В корпусе':'Недоступен')},
  {l:'Примечание',k:'note',r:x=>`<span class="small">${esc(x.note)}</span>`}
];
renderTable($('#manTable'),manCols,D.corpus);
$$('#corpus .mbtn').forEach(b=>b.onclick=()=>{
  $$('#corpus .mbtn').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  renderTable($('#manTable'),manCols,D.corpus.filter(r=>b.dataset.m==='all'||r.status===b.dataset.m));
});

const ARCH={
  overview:[
    {id:'s1',tag:'ШАГ 1',t:'Очистка и декомпозиция',sub:'frontend->FastAPI | витрина->data.json',ok:'Непроб. текст 100%, сшивка батчей',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',
     desc:'Рабочий веб-сервис (frontend -> FastAPI + SQLite) извлекает .txt/.docx/PDF (для timeweb_cloud_privacy.pdf восстановлен поток чтения, табличный consent PDF требует доработки), статическая витрина sites/legaltech-demo читает встроенный data.json. Декомпозиция размечает 25 block_type и сшивает однотипные блоки.'},
    {id:'s2',tag:'ШАГ 2',t:'Методика risk-methodology-v6',sub:'9 критериев + decision_checks',ok:'risks[] vs open_questions[]',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',
     desc:'Модель заполняет 5 булевых проверок до выставления severity. Если критерий не подтверждён дословно или зависит от внешнего документа — он переводится в open_questions[].'},
    {id:'s3',tag:'ШАГ 3',t:'Harness §07: Tools → (Judge → Fixer)',sub:'CORRECT=выход | NONSENSE=стоп',ok:'Judge только при FIXABLE',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',
     desc:'Tools=CORRECT (0 ошибок) принимается сразу; Tools=NONSENSE завершает этап до Judge; только при FIXABLE запускается LLM Judge (где CORRECT при активных ошибках Tools принудительно даёт tools_veto -> FIXABLE -> Fixer).'},
    {id:'s4',tag:'ШАГ 4',t:'Гибридный граф связей',sub:'JSON блоков<=11К байт | 10 пар',ok:'ст. 6 / ч. 2 ст. 9 -> exception',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',
     desc:'Если UTF-8 размер сериализованного JSON массива blocks (с метаданными) <= 11 000 байт (3 500 для Gemma) — 1 проход целиком; иначе 10 канонических пар + LLM-кандидаты (max_pairs=8). Бракованные рёбра отбрасываются с сохранением валидных.'}
  ],
  seg:[
    {id:'g1',tag:'ВХОД',t:'Текст + абзацы',sub:'_coalesce_stream_lines()',ok:'Поток privacy OK (табл. PDF в Этап 4)',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Собирает разорванные текстовые потоки PDF (timeweb_cloud_privacy.pdf) и режет на абзацы; табличный 2-колоночный timeweb_cloud_consent.pdf пока чередует колонки (лимит: 120 000 симв.).'},
    {id:'g2',tag:'LLM',t:'Разметка границ и типов',sub:'semantic_blocks (25 типов)',ok:'propertyOrdering JSON',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Определяет границы смысловых блоков и запрещает отрывать оглавление от основного текста.'},
    {id:'g3',tag:'СШИВКА',t:'Межбатчевый шов',sub:'_merge_adjacent_same_type',ok:'Непробельный текст 100%',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Объединяет разорванные на стыках батчей однотипные блоки; межблочные пробелы и переносы восстанавливаются из оригинала по start/end.'},
    {id:'g4',tag:'TOOLS',t:'Инвариант смещений',sub:'start / end проверка',ok:'71.9% Boundary F1',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'Проверяет text[start:end] == block.text и при расхождении запускает ремонт границ (0 ремонтов для checklist, до 2 для v6).'}
  ],
  risks:[
    {id:'r1',tag:'PROMPT',t:'9 критериев + <decision_tree>',sub:'5 decision_checks',ok:'Без тестовых спойлеров',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Проверяет релевантность, триггер, исключения в том же документе, достаточность контекста и полноту цитаты.'},
    {id:'r2',tag:'TOOLS',t:'Детерминированный контроль',sub:'locate_evidence в block["text"]',ok:'CORRECT=выход | NONSENSE=стоп',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Если нарушений Tools нет (CORRECT) — сразу Выход без Judge; при NONSENSE — ранний выход до Judge; только FIXABLE идёт в Judge (у v6: __BLIND_JUDGE_CALLS__ вызова в blind_v1, __HON_JUDGE_CALLS__ в unseen_v2; 0 у checklist).'},
    {id:'r3',tag:'JUDGE',t:'LLM Judge (§07)',sub:'Только при Tools = FIXABLE',ok:'NONSENSE=стоп | veto->FIXABLE',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Judge не переводит результат напрямую в Принято: при активных ошибках Tools даже вердикт CORRECT через tools_veto возвращает FIXABLE -> Fixer; NONSENSE завершает анализ.'},
    {id:'r4',tag:'FIXER',t:'Точечное исправление',sub:'max_repairs = 2',ok:'Только проблемные поля',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'Чинит конкретные issues от Judge и переводит недоказанные гипотезы в open_questions.'}
  ],
  rels:[
    {id:'l1',tag:'ВЕТВЛЕНИЕ',t:'1 шаг vs 10 пар + LLM',sub:'JSON blocks <= 11К байт',ok:'Иначе: 10 пар + LLM (<=8)',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Если сериализованный JSON массива blocks с метаданными (UTF-8) <= 11 000 байт (3 500 для Gemma) — весь граф за 1 вызов; иначе 10 канонических пар + LLM-отбор (max_pairs=8).'},
    {id:'l2',tag:'СВЕРКА',t:'RELATION_SYSTEM',sub:'contradiction/exception/dep',ok:'Правило ст. 6 и 9(2) 152-ФЗ',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Отделяет прямое нарушение гарантии от законного исключения (exception) и перекрёстной ссылки (dependency).'},
    {id:'l3',tag:'КАРАНТИН',t:'GROUNDING & дубли',sub:'_validate_relation_edges',ok:'Отсев плохих с сохр. прочих',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Некорректные или дублирующие рёбра отбрасываются в карантин при сохранении остальных валидных связей.'},
    {id:'l4',tag:'ВЫХОД',t:'Граф связей (JSON)',sub:'UI-подсветка и переходы',ok:'7 contradiction из 36 связей',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'На bad_full число рёбер contradiction снизилось с 23 до 7 (−70%; всего связей всех типов — 36).'}
  ]
};
function drawArch(mode){
  const list=ARCH[mode]||ARCH.overview,svg=$('#archSvg'),info=$('#archInfo');
  if(!svg||!info)return;
  let html=`<defs><marker id="arrA" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z" fill="#6E6A60"/></marker></defs>`;
  list.forEach((n,i)=>{
    const x=6+i*242;
    html+=`<g class="node ${i===0?'act':''}" tabindex="0" data-idx="${i}">
      <rect x="${x}" y="14" width="218" height="116" rx="10" fill="${n.col}" stroke="${n.bd}" stroke-width="1.6"/>
      <text x="${x+14}" y="38" font-size="11.5" font-weight="700" fill="${n.tc}">${esc(n.tag)}</text>
      <text x="${x+14}" y="60" font-size="13.5" font-weight="700" fill="#16140F">${esc(n.t)}</text>
      <text x="${x+14}" y="80" font-size="11" fill="#4A463E">${esc(n.sub)}</text>
      <text x="${x+14}" y="110" font-size="11" font-weight="700" fill="#155F54">✓ ${esc(n.ok)}</text>
    </g>`;
    if(i<list.length-1)html+=`<path d="M${x+218} 72H${x+240}" stroke="#6E6A60" stroke-width="1.8" marker-end="url(#arrA)"/>`;
  });
  svg.innerHTML=html;
  const setAct=idx=>{
    svg.querySelectorAll('.node').forEach(g=>g.classList.toggle('act',Number(g.dataset.idx)===idx));
    const it=list[idx];
    info.innerHTML=`<b>${esc(it.tag)} · ${esc(it.t)}:</b> ${esc(it.desc)}`;
  };
  setAct(0);
  svg.querySelectorAll('.node').forEach(g=>{
    const idx=Number(g.dataset.idx);
    g.onclick=()=>setAct(idx);
    g.onmouseenter=()=>setAct(idx);
    g.onfocus=()=>setAct(idx);
  });
}
drawArch('overview');
$$('#pipeline .pbtn').forEach(b=>b.onclick=()=>{
  $$('#pipeline .pbtn').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  drawArch(b.dataset.m);
});

function bindTips(box,tip){
  if(!box||!tip)return;
  box.querySelectorAll('[data-tip]').forEach(el=>{
    const show=e=>{
      tip.textContent=el.dataset.tip;tip.style.opacity='1';
      const br=box.getBoundingClientRect();
      const er=el.getBoundingClientRect();
      const x=(e&&e.clientX?e.clientX:(er.left+er.width/2))-br.left+10;
      const y=(e&&e.clientY?e.clientY:er.top)-br.top-34;
      tip.style.left=Math.max(8,Math.min(x,box.clientWidth-260))+'px';
      tip.style.top=Math.max(6,y)+'px';
    };
    const hide=()=>{tip.style.opacity='0';};
    el.onmousemove=show;el.onmouseenter=show;el.onfocus=show;
    el.onmouseleave=hide;el.onblur=hide;
  });
}

(function(){
  const svg=$('#segSvg'),box=$('#segChartBox'),tip=$('#segTip');
  if(!svg)return;
  const rows=D.seg;
  const W=920,H=270,padL=195,padR=28,padT=28,padB=38,cw=W-padL-padR,ch=H-padT-padB;
  let active={sem:true,head:true,sent:false,bt:true};
  const series=[
    {k:'sem',col:'#1F8A7A',field:'sem_f1',label:'Semantic F1 (v6)'},
    {k:'head',col:'#3D4B63',field:'rule_head_f1',label:'Rule-headings F1'},
    {k:'sent',col:'#B3261E',field:'rule_sent_f1',label:'Абзацы/размер (sentences=False)'},
    {k:'bt',col:'#E2A12B',field:'bt_acc',label:'block_type (перекр. эталон)'}
  ];
  function draw(){
    const on=series.filter(s=>active[s.k]);
    let out=`<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT+ch}" stroke="#2B2924" stroke-width="1.2"/>`;
    out+=`<line x1="${padL}" y1="${padT+ch}" x2="${padL+cw}" y2="${padT+ch}" stroke="#2B2924" stroke-width="1.2"/>`;
    [0,25,50,75,100].forEach(v=>{
      const x=padL+(v/100)*cw;
      out+=`<line x1="${x}" y1="${padT}" x2="${x}" y2="${padT+ch}" stroke="#EDEAE3" stroke-width="1"/>`;
      out+=`<text x="${x}" y="${padT+ch+16}" text-anchor="middle" font-size="11" fill="#6E6A60">${v}%</text>`;
    });
    const rh=ch/rows.length;
    rows.forEach((r,i)=>{
      const y0=padT+i*rh;
      out+=`<text x="${padL-10}" y="${y0+rh/2+4}" text-anchor="end" font-size="12" font-weight="600" fill="#16140F">${esc(r.id)}</text>`;
      const bh=Math.max(6,Math.min(11,(rh-8)/Math.max(1,on.length)));
      on.forEach((s,j)=>{
        const val=r[s.field];const w=(val/100)*cw;const by=y0+5+j*bh;
        out+=`<rect tabindex="0" x="${padL}" y="${by}" width="${Math.max(2,w)}" height="${bh-1.5}" rx="2" fill="${s.col}" data-tip="${esc(r.id)} · ${esc(s.label)}: ${val}% (блоков ${esc(r.blocks)})"/>`;
      });
    });
    out+=`<text x="${padL+cw/2}" y="${H-4}" text-anchor="middle" font-size="11.5" fill="#6E6A60">Проценты (%), 6 целых реальных документов (3.9–28.2 тыс. симв., results/segmentation-eval-v3.json)</text>`;
    svg.innerHTML=out;
    bindTips(box,tip);
  }
  draw();
  $$('#segLeg .legbtn').forEach(b=>b.onclick=()=>{
    const k=b.dataset.s;active[k]=!active[k];b.setAttribute('aria-pressed',String(active[k]));draw();
  });
})();

(function(){
  const svg=$('#abSvg'),box=$('#abChartBox'),tip=$('#abTip'),cap=$('#abChartCap');
  if(!svg)return;
  let suite='blind',showChk=true,showV=true;
  function draw(){
    const cfg=D.ab_charts[suite];
    if(!cfg)return;
    const W=880,H=240,padL=220,padR=60,padT=34,padB=38,cw=W-padL-padR,ch=H-padT-padB;
    let out=`<text x="8" y="19" font-size="13" font-weight="700" fill="#16140F">${esc(cfg.title)}</text>`;
    out+=`<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT+ch}" stroke="#2B2924" stroke-width="1.2"/>`;
    out+=`<line x1="${padL}" y1="${padT+ch}" x2="${padL+cw}" y2="${padT+ch}" stroke="#2B2924" stroke-width="1.2"/>`;
    [0,25,50,75,100].forEach(v=>{
      const x=padL+(v/100)*cw;
      out+=`<line x1="${x}" y1="${padT}" x2="${x}" y2="${padT+ch}" stroke="#EDEAE3" stroke-width="1"/>`;
      out+=`<text x="${x}" y="${padT+ch+16}" text-anchor="middle" font-size="11" fill="#6E6A60">${v}%</text>`;
    });
    const rh=ch/cfg.metrics.length;
    cfg.metrics.forEach((m,i)=>{
      const y0=padT+i*rh;
      out+=`<text x="${padL-10}" y="${y0+rh/2+4}" text-anchor="end" font-size="12" font-weight="600" fill="#16140F">${esc(m.name)}</text>`;
      if(showChk){
        const y=y0+7,w=(m.chk/100)*cw;
        out+=`<rect x="${padL}" y="${y}" width="${cw}" height="14" rx="3" fill="#EBEEF4"/>`;
        out+=`<rect tabindex="0" x="${padL}" y="${y}" width="${Math.max(2,w)}" height="14" rx="3" fill="#3D4B63" data-tip="${esc(m.name)} · ${esc(cfg.chkLabel)}: ${m.chk}%"/>`;
        out+=`<text x="${padL+cw+8}" y="${y+11}" font-size="11.5" fill="#3D4B63">${m.chk}%</text>`;
      }
      if(showV){
        const y=y0+(showChk?23:14),w=(m.v/100)*cw;
        out+=`<rect x="${padL}" y="${y}" width="${cw}" height="14" rx="3" fill="#E6F4F1"/>`;
        out+=`<rect tabindex="0" x="${padL}" y="${y}" width="${Math.max(2,w)}" height="14" rx="3" fill="#1F8A7A" data-tip="${esc(m.name)} · ${esc(cfg.vLabel)}: ${m.v}%"/>`;
        out+=`<text x="${padL+cw+8}" y="${y+11}" font-size="11.5" font-weight="700" fill="#155F54">${m.v}%</text>`;
      }
    });
    out+=`<text x="${padL+cw/2}" y="${H-4}" text-anchor="middle" font-size="11.5" fill="#6E6A60">Значение метрики (%), источник: ${esc(cfg.source)}</text>`;
    svg.innerHTML=out;
    if(cap)cap.textContent=`График A/B: ${cfg.chkLabel} (серый) vs ${cfg.vLabel} (бирюзовый). Источник: ${cfg.source}.`;
    bindTips(box,tip);
  }
  draw();
  $$('#tests .abtab').forEach(b=>b.onclick=()=>{
    $$('#tests .abtab').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
    suite=b.dataset.suite;draw();
  });
  $$('#abLeg .legbtn').forEach(b=>b.onclick=()=>{
    const k=b.dataset.s;
    if(k==='chk')showChk=!showChk;else showV=!showV;
    b.setAttribute('aria-pressed',String(k==='chk'?showChk:showV));draw();
  });
})();

$$('pre.code').forEach(pre=>{
  const raw=pre.textContent;
  pre.dataset.raw=raw;
  const h=esc(raw)
    .replace(/(&lt;\/?[a-zA-Z0-9_]+&gt;)/g,'<span class="tk-tag">$1</span>')
    .replace(/(&quot;[a-zA-Z0-9_]+&quot;)(?=\s*:)/g,'<span class="tk-key">$1</span>')
    .replace(/(&quot;[^&]*?&quot;)/g,'<span class="tk-str">$1</span>')
    .replace(/\b(Follow these steps|If NO|IMPORTANT|Do NOT return|Return verdict)\b/g,'<span class="tk-kw">$1</span>')
    .replace(/\b([1-5]\.|max_repairs|NONSENSE|FIXABLE|CORRECT)\b/g,'<span class="tk-num">$1</span>');
  pre.innerHTML=h;
});
$$('.copy-btn').forEach(btn=>btn.onclick=()=>{
  const pre=btn.closest('.codewrap')?.querySelector('pre.code');
  const txt=pre?.dataset.raw||pre?.textContent||'';
  const done=()=>{const old=btn.textContent;btn.textContent='Скопировано ✓';setTimeout(()=>btn.textContent=old,1500);};
  try{
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(txt).then(done).catch(()=>{});}
    else{const ta=document.createElement('textarea');ta.value=txt;document.body.appendChild(ta);ta.select();document.execCommand('copy');ta.remove();done();}
  }catch(_e){}
});

const setAll=open=>$$('details.sec').forEach(d=>d.open=open);
$('#expAllBtn').onclick=()=>setAll(true);
$('#colAllBtn').onclick=()=>setAll(false);
$('#printBtn').onclick=()=>{setAll(true);window.print();};
try{window.addEventListener('beforeprint',()=>setAll(true));}catch(_e){}

const links=$$('.topnav a'),secs=links.map(a=>$(a.getAttribute('href'))).filter(Boolean);
const setNav=id=>links.forEach(a=>a.setAttribute('aria-current',String(a.getAttribute('href')==='#'+id)));
links.forEach(a=>a.onclick=()=>{const target=$(a.getAttribute('href'));if(target&&target.tagName==='DETAILS')target.open=true;setNav(a.getAttribute('href').slice(1));});
if('IntersectionObserver' in window){
  const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting)setNav(e.target.id);}),{rootMargin:'-35% 0px -55% 0px'});
  secs.forEach(s=>io.observe(s));
}
if(secs[0])setNav(secs[0].id);
})();
"""

    html_doc = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Этап 3 (Редакция v6) · Модульный конструктор договоров · ANTEI × ИТМО</title>
<style>__CSS__</style>
</head>
<body>

<header class="hero">
  <div class="wrap">
    <div class="eyebrow">PERFORMANCE ENGINEERING (ANTEI × ИТМО) · ЭТАП 3 · ДОРАБОТКА V6</div>
    <h1>Модульный конструктор договоров: корпус (__CLEAN_DOCS__), методика __METHOD_VER__ и доп. контроль v6</h1>
    <p class="sub">Исследовательский и инженерный отчёт по доработке Этапа 3 (после замечаний от 13.11.2026): DOM-очистка корпуса, восстановление порядка чтения колонок PDF (частично: табличный <code>timeweb_cloud_consent.pdf</code> остаётся с чередованием колонок), промпты по Harness §01–07, Tools → (при FIXABLE: LLM Judge → Fixer), граф противоречий, доп. прогон на 6 парах корпуса, тест конкурентов и честный разбор ограничений.</p>
    <div class="meta">
      <span>Студент: Новиков Тимофей Витальевич</span>
      <span>Сформирован: __STAMP__</span>
      <span>Методика: __METHOD_VER__</span>
      <span>Модель по умолчанию: google/gemini-3.1-flash-lite</span>
      <span>Модульные тесты: __PY_TESTS__ + 3 теста логики UI</span>
    </div>
    <div class="stats">
      <div class="stat"><b>__CLEAN_NUM__</b><span>полных документов РФ (__COMPANIES_GEN__ · 3 класса)</span></div>
      <div class="stat"><b>__BLIND_F1_V6__% F1</b><span>6 доп. пар при фикс. v6 (12 к. vs __BLIND_F1_CHK__% chk; известные источники)</span></div>
      <div class="stat"><b>__SEG_F1__% F1</b><span>границы блоков (vs __RH_F1__% заголовки; __BT_ACC__% типы)</span></div>
      <div class="stat"><b>__BAD_RISK_HITS__/__BAD_RISK_TOT__ · __BAD_REL_HITS__/__BAD_REL_TOT__</b><span>внесённые риски (из __BAD_ALL_RISKS__ флагов) и связи-пары (строго __BAD_REL_VERB__/__BAD_REL_TOT__)</span></div>
    </div>
    <div class="tldr">
      <b>TL;DR:</b> Корпус — <b>__CLEAN_NUM__</b> документа (__COMPANIES_GEN__). На 6 доп. парах (<code>blind_holdout_v1</code>, фикс. код <code>v6</code>) кейсовый F1 = <b>__BLIND_F1_V6__%</b> против <b>__BLIND_F1_CHK__%</b> у <code>checklist</code>; сегментация на 6 полных документах — <b>__SEG_F1__%</b> vs __RH_F1__% заголовков; сквозной прогон — <b>__CLEAN_OK__/__CLEAN_TOT__</b> чистых и <b>4/4</b> проблемных документов. <b>Главные ограничения:</b> все 5 компаний и 6 источников <code>blind_v1</code> встречались в ранних наборах (перенос на новые компании не доказан); в демонстрационном PDF <code>timeweb_cloud_consent</code> строки 2-колоночных таблиц чередуются; <code>cloudru_marketplace_terms</code> прерван на <code>locate_evidence</code>; опечатка <code>1420500</code> пропущена; <code>hh_terms</code> &gt; 120 000 симв.
    </div>
  </div>
</header>

<nav class="topnav" aria-label="Разделы отчёта"><div class="wrap">
  <a href="#summary">Итоги</a>
  <a href="#feedback">1. Отзыв (8)</a>
  <a href="#market">2. Конкуренты</a>
  <a href="#method">3. Методика</a>
  <a href="#pipeline">4. Архитектура</a>
  <a href="#corpus">5. Корпус и блоки</a>
  <a href="#tests">6. Эксперименты</a>
  <a href="#failed">7. Тупики</a>
  <a href="#next">8. Дальше</a>
  <a href="#sources">Источники</a>
  <span class="sp"></span>
  <button class="btn" id="expAllBtn" type="button">Развернуть всё</button>
  <button class="btn" id="colAllBtn" type="button">Свернуть всё</button>
  <button class="btn pri" id="printBtn" type="button">Печать / PDF</button>
</div></nav>

<main class="wrap">

<section class="sec" id="summary">
  <div class="stag">Обязательная сводка (/reports/guide)</div>
  <h2>Что пробовали и что получилось</h2>
  <p class="take"><b>Главный итог:</b> в таблице собраны все 12 проверок — включая доп. прогон на 6 парах при зафиксированной v6 (на источниках корпуса), уточнённые метрики E2E и три честно провалившихся подхода.</p>
  <div class="filters" role="group" aria-label="Фильтр статусов экспериментов">
    <button class="fbtn" type="button" data-f="all" aria-pressed="true">Все (12)</button>
    <button class="fbtn" type="button" data-f="ok" aria-pressed="false">Сработало</button>
    <button class="fbtn" type="button" data-f="part" aria-pressed="false">Частично</button>
    <button class="fbtn" type="button" data-f="fail" aria-pressed="false">Не сработало</button>
  </div>
  <div id="sumTable"></div>
  <div class="verdict"><b>Вердикт:</b> на дополнительных 6 парах (<code>blind_holdout_v1</code>, n=12, код v6 заморожен) полная конфигурация <code>__METHOD_VER__</code> дала кейсовый F1 = __BLIND_F1_V6__% (0 FP против 2 FP у <code>checklist</code> на Selectel и VK), но поскольку все 5 компаний и фрагменты СберТеха/Касперского/Selectel уже были в ранних наборах, для доказательства переноса на новые компании вне корпуса 42 документов и покомпонентной абляции нужен прогон Этапа 4.</div>
</section>

<details class="sec" id="feedback" open>
  <summary><div><div class="stag">Сверка с отзывом от 13.11.2026</div><h2>1. Закрытие всех 8 замечаний преподавателя</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> пункты по корпусу, методике, Harness Guide §01–07, очистке отчёта от ошибок API и отсылок к внешнему юристу, анализу конкурентов и структуре отчёта закрыты; пункт 4 (схема ИИ-пайплайна) вынесен в статус <b>«На согласовании»</b>.</p>
  <div class="filters" role="group" aria-label="Фильтр замечаний">
    <button class="fbtn" type="button" data-f="all" aria-pressed="true">Все пункты (8)</button>
    <button class="fbtn" type="button" data-f="ok" aria-pressed="false">Выполнено</button>
    <button class="fbtn" type="button" data-f="part" aria-pressed="false">На согласовании</button>
  </div>
  <div id="fbTable"></div>
  <p class="small muted"><span class="lab fact">Прозрачность данных</span>Полных очищенных документов в корпусе — 42; сквозных проверок — 6 (границы блоков) + 4 (проблемные E2E) + 6 (чистые E2E); парных вырезок — 12 (доп. набор <code>blind_holdout_v1</code> на источниках из ранних наборов при фикс. <code>v6</code>) + 18 (повторный <code>unseen_honest_v2</code>) + 32 (архивный <code>realistic_pairs_v2_specs</code> + <code>heldout-hard-v1</code>). Вся разметка авторская по <code>docs/annotation_protocol.md</code>.</p>
</details>

<details class="sec" id="market" open>
  <summary><div><div class="stag">Фаза 1 · Рынок и сравнение продуктов</div><h2>2. Анализ конкурентов и тест на 3 стандартизированных кейсах</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> по исходной рубрике Case A (4 цели) результаты — <code>AI Lawyer</code> 100%, <code>Яндекс Нейроюрист</code> 75%, <code>LegalTech v6</code> 50%; по согласованному с <code>annotation_protocol.md:48</code> пересчёту (3 бесспорных жёстких риска без приравнивания срока согласия «до отзыва» к <code>retention</code>) — 100% / 67% / 67% (+ биометрия в <code>open_questions</code>). На Case B — 3/3 у всех; на Case C п. 2.3 («либо» по ст. 12 152-ФЗ) признан спорным, и <code>v6</code> эту двусмысленность пропустила. Общего превосходства над чатами эти 3 кейса не показывают; отличие <code>v6</code> — типизированные блоки, оффсеты и граф связей.</p>
  <div id="compTable"></div>
  <p class="small"><span class="lab fact">Факт</span>Методика теста: внешние чаты получили нейтральный промпт без подсказок, <code>LegalTech v6</code> — штатный конвейер с <code>doc_type</code> (<code>docs/competitor_audit.md</code>, <code>results/competitor-comparison-v2.json</code>). В <code>competitor-comparison-v2.json</code> сохранён полный текст для <code>AI Lawyer (Case A)</code>, резюме/оценки для 5 прогонов чатов (без сырых дампов в Git) и все 3 JSON <code>v6</code>. В Case B у Нейроюриста ссылка <code>ч. 1</code> вместо <code>ч. 5.1 ст. 21 152-ФЗ</code>; в Case C у <code>AI Lawyer</code> по резюме однозначно спорны 2 из 8 замечаний (п. 3.2 и п. 4 ст. 401 ГК), тогда как замечание по ст. 12 опирается на спорную формулировку п. 2.3.</p>
  <p class="small muted"><span class="lab interp">Интерпретация</span>Преимущество LegalTech на данном этапе — не превосходство в общих юридических знаниях (данных для такого вывода недостаточно), а машиночитаемые типы блоков, точные координаты фрагментов и граф перекрёстных зависимостей.</p>
</details>

<details class="sec" id="method" open>
  <summary><div><div class="stag">Фаза 2 · Первоисточники и Harness Guide §01–07</div><h2>3. Методика __METHOD_VER__: 9 критериев, промпты и JSON-схемы</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> методика опирается на 152-ФЗ, Рекомендации РКН 2017, ГК РФ, ЗоЗПП, CUAD и LegalBench; в коде реализованы <code>propertyOrdering</code>, <code>&lt;decision_tree&gt;</code> с 5 <code>decision_checks</code>, пары <code>CORRECT/WRONG</code> и условный вызов <code>LLM Judge</code> при срабатывании детерминированных <code>Tools</code>.</p>
  <div id="critTable"></div>
  <div class="grid g2">
    <div class="codewrap">
      <div class="codehead"><span>risk_methodology.py · &lt;decision_tree&gt; (L405–417)</span><button class="copy-btn" type="button">Копировать</button></div>
      <pre class="code">__TREE_CODE__</pre>
    </div>
    <div class="codewrap">
      <div class="codehead"><span>pipeline.py · JUDGE_SCHEMA (issues → verdict) и правило ст. 9(2) 152-ФЗ</span><button class="copy-btn" type="button">Копировать</button></div>
      <pre class="code">__JUDGE_CODE__</pre>
    </div>
  </div>
</details>

<details class="sec" id="pipeline" open>
  <summary><div><div class="stag">Архитектура ИИ · На согласование преподавателю</div><h2>4. Четырёхэтапный ИИ-пайплайн (реальная логика ветвлений)</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> схема разделяет веб-сервис и статическую витрину, явно показывает ветки <code>Tools = CORRECT → сразу Выход</code>, <code>Tools = NONSENSE → стоп до Judge</code> и <code>Tools = FIXABLE → LLM Judge → Fixer</code> (причём при активных ошибках Tools даже ответ <code>Judge = CORRECT</code> через <code>tools_veto</code> переводится в <code>FIXABLE</code>) и вынесена на согласование с преподавателем.</p>
  <div class="filters" role="group" aria-label="Выбор схемы этапа">
    <button class="fbtn pbtn" type="button" data-m="overview" aria-pressed="true">Общая схема (4 шага)</button>
    <button class="fbtn pbtn" type="button" data-m="seg" aria-pressed="false">AI-функция 1 · Декомпозиция</button>
    <button class="fbtn pbtn" type="button" data-m="risks" aria-pressed="false">AI-функция 2 · Риски + Judge</button>
    <button class="fbtn pbtn" type="button" data-m="rels" aria-pressed="false">AI-функция 3 · Граф связей</button>
  </div>
  <div class="svgbox">
    <svg id="archSvg" viewBox="0 0 960 144" role="img" aria-label="Интерактивная схема ИИ-пайплайна LegalTech v6"></svg>
  </div>
  <div class="panel small" id="archInfo" style="margin-bottom:14px">Наведите или нажмите на любой блок схемы, чтобы посмотреть реальные условия переходов и ветвления.</div>

  <div class="iceberg">
    <div class="ice-top">
      <h4>Айсберг работы · Выше ватерлинии (измеряемый результат)</h4>
      <p class="small" style="margin:0"><span class="chip t">__CLEAN_NUM__ полных документов</span> <span class="chip t">__BLIND_F1_V6__% F1 (6 доп. пар v6, известные источники)</span> <span class="chip t">__CLEAN_OK__/__CLEAN_TOT__ чистых E2E</span> <span class="chip t">__BAD_RISK_HITS__/__BAD_RISK_TOT__ рисков (из __BAD_ALL_RISKS__) и __BAD_REL_HITS__/__BAD_REL_TOT__ блок-связей (строго __BAD_REL_VERB__/__BAD_REL_TOT__)</span> <span class="chip t">__PY_TESTS__ + 3 JS-теста</span></p>
    </div>
    <div class="ice-sub">
      <h4>Ниже ватерлинии (инженерная база)</h4>
      <ul class="small" style="margin:6px 0 0">
        <li>Пересборка __CLEAN_ADJ_GEN__ через DOM-очистку + сборка потока для <code>timeweb_cloud_privacy.pdf</code> (табличный 2-col PDF <code>timeweb_cloud_consent</code> пока чередует колонки и отмечен как открытый дефект).</li>
        <li>Удаление спойлеров из <code>RELATION_SYSTEM</code> и примеров; дополнительный прогон <code>blind_holdout_v1</code> без единой правки <code>risk_methodology.py</code> и <code>pipeline.py</code>.</li>
        <li>Реализация <code>tools_veto</code>, раннего выхода <code>NONSENSE</code>, карантина плохих рёбер в графе и честное исключение R&amp;D <code>gemini-decision-1</code> (1/4 точных категорий) из UI/API.</li>
      </ul>
    </div>
  </div>
</details>

<details class="sec" id="corpus" open>
  <summary><div><div class="stag">Фаза 3 · Корпус (__CLEAN_NUM__ документа) и gold_segmentation_v1</div><h2>5. Качество корпуса и оценка декомпозиции</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> семантическая декомпозиция <code>__METHOD_VER__</code> на 6 полных документах (3.9–28.2 тыс. симв.) показала <b>__SEG_F1__% Boundary F1</b> (±50 симв.) против <b>__RH_F1__%</b> у заголовков и <b>__RULE_F1__%</b> у абзацев/размера (<code>split_blocks, sentences=False</code>); при этом на <code>cloudru_consent</code> зафиксировано 23.5%, а на Ростелекоме заголовки дали 72.7% против 69.6%.</p>
  <div class="filters" id="segLeg" role="group" aria-label="Серии графика декомпозиции">
    <span class="small muted">Показать на графике:</span>
    <button class="legbtn" type="button" data-s="sem" aria-pressed="true"><span class="legdot" style="background:#1F8A7A"></span>Semantic F1 (v6)</button>
    <button class="legbtn" type="button" data-s="head" aria-pressed="true"><span class="legdot" style="background:#3D4B63"></span>Rule-headings F1</button>
    <button class="legbtn" type="button" data-s="sent" aria-pressed="false"><span class="legdot" style="background:#B3261E"></span>Абзацы/размер (sentences=False)</button>
    <button class="legbtn" type="button" data-s="bt" aria-pressed="true"><span class="legdot" style="background:#E2A12B"></span>block_type (перекр.)</button>
  </div>
  <div class="svgbox" id="segChartBox">
    <div class="tip" id="segTip"></div>
    <svg id="segSvg" viewBox="0 0 920 270" role="img" aria-label="Сравнение методов декомпозиции по 6 полным документам"></svg>
  </div>
  <div id="segTable"></div>
  <p class="small muted"><span class="lab fact">Точные определения метрик</span>(1) <b>Сохранность текста:</b> в проверке сопоставляется 100% <b>непробельного</b> текста (<code>"".join(text.split())</code>); при прямой конкатенации блоков выпадают 8–28 межблочных пробельных символов, поэтому при сборке текста разделители берутся из оригинала по координатам <code>start/end</code>. (2) <b>Точность <code>block_type</code> (__BT_ACC__%):</b> считается по эталонному блоку с наибольшим перекрытием (при буквальном посимвольном сравнении с учётом межблочных пробелов ниже). (3) Вместо нарезки по предложениям в нижнем бейзлайне (__RULE_F1__%) в коде использована нарезка по абзацам и размеру (<code>sentences=False, max_chars=2500</code>).</p>

  <details style="margin-top:8px">
    <summary style="cursor:pointer;font-weight:700;padding:8px 12px;background:var(--soft);border-radius:10px">Состав полного корпуса (__TOTAL_SOURCES__ источников: __CLEAN_DOCS__ в чистом наборе + 5 заблокированных) — развернуть таблицу</summary>
    <div style="margin-top:12px">
      <div class="filters" role="group" aria-label="Фильтр корпуса">
        <button class="fbtn mbtn" type="button" data-m="all" aria-pressed="true">Все (__TOTAL_SOURCES__)</button>
        <button class="fbtn mbtn" type="button" data-m="ok" aria-pressed="false">В чистом корпусе (__CLEAN_TOTAL_NUM__)</button>
        <button class="fbtn mbtn" type="button" data-m="fail" aria-pressed="false">Заблокированы / антибот</button>
      </div>
      <div id="manTable"></div>
    </div>
  </details>
</details>

<details class="sec" id="tests" open>
  <summary><div><div class="stag">Фаза 4 · Доп. контроль v6, E2E и модели</div><h2>6. Результаты экспериментов и сквозной проверки</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> на дополнительных 6 парах <code>blind-holdout-v1-ab</code> (12 кейсов, источники уже встречались в ранних наборах; код v6 заморожен) полная конфигурация v6 получила кейсовый <b>__BLIND_F1_V6__% F1</b> против <b>__BLIND_F1_CHK__%</b> у <code>checklist</code> (разница — 2 FP чеклиста на контролях Selectel и VK); на <code>unseen_honest_v2</code> — <b>__HON_F1_V6__%</b> vs __HON_F1_CHK__%; на 4 проблемных документах выявлены <b>__BAD_RISK_HITS__/__BAD_RISK_TOT__</b> инъекций (из __BAD_ALL_RISKS__ флагов; 11 дополнительных флагов не размечены) и <b>__BAD_REL_HITS__/__BAD_REL_TOT__</b> противоречий по паре блоков (<b>__BAD_REL_VERB__/__BAD_REL_TOT__</b> строго по цитатам).</p>
  <div class="filters" role="group" aria-label="Выбор A/B выборки и легенда">
    <button class="fbtn abtab" type="button" data-suite="blind" aria-pressed="true">blind-holdout-v1-ab (12 к. · 6 доп. пар v6)</button>
    <button class="fbtn abtab" type="button" data-suite="unseen" aria-pressed="false">unseen-honest-v2-ab (18 к. · повторный)</button>
    <button class="fbtn abtab" type="button" data-suite="pairs" aria-pressed="false">realistic-pairs-v2-ab (32 к. · архив v5)</button>
    <span style="width:12px"></span>
    <span id="abLeg" style="display:inline-flex;gap:8px;flex-wrap:wrap">
      <button class="legbtn" type="button" data-s="chk" aria-pressed="true"><span class="legdot" style="background:#3D4B63"></span>checklist</button>
      <button class="legbtn" type="button" data-s="v" aria-pressed="true"><span class="legdot" style="background:#1F8A7A"></span>risk-methodology</button>
    </span>
  </div>
  <div class="svgbox" id="abChartBox">
    <div class="tip" id="abTip"></div>
    <svg id="abSvg" viewBox="0 0 880 240" role="img" aria-label="График A/B сравнения checklist и методики"></svg>
  </div>
  <p class="small muted" id="abChartCap" style="margin-top:-6px"></p>
  <p class="small muted"><span class="lab interp">Условия A/B</span>В обоих тестах сравниваются <b>полные конфигурации целиком</b> (у <code>checklist</code> принудительно <code>max_repairs=0</code> в сегментации и нет <code>open_questions</code> / <code>LLM Judge</code>). Кейсовый F1 не штрафует за лишние вторичные флаги (в <code>blind_v1</code> на 3/6 мутаций <code>v6</code> выдала по 2 флага риска). На <code>blind_v1</code> обе ветки поймали 6/6 мутаций; разница — 2 ложных флага <code>checklist</code> на контролях <code>Selectel</code> (ранее участвовавшем в калибровке) и <code>VK</code>.</p>

  <h3>Разбор пограничных кейсов и контролей (полный текст обоснований)</h3>
  <div id="abTable"></div>

  <h3>Верификация 4 целевых противоречий (<code>bad-full-docs-e2e-v3.json</code>)</h3>
  <div id="contTable"></div>
  <p class="small muted"><span class="lab fact">О числе рёбер и флагов</span>На 4 проблемных документах выявлены <b>__BAD_RISK_HITS__/__BAD_RISK_TOT__</b> внесённых дефектов при <b>__BAD_ALL_RISKS__</b> выданных флагах риска, а общее число рёбер <code>contradiction</code> снизилось с 23 до <b>__BAD_CONT_TOTAL__</b> (−70%, в 3.3 раза; всего рёбер всех типов — <b>__BAD_ALL_RELS__</b>). Отдельная разметка истинности оставшихся 11 флагов риска и всех __BAD_CONT_TOTAL__ рёбер <code>contradiction</code> не выполнялась, поэтому Precision по всем находкам не заявляется.</p>

  <h3>Сравнение 7 моделей (<code>model-comparison-v5.json</code>)</h3>
  <div id="modTable"></div>
  <p class="small muted"><span class="lab interp">Интерпретация</span>Выборка из 8 коротких кейсов (<code>segmentation="paragraphs", check_relations=False</code>) не различает модели (7/7 набрали 100.0%) и не проверяет полный пайплайн; различия проявились только на полном <code>bad_skillbox_consent</code> (<code>rels=0</code> у 3.5/3.6 vs <code>14</code> у 3.1-flash-lite).</p>

  <h3>Сквозной прогон на 10 целых документах (6 чистых + 4 проблемных)</h3>
  <div class="grid g2">__E2E_CARDS__</div>
</details>

<details class="sec" id="failed" open>
  <summary><div><div class="stag">Честный разбор тупиков и границ</div><h2>7. Что не получилось, почему и угрозы валидности</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> четыре эксперимента дали отрицательный или ограниченный результат; они не маскируются и задают инженерную повестку Этапа 4.</p>
  <div class="grid g2">
    <div class="card">
      <div class="bar" style="background:var(--red)"></div>
      <h4>1. Дообученная классификация <code>gemini-decision-1</code></h4>
      <p class="small"><span class="lab fact">Факт</span>На 8 кейсах дала 100% бинарный F1 («риск есть/нет»), но точную целевую категорию без лишних флагов угадала лишь в <b>1/4 (__DEC_EXACT_PCT__%)</b> случаев: добавила 4 лишние категории и <b>2/7</b> лишних <code>needs_context</code> на 7 кейсах без ожидаемого воздержания (мутации <code>VSK</code> и <code>Rambler</code>).</p>
      <p class="small" style="margin:0"><b>Вывод:</b> модель исключена из UI и API (<code>app.MODELS</code>).</p>
    </div>
    <div class="card">
      <div class="bar" style="background:var(--red)"></div>
      <h4>2. Rule-нарезка и слабые места декомпозиции (<code>cloudru_consent</code>)</h4>
      <p class="small"><span class="lab fact">Факт</span>Эвристика заголовков дала <code>__RH_F1__%</code>, а нарезка по абзацам/размеру (<code>sentences=False</code>) — <code>__RULE_F1__%</code>. Но и у LLM-сегментации на <code>cloudru_consent</code> Boundary F1 составил лишь <code>23.5%</code>, а на Ростелекоме заголовки обошли модель (<code>72.7%</code> vs <code>69.6%</code>).</p>
      <p class="small" style="margin:0"><b>Вывод:</b> нужна калибровка объединения смежных разделов и проверка попозиционного восстановления пробелов.</p>
    </div>
    <div class="card">
      <div class="bar" style="background:var(--red)"></div>
      <h4>3. Чередование колонок <code>timeweb_cloud_consent.pdf</code>, отказ <code>cloudru_marketplace_terms</code> и пропуск <code>1420500</code></h4>
      <p class="small"><span class="lab fact">Факт</span>В демонстрационном 2-колоночном PDF <code>timeweb_cloud_consent.pdf</code> (<code>pypdf_layout</code>) строки левой и правой колонок всё ещё чередуются (строки 20–21 и 50–52: <i>«Как отозвать согласие на Направить в адрес…»</i>). Кроме того, <code>locate_evidence</code> (внутри <code>block["text"]</code>) на <code>cloudru_marketplace_terms</code> объединяет <code>not_found</code> и <code>ambiguous</code>, а LLM пропустила индекс <code>1420500</code> (Case A) и <code>«либо»</code> в п. 2.3 (Case C).</p>
      <p class="small" style="margin:0"><b>Вывод:</b> в Этапе 4 переходим на координатное чтение 2-колоночных PDF (с обновлением смещений), разделяем коды <code>locate_evidence</code> и добавляем Python-валидаторы реквизитов.</p>
    </div>
    <div class="card">
      <div class="bar" style="background:var(--red)"></div>
      <h4>4. Большое число рёбер старого префильтра графа и насыщенный срез моделей</h4>
      <p class="small"><span class="lab fact">Факт</span>Матрица из 21 пары выдавала 23 ребра <code>contradiction</code> (сокращено до 7, всего связей 36; истинность всех 7 рёбер не размечена). Срез 8 кейсов для 7 моделей (без графа) дал потолок 100.0% у всех участников.</p>
      <p class="small" style="margin:0"><b>Вывод:</b> в Этапе 4 необходимы единый многодокументный граф-бенчмарк с полной разметкой рёбер и отбор моделей на длинных текстах.</p>
    </div>
  </div>
  <div class="panel" style="margin-top:12px">
    <h4>Ограничения и угрозы валидности</h4>
    <ul class="small" style="margin:6px 0 0">
      <li><span class="lab fact">Факт</span><b>Авторская разметка и перекрытие источников:</b> эталоны размечены автором по <code>docs/annotation_protocol.md</code>; в <code>unseen_honest_v2</code> тексты <code>Habr</code>/<code>ВШЭ</code> пересекаются с <code>v1</code>, а в <code>blind_holdout_v1</code> (12 кейсов) все 5 компаний и 6 источников уже фигурировали в <code>pair_specs</code>/<code>heldout_specs</code>/<code>context_pair_specs</code> (совпадают контроли СберТех 118/118, Касперский 400/400 и калиброванный Selectel 240/240). Независимый перенос на совершенно новые компании этим набором не доказывается.</li>
      <li><span class="lab fact">Факт</span><b>Размер текстов и UTF-8 vs лимит 120 000 симв.:</b> указанные диапазоны (например, <code>3.9–28.2 тыс. симв.</code>) приведены в символах (байтовый размер кириллицы в UTF-8 примерно в 2× выше: у <code>yandex_terms</code> 28 248 симв. = 50 442 байта). Документ <code>hh_terms</code> (127 945 симв.) превышает лимит пайплайна 120 000 симв.</li>
      <li><span class="lab fact">Факт</span><b>Повторно-парные вырезки и нераздельность конфигурации:</b> A/B замеряет эффект полной конфигурации (<code>v6</code> vs <code>checklist</code> без Judge/ремонтов сегментации/<code>open_questions</code>) и не выделяет вклад каждого шага в отдельности.</li>
      <li><span class="lab hyp">Гипотеза</span><b>Детерминизм и стабильность на длинных текстах:</b> все прогоны одиночные; разброс числа связей на длинных документах у разных моделей требует минимум 3 повторов в Этапе 4.</li>
    </ul>
  </div>
</details>

<details class="sec" id="next" open>
  <summary><div><div class="stag">Инженерный план Этапа 4</div><h2>8. Следующие шаги (Что · Как · Почему)</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> 6 проверяемых задач, закрывающих все обнаруженные дыры перед запуском модульного конструктора.</p>
  <ul class="chklist">
    <li><input type="checkbox" aria-label="Шаг 1"><div><b>1. Согласовать 4-шаговую архитектуру ИИ-пайплайна с преподавателем.</b><br><span class="small muted"><b>Как:</b> передать схемы из раздела 4 и 4 Mermaid-диаграммы на ревью при сдаче этапа. <b>Почему:</b> пункт прямо запрошен в отзыве от 13.11 перед реализацией генерации и замены блоков.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 2"><div><b>2. Исправить порядок чтения 2-колоночных PDF, разделить <code>locate_evidence</code> (<code>not_found</code> vs <code>ambiguous</code>) и починить <code>cloudru_marketplace_terms</code>.</b><br><span class="small muted"><b>Как:</b> внедрить координатное извлечение колонок PDF (для табличных согласий уровня <code>timeweb_cloud_consent</code>) с пересчётом зависимых оффсетов и разделением кодов <code>not_found</code> / <code>ambiguous</code> внутри <code>block["text"]</code>. <b>Почему:</b> закроет чередование строк в <code>timeweb_cloud_consent.pdf</code> и отказ на длинной оферте.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 3"><div><b>3. Добавить детерминированные Python-валидаторы реквизитов, сроков и межблочной реконструкции.</b><br><span class="small muted"><b>Как:</b> реализовать проверки 6-значного индекса, 10/12-значного ИНН, 13-значного ОГРН, сроков 10/30 дней (ч. 5 и ч. 5.1 ст. 21 152-ФЗ) + тест точного восстановления строки по координатам <code>start/end</code>. <b>Почему:</b> закроет пропуск <code>1420500</code> (Case A) и гарантирует посимвольный экспорт в конструкторе.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 4"><div><b>4. Проверить перенос на действительно новых компаниях (вне корпуса 42 документов), провести абляцию <code>v6</code> и снизить лишние <code>open_questions</code>.</b><br><span class="small muted"><b>Как:</b> собрать выборку ≥30–40 кейсов из компаний, которых не было ни в одном прежнем наборе; отдельно замерить вклад <code>decision_checks</code>, <code>Judge</code> и <code>max_repairs</code>; откалибровать <code>open_questions</code> (сейчас __BLIND_FALSE_OQ__ на <code>blind_v1</code> и 3/7 на <code>unseen_v2</code>). <b>Почему:</b> закроет перекрытие источников и отделит вклад каждого модуля.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 5"><div><b>5. Поддержка документов >120 000 симв., параллелизация графа и полная разметка рёбер.</b><br><span class="small muted"><b>Как:</b> добавить секционное чанкование для 120К+ документов (<code>hh_terms</code>), распараллелить <code>review_relations</code> и полностью разметить истинность всех рёбер графа. <b>Почему:</b> позволит замерять не только полноту (3/4), но и точность (Precision) графа.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 6"><div><b>6. Модульный блочный редактор и экспорт <code>.docx</code>.</b><br><span class="small muted"><b>Как:</b> на базе точных координат <code>start/end</code> (с сохранением оригинальных разделителей) реализовать замену формулировок и выгрузку в Word. <b>Почему:</b> целевая функциональность Этапа 4 после закрытия аналитических ограничений.</span></div></li>
  </ul>
  <p class="small muted" style="margin-top:8px">Примечание: отметки чекбоксов носят визуальный характер и не сохраняются после закрытия страницы (отчёт работает в изолированном окне).</p>
</details>

<details class="sec" id="sources">
  <summary><div><div class="stag">Библиография и локальные артефакты</div><h2>Использованные материалы и источники</h2></div><span class="chev"></span></summary>
  <ul class="small" style="margin:6px 0 0">
    <li><b>Нормативная база РФ:</b> Федеральный закон № 152-ФЗ (ст. 5, 6, 9, 11, 12, 18, 18.1, 19, 21 — в т.ч. ч. 5 и ч. 5.1), Рекомендации Роскомнадзора от 31.07.2017, ГК РФ (ст. 310, 400, 401), Закон РФ «О защите прав потребителей» (ст. 16, 17, 32), № 63-ФЗ (ст. 6), № 38-ФЗ (ст. 18) — <code>docs/methodology_sources/ru_law_basis.md</code>.</li>
    <li><b>Методологические первоисточники:</b> Atticus Project CUAD Labeling Handbook (<code>docs/methodology_sources/cuad_handbook_notes.md</code>); Stanford Hazy Research LegalBench (<code>docs/methodology_sources/legalbench_notes.md</code>); Specific Prompt-Based Harness Guide §01–07.</li>
    <li><b>Аудит конкурентов:</b> AI Lawyer (<code>app.ailawyer.pro</code>), Яндекс Нейроюрист (<code>neurolegal.ya.ru/expert</code>), обзор зарубежных решений Spellbook / Harvey / Luminance — <code>docs/competitor_audit.md</code>.</li>
    <li><b>Воспроизводимые артефакты репозитория:</b> <code>data/corpus/clean/clean_manifest.json</code>, <code>data/evaluation/blind_holdout_v1.json</code>, <code>data/evaluation/unseen_honest_v2.json</code>, <code>data/evaluation/realistic_pairs_v2_specs.json</code>, <code>data/evaluation/bad_full_docs_v1.json</code>, <code>data/evaluation/gold_segmentation_v1.json</code>, <code>results/blind-holdout-v1-ab.json</code>, <code>results/unseen-honest-v2-ab.json</code>, <code>results/realistic-pairs-v2-ab.json</code>, <code>results/segmentation-eval-v3.json</code>, <code>results/bad-full-docs-e2e-v3.json</code>, <code>results/clean-real-full-docs-e2e-v4.json</code>, <code>results/competitor-comparison-v2.json</code>, <code>results/model-comparison-v5.json</code>, <code>results/decision-model-pilot-v1.json</code>.</li>
  </ul>
</details>

<footer class="foot">
  Воспроизведение: <code>.venv/bin/python generate_stage3_revision_report.py</code> · <code>.venv/bin/python -m unittest discover -s tests -v</code><br>
  Репозиторий: <code>github.com/nvtm03/LegalTech</code> (ветка <code>stage3-revision</code>) · Дата генерации: __STAMP__ · Автономный HTML без внешних сетевых запросов и клиентского хранилища.
</footer>

</main>
<script>__JS__</script>
</body>
</html>"""

    replacements = {
        "__CSS__": css,
        "__JS__": js.replace("__DATA_JSON__", data_payload),
        "__METHOD_VER__": escape(METHODOLOGY_VERSION),
        "__STAMP__": escape(stamp),
        "__PY_TESTS__": _ru_plural(py_tests_count, "Python-тест", "Python-теста", "Python-тестов"),
        "__CLEAN_NUM__": str(len(clean_records)),
        "__CLEAN_DOCS__": escape(clean_docs_str),
        "__CLEAN_ADJ_GEN__": escape(clean_adj_gen),
        "__COMPANIES_GEN__": escape(companies_gen_str),
        "__BLIND_F1_V6__": str(blind_f1_v6),
        "__BLIND_F1_CHK__": str(blind_f1_chk),
        "__BLIND_SPEC_V6__": str(blind_spec_v6),
        "__BLIND_SPEC_CHK__": str(blind_spec_chk),
        "__BLIND_FALSE_OQ__": str(blind_false_oq),
        "__BLIND_JUDGE_CALLS__": str(blind_judge_calls),
        "__HON_JUDGE_CALLS__": str(hon_judge_calls),
        "__BAD_ALL_RISKS__": str(bad_all_risks),
        "__HON_F1_V6__": str(hon_f1_v5),
        "__HON_F1_CHK__": str(hon_f1_chk),
        "__SEG_F1__": str(seg_f1),
        "__RH_F1__": str(rh_f1),
        "__RULE_F1__": str(rule_f1),
        "__BT_ACC__": str(bt_acc),
        "__BAD_RISK_HITS__": str(bad_risk_hits),
        "__BAD_RISK_TOT__": str(bad_risk_tot),
        "__BAD_REL_HITS__": str(bad_rel_hits),
        "__BAD_REL_VERB__": str(bad_rel_verb),
        "__BAD_REL_TOT__": str(bad_rel_tot),
        "__BAD_CONT_TOTAL__": str(bad_cont_total),
        "__BAD_ALL_RELS__": str(bad_all_rels),
        "__CLEAN_OK__": str(clean_ok),
        "__CLEAN_TOT__": str(clean_tot),
        "__CLEAN_RELS_STR__": escape(clean_rels_str),
        "__DEC_EXACT_PCT__": str(dec_exact_pct),
        "__TOTAL_SOURCES__": str(len(corpus_rows)),
        "__CLEAN_TOTAL_NUM__": str(len(clean_records)),
        "__TREE_CODE__": escape(tree_excerpt),
        "__JUDGE_CODE__": escape(judge_excerpt),
        "__E2E_CARDS__": "".join(e2e_cards),
    }
    for k, v in replacements.items():
        html_doc = html_doc.replace(k, v)
    return html_doc


def main() -> None:
    out = ROOT / "reports/LegalTech-stage3-revision.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    html = build_report()
    out.write_text(html, encoding="utf-8")
    print(f"Wrote {out} ({len(html.encode('utf-8'))} bytes)")


if __name__ == "__main__":
    main()
