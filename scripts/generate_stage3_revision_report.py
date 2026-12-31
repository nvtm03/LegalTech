"""Generate the standalone editorial Stage 3 revision HTML report strictly matching /reports/guide."""
from __future__ import annotations

from html import escape
import json
from pathlib import Path
import re

from scripts.evaluate_phase4 import _match_relation
from risk_methodology import ALL_BLOCK_TYPES, CRITERIA_SPECS, METHODOLOGY_VERSION

ROOT = Path(__file__).resolve().parents[1]

BLOCK_TYPE_RU = {
    "operator_and_subject": "Оператор и субъект",
    "data_categories": "Категории ПДн",
    "purposes": "Цели обработки",
    "processing_actions": "Действия с ПДн",
    "third_parties_and_cross_border": "Третьи лица и трансграничная передача",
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
    tree_start = next(i for i, line in enumerate(rm_lines) if '"<decision_tree>' in line)
    tree_end = next(i for i, line in enumerate(rm_lines) if '"</decision_tree>' in line)
    tree_excerpt = "\n".join(rm_lines[tree_start:tree_end + 1])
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

    by_type_clean = {
        dt: sum(1 for r in clean_records if r.get("doc_type") == dt)
        for dt in ("consent", "privacy", "terms")
    }
    companies_clean = sorted({r.get("company") for r in clean_records if r.get("company")})
    clean_docs_str = _ru_plural(len(clean_records), "документ", "документа", "документов")
    companies_gen_str = f"от {len(companies_clean)} " + ("компании" if len(companies_clean) % 10 == 1 and len(companies_clean) % 100 != 11 else "компаний")

    blind_vars = blind_ab.get("variants", {})
    blind_chk = (blind_vars.get("checklist") or {}).get("summary", {})
    blind_v6 = (blind_vars.get("risk-methodology-v6") or {}).get("summary", {})
    blind_f1_chk = round(100 * blind_chk.get("f1", 0.0), 2)
    blind_rec_chk = round(100 * blind_chk.get("recall_localized", 0.0), 1)
    blind_prec_chk = round(100 * blind_chk.get("precision_case_level", 0.0), 1)
    blind_spec_chk = round(100 * blind_chk.get("clean_control_specificity", 0.0), 1)
    blind_f1_v6 = round(100 * blind_v6.get("f1", 0.0), 1)
    blind_rec_v6 = round(100 * blind_v6.get("recall_localized", 0.0), 1)
    blind_prec_v6 = round(100 * blind_v6.get("precision_case_level", 0.0), 1)
    blind_spec_v6 = round(100 * blind_v6.get("clean_control_specificity", 0.0), 1)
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

    hon_f1_chk = round(100 * hon_chk.get("f1", 0.0), 2)
    hon_rec_chk = round(100 * hon_chk.get("recall_localized", 0.0), 1)
    hon_spec_chk = round(100 * hon_chk.get("clean_control_specificity", 0.0), 1)
    hon_prec_chk = round(100 * hon_chk.get("precision_case_level", 0.0), 1)

    hon_f1_v5 = round(100 * hon_v5.get("f1", 0.0), 2)
    hon_rec_v5 = round(100 * hon_v5.get("recall_localized", 0.0), 1)
    hon_spec_v5 = round(100 * hon_v5.get("clean_control_specificity", 0.0), 1)
    hon_prec_v5 = round(100 * hon_v5.get("precision_case_level", 0.0), 1)

    seg_f1 = round(100 * seg_sum.get("macro_semantic_boundary_f1", 0.0), 2)
    rh_f1 = round(100 * seg_sum.get("macro_rule_heading_boundary_f1", 0.0), 2)
    rule_f1 = round(100 * seg_sum.get("macro_rule_boundary_f1", 0.0), 2)
    bt_acc = round(100 * seg_sum.get("macro_block_type_char_accuracy", 0.0), 2)

    bad_rel_hits = bad_sum.get("injected_relations_hits", 0)
    bad_rel_verb = bad_sum.get("injected_relations_verbatim_hits", 0)
    bad_rel_tot = bad_sum.get("injected_relations_total", 0)
    bad_risk_hits = bad_sum.get("injected_risks_localized_hits", 0)
    bad_risk_tot = bad_sum.get("injected_risks_total", 0)
    bad_cont_total = bad_sum.get("total_contradiction_edges_found", 0)
    bad_all_rels = sum(d.get("relations_found", 0) for d in bad_full.get("docs", []))
    bad_all_risks = sum(d.get("risks_found", 0) for d in bad_full.get("docs", []))

    clean_ok = clean_sum.get("completed_ok", 0)
    clean_tot = clean_sum.get("docs_count", 0)
    dec_exact_hits = dec_sum.get("exact_category_only_hits", "—")

    # 1. REQUIRED FIRST BLOCK (/reports/guide): "Что пробовали и что получилось"
    summary_rows = [
        {
            "approach": "Повторная проверка на 6 парах",
            "what": "Сравнил базовый чеклист и расширенную проверку на 12 примерах. В каждой паре исходный текст и версия с одним изменённым условием.",
            "result": f"F1 {blind_f1_v6}% против {blind_f1_chk}%. Оба варианта нашли 6 из 6 мутаций. Чеклист добавил два ложных замечания.",
            "conclusion": "Разница объясняется контролями Selectel и VK. Все источники уже встречались в ранних наборах.",
            "status": "part", "status_rank": 2,
        },
        {
            "approach": "Сбор корпуса и извлечение текста",
            "what": f"Подготовил полные тексты {companies_gen_str}. Убрал навигацию и другие служебные вставки там, где это удалось.",
            "result": f"В корпусе {clean_docs_str}. В согласии Timeweb Cloud строки двух колонок всё ещё перемешиваются.",
            "conclusion": "Для двухколоночных PDF нужно проверять порядок чтения.",
            "status": "part", "status_rank": 2,
        },
        {
            "approach": "Разбиение по смыслу",
            "what": f"Сравнил выделенные моделью разделы с ручной разметкой {seg_sum.get('docs_count', 6)} документов.",
            "result": f"F1 по границам {seg_f1}%. У разбивки по заголовкам {rh_f1}%.",
            "conclusion": "Модель выигрывает в среднем. На согласии Cloud.ru она получила 23,5%.",
            "status": "ok", "status_rank": 1,
        },
        {
            "approach": "Разбиение по заголовкам и абзацам",
            "what": "Использовал заголовки и деление по абзацам с ограничением длины как два базовых подхода.",
            "result": f"F1 {rh_f1}% у заголовков и {rule_f1}% у разбивки по абзацам.",
            "conclusion": "Разбивка по заголовкам полезна как ориентир. Деление по размеру плохо держит границы разделов.",
            "status": "fail", "status_rank": 3,
        },
        {
            "approach": "Повторная проверка на 9 парах",
            "what": "Запустил оба варианта на 18 примерах с менее явными формулировками и случаями, где не хватает контекста.",
            "result": f"F1 {hon_f1_v5}% у расширенной проверки и {hon_f1_chk}% у чеклиста.",
            "conclusion": "Расширенная проверка реже отмечала риск в контрольных текстах. Часть фрагментов пересекается с ранним набором.",
            "status": "ok", "status_rank": 1,
        },
        {
            "approach": "Полные документы с внесёнными дефектами",
            "what": f"Прогнал анализ от разбивки до поиска связей на {bad_sum.get('docs_count', 4)} целых документах.",
            "result": f"Найдено {bad_risk_hits} из {bad_risk_tot} внесённых рисков. Противоречия: {bad_rel_hits} из {bad_rel_tot} по разделам, {bad_rel_verb} из {bad_rel_tot} по обеим цитатам.",
            "conclusion": f"Из {bad_all_risks} замечаний дополнительно осталось {bad_all_risks - bad_risk_hits} без разметки. Точность всех находок неизвестна.",
            "status": "part", "status_rank": 2,
        },
        {
            "approach": "Раннее сравнение на 32 примерах",
            "what": "Сравнил предыдущий вариант проверки с базовым чеклистом.",
            "result": f"F1 {f1_v5}% против {f1_chk}%.",
            "conclusion": "У вариантов было разное число попыток исправления. Замер остаётся историческим.",
            "status": "part", "status_rank": 2,
        },
        {
            "approach": "Сквозной прогон на оригиналах",
            "what": f"Запустил разбор и поиск связей на {clean_tot} полных опубликованных документах.",
            "result": f"{clean_ok} из {clean_tot} разборов завершились. В условиях Cloud.ru проверка остановилась из-за неоднозначной цитаты.",
            "conclusion": "По этому прогону можно оценить завершение анализа. Истинность замечаний на оригиналах отдельно не размечалась.",
            "status": "part", "status_rank": 2,
        },
        {
            "approach": "Ручной тест конкурентов",
            "what": "Проверил три ситуации в AI Lawyer, Яндекс Нейроюристе и LegalTech.",
            "result": "На согласии Timeweb Cloud по исходной разметке AI Lawyer нашёл 4 из 4 целей, Яндекс — 3 из 4, LegalTech — 2 из 4.",
            "conclusion": "На этом документе лучше справился AI Lawyer. По трём ситуациям общий рейтинг составлять рано.",
            "status": "part", "status_rank": 2,
        },
        {
            "approach": "Сравнение семи моделей",
            "what": "Проверил восемь коротких примеров и отдельный полный документ на основе согласия Skillbox.",
            "result": "Короткий тест прошли все. На полном тексте число связей отличалось от 0 до 14.",
            "conclusion": "Число связей не говорит об их точности. Для сравнения моделей нужны полные тексты с разметкой.",
            "status": "part", "status_rank": 2,
        },
        {
            "approach": "Первый отбор пар для поиска противоречий",
            "what": "Проверял пары разделов по расширенному списку из 21 сочетания.",
            "result": f"В results/bad-full-docs-e2e-v3.json из коммита 072ddcd — 23 противоречия при 46 проверенных парах; в текущей редакции — {bad_cont_total} при 31 паре.",
            "conclusion": "Между прогонами менялись отбор пар, промпт и разбиение на блоки. Вклад каждого изменения и точность итоговых связей ещё нужно измерить.",
            "status": "fail", "status_rank": 3,
        },
        {
            "approach": "Пилот классификации рисков",
            "what": f"На {dec_sum.get('total', 8)} примерах задал gemini-decision-1 отдельные вопросы «да/нет» по видам риска и нехватке контекста.",
            "result": f"Целевые риски найдены во всех четырёх случаях. Без лишних отметок — {dec_exact_hits} среди примеров с риском.",
            "conclusion": "Для рабочего анализатора оставил Gemini 3.1 Flash-Lite.",
            "status": "fail", "status_rank": 3,
        },
    ]

    # Project changes following the November 13 review
    feedback_rows = [
        {
            "f": "Расширить выборку",
            "a": f"Собрал {clean_docs_str}: {by_type_clean['consent']} согласий, {by_type_clean['privacy']} политик и {by_type_clean['terms']} пользовательских соглашений. Для четырёх полных текстов подготовил версии с внесёнными рисками. Для шести документов разметил границы блоков.",
            "p": "clean_manifest.json, bad_full_docs_v1.json, gold_segmentation_v1.json",
        },
        {
            "f": "Обосновать критерии и разбивку",
            "a": "Сопоставил виды рисков с нормативными источниками. Для каждого критерия описал, какая цитата нужна, какие условия являются исключением и что спросить при нехватке контекста.",
            "p": "docs/annotation_protocol.md, docs/methodology_sources/",
        },
        {
            "f": "Применить Harness Guide",
            "a": "В промптах есть контрольные вопросы и пары примеров. Код проверяет схему и цитаты. Судья подключается только при исправимых ошибках, исправление ограничено числом попыток.",
            "p": f"risk_methodology.py, pipeline.py. Число вызовов судьи в двух повторных тестах — {blind_judge_calls} и {hon_judge_calls}.",
        },
        {
            "f": "Предложить архитектуру анализа",
            "a": "Подготовил общую схему и отдельно показал разбиение документа, проверку рисков и отбор связей.",
            "p": "Раздел 4, диаграммы в docs/portal_submission_kit.md",
        },
        {
            "f": "Обрабатывать сбои вызовов модели",
            "a": "Обработчик повторяет запросы и может обратиться к резервной модели. Выбор основной модели проверен коротким тестом и прогоном полного текста.",
            "p": "model_client.py, results/model-comparison-v5.json",
        },
        {
            "f": "Самостоятельно провести проверку",
            "a": "Разметил примеры по единому протоколу. В результатах отдельно учитываю найденные риски и вопросы, на которые текст не даёт ответа.",
            "p": "docs/annotation_protocol.md",
        },
        {
            "f": "Переделать отчёт",
            "a": "Вынес результаты экспериментов в первую таблицу. Для спорных находок привёл фактические цитаты и условия зачёта.",
            "p": "Разделы 6 и 7",
        },
        {
            "f": "Проверить конкурентов вручную",
            "a": "Сравнил AI Lawyer, Яндекс Нейроюрист и LegalTech на трёх документах. Отдельно разобрал расхождения с разметкой.",
            "p": "docs/competitor_audit.md, results/competitor-comparison-v2.json",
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
        (own_key, "LegalTech"),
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
        ("6 пар", blind_vars, "risk-methodology-v6"),
        ("9 пар", hon_vars, hon_v6_key),
        ("Ранний тест", rp_vars, rp_v6_key),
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

    ab_charts = {
        "blind": {
            "title": "Повторный тест на шести парах",
            "source": "results/blind-holdout-v1-ab.json",
            "chkLabel": "Базовый чеклист",
            "vLabel": "Расширенная проверка",
            "metrics": [
                {"name": "Локализация (Recall)", "chk": blind_rec_chk, "v": blind_rec_v6},
                {"name": "Точность (Precision)", "chk": blind_prec_chk, "v": blind_prec_v6},
                {"name": "F1 (кейсовый)", "chk": blind_f1_chk, "v": blind_f1_v6},
                {"name": "Чистые контроли (Sp.)", "chk": blind_spec_chk, "v": blind_spec_v6},
            ],
        },
        "unseen": {
            "title": "Повторный тест на девяти парах",
            "source": "results/unseen-honest-v2-ab.json",
            "chkLabel": "Базовый чеклист",
            "vLabel": "Расширенная проверка",
            "metrics": [
                {"name": "Локализация (Recall)", "chk": hon_rec_chk, "v": hon_rec_v5},
                {"name": "Точность (Precision)", "chk": hon_prec_chk, "v": hon_prec_v5},
                {"name": "F1 (кейсовый)", "chk": hon_f1_chk, "v": hon_f1_v5},
                {"name": "Чистые контроли (Sp.)", "chk": hon_spec_chk, "v": hon_spec_v5},
            ],
        },
        "pairs": {
            "title": f"Ранний тест ({rp_v2.get('cases_count', 32)} примера)",
            "source": "results/realistic-pairs-v2-ab.json",
            "chkLabel": "Базовый чеклист",
            "vLabel": "Ранний вариант проверки",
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
.stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-top:4px}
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
  {l:'Что изменилось',k:'a'},
  {l:'Где проверить',k:'p',r:x=>`<code>${esc(x.p)}</code>`}
];
renderTable($('#fbTable'),fbCols,D.feedback);

renderTable($('#compTable'),[
  {l:'Система',k:'sys',r:x=>`<b>${esc(x.sys)}</b>`},
  {l:'Case A (Timeweb 2-col PDF)',k:'a'},
  {l:'Case B (Скрытые + противоречие)',k:'b'},
  {l:'Case C (спорный п. 2.3)',k:'c'},
  {l:'Структура / JSON / граф',k:'struct'}
],D.comp,'Сравнение пользовательских результатов на 3 стандартизированных кейсах');

renderTable($('#critTable'),[
  {l:'ID и категория',k:'id',r:x=>`<code>${esc(x.id)}</code><br><span class="chip">${esc(x.cat)}</span> <span class="small muted">${esc(x.types)}</span>`},
  {l:'Критерий',k:'title'},
  {l:'Источник права',k:'law',r:x=>`<b>${esc(x.law)}</b>`},
  {l:'Когда нужно уточнение',k:'gap'}
],D.criteria,'Критерии проверки рисков');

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
  {l:'Цитаты из ответа',k:'actual',r:x=>`<span class="small">${esc(x.actual)}</span>`},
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
    {id:'s1',tag:'ШАГ 1',t:'Извлечение и разбивка',sub:'TXT, DOCX и PDF',ok:'Блоки с координатами',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',
     desc:'Сервис извлекает текст и выделяет смысловые блоки. Порядок чтения в двухколоночных PDF остаётся слабым местом.'},
    {id:'s2',tag:'ШАГ 2',t:'Проверка рисков',sub:'9 критериев и 5 вопросов',ok:'Риски и вопросы',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',
     desc:'Модель сопоставляет формулировку с критериями и выделяет цитату. Если для оценки нужен недостающий пункт или внешний документ, она формулирует вопрос.'},
    {id:'s3',tag:'ШАГ 3',t:'Контроль ответа',sub:'Проверка схемы и цитат',ok:'Исправляются отдельные поля',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',
     desc:'Код проверяет форму ответа и наличие цитат в исходном тексте. Судья подключается при исправимых ошибках.'},
    {id:'s4',tag:'ШАГ 4',t:'Связи между условиями',sub:'Сопоставление цитат',ok:'Противоречия и оговорки',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',
     desc:'Для краткого материала модель получает все блоки. Для длинного текста система отбирает пары на проверку. В граф попадают связи, для которых найдены обе цитаты.'}
  ],
  seg:[
    {id:'g1',tag:'ВХОД',t:'Текст + абзацы',sub:'_coalesce_stream_lines()',ok:'Поток privacy OK (табл. PDF в Этап 4)',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Собирает разорванные текстовые потоки PDF (timeweb_cloud_privacy.pdf) и режет на абзацы; табличный 2-колоночный timeweb_cloud_consent.pdf пока чередует колонки (лимит: 120 000 симв.).'},
    {id:'g2',tag:'LLM',t:'Разметка границ и типов',sub:'semantic_blocks (25 типов)',ok:'propertyOrdering JSON',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Определяет границы смысловых блоков и запрещает отрывать оглавление от основного текста.'},
    {id:'g3',tag:'СШИВКА',t:'Межбатчевый шов',sub:'_merge_adjacent_same_type',ok:'Непробельный текст 100%',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Объединяет разорванные на стыках батчей однотипные блоки; межблочные пробелы и переносы восстанавливаются из оригинала по start/end.'},
    {id:'g4',tag:'TOOLS',t:'Проверка границ',sub:'Координаты в исходном тексте',ok:'__SEG_F1__% F1 на 6 текстах',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'Код проверяет, совпадает ли текст блока с исходным фрагментом по указанным координатам. Расширенная проверка допускает до двух попыток исправить границы.'}
  ],
  risks:[
    {id:'r1',tag:'PROMPT',t:'9 критериев + <decision_tree>',sub:'5 decision_checks',ok:'Цитата привязана к блоку',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Проверяет релевантность, триггер, исключения в том же документе, достаточность контекста и полноту цитаты.'},
    {id:'r2',tag:'TOOLS',t:'Детерминированный контроль',sub:'locate_evidence в block["text"]',ok:'CORRECT=выход | NONSENSE=стоп',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Если нарушений Tools нет (CORRECT) — сразу Выход без Judge; при NONSENSE — ранний выход до Judge; только FIXABLE идёт в Judge (в тестах на шести и девяти парах число вызовов составило __BLIND_JUDGE_CALLS__ и __HON_JUDGE_CALLS__. В базовом чеклисте судья отключён).'},
    {id:'r3',tag:'JUDGE',t:'LLM Judge (§07)',sub:'Только при Tools = FIXABLE',ok:'NONSENSE=стоп | veto->FIXABLE',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Judge не переводит результат напрямую в Принято: при активных ошибках Tools даже вердикт CORRECT через tools_veto возвращает FIXABLE -> Fixer; NONSENSE завершает анализ.'},
    {id:'r4',tag:'FIXER',t:'Точечное исправление',sub:'max_repairs = 2',ok:'Только проблемные поля',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'Чинит конкретные issues от Judge и переводит недоказанные гипотезы в open_questions.'}
  ],
  rels:[
    {id:'l1',tag:'ОТБОР',t:'Блоки для сравнения',sub:'Короткий текст — все блоки',ok:'Длинный — до 8 пар',col:'#F6F4EF',bd:'#E4E0D6',tc:'#7A5208',desc:'Порог считается по размеру блоков с метаданными в UTF-8: 11 000 байт, для Gemma — 3 500. Выше порога модель предлагает пары, код дополняет их по ссылкам и типам разделов. После удаления дублей проверяются до восьми пар.'},
    {id:'l2',tag:'СВЕРКА',t:'RELATION_SYSTEM',sub:'contradiction/exception/dep',ok:'Правило ст. 6 и 9(2) 152-ФЗ',col:'#FCF3E1',bd:'#E2A12B',tc:'#7A5208',desc:'Отделяет прямое нарушение гарантии от законного исключения (exception) и перекрёстной ссылки (dependency).'},
    {id:'l3',tag:'КАРАНТИН',t:'GROUNDING & дубли',sub:'_validate_relation_edges',ok:'Отсев плохих с сохр. прочих',col:'#E6F4F1',bd:'#1F8A7A',tc:'#155F54',desc:'Некорректные или дублирующие рёбра отбрасываются в карантин при сохранении остальных валидных связей.'},
    {id:'l4',tag:'ВЫХОД',t:'Граф связей (JSON)',sub:'UI-подсветка и переходы',ok:'7 contradiction из 36 связей',col:'#EBEEF4',bd:'#3D4B63',tc:'#3D4B63',desc:'В коммите 072ddcd на bad_full выдано 23 ребра contradiction при 46 проверенных парах. В текущем прогоне выдано 7 при 31 паре. Точность всех рёбер ещё не измерялась.'}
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
    {k:'sem',col:'#1F8A7A',field:'sem_f1',label:'Разбивка по смыслу'},
    {k:'head',col:'#3D4B63',field:'rule_head_f1',label:'По заголовкам'},
    {k:'sent',col:'#B3261E',field:'rule_sent_f1',label:'По абзацам'},
    {k:'bt',col:'#E2A12B',field:'bt_acc',label:'Точность типов блоков'}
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

const setAll=open=>$$('main details').forEach(d=>d.open=open);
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
<title>Модульный конструктор договоров. Этап 3</title>
<style>__CSS__</style>
</head>
<body>

<header class="hero">
  <div class="wrap">
    <div class="eyebrow">Performance Engineering, ANTEI × ИТМО. Этап 3</div>
    <h1>Модульный конструктор договоров</h1>
    <p class="sub">Разбиение договора на смысловые блоки и проверка рисков по исходным цитатам.</p>
    <div class="meta">
      <span>Студент: Новиков Тимофей Витальевич</span>
    </div>
    <div class="stats">
      <div class="stat"><b>__CLEAN_NUM__</b><span>полных документов __COMPANIES_GEN__</span></div>
      <div class="stat"><b>__SEG_F1__% F1</b><span>совпадение границ блоков на 6 документах</span></div>
      <div class="stat"><b>__BAD_REL_VERB__/__BAD_REL_TOT__</b><span>противоречий с обеими целевыми цитатами · по паре блоков __BAD_REL_HITS__/__BAD_REL_TOT__</span></div>
    </div>
    <div class="tldr">
      <b>Кратко.</b> Для проверки анализатора я расширил корпус с 9 до __CLEAN_NUM__ документов. На шести размеченных текстах модель лучше выделила границы разделов: __SEG_F1__% F1 против __RH_F1__% у разбивки по заголовкам. В четырёх документах с внесёнными дефектами нашлись __BAD_RISK_HITS__ из __BAD_RISK_TOT__ целевых рисков. Поиск противоречий слабее: обе нужные цитаты нашлись только в __BAD_REL_VERB__ из __BAD_REL_TOT__ случаев.
      <p class="small">В сохранённых экспериментах тип документа был задан заранее. Веб-интерфейс запускает анализ без задания типа. Уточнение сроков по ст. 21 152-ФЗ внесено после этих экспериментов.</p>
    </div>
  </div>
</header>

<nav class="topnav" aria-label="Разделы отчёта"><div class="wrap">
  <a href="#summary">Итоги</a>
  <a href="#feedback">1. Доработки</a>
  <a href="#market">2. Конкуренты</a>
  <a href="#method">3. Проверка рисков</a>
  <a href="#pipeline">4. Архитектура</a>
  <a href="#corpus">5. Корпус и блоки</a>
  <a href="#tests">6. Эксперименты</a>
  <a href="#failed">7. Неудачи</a>
  <a href="#next">8. Дальше</a>
  <a href="#sources">Источники</a>
  <span class="sp"></span>
  <button class="btn" id="expAllBtn" type="button">Развернуть всё</button>
  <button class="btn" id="colAllBtn" type="button">Свернуть всё</button>
  <button class="btn pri" id="printBtn" type="button">Печать / PDF</button>
</div></nav>

<main class="wrap">

<section class="sec" id="summary">
  <h2>Что пробовали и что получилось</h2>
  <div class="filters" role="group" aria-label="Фильтр статусов экспериментов">
    <button class="fbtn" type="button" data-f="all" aria-pressed="true">Все (12)</button>
    <button class="fbtn" type="button" data-f="ok" aria-pressed="false">Сработало</button>
    <button class="fbtn" type="button" data-f="part" aria-pressed="false">Частично</button>
    <button class="fbtn" type="button" data-f="fail" aria-pressed="false">Не сработало</button>
  </div>
  <div id="sumTable"></div>
  <div class="verdict"><b>Вердикт:</b> для разбивки оставляю модель. Поиск рисков с проверкой цитат оставляю для дальнейших тестов. На шести парах он убрал два ложных замечания чеклиста, но все источники уже встречались в ранних проверках. Поиск противоречий нужно улучшить: совпадение пары разделов часто даёт другую цитату.</div>
</section>

<details class="sec" id="feedback" open>
  <summary><div><h2>1. Что изменилось после отзыва от 13 ноября</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> корпус вырос с 9 до 42 документов. Для проверки разбиения подготовлены шесть размеченных документов, для поиска рисков — четыре полных текста с внесёнными дефектами.</p>
  <div id="fbTable"></div>
  <p class="small muted"><span class="lab fact">Факт</span>Границы размечены на шести документах. Сквозной анализ проверялся отдельно на шести оригиналах и четырёх изменённых текстах. Риски в проверочных примерах размечены по <code>docs/annotation_protocol.md</code>.</p>
</details>

<details class="sec" id="market" open>
  <summary><div><h2>2. Как справились конкуренты</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> на согласии Timeweb Cloud AI Lawyer нашёл больше целевых рисков. На втором документе все три системы нашли по три цели. В третьем LegalTech пропустил двусмысленность пункта 2.3. Трёх документов недостаточно для общего рейтинга.</p>
  <div id="compTable"></div>
  <p class="small"><span class="lab fact">Факт</span>Внешние сервисы получили одинаковый нейтральный запрос. Для прогона LegalTech тип документа был задан заранее. Сохранены три полных разбора LegalTech, один полный ответ AI Lawyer и краткие записи пяти остальных внешних прогонов.</p>
</details>

<details class="sec" id="method" open>
  <summary><div><h2>3. Как проверяется риск</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> у замечания должны быть категория, объяснение и цитата, которую можно найти в исходном документе. Когда для вывода не хватает условий, анализатор формулирует вопрос.</p>
  <p>В расширенной проверке девять критериев, выбранных по нормативным источникам и примерам разметки. Модель проверяет, подходит ли критерий, есть ли явное условие, предусмотрено ли исключение, хватает ли контекста и полна ли цитата. В протоколах экспериментов этот вариант называется <code>__METHOD_VER__</code>, базовый чеклист — <code>checklist</code>.</p>
  <div id="critTable"></div>
  <details class="panel small">
    <summary>Промпты и проверка ответа по Harness Guide</summary>
    <p>Англоязычные инструкции используют XML-теги и примеры правильных и ошибочных ответов. JSON-схема задаёт порядок полей через <code>propertyOrdering</code>. Ниже показаны вопросы к модели и правила проверки её ответа.</p>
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
</details>

<details class="sec" id="pipeline" open>
  <summary><div><h2>4. От документа к результату</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> система извлекает текст, делит его на разделы, проверяет риски и сопоставляет связанные условия. Код сверяет цитаты и структуру ответа. Исправимые замечания уходят на отдельную проверку и исправление.</p>
  <div class="filters" role="group" aria-label="Выбор схемы этапа">
    <button class="fbtn pbtn" type="button" data-m="overview" aria-pressed="true">Общая схема (4 шага)</button>
    <button class="fbtn pbtn" type="button" data-m="seg" aria-pressed="false">Разбивка на блоки</button>
    <button class="fbtn pbtn" type="button" data-m="risks" aria-pressed="false">Проверка рисков</button>
    <button class="fbtn pbtn" type="button" data-m="rels" aria-pressed="false">Поиск связей</button>
  </div>
  <div class="svgbox">
    <svg id="archSvg" viewBox="0 0 960 144" role="img" aria-label="Интерактивная схема анализа документов LegalTech"></svg>
  </div>
  <div class="panel small" id="archInfo" style="margin-bottom:14px">Выберите шаг на схеме, чтобы увидеть его условия.</div>
  <p class="small">Линия соединяет два условия, для которых анализатор нашёл зависимость, исключение или противоречие и показал обе цитаты. В длинном тексте он сначала отбирает пары разделов для сравнения. Блок мог остаться без найденных связей или не попасть в отобранные пары.</p>


</details>

<details class="sec" id="corpus" open>
  <summary><div><h2>5. Корпус и качество разбивки</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> на шести полных текстах F1 совпадения границ с допуском ±50 символов составил __SEG_F1__% у модели, __RH_F1__% у заголовков и __RULE_F1__% у разбивки по абзацам. Модель справилась хуже всего на согласии Cloud.ru (23,5%).</p>
  <div class="filters" id="segLeg" role="group" aria-label="Серии графика декомпозиции">
    <span class="small muted">Показать на графике:</span>
    <button class="legbtn" type="button" data-s="sem" aria-pressed="true"><span class="legdot" style="background:#1F8A7A"></span>Разбивка по смыслу</button>
    <button class="legbtn" type="button" data-s="head" aria-pressed="true"><span class="legdot" style="background:#3D4B63"></span>По заголовкам</button>
    <button class="legbtn" type="button" data-s="sent" aria-pressed="false"><span class="legdot" style="background:#B3261E"></span>По абзацам</button>
    <button class="legbtn" type="button" data-s="bt" aria-pressed="true"><span class="legdot" style="background:#E2A12B"></span>Точность типов блоков</button>
  </div>
  <div class="svgbox" id="segChartBox">
    <div class="tip" id="segTip"></div>
    <svg id="segSvg" viewBox="0 0 920 270" role="img" aria-label="Сравнение методов декомпозиции по 6 полным документам"></svg>
  </div>
  <div id="segTable"></div>
  <p class="small"><span class="lab fact">Факт</span>На шести текстах сохранились все непробельные символы. При склейке блоков пропадают 8–28 пробельных символов. Их копируем из исходника по координатам. Для точности типов (__BT_ACC__%) каждый блок сравнивался с эталонным блоком, с которым он больше всего перекрывается.</p>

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
  <summary><div><h2>6. Результаты экспериментов</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> расширенная проверка реже отмечала риск в контрольных текстах. Обе целевые цитаты нашлись лишь у __BAD_REL_VERB__ из __BAD_REL_TOT__ противоречий в полных документах.</p>
  <p>Основные замеры разбивки, поиска рисков и связей сделаны на Gemini 3.1 Flash-Lite. Эта же модель выбрана по умолчанию в анализаторе.</p>
  <div class="filters" role="group" aria-label="Выбор A/B выборки и легенда">
    <button class="fbtn abtab" type="button" data-suite="blind" aria-pressed="true">6 пар, 12 примеров</button>
    <button class="fbtn abtab" type="button" data-suite="unseen" aria-pressed="false">9 пар, 18 примеров</button>
    <button class="fbtn abtab" type="button" data-suite="pairs" aria-pressed="false">Ранний тест, 32 примера</button>
    <span style="width:12px"></span>
    <span id="abLeg" style="display:inline-flex;gap:8px;flex-wrap:wrap">
      <button class="legbtn" type="button" data-s="chk" aria-pressed="true"><span class="legdot" style="background:#3D4B63"></span>Базовый чеклист</button>
      <button class="legbtn" type="button" data-s="v" aria-pressed="true"><span class="legdot" style="background:#1F8A7A"></span>Расширенная проверка</button>
    </span>
  </div>
  <div class="svgbox" id="abChartBox">
    <div class="tip" id="abTip"></div>
    <svg id="abSvg" viewBox="0 0 880 240" role="img" aria-label="График A/B сравнения checklist и методики"></svg>
  </div>
  <p class="small muted" id="abChartCap" style="margin-top:-6px"></p>
  <p class="small"><span class="lab interp">Интерпретация</span>На шести парах оба варианта нашли все шесть заданных рисков. Разница в F1 (__BLIND_F1_V6__% против __BLIND_F1_CHK__%) возникла из-за двух ложных замечаний чеклиста. На девяти парах F1 составил __HON_F1_V6__% против __HON_F1_CHK__%. Сравнение показывает эффект всей процедуры: вклад проверки цитат и отдельных шагов исправления измерялся вместе.</p>
  <details class="panel small">
    <summary>Отдельные примеры и пояснения к разметке</summary>
    <div id="abTable"></div>
  </details>

  <h3>Четыре противоречия и фактические цитаты</h3>
  <div id="contTable"></div>
  <p class="small"><span class="lab fact">Факт</span>На четырёх изменённых текстах анализатор нашёл __BAD_RISK_HITS__ из __BAD_RISK_TOT__ внесённых рисков. Из __BAD_ALL_RISKS__ замечаний ещё 11 не размечены. Из __BAD_ALL_RELS__ связей __BAD_CONT_TOTAL__ помечены как противоречия. Точность всех замечаний и связей по этому тесту посчитать нельзя.</p>

  <details class="panel small">
    <summary>Дополнительный тест семи моделей</summary>
    <p>На восьми коротких примерах все модели получили 100% F1. На полном тексте согласия Skillbox результаты разошлись: у двух моделей не было связей, у Gemini 3.1 Flash-Lite нашлось 14. Их число само по себе не измеряет качество.</p>
    <div id="modTable"></div>
  </details>

  <h3>Сквозной прогон на 10 целых документах (6 чистых + 4 проблемных)</h3>
  <div class="grid g2">__E2E_CARDS__</div>
</details>

<details class="sec" id="failed" open>
  <summary><div><h2>7. Что не получилось и почему</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> слабые места — извлечение текста из PDF и поиск обеих цитат при противоречии. На коротких примерах эти ошибки почти не видны.</p>
  <ul>
    <li><b>Две колонки PDF.</b> В согласии Timeweb Cloud смешались строки из соседних колонок. В отдельном прогоне условий Cloud.ru анализ остановился, когда не смог найти цитату однозначно.</li>
    <li><b>Связи между разделами.</b> Совпадение блоков засчитано в __BAD_REL_HITS__ из __BAD_REL_TOT__ случаев, обе целевые цитаты — в __BAD_REL_VERB__ из __BAD_REL_TOT__. Например, в тексте на основе Яндекс Пэй анализатор процитировал удаление данных вместо условия об их хранении.</li>
    <li><b>Новые источники.</b> В проверке на шести парах повторно использованы все шесть источников, а три контрольных фрагмента совпали с ранними. Для оценки переноса нужен отдельный набор документов других компаний.</li>
  </ul>
  <p class="small"><span class="lab hyp">Гипотеза</span>При повторных запусках на одном длинном документе найденные связи могут меняться. Текущие одиночные прогоны не позволяют оценить этот разброс.</p>
</details>

<details class="sec" id="next">
  <summary><div><h2>8. Следующие шаги</h2></div><span class="chev"></span></summary>
  <p class="take"><b>Вывод:</b> перед редактором проверю, насколько надёжно анализатор сохраняет исходный текст и находит обе цитаты.</p>
  <ol>
    <li>Проверить, помогает ли отбор пар по прямым ссылкам между пунктами. Сравнить с текущим отбором по числу найденных противоречий с обеими цитатами и времени анализа.</li>
    <li>Исправить порядок чтения двухколоночных PDF и повторить прогон согласия Timeweb Cloud. Отдельно разобрать неоднозначную цитату в условиях Cloud.ru.</li>
    <li>Разметить документы новых компаний и повторить проверку. Для противоречий считать точными только находки с обеими целевыми цитатами.</li>
  </ol>
</details>

<details class="sec" id="sources">
  <summary><div><div class="stag">Библиография и локальные артефакты</div><h2>Использованные материалы и источники</h2></div><span class="chev"></span></summary>
  <ul class="small" style="margin:6px 0 0">
    <li><b>Нормативная база РФ:</b> Федеральный закон № 152-ФЗ (ст. 5, 6, 9, 11, 12, 18, 18.1, 19, 21 — в т.ч. ч. 5 и ч. 5.1), Рекомендации Роскомнадзора от 31.07.2017, ГК РФ (ст. 310, 400, 401), Закон РФ «О защите прав потребителей» (ст. 16, 17, 32), № 63-ФЗ (ст. 6), № 38-ФЗ (ст. 18) — <code>docs/methodology_sources/ru_law_basis.md</code>.</li>
    <li><b>Методологические первоисточники:</b> Atticus Project CUAD Labeling Handbook (<code>docs/methodology_sources/cuad_handbook_notes.md</code>); Stanford Hazy Research LegalBench (<code>docs/methodology_sources/legalbench_notes.md</code>); Specific Prompt-Based Harness Guide §01–07.</li>
    <li><b>Аудит конкурентов:</b> AI Lawyer (<code>app.ailawyer.pro</code>), Яндекс Нейроюрист (<code>neurolegal.ya.ru/expert</code>), обзор зарубежных решений Spellbook / Harvey / Luminance — <code>docs/competitor_audit.md</code>.</li>
    <li><b>Архивный тест сложных формулировок</b> <code>heldout-hard-v1</code> — разметка в <code>data/evaluation/heldout_hard_specs.json</code>, прогон в <code>results/heldout-hard-bench-v1.json</code>.</li>
    <li><b>Воспроизводимые артефакты репозитория:</b> <code>data/corpus/clean/clean_manifest.json</code>, <code>data/evaluation/blind_holdout_v1.json</code>, <code>data/evaluation/unseen_honest_v2.json</code>, <code>data/evaluation/realistic_pairs_v2_specs.json</code>, <code>data/evaluation/bad_full_docs_v1.json</code>, <code>data/evaluation/gold_segmentation_v1.json</code>, <code>results/blind-holdout-v1-ab.json</code>, <code>results/unseen-honest-v2-ab.json</code>, <code>results/realistic-pairs-v2-ab.json</code>, <code>results/segmentation-eval-v3.json</code>, <code>results/bad-full-docs-e2e-v3.json</code>, <code>results/clean-real-full-docs-e2e-v4.json</code>, <code>results/competitor-comparison-v2.json</code>, <code>results/model-comparison-v5.json</code>, <code>results/decision-model-pilot-v1.json</code>.</li>
  </ul>
</details>

<footer class="foot">
  Воспроизведение: <code>.venv/bin/python generate_stage3_revision_report.py</code> · <code>.venv/bin/python -m unittest discover -s tests -v</code><br>
  Живой анализатор <code>legaltech-contract-analyzer.onrender.com</code>. Исходники, данные и результаты <code>github.com/nvtm03/LegalTech</code>, ветка <code>main</code>.
</footer>

</main>
<script>__JS__</script>
</body>
</html>"""

    replacements = {
        "__CSS__": css,
        "__JS__": js.replace("__DATA_JSON__", data_payload),
        "__METHOD_VER__": escape("risk-methodology-v6"),
        "__CLEAN_NUM__": str(len(clean_records)),
        "__CLEAN_DOCS__": escape(clean_docs_str),
        "__COMPANIES_GEN__": escape(companies_gen_str),
        "__BLIND_F1_V6__": str(blind_f1_v6),
        "__BLIND_F1_CHK__": str(blind_f1_chk),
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
