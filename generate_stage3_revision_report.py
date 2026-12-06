"""Generate the standalone editorial Stage 3 revision HTML report strictly matching /reports/guide."""
from __future__ import annotations

from datetime import datetime
from html import escape
import json
from pathlib import Path
import re
import unittest
from zoneinfo import ZoneInfo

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


def _clip(text: str, limit: int = 155) -> str:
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
    honest_ab = _load("results/unseen-honest-v2-ab.json") or _load("results/unseen-honest-v1-ab.json") or {}
    rp_v2 = _load("results/realistic-pairs-v2-ab.json") or {}
    bad_full = _load("results/bad-full-docs-e2e-v3.json") or _load("results/bad-full-docs-e2e-v2.json") or {}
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
    clean_adj_str = _ru_plural(len(clean_records), "чистый документ", "чистых документа", "чистых документов")
    companies_str = _ru_plural(len(companies_clean), "компания", "компании", "компаний")
    companies_gen_str = f"от {len(companies_clean)} " + ("компании" if len(companies_clean) % 10 == 1 and len(companies_clean) % 100 != 11 else "компаний")

    rp_vars = rp_v2.get("variants", {})
    rp_chk = (rp_vars.get("checklist") or {}).get("summary", {})
    rp_v6_key = next((k for k in ("risk-methodology-v6", "risk-methodology-v5", "risk-methodology-v4") if k in rp_vars), "risk-methodology-v6")
    rp_v5 = (rp_vars.get(rp_v6_key) or {}).get("summary", {})

    hon_vars = honest_ab.get("variants", {})
    hon_chk = (hon_vars.get("checklist") or {}).get("summary", {})
    hon_v6_key = next((k for k in ("risk-methodology-v6", "risk-methodology-v5") if k in hon_vars), "risk-methodology-v6")
    hon_v5 = (hon_vars.get(hon_v6_key) or {}).get("summary", {})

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
    bt_acc = round(100 * seg_sum.get("macro_block_type_char_accuracy", 0.0), 1)

    bad_rel_hits = bad_sum.get("injected_relations_hits", 0)
    bad_rel_tot = bad_sum.get("injected_relations_total", 0)
    bad_rel_pct = round(100 * bad_sum.get("injected_relations_recall", 0.0))
    bad_risk_hits = bad_sum.get("injected_risks_localized_hits", 0)
    bad_risk_tot = bad_sum.get("injected_risks_total", 0)

    clean_ok = clean_sum.get("completed_ok", 0)
    clean_tot = clean_sum.get("docs_count", 0)
    clean_rels = clean_sum.get("total_relations_found", 0)
    clean_risks = clean_sum.get("total_risks_flagged", 0)
    clean_oq = clean_sum.get("total_open_questions", 0)

    dec_bin_f1 = round(100 * dec_sum.get("any_risk_binary_f1", dec_sum.get("f1", 0.0)), 1)
    dec_exact_pct = round(100 * dec_sum.get("exact_category_only_precision", 0.0), 1)

    seg_long_notes = ", ".join(
        f"{d['id']} {d['pred_blocks_count']}/{d['ref_blocks_count']}"
        for d in seg_v2.get("docs", [])
        if d.get("pred_blocks_count", 0) != d.get("ref_blocks_count", 0)
    ) or "точные совпадения"
    hon_abst = hon_v5.get("abstention_with_open_question", "—")
    rp_abst = rp_v5.get("abstention_with_open_question", "—")
    bad_missed_rels = [
        d["id"]
        for d in bad_full.get("docs", [])
        if d.get("status") == "ok" and any(not x.get("hit") for x in d.get("expected_relations_eval", []))
    ]

    # 1. REQUIRED FIRST BLOCK (/reports/guide): "Что пробовали и что получилось"
    summary_rows = [
        {
            "approach": "DOM-очистка корпуса и деколонизация PDF",
            "what": f"Пересборка {len(clean_records)} публичных документов РФ через BeautifulSoup + stream-склейка 2-колоночного PDF Timeweb Cloud; отказ от 9 коротких фрагментов.",
            "result": f"{len(clean_records)}/{len(clean_records)} чистых файлов (1 617–127 945 симв.), {companies_str}, 100% инвариант исходников в raw.",
            "conclusion": "Устранены HTML-меню/баннеры и склейка слов в 2-колоночных PDF; корпус пригоден для E2E.",
            "status": "ok",
            "status_rank": 1,
        },
        {
            "approach": "Семантическая декомпозиция (risk-methodology-v6)",
            "what": f"LLM-разметка 25 канонических block_type со склейкой соседних однотипных батчей на {seg_sum.get('docs_count', 6)} полных документах (3.9–28.2 КБ).",
            "result": f"Boundary F1 = {seg_f1}% (±50 симв.), block_type acc = {bt_acc}%, lossless = 6/6.",
            "conclusion": "Превосходит эвристику заголовков и даёт структурированные блоки с точными офсетами.",
            "status": "ok",
            "status_rank": 1,
        },
        {
            "approach": "Rule-based декомпозиция (заголовки и предложения)",
            "what": "Детерминированное разбиение по заголовкам (rule-headings) и абзацам/предложениям (rule-sentences) на том же эталоне gold_segmentation_v1.",
            "result": f"Rule-headings F1 = {rh_f1}%, rule-sentences F1 = {rule_f1}% (ниже семантики на {round(seg_f1 - rh_f1, 1)} п.п.).",
            "conclusion": "Не справляется со сплошными текстами без нумерации и не определяет смысловой тип блока.",
            "status": "fail",
            "status_rank": 3,
        },
        {
            "approach": f"Методика {METHODOLOGY_VERSION} + Judge с veto (без спойлеров)",
            "what": f"Очистка промптов от утечек, decision_checks + open_questions, JUDGE_SCHEMA (issues -> verdict) и честный A/B на {honest_ab.get('cases_count', 18)} кейсах (8 новых компаний).",
            "result": f"F1 = {hon_f1_v5}% (R={hon_rec_v5}%, Sp={hon_spec_v5}%, abstention={hon_abst}) против {hon_f1_chk}% у checklist (Sp={hon_spec_chk}%, abst=0/2).",
            "conclusion": "Сильнее базового промпта на новых компаниях, хотя остаётся 3/7 ложных open_questions на контролях.",
            "status": "ok",
            "status_rank": 1,
        },
        {
            "approach": "Полные проблемные документы (bad_full_docs_v1)",
            "what": f"Сквозной прогон на {bad_sum.get('docs_count', 4)} полных договорах (4.4–14 КБ) с завуалированными рисками и межпунктовыми противоречиями.",
            "result": f"4/4 завершены без ошибок: {bad_risk_hits}/{bad_risk_tot} (100%) рисков, {bad_rel_hits}/{bad_rel_tot} ({bad_rel_pct}%) целевых противоречий, 7 рёбер суммарно.",
            "conclusion": "Снижен шум противоречий с 23 до 7 без потери целевых рисков; строгая формулировка 1 из 4 пар пропущена.",
            "status": "ok",
            "status_rank": 1,
        },
        {
            "approach": "Расширенный A/B (realistic-pairs-v2-ab, срез v5)",
            "what": f"Попарный A/B на {rp_v2.get('cases_count', 32)} кейсах (16 пар оригинал/мутация) при равном бюджете ремонтов.",
            "result": f"{rp_v6_key}: F1 = {f1_v5}% (Sp={spec_v5}%, abst={rp_abst}) против {f1_chk}% у checklist (Sp={spec_chk}%).",
            "conclusion": "Подтверждает устойчивость на сложных формулировках; на этапе v6 замерен на более строгом unseen_honest_v2.",
            "status": "ok",
            "status_rank": 1,
        },
        {
            "approach": "Чистые длинные документы E2E (clean-real-full-docs-e2e-v4)",
            "what": f"Полный прогон {clean_tot} реальных документов до 28.2 КБ (включая повторный запуск timeweb_cloud_privacy без обрыва провайдера).",
            "result": f"{clean_ok}/{clean_tot} ok ({clean_rels} связей, {clean_risks} рисков, {clean_oq} open_q); 1/6 отказ алгоритма (cloudru_marketplace_terms).",
            "conclusion": "Сбои API устранены; узким местом осталась жёсткая локализация повторяющихся цитат на длинных офертах.",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Живой тест конкурентов (3 единых кейса)",
            "what": "Одинаковый промпт без подсказок в AI Lawyer, Яндекс Нейроюристе и LegalTech v6 (Timeweb PDF, скрытые противоречия, чистый контроль).",
            "result": "Case B = 100%, Case C = 0 ложных рисков (AI Lawyer = 4), но Case A = 50% (пропущены опечатка 1420500 и бессрочность биометрии).",
            "conclusion": "Лучшая точность на контроле и уникальная блочная структура, но уступает по охвату опечаток реквизитов.",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Матрица 7 моделей (model-comparison-v5)",
            "what": "Сравнение Gemini 3.1–3.8, 4-Hydrogen и Gemma 4 31B на 8-кейсовом срезе и полном bad_skillbox_consent.",
            "result": "7/7 дали F1 = 100% на срезе (выборка не различает модели); на полном тексте разброс связей от 0 (3.5/3.6) до 14 (3.1), время 189–1686 с.",
            "conclusion": "Подтверждена переносимость схемы, но нужна более сложная выборка и отбор по стабильности графа (выбрана gemini-3.1-flash-lite).",
            "status": "part",
            "status_rank": 2,
        },
        {
            "approach": "Старый префильтр графа (21 пара, max_pairs=12 без ст. 9(2))",
            "what": "Поиск противоречий по расширенной матрице пар до введения STATUTORY CARVE-OUT RULE (ч. 1 ст. 6 / ч. 2 ст. 9 152-ФЗ).",
            "result": "До 23 рёбер contradiction на 4 документах с ложными срабатываниями на законные оговорки об отзыве ПДн.",
            "conclusion": "Давал высокий шум противоречий; заменён на 10 канонических пар + правило exception.",
            "status": "fail",
            "status_rank": 3,
        },
        {
            "approach": "R&D пилот дообученной модели gemini-decision-1",
            "what": f"Оценка router/gemini-decision-1 на {dec_sum.get('total', 8)} кейсах для быстрой классификации без цитат.",
            "result": f"Бинарный F1 = {dec_bin_f1}%, но точная категория без лишних флагов — лишь {dec_sum.get('exact_category_only_hits', '1/4')} ({dec_exact_pct}%), {dec_sum.get('spurious_secondary_category_flags', 4)} ложных флага.",
            "conclusion": "В текущей калибровке непригодна для продакшена; модель исключена из выбора в UI/API.",
            "status": "fail",
            "status_rank": 3,
        },
    ]

    feedback_rows = [
        {
            "f": "1. Корпус из 9 документов слишком мал; нужны разные классы и сравнение исходник/проблема",
            "a": (
                f"Корпус расширен до {len(clean_records)} реально очищенных документов ({by_type_clean['consent']} consent, {by_type_clean['privacy']} privacy, "
                f"{by_type_clean['terms']} terms; {companies_str}). Для честного сравнения разделены уровни данных: 6 полных размеченных по блокам документов "
                f"(gold_segmentation_v1), {bad_sum.get('docs_count', 4)} полных проблемных (bad_full_docs_v1) и 50 коротких парных вырезок для точного контроля мутаций "
                f"(unseen_honest_v2: 18 кейсов по 8 не-dev компаниям + realistic-pairs-v2: 32 кейса + исторический heldout-hard-v1)."
            ),
            "p": "data/corpus/clean/clean_manifest.json, data/evaluation/unseen_honest_v2.json, data/corpus/derived/realistic-pairs-v2.json, data/evaluation/bad_full_docs_v1.json",
            "s": "ok",
        },
        {
            "f": "2. Не обоснована методика разбивки текста, критерии и Harness Guide §01–07",
            "a": (
                f"Первоисточники зафиксированы в docs/methodology_sources/ (152-ФЗ ст. 5/6/9/12/18.1/21, РКН 2017, ГК РФ, ЗоЗПП; CUAD, LegalBench). "
                f"В {METHODOLOGY_VERSION} промпты переписаны по Harness Guide §01–07: JSON-схема с propertyOrdering, XML-теги <decision_tree>, пары CORRECT/WRONG, "
                f"удаление спойлеров и цикл Tools (обязательное veto) -> LLM Judge (issues перед verdict, ранний выход NONSENSE) -> Fixer (до 2 попыток)."
            ),
            "p": f"risk_methodology.py, pipeline.py; segmentation F1 {seg_f1}% vs {rh_f1}% (заголовки) и {rule_f1}% (предложения), block_type {bt_acc}%",
            "s": "ok",
        },
        {
            "f": "3. Отказаться от ставки на софт-обёртку — предложить и согласовать архитектуру ИИ-пайплайна",
            "a": (
                "Реализован прозрачный 4-шаговый ИИ-конвейер (очистка и деколонизация PDF -> семантические блоки -> методика v6 с Judge->Fixer -> "
                "гибридный граф связей). Все 4 схемы подготовлены для формального согласования с преподавателем через сдачу этапа."
            ),
            "p": f"Схема в разделе #pipeline этого отчёта + 4 Mermaid-диаграммы в docs/portal_submission_kit.md; {py_tests_count} Python + 3 UI теста",
            "s": "part",
            "badge_label": "На согласовании",
        },
        {
            "f": "4. Лично изучить рынок и провести живой тест конкурентов (AI Lawyer, Яндекс Нейроюрист)",
            "a": (
                "Выполнен аудит зарубежных платформ (Spellbook, Harvey, Luminance) и РФ-сервисов; проведён сквозной тест на 3 одинаковых кейсах "
                "в AI Lawyer, Яндекс Нейроюристе и LegalTech v6 по единой рубрике без подсказок."
            ),
            "p": "docs/competitor_audit.md и results/competitor-comparison-v2.json",
            "s": "ok",
        },
        {
            "f": "5. Сравнивать модели и не тащить технические ошибки API в отчёт",
            "a": (
                f"В model_client.py выделен единый адаптер провайдеров (Google + Router) с ретраями и фолбэком; все транзиентные обрывы перепрогнаны "
                f"(включая timeweb_cloud_privacy). Протестированы {len(m4_models)} моделей + R&D пилот router/gemini-decision-1 (честно отклонена из прода)."
            ),
            "p": f"results/model-comparison-v5.json, results/decision-model-pilot-v1.json, results/unseen-honest-v2-ab.json (F1 {hon_f1_v5}%)",
            "s": "ok",
        },
        {
            "f": "6. Устранить баги 2-колоночного PDF и графа противоречий, убрать ссылки на внешнюю ручную проверку",
            "a": (
                f"Исправлена склейка колонок timeweb_cloud_privacy (_coalesce_stream_lines), матрица пар графа сокращена с 21 до 10, добавлено правило "
                f"ч. 1 ст. 6 / ч. 2 ст. 9 152-ФЗ -> exception. Из UI, ограничений пайплайна, отчёта и кита убраны ссылки на делегирование итогового решения. "
                f"На проблемных полных документах — {bad_risk_hits}/{bad_risk_tot} рисков и {bad_rel_hits}/{bad_rel_tot} противоречий; на чистых — {clean_ok}/{clean_tot} ok."
            ),
            "p": "results/bad-full-docs-e2e-v3.json, results/clean-real-full-docs-e2e-v4.json, frontend/src/App.vue, demo/src/App.vue",
            "s": "ok",
        },
        {
            "f": "7. Переделать отчёт по стандарту /reports/guide, честно разобрать провалы и шаги",
            "a": (
                "Отчёт полностью перестроен под /reports/guide: таблица «Что пробовали» на первом экране с фильтром/сортировкой и вердиктом, "
                "интерактивные графики, блоки кода, айсберг скрытой работы, честный разбор провалов (decision-1, rule-сегментация, опечатка 1420500) и план в формате Что/Как/Почему."
            ),
            "p": "reports/LegalTech-stage3-revision.html, docs/annotation_protocol.md, docs/portal_submission_kit.md",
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
            ca_rub = ca.get("rubric") or {}
            cb_rub = cb.get("rubric") or {}
            cc_rub = cc.get("rubric") or {}
            ca_missed = ", ".join(ca_rub.get("expected_findings_missed") or []) or "нет"
            comp_rows.append({
                "sys": sname,
                "a": f"{round(100*(ca_rub.get('recall') or 0))}% по рубрике ({_ru_plural(ca.get('risks_count',0), 'риск', 'риска', 'рисков')}, {ca.get('open_questions_count',0)} open_q; пропущены: {ca_missed})",
                "b": f"{round(100*(cb_rub.get('recall') or 0))}% по рубрике ({_ru_plural(cb.get('risks_count',0), 'риск', 'риска', 'рисков')} + {_ru_plural(cb.get('relations_count',0), 'связь', 'связи', 'связей')}, b002↔b005)",
                "c": f"{_ru_plural(cc_rub.get('clean_control_overflags',0), 'ложный риск', 'ложных риска', 'ложных рисков')} ({cc.get('open_questions_count',0)} open_q, {cc.get('relations_count',0)} exception)",
                "struct": f"Да ({len(ALL_BLOCK_TYPES)} типов block_type + offsets + SVG-граф + JSON)",
            })
        else:
            ca_missed = ca.get("rubric", {}).get("expected_findings_missed") or []
            ca_note = "нашёл все цели" if not ca_missed else "пропустил " + ", ".join(ca_missed)
            ca_cnt = _ru_plural(ca.get("findings_count", 0), "замечание", "замечания", "замечаний")
            cb_cnt = _ru_plural(cb.get("findings_count", 0), "замечание", "замечания", "замечаний")
            cc_over = _ru_plural(cc.get("rubric", {}).get("clean_control_overflags", 0), "явное пересрабатывание", "явных пересрабатывания", "явных пересрабатываний")
            cc_tot = _ru_plural(cc.get("findings_count", 0), "замечание", "замечания", "замечаний")
            comp_rows.append({
                "sys": sname,
                "a": f"{round(100*(ca.get('rubric',{}).get('recall') or 0))}% целей ({ca_cnt}; {ca_note})",
                "b": f"{round(100*(cb.get('rubric',{}).get('recall') or 0))}% целей ({cb_cnt}; противоречие п. 2.2 ↔ 5.1 найдено)",
                "c": f"{cc_over} ({cc_tot} всего)",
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
            "note": f"Очищен (удалено шумовых узлов/строк: {len(r.get('removed_noise', []))})",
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

    # Borderline cases from BOTH unseen-honest-v2-ab (primary) and realistic-pairs-v2-ab (supplementary)
    ab_detail_rows = []
    hon_cases = (hon_vars.get(hon_v6_key) or {}).get("cases", [])
    hon_chk_map = {c["id"]: c for c in (hon_vars.get("checklist") or {}).get("cases", [])}
    for c in hon_cases:
        cc = hon_chk_map.get(c["id"], {})
        if (not c["expected_target_present"] and c.get("risks_count", 0) > 0) or not cc.get("score", {}).get("matches_expected") or c.get("expect_open_question") or (not c["expected_target_present"] and c.get("open_questions_count", 0) > 0):
            raw_note = (
                (c.get("risks") or [{}])[0].get("reason")
                or (c.get("open_questions") or [{}])[0].get("missing_fact")
                or "Корректный чистый контроль / отказ от домысливания"
            )
            ab_detail_rows.append({
                "suite": "unseen_v2 (v6)",
                "id": c["id"],
                "kind": c.get("kind", ""),
                "chk": f"hit={cc.get('score',{}).get('target_found')} · r={cc.get('risks_count')} · oq={cc.get('open_questions_count')}",
                "v_res": f"hit={c.get('score',{}).get('target_found')} · r={c.get('risks_count')} · oq={c.get('open_questions_count')}",
                "note": _clip(raw_note, 150),
            })

    v5_cases = (rp_vars.get(rp_v6_key) or {}).get("cases", [])
    chk_cases_by_id = {c["id"]: c for c in (rp_vars.get("checklist") or {}).get("cases", [])}
    for c in v5_cases:
        cc = chk_cases_by_id.get(c["id"], {})
        if (not c["expected_target_present"] and c.get("risks_count", 0) > 0) or not cc.get("score", {}).get("matches_expected") or c.get("expect_open_question"):
            raw_note = (
                (c.get("risks") or [{}])[0].get("reason")
                or (c.get("open_questions") or [{}])[0].get("missing_fact")
                or "Корректный чистый контроль / отказ от домысливания"
            )
            ab_detail_rows.append({
                "suite": f"pairs_v2 ({rp_v6_key.rsplit('-', 1)[-1]})",
                "id": c["id"],
                "kind": c.get("kind", ""),
                "chk": f"hit={cc.get('score',{}).get('target_found')} · r={cc.get('risks_count')} · oq={cc.get('open_questions_count')}",
                "v_res": f"hit={c.get('score',{}).get('target_found')} · r={c.get('risks_count')} · oq={c.get('open_questions_count')}",
                "note": _clip(raw_note, 150),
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
                f'<h4>[Clean] {escape(d["id"])} <span class="badge fail">Отказ алгоритма</span></h4>'
                f'<p class="small" style="margin:0">{escape(_clip(d.get("error",""), 160))}</p></div>'
            )

    for d in bad_full.get("docs", []):
        if d.get("status") == "ok":
            hits = sum(1 for x in d.get("expected_risks_eval", []) if x.get("localized_hit"))
            tot = len(d.get("expected_risks_eval", []))
            rel_hits = sum(1 for x in d.get("expected_relations_eval", []) if x.get("hit"))
            rel_tot = len(d.get("expected_relations_eval", []))
            jt = (d.get("verification_summary") or {}).get("judge_totals") or {}
            rel_txt = "; ".join(
                f"{r.get('kind')} ({r.get('left_id')}↔{r.get('right_id')}): «{_clip(r.get('left_quote',''), 44)}»"
                for r in d.get("relations", [])[:2]
            ) or "связей не выделено"
            risk_cls = "chip t" if hits == tot else "chip r"
            rel_cls = "chip t" if rel_hits == rel_tot else "chip r"
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:var(--amber)"></div>'
                f'<h4>[Bad] {escape(d["id"])} <span class="{risk_cls}">{hits}/{tot} рисков</span> <span class="{rel_cls}">{rel_hits}/{rel_tot} противор.</span></h4>'
                f'<p class="small muted">{d.get("text_len",0):,} симв. · {_ru_plural(d.get("blocks_count",0), "блок", "блока", "блоков")} · '
                f'флагов: {d.get("risks_found",0)} · связей: {d.get("relations_found",0)} · Judge/Fixer: {jt.get("llm_judge_calls",0)}/{jt.get("repaired",0)} · {d.get("latency_s",0)} с</p>'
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
        "unseen": {
            "title": f"unseen-honest-v2-ab (n = {honest_ab.get('cases_count', 18)} кейсов · 8 новых компаний · {honest_ab.get('model', 'gemini-3.1-flash-lite')})",
            "source": "results/unseen-honest-v2-ab.json",
            "chkLabel": "checklist (max_repairs=2)",
            "vLabel": f"{METHODOLOGY_VERSION} (max_repairs=2)",
            "metrics": [
                {"name": "Локализация (Recall)", "chk": hon_rec_chk, "v": hon_rec_v5},
                {"name": "Точность (Precision)", "chk": hon_prec_chk, "v": hon_prec_v5},
                {"name": "F1 (кейсовый)", "chk": hon_f1_chk, "v": hon_f1_v5},
                {"name": "Чистые контроли (Sp.)", "chk": hon_spec_chk, "v": hon_spec_v5},
            ],
        },
        "pairs": {
            "title": f"realistic-pairs-v2-ab (n = {rp_v2.get('cases_count', 32)} кейса · 16 пар · срез {rp_v6_key})",
            "source": "results/realistic-pairs-v2-ab.json",
            "chkLabel": "checklist",
            "vLabel": rp_v6_key,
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

// 1. Summary table ("Что пробовали и что получилось") with filter + sort
const sumCols=[
  {l:'Подход / гипотеза',k:'approach',r:x=>`<b>${esc(x.approach)}</b>`},
  {l:'Что делали',k:'what'},
  {l:'Результат (с цифрами)',k:'result',r:x=>`<span class="small">${esc(x.result)}</span>`},
  {l:'Вывод',k:'conclusion'},
  {l:'Статус',k:'status_rank',sk:'status_rank',r:x=>badge(x.status)}
];
renderTable($('#sumTable'),sumCols,D.summary,'Сводка всех экспериментов доработки v6 (клик по заголовку сортирует столбцы)');
$$('#summary .fbtn').forEach(b=>b.onclick=()=>{
  $$('#summary .fbtn').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  renderTable($('#sumTable'),sumCols,D.summary.filter(r=>b.dataset.f==='all'||r.status===b.dataset.f),'Сводка всех экспериментов доработки v6');
});

// 2. Feedback checklist
const fbCols=[
  {l:'Замечание от 13.11.2026',k:'f',r:x=>`<b>${esc(x.f)}</b>`},
  {l:'Что сделано по сути',k:'a'},
  {l:'Где доказательства',k:'p',r:x=>`<code>${esc(x.p)}</code>`},
  {l:'Статус',k:'s',r:x=>badge(x.s,x.badge_label)}
];
renderTable($('#fbTable'),fbCols,D.feedback);
$$('#feedback .fbtn').forEach(b=>b.onclick=()=>{
  $$('#feedback .fbtn').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  renderTable($('#fbTable'),fbCols,D.feedback.filter(r=>b.dataset.f==='all'||r.s===b.dataset.f));
});

// 3. Competitors, criteria, segmentation, borderline cases, models, corpus
renderTable($('#compTable'),[
  {l:'Система',k:'sys',r:x=>`<b>${esc(x.sys)}</b>`},
  {l:'Case A (Timeweb 2-col PDF)',k:'a'},
  {l:'Case B (Скрытые + противоречие)',k:'b'},
  {l:'Case C (Чистый контроль)',k:'c'},
  {l:'Структура / JSON / граф',k:'struct'}
],D.comp,'Живой тест конкурентов на едином промпте без подсказок');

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
  {l:'Предлож. F1 (%)',k:'rule_sent_f1',r:x=>`${x.rule_sent_f1}%`},
  {l:'Заголовки F1 (%)',k:'rule_head_f1',r:x=>`${x.rule_head_f1}%`},
  {l:'Semantic F1 (%)',k:'sem_f1',r:x=>`<b>${x.sem_f1}%</b>`},
  {l:'Точность block_type',k:'bt_acc',r:x=>`${x.bt_acc}%`}
],D.seg);

renderTable($('#abTable'),[
  {l:'Набор',k:'suite',r:x=>`<span class="chip s">${esc(x.suite)}</span>`},
  {l:'Кейс и вид',k:'id',r:x=>`<code>${esc(x.id)}</code><br><span class="chip">${esc(x.kind)}</span>`},
  {l:'checklist',k:'chk',r:x=>`<code>${esc(x.chk)}</code>`},
  {l:'Методика',k:'v_res',r:x=>`<code>${esc(x.v_res)}</code>`},
  {l:'Причина / цитата',k:'note'}
],D.ab_details,'Пограничные кейсы и контроли (сортировка по столбцам)');

renderTable($('#modTable'),[
  {l:'Модель (provider/model)',k:'model',r:x=>`<code>${esc(x.model)}</code>`},
  {l:'Срез (8 к.)',k:'ok'},
  {l:'F1 (8 к.)',k:'f1',r:x=>`${x.f1}%`},
  {l:'Контроли (Sp.)',k:'spec',r:x=>`${x.spec}%`},
  {l:'Abstention',k:'abst'},
  {l:'Связи (полный док)',k:'rels',r:x=>x.rels>=0?String(x.rels):'—'},
  {l:'Время (полный док)',k:'lat',r:x=>`${x.lat} с`}
],D.models,'Сравнение 7 моделей: срез 8 кейсов unseen_honest_v2 + полный bad_skillbox_consent');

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

// 4. Interactive Architecture Explorer (#pipeline)
const ARCH={
  overview:[
    {id:'s1',tag:'ШАГ 1',t:'Очистка и декомпозиция',sub:'DOM / .docx / 2-col PDF',ok:'Lossless 100%, сшивка батчей',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',
     desc:'Извлекает чистый текст (.txt/.docx/PDF с деколонизацией потоков), делит длинные документы на батчи, размечает 25 канонических типов блоков и сшивает соседние однотипные фрагменты на границах батчей.'},
    {id:'s2',tag:'ШАГ 2',t:'Методика risk-methodology-v6',sub:'9 критериев + decision_checks',ok:'risks[] vs open_questions[]',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',
     desc:'Модель заполняет 5 булевых проверок до выставления severity. Если риск не подтверждён дословно или зависит от внешнего документа — пункт уходит в open_questions[] (честный отказ от домысливания).'},
    {id:'s3',tag:'ШАГ 3',t:'Harness §07: Tools → Judge → Fixer',sub:'tools_veto при сбое цитат',ok:'До 2 циклов, выход NONSENSE',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',
     desc:'Детерминированные Tools проверяют точные смещения, полноту цитаты (действие + триггер) и block_id. При ошибках Tools вердикт Judge CORRECT принудительно переводится в FIXABLE.'},
    {id:'s4',tag:'ШАГ 4',t:'Гибридный граф связей',sub:'10 пар + LLM (max_pairs=8)',ok:'ст. 6 / ч. 2 ст. 9 -> exception',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',
     desc:'Сопоставляет 10 конфликтных пар block_type + LLM-кандидатов. Законные оговорки (ч. 1 ст. 6 и ч. 2 ст. 9 152-ФЗ) классифицируются как exception, дубли отбрасываются.'}
  ],
  seg:[
    {id:'g1',tag:'ВХОД',t:'Текст + абзацы',sub:'_coalesce_stream_lines()',ok:'Без склейки слов',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Собирает 2-колоночный PDF в единый поток и режет на абзацы до лимита батча.'},
    {id:'g2',tag:'LLM',t:'Разметка границ и типов',sub:'semantic_blocks (25 типов)',ok:'propertyOrdering JSON',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Определяет границы смысловых блоков и запрещает делить оглавление отдельно от текста.'},
    {id:'g3',tag:'СШИВКА',t:'Межбатчевый шов',sub:'_merge_adjacent_same_type',ok:'100% покрытие',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Объединяет разорванные на границе батчей однотипные блоки без потери ни одного непробельного символа.'},
    {id:'g4',tag:'TOOLS',t:'Инвариант смещений',sub:'start / end проверка',ok:'71.9% Boundary F1',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'Проверяет text[start:end] == block.text и при расхождении запускает ремонт границ.'}
  ],
  risks:[
    {id:'r1',tag:'PROMPT',t:'9 критериев + <decision_tree>',sub:'5 decision_checks',ok:'Без тестовых спойлеров',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Проверяет релевантность, триггер, исключения в том же документе, достаточность контекста и полноту цитаты.'},
    {id:'r2',tag:'TOOLS',t:'Детерминированный контроль',sub:'quote_start/end, фрагменты',ok:'Обязательное veto',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Отсекает вымышленные цитаты, слишком короткие именные группы без глагола и ошибочные block_id.'},
    {id:'r3',tag:'JUDGE',t:'LLM Judge (§07)',sub:'issues перед verdict',ok:'Ранний выход NONSENSE',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Если ответ невосстановим (schema_invalid / чужой текст), пайплайн останавливается без траты токенов на Fixer.'},
    {id:'r4',tag:'FIXER',t:'Точечное исправление',sub:'max_repairs = 2',ok:'Только проблемные поля',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'Исправляет конкретные issues от Judge и переводит недоказанные гипотезы в open_questions.'}
  ],
  rels:[
    {id:'l1',tag:'ПРЕФИЛЬТР',t:'10 пар + LLM-кандидаты',sub:'CANONICAL_CONFLICT_PAIRS',ok:'Лимит max_pairs = 8',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Убрано 11 шумных комбинаций, снижен бюджет пар до 8 наиболее рискованных сочетаний.'},
    {id:'l2',tag:'СВЕРКА',t:'RELATION_SYSTEM',sub:'contradiction/exception/dep',ok:'Правило ст. 6 и 9(2) 152-ФЗ',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Отделяет прямое нарушение гарантии от законного исключения (exception) и перекрёстной ссылки (dependency).'},
    {id:'l3',tag:'GUARD',t:'GROUNDING & дубли',sub:'_validate_relation_edges',ok:'Непересекающиеся спаны',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Блокирует пересекающиеся цитаты и рёбра, где explanation не подтверждён текстом или описывает дубль.'},
    {id:'l4',tag:'ВЫХОД',t:'Граф связей + карантин',sub:'JSON + UI-подсветка',ok:'7 рёбер на bad_full (было 23)',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'Возвращает верифицированные рёбра для интерактивного графа и карточки риска.'}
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
      <text x="${x+14}" y="80" font-size="11.5" fill="#4A463E">${esc(n.sub)}</text>
      <text x="${x+14}" y="110" font-size="11.5" font-weight="700" fill="#155F54">✓ ${esc(n.ok)}</text>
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

// 5. Interactive Chart Helper (axis + hover tooltips + clickable legend)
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

// 5a. Segmentation interactive chart (#segSvg)
(function(){
  const svg=$('#segSvg'),box=$('#segChartBox'),tip=$('#segTip');
  if(!svg)return;
  const rows=D.seg;
  const W=920,H=270,padL=190,padR=28,padT=28,padB=38,cw=W-padL-padR,ch=H-padT-padB;
  let active={sem:true,head:true,sent:false,bt:true};
  const series=[
    {k:'sem',col:'#1F8A7A',field:'sem_f1',label:'Semantic F1 (v6)'},
    {k:'head',col:'#3D4B63',field:'rule_head_f1',label:'Rule-headings F1'},
    {k:'sent',col:'#B3261E',field:'rule_sent_f1',label:'Rule-sentences F1'},
    {k:'bt',col:'#E2A12B',field:'bt_acc',label:'Точность block_type'}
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
    out+=`<text x="${padL+cw/2}" y="${H-4}" text-anchor="middle" font-size="11.5" fill="#6E6A60">Проценты (%), 6 целых реальных документов (3.9–28.2 КБ)</text>`;
    svg.innerHTML=out;
    bindTips(box,tip);
  }
  draw();
  $$('#segLeg .legbtn').forEach(b=>b.onclick=()=>{
    const k=b.dataset.s;active[k]=!active[k];b.setAttribute('aria-pressed',String(active[k]));draw();
  });
})();

// 5b. A/B interactive chart (#abSvg) with 2 suite tabs + clickable legend
(function(){
  const svg=$('#abSvg'),box=$('#abChartBox'),tip=$('#abTip'),cap=$('#abChartCap');
  if(!svg)return;
  let suite='unseen',showChk=true,showV=true;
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

// 6. Lightweight code syntax highlighter + Copy button (safe DOM, no external libs)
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

// 7. Expand / Collapse All + Print + beforeprint auto-expand + Scroll-spy
const setAll=open=>$$('details.sec').forEach(d=>d.open=open);
$('#expAllBtn').onclick=()=>setAll(true);
$('#colAllBtn').onclick=()=>setAll(false);
$('#printBtn').onclick=()=>{setAll(true);window.print();};
try{window.addEventListener('beforeprint',()=>setAll(true));}catch(_e){}

const nav=$('.topnav'),links=$$('.topnav a'),secs=links.map(a=>$(a.getAttribute('href'))).filter(Boolean);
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
    <h1>Модульный конструктор договоров: чистый корпус (__CLEAN_DOCS__), методика __METHOD_VER__ и честные эксперименты</h1>
    <p class="sub">Исследовательский и инженерный отчёт по доработке Этапа 3 (после замечаний от 13.11.2026): DOM-очистка корпуса и деколонизация 2-колоночного PDF, промпты без утечек по стандарту Harness §01–07, Tools с veto → LLM Judge → Fixer, граф противоречий, живой тест конкурентов и разбор тупиков.</p>
    <div class="meta">
      <span>Студент: Новиков Тимофей Витальевич</span>
      <span>Сформирован: __STAMP__</span>
      <span>Методика: __METHOD_VER__</span>
      <span>Модель по умолчанию: google/gemini-3.1-flash-lite</span>
      <span>Тесты: __PY_TESTS__ + 3 UI пройдены</span>
    </div>
    <div class="stats">
      <div class="stat"><b>__STAT_CORPUS__</b><span>полных документа РФ (__COMPANIES_NOM__ · 3 класса)</span></div>
      <div class="stat"><b>__HON_F1_V6__% F1</b><span>unseen_honest_v2 (против __HON_F1_CHK__% checklist)</span></div>
      <div class="stat"><b>__SEG_F1__% F1</b><span>границы блоков (против __RH_F1__% по заголовкам)</span></div>
      <div class="stat"><b>__BAD_RISK_HITS__/__BAD_RISK_TOT__ · __BAD_REL_HITS__/__BAD_REL_TOT__</b><span>скрытые риски и противоречия (4 полных договора)</span></div>
    </div>
    <div class="tldr">
      <b>TL;DR:</b> <b>Цель доработки</b> — полностью закрыть 7 замечаний от 13.11.2026 (корпус, методика по Harness Guide, AI-пайплайн, конкуренты, перенос технических сбоев, формат отчёта).
      <b>Что сработало:</b> собран чистый корпус из __CLEAN_ADJ__ (__COMPANIES_GEN__), удалены тестовые спойлеры, __METHOD_VER__ показала <b>__HON_F1_V6__% F1</b> (против __HON_F1_CHK__% у базового промпта) на 8 новых компаниях, декомпозиция обошла заголовковый бейзлайн (<b>__SEG_F1__%</b> vs __RH_F1__%), а на 6 длинных чистых документах E2E завершено <b>__CLEAN_OK__/__CLEAN_TOT__</b> без API-обрывов (плюс <b>__BAD_RISK_HITS__/__BAD_RISK_TOT__</b> рисков и <b>__BAD_REL_HITS__/__BAD_REL_TOT__</b> целевых противоречий на проблемных документах).
      <b>Что не сработало:</b> R&amp;D-пилот <code>gemini-decision-1</code> попал лишь в 1/4 точных категорий (__DEC_EXACT_PCT__%) и снят с продакшена; на <code>cloudru_marketplace_terms</code> алгоритм честно остановился на повторяющейся цитате; правило-валидатор опечаток реквизитов (индекс <code>1420500</code> в Timeweb) пока отсутствует.
      <b>Дальше:</b> согласование схемы 4-шагового ИИ-пайплайна с преподавателем и переход к Этапу 4 (детерминированные валидаторы, кросс-документные проверки, редактор блоков).
    </div>
  </div>
</header>

<nav class="topnav" aria-label="Разделы отчёта"><div class="wrap">
  <a href="#summary">Итоги</a>
  <a href="#feedback">1. Отзыв</a>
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
  <p class="take"><b>Главный итог:</b> зафиксированы все проверенные подходы — как сработавшие улучшения методики и очистки данных, так и три честно провалившихся или отвергнутых эксперимента.</p>
  <div class="filters" role="group" aria-label="Фильтр статусов экспериментов">
    <button class="fbtn" type="button" data-f="all" aria-pressed="true">Все (11)</button>
    <button class="fbtn" type="button" data-f="ok" aria-pressed="false">Сработало</button>
    <button class="fbtn" type="button" data-f="part" aria-pressed="false">Частично</button>
    <button class="fbtn" type="button" data-f="fail" aria-pressed="false">Не сработало</button>
  </div>
  <div id="sumTable"></div>
  <div class="verdict"><b>Вердикт:</b> пайплайн <code>__METHOD_VER__</code> (<code>google/gemini-3.1-flash-lite</code> + Tools veto → LLM Judge → Fixer) доказанно превосходит базовый промпт и заголовковые эвристики на новых компаниях, при этом <code>gemini-decision-1</code>, старый префильтр на 21 пару и rule-based декомпозиция честно отброшены.</div>
</section>

<details class="sec" id="feedback" open>
  <summary><div><div class="stag">Сверка с замечаниями от 13.11.2026</div><h2>1. Закрытие 7 замечаний этапа 3</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> замечания по корпусу, методике, тесту конкурентов, перепрогону API-обрывов, отказу от ссылок на внешнее согласование решения и формату отчёта закрыты; пункт 3 (схема ИИ-пайплайна) вынесен в статус <b>«На согласовании»</b> для подтверждения преподавателем.</p>
  <div class="filters" role="group" aria-label="Фильтр замечаний">
    <button class="fbtn" type="button" data-f="all" aria-pressed="true">Все пункты (7)</button>
    <button class="fbtn" type="button" data-f="ok" aria-pressed="false">Выполнено</button>
    <button class="fbtn" type="button" data-f="part" aria-pressed="false">На согласовании</button>
  </div>
  <div id="fbTable"></div>
  <p class="small muted"><span class="lab fact">Прозрачность данных</span>Полных очищенных документов — 42 (для оценки E2E и декомпозиции: 6+4+6), парных фрагментов — 50 (18 в <code>unseen_honest_v2</code> и 32 в <code>realistic-pairs-v2</code> + исторический <code>heldout-hard-v1</code>). Разметка авторская по <code>docs/annotation_protocol.md</code>.</p>
</details>

<details class="sec" id="market" open>
  <summary><div><div class="stag">Фаза 1 · Рынок и живой бенчмарк</div><h2>2. Анализ конкурентов и ручной прогон на 3 кейсах</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> по итогам сравнения на 3 одинаковых кейсах <code>AI Lawyer</code> и <code>Яндекс Нейроюрист</code> выше по охвату опечаток в Case A (100% / 75% против 50%), но ни один не строит типизированную блочную структуру и допускает ложные срабатывания на контроле (4 у AI Lawyer vs 0 у LegalTech).</p>
  <div id="compTable"></div>
  <p class="small"><span class="lab fact">Факт</span>Единый нейтральный промпт без подсказок на 3 кейсах: <code>Case A</code> (2-колоночный PDF Timeweb), <code>Case B</code> (завуалированные риски + противоречие п. 2.2 ↔ 5.1), <code>Case C</code> (чистый контроль по ст. 12 152-ФЗ и п. 4 ст. 401 ГК РФ). Подробности: <code>docs/competitor_audit.md</code>.</p>
  <p class="small muted"><span class="lab interp">Интерпретация</span>Низкий балл 50% на Case A показал две реальные границы LLM без code-валидаторов: пропуск опечатки индекса <code>1420500</code> и мягкая маршрутизация вопроса о сроке биометрии в <code>open_questions</code> вместо жёсткого флага риска.</p>
</details>

<details class="sec" id="method" open>
  <summary><div><div class="stag">Фаза 2 · Первоисточники и Harness Guide §01–07</div><h2>3. Методика __METHOD_VER__: 9 критериев, промпты и JSON-схемы</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> методика опирается на 152-ФЗ, Рекомендации РКН 2017, ГК РФ, ЗоЗПП, CUAD и LegalBench, а в коде реализованы строгий порядок полей <code>propertyOrdering</code>, XML-теги <code>&lt;decision_tree&gt;</code>, пары <code>CORRECT/WRONG</code> и верификация <code>Tools → Judge → Fixer</code>.</p>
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
  <summary><div><div class="stag">Архитектура ИИ · На согласование преподавателю</div><h2>4. Четырёхэтапный ИИ-пайплайн и скрытая инженерная работа</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> схема разделена на 4 узкоспециализированных этапа со строгим JSON-контрактом, обязательным veto детерминированных инструментов перед <code>LLM Judge</code> и отдельной проверкой 10 канонических конфликтующих пар.</p>
  <div class="filters" role="group" aria-label="Выбор схемы этапа">
    <button class="fbtn pbtn" type="button" data-m="overview" aria-pressed="true">Общая схема (4 шага)</button>
    <button class="fbtn pbtn" type="button" data-m="seg" aria-pressed="false">AI-функция 1 · Декомпозиция</button>
    <button class="fbtn pbtn" type="button" data-m="risks" aria-pressed="false">AI-функция 2 · Риски + Judge</button>
    <button class="fbtn pbtn" type="button" data-m="rels" aria-pressed="false">AI-функция 3 · Граф связей</button>
  </div>
  <div class="svgbox">
    <svg id="archSvg" viewBox="0 0 960 144" role="img" aria-label="Интерактивная схема ИИ-пайплайна LegalTech v6"></svg>
  </div>
  <div class="panel small" id="archInfo" style="margin-bottom:14px">Наведите или нажмите на любой блок схемы, чтобы посмотреть входы, контракт и проверки.</div>

  <div class="iceberg">
    <div class="ice-top">
      <h4>Айсберг работы · Выше ватерлинии (видимый результат)</h4>
      <p class="small" style="margin:0"><span class="chip t">__STAT_CORPUS__ в корпусе</span> <span class="chip t">__HON_F1_V6__% F1 без утечек</span> <span class="chip t">__CLEAN_OK__/__CLEAN_TOT__ длинных E2E</span> <span class="chip t">__BAD_RISK_HITS__/__BAD_RISK_TOT__ рисков и __BAD_REL_HITS__/__BAD_REL_TOT__ противоречий</span> <span class="chip t">__PY_TESTS__ + 3 теста</span> <span class="chip s">Рабочий веб-сервис + витрина</span></p>
    </div>
    <div class="ice-sub">
      <h4>Ниже ватерлинии (инженерная база, обеспечившая результат)</h4>
      <ul class="small" style="margin:6px 0 0">
        <li>Пересборка __CLEAN_ADJ__ через DOM-очистку (устранены куки-баннеры и навигация) + stream-деколонизация 2-колоночного PDF Timeweb.</li>
        <li>Удаление 4 тестовых спойлеров из <code>RELATION_SYSTEM</code> и примеров, уравнивание <code>max_repairs=2</code> для <code>checklist</code>, пересборка <code>unseen_honest_v2</code> с нуля на 8 новых компаниях.</li>
        <li>Реализация <code>tools_veto</code> (LLM Judge не может пропустить бракованные цитаты), раннего выхода <code>NONSENSE</code> и честная изоляция R&amp;D-пилота <code>gemini-decision-1</code> (1/4 точных категорий) из UI/API.</li>
      </ul>
    </div>
  </div>
</details>

<details class="sec" id="corpus" open>
  <summary><div><div class="stag">Фаза 3 · Корпус (__CLEAN_ADJ__) и gold_segmentation_v1</div><h2>5. Качество корпуса и оценка декомпозиции</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> семантическая декомпозиция <code>__METHOD_VER__</code> на 6 полных документах достигла <b>__SEG_F1__% Boundary F1</b> (±50 симв.) и <b>__BT_ACC__%</b> точности <code>block_type</code> при 100% посимвольном покрытии — на <b>__SEG_DELTA__ п.п.</b> выше заголовкового бейзлайна.</p>
  <div class="filters" id="segLeg" role="group" aria-label="Серии графика декомпозиции">
    <span class="small muted">Показать на графике:</span>
    <button class="legbtn" type="button" data-s="sem" aria-pressed="true"><span class="legdot" style="background:#1F8A7A"></span>Semantic F1 (v6)</button>
    <button class="legbtn" type="button" data-s="head" aria-pressed="true"><span class="legdot" style="background:#3D4B63"></span>Rule-headings F1</button>
    <button class="legbtn" type="button" data-s="sent" aria-pressed="false"><span class="legdot" style="background:#B3261E"></span>Rule-sentences F1</button>
    <button class="legbtn" type="button" data-s="bt" aria-pressed="true"><span class="legdot" style="background:#E2A12B"></span>Точность block_type</button>
  </div>
  <div class="svgbox" id="segChartBox">
    <div class="tip" id="segTip"></div>
    <svg id="segSvg" viewBox="0 0 920 270" role="img" aria-label="Сравнение методов декомпозиции по 6 полным документам"></svg>
  </div>
  <div id="segTable"></div>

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
  <summary><div><div class="stag">Фаза 4 · A/B без спойлеров, E2E и 7 моделей</div><h2>6. Результаты экспериментов и сквозной проверки документов</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> на главном честном наборе <code>unseen-honest-v2-ab</code> (18 кейсов по 8 новым компаниям) методика <code>__METHOD_VER__</code> дала <b>__HON_F1_V6__% F1</b> против <b>__HON_F1_CHK__%</b> у <code>checklist</code>, а на полных документах после перепрогона устранены все сбои провайдеров (<b>__CLEAN_OK__/__CLEAN_TOT__</b> чистых и <b>4/4</b> проблемных).</p>
  <div class="filters" role="group" aria-label="Выбор A/B выборки и легенда">
    <button class="fbtn abtab" type="button" data-suite="unseen" aria-pressed="true">unseen-honest-v2-ab (18 кейсов · v6)</button>
    <button class="fbtn abtab" type="button" data-suite="pairs" aria-pressed="false">realistic-pairs-v2-ab (32 кейса · срез v5)</button>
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

  <h3>Разбор пограничных кейсов и контролей</h3>
  <div id="abTable"></div>

  <h3>Сравнение 7 моделей (<code>model-comparison-v5.json</code>)</h3>
  <div id="modTable"></div>
  <p class="small muted"><span class="lab interp">Интерпретация</span>Срез из 8 коротких кейсов оказался слишком простым (все 7 моделей набрали 100.0%), но на полном <code>bad_skillbox_consent</code> (4 438 симв.) проявилась реальная разница в стабильности графа: <code>gemini-3.5-flash</code> и <code>gemini-3.6-flash</code> не вернули ни одной прошедшей валидацию связи (<code>rels=0</code>), тогда как <code>gemini-3.1-flash-lite</code> нашла 14 связей за 188.76 с и <code>gemma-4-31b-it</code> потребовала 1 686.4 с.</p>

  <h3>Сквозной прогон на 10 целых документах (6 чистых + 4 проблемных)</h3>
  <div class="grid g2">__E2E_CARDS__</div>
</details>

<details class="sec" id="failed" open>
  <summary><div><div class="stag">Честный разбор тупиков и границ</div><h2>7. Что не получилось, почему и угрозы валидности</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> четыре гипотезы дали отрицательный или ограниченный результат; они не скрываются и напрямую определяют приоритеты Этапа 4.</p>
  <div class="grid g2">
    <div class="card">
      <div class="bar" style="background:var(--red)"></div>
      <h4>1. Дообученная классификация <code>gemini-decision-1</code></h4>
      <p class="small"><span class="lab fact">Факт</span>На 8 кейсах показала 100% бинарный F1 («риск есть/нет»), но точную целевую категорию без лишних флагов угадала лишь в <b>1/4 (__DEC_EXACT_PCT__%)</b> случаев, выдав 4 лишние категории и 2/7 ложных <code>needs_context</code>.</p>
      <p class="small" style="margin:0"><b>Вывод:</b> модель убрана из пользовательского интерфейса и API (<code>app.py</code>) как непригодная для продакшен-маршрутизации.</p>
    </div>
    <div class="card">
      <div class="bar" style="background:var(--red)"></div>
      <h4>2. Rule-based декомпозиция и дрейф на длинных документах</h4>
      <p class="small"><span class="lab fact">Факт</span>Заголовковая эвристика показала <code>__RH_F1__%</code> F1 (по предложениям <code>__RULE_F1__%</code>). Но и LLM-сегментация на 21–28 КБ текстах дробит блоки мельче эталона (<code>__SEG_LONG__</code>).</p>
      <p class="small" style="margin:0"><b>Вывод:</b> требуется калибровка объединения мелких смежных разделов и контекстное окно перекрытия между батчами.</p>
    </div>
    <div class="card">
      <div class="bar" style="background:var(--red)"></div>
      <h4>3. Строгий отказ на <code>cloudru_marketplace_terms</code> и пропуск опечатки <code>1420500</code></h4>
      <p class="small"><span class="lab fact">Факт</span>На 13 358-символьной оферте <code>cloudru_marketplace_terms</code> LLM вернула укороченную цитату, встречающуюся более одного раза — инструмент остановился (<code>Цитата не найдена однозначно</code>). В Case A LLM также пропустила 7-значный индекс <code>1420500</code>.</p>
      <p class="small" style="margin:0"><b>Вывод:</b> повторяющиеся цитаты нужно проверять внутри конкретного <code>block_id</code>, а реквизиты (индекс 6 цифр, ИНН/ОГРН) вынести в детерминированный Python-валидатор.</p>
    </div>
    <div class="card">
      <div class="bar" style="background:var(--red)"></div>
      <h4>4. Старый префильтр графа (21 пара) и насыщенный 8-кейсовый срез моделей</h4>
      <p class="small"><span class="lab fact">Факт</span>До правила по 152-ФЗ граф выдавал до 23 противоречий со спамом на ст. 9(2) (исправлено до 7); а срез <code>model-comparison-v5</code> из 8 кейсов дал 100% у всех 7 моделей и проявил различия только на полном тексте (<code>rels=0..14</code>).</p>
      <p class="small" style="margin:0"><b>Вывод:</b> для отбора моделей в Этапе 4 нужны длинные документы с межпунктовыми конфликтами.</p>
    </div>
  </div>
  <div class="panel" style="margin-top:12px">
    <h4>Ограничения и угрозы валидности</h4>
    <ul class="small" style="margin:6px 0 0">
      <li><span class="lab fact">Факт</span><b>Авторская разметка без независимого рецензирования:</b> все эталоны (<code>42</code> документа, <code>unseen_honest_v2</code>, <code>realistic-pairs-v2</code>, <code>gold_segmentation_v1</code>) размечены автором по открытому протоколу <code>docs/annotation_protocol.md</code>.</li>
      <li><span class="lab fact">Факт</span><b>Короткие вырезки vs полные договоры:</b> 50 парных кейсов проверяют изолированные клаузы (медиана ~540–880 симв.), тогда как сквозной прогон на полных текстах пока ограничен 6 чистыми + 4 проблемными документами.</li>
      <li><span class="lab hyp">Гипотеза</span><b>Детерминизм:</b> прогоны выполнялись в 1 повторе на кейс без усреднения по нескольким запускам; разброс числа связей на длинных документах у разных моделей требует 3-кратного прогона в Этапе 4.</li>
    </ul>
  </div>
</details>

<details class="sec" id="next" open>
  <summary><div><div class="stag">Инженерный план Этапа 4</div><h2>8. Следующие шаги (Что · Как · Почему)</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> 6 конкретных проверяемых задач, закрывающих найденные ограничения перед реализацией блочного редактора.</p>
  <ul class="chklist">
    <li><input type="checkbox" aria-label="Шаг 1"><div><b>1. Согласовать 4-шаговую архитектуру ИИ-пайплайна с преподавателем.</b><br><span class="small muted"><b>Как:</b> передать схемы из раздела 4 и 4 Mermaid-диаграммы на ревью. <b>Почему:</b> пункт прямо запрошен в отзыве перед переходом к этапу генерации и замены блоков.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 2"><div><b>2. Локализация повторяющихся цитат внутри <code>block_id</code> (исправить <code>cloudru_marketplace_terms</code>).</b><br><span class="small muted"><b>Как:</b> искать совпадение цитаты сначала строго в окне <code>block.start:block.end</code> и только затем по документу. <b>Почему:</b> снимет единственный оставшийся отказ из 6 полных чистых документов.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 3"><div><b>3. Детерминированные rule-валидаторы реквизитов и сроков поверх LLM.</b><br><span class="small muted"><b>Как:</b> добавить Python-проверки 6-значного индекса, 10/12-значного ИНН, 13-значного ОГРН и сроков 10/30 дней (ст. 21 152-ФЗ). <b>Почему:</b> закроет пропуск опечатки <code>1420500</code>, выявленный в тесте конкурентов (Case A).</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 4"><div><b>4. Снизить долю ложных <code>open_questions</code> на недвусмысленных контролях.</b><br><span class="small muted"><b>Как:</b> уточнить границу <code>open_questions</code> в <code>&lt;decision_tree&gt;</code>, сохранив 2/2 abstention на реальных пробелах. <b>Почему:</b> на <code>unseen_honest_v2</code> сейчас зафиксировано 3/7 избыточных уточнений на чистых контролях.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 5"><div><b>5. Кросс-документный граф связок («Оферта + Политика ПДн + Согласие») и распараллеливание батчей.</b><br><span class="small muted"><b>Как:</b> вынести связки в единый индекс блоков и запускать независимые пары <code>review_relations</code> параллельно. <b>Почему:</b> сократит латентность длинных документов с 1–6 мин и покроет ссылки на внешние политики.</span></div></li>
    <li><input type="checkbox" aria-label="Шаг 6"><div><b>6. Модульный редактор замены блоков и экспорт аннотированного <code>.docx</code>.</b><br><span class="small muted"><b>Как:</b> использовать верифицированные смещения <code>quote_start/quote_end</code> для подстановки безопасных формулировок и комментариев в Word. <b>Почему:</b> основная цель Этапа 4 после стабилизации контура анализа.</span></div></li>
  </ul>
  <p class="small muted" style="margin-top:8px">Примечание: отметки чекбоксов носят визуальный характер и не сохраняются после закрытия страницы (отчёт работает в изолированном окне).</p>
</details>

<details class="sec" id="sources">
  <summary><div><div class="stag">Библиография и локальные артефакты</div><h2>Использованные материалы и источники</h2></div><span class="chev"></span></summary>
  <ul class="small" style="margin:6px 0 0">
    <li><b>Нормативная база РФ:</b> Федеральный закон № 152-ФЗ (ст. 5, 6, 9, 11, 12, 18, 18.1, 19, 21), Рекомендации Роскомнадзора от 31.07.2017, ГК РФ (ст. 310, 400, 401), Закон РФ «О защите прав потребителей» (ст. 16, 17, 32), № 63-ФЗ (ст. 6), № 38-ФЗ (ст. 18) — конспект в <code>docs/methodology_sources/ru_law_basis.md</code>.</li>
    <li><b>Методологические первоисточники:</b> Atticus Project CUAD Labeling Handbook (<code>docs/methodology_sources/cuad_handbook_notes.md</code>); Stanford Hazy Research LegalBench (<code>docs/methodology_sources/legalbench_notes.md</code>); Specific Prompt-Based Harness Guide §01–07.</li>
    <li><b>Живой аудит конкурентов:</b> AI Lawyer (<code>app.ailawyer.pro</code>), Яндекс Нейроюрист (<code>neurolegal.ya.ru/expert</code>), обзор зарубежных решений Spellbook / Harvey / Luminance — <code>docs/competitor_audit.md</code>.</li>
    <li><b>Воспроизводимые артефакты репозитория:</b> <code>data/corpus/clean/clean_manifest.json</code>, <code>data/evaluation/unseen_honest_v2.json</code>, <code>data/corpus/derived/realistic-pairs-v2.json</code>, <code>data/evaluation/bad_full_docs_v1.json</code>, <code>data/evaluation/gold_segmentation_v1.json</code>, <code>results/unseen-honest-v2-ab.json</code>, <code>results/realistic-pairs-v2-ab.json</code>, <code>results/segmentation-eval-v3.json</code>, <code>results/bad-full-docs-e2e-v3.json</code>, <code>results/clean-real-full-docs-e2e-v4.json</code>, <code>results/competitor-comparison-v2.json</code>, <code>results/model-comparison-v5.json</code>, <code>results/decision-model-pilot-v1.json</code>.</li>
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
        "__CLEAN_DOCS__": escape(clean_docs_str),
        "__CLEAN_ADJ__": escape(clean_adj_str),
        "__STAT_CORPUS__": escape(_ru_plural(len(clean_records), "документ", "документа", "документов")),
        "__COMPANIES_NOM__": escape(companies_str),
        "__COMPANIES_GEN__": escape(companies_gen_str),
        "__HON_F1_V6__": str(hon_f1_v5),
        "__HON_F1_CHK__": str(hon_f1_chk),
        "__SEG_F1__": str(seg_f1),
        "__RH_F1__": str(rh_f1),
        "__RULE_F1__": str(rule_f1),
        "__BT_ACC__": str(bt_acc),
        "__SEG_DELTA__": str(round(seg_f1 - rh_f1, 1)),
        "__SEG_LONG__": escape(seg_long_notes),
        "__BAD_RISK_HITS__": str(bad_risk_hits),
        "__BAD_RISK_TOT__": str(bad_risk_tot),
        "__BAD_REL_HITS__": str(bad_rel_hits),
        "__BAD_REL_TOT__": str(bad_rel_tot),
        "__CLEAN_OK__": str(clean_ok),
        "__CLEAN_TOT__": str(clean_tot),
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
