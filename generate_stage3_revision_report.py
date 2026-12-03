"""Generate the standalone editorial Stage 3 revision HTML report from recorded JSON artifacts."""
from __future__ import annotations

from datetime import datetime
from html import escape
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from risk_methodology import ALL_BLOCK_TYPES, CRITERIA_SPECS, METHODOLOGY_VERSION

ROOT = Path(__file__).resolve().parent


def _load(rel_path: str):
    path = ROOT / rel_path
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def build_report() -> str:
    clean_manifest = _load("data/corpus/clean/clean_manifest.json") or {}
    clean_records = clean_manifest.get("records", [])
    manifest = _load("data/corpus/manifest.json") or []
    failed_sources = [r for r in manifest if isinstance(r, dict) and r.get("status") != "downloaded"]

    comp_v2 = _load("results/competitor-comparison-v2.json") or {}
    seg_v1 = _load("results/segmentation-eval-v1.json") or {}
    rp_v2 = _load("results/realistic-pairs-v2-ab.json") or {}
    bad_full = _load("results/bad-full-docs-e2e-v1.json") or {}
    clean_full = _load("results/clean-real-full-docs-e2e-v2.json") or {}
    model_v3 = _load("results/model-comparison-v3.json") or {}
    heldout_hard = _load("results/heldout-hard-bench-v1.json") or {}

    by_type_clean = {
        dt: sum(1 for r in clean_records if r.get("doc_type") == dt)
        for dt in ("consent", "privacy", "terms")
    }
    companies_clean = sorted({r.get("company") for r in clean_records if r.get("company")})

    rp_vars = rp_v2.get("variants", {})
    rp_chk = (rp_vars.get("checklist") or {}).get("summary", {})
    rp_v4 = (rp_vars.get("risk-methodology-v4") or {}).get("summary", {})
    seg_sum = seg_v1.get("summary", {})
    bad_sum = bad_full.get("summary", {})
    clean_sum = clean_full.get("summary", {})

    f1_chk = round(100 * rp_chk.get("f1", 0.0), 1)
    f1_v4 = round(100 * rp_v4.get("f1", 0.0), 1)
    rec_chk = round(100 * rp_chk.get("recall_localized", 0.0), 1)
    rec_v4 = round(100 * rp_v4.get("recall_localized", 0.0), 1)
    spec_chk = round(100 * rp_chk.get("clean_control_specificity", 0.0), 1)
    spec_v4 = round(100 * rp_v4.get("clean_control_specificity", 0.0), 1)
    seg_f1 = round(100 * seg_sum.get("macro_semantic_boundary_f1", 0.0), 1)
    rule_f1 = round(100 * seg_sum.get("macro_rule_boundary_f1", 0.0), 1)
    bt_acc = round(100 * seg_sum.get("macro_block_type_char_accuracy", 0.0), 1)

    feedback_rows = [
        {
            "f": "1. Корпус из 9 документов слишком мал; нужны разные классы и сравнение исходник/проблема",
            "a": (
                f"Корпус расширен до {len(clean_records)} очищенных документов ({by_type_clean['consent']} consent, "
                f"{by_type_clean['privacy']} privacy, {by_type_clean['terms']} terms across {len(companies_clean)} компаний). "
                "Помимо heldout-hard-v1 собран нетривиальный бенчмарк realistic-pairs-v2 (32 кейса без ключевых слов-маркеров, 0 пересечений семейств с dev) "
                "и 4 полных проблемных документа bad_full_docs_v1."
            ),
            "p": f"clean_manifest.json ({len(clean_records)} док.), realistic-pairs-v2.json (32 кейса), bad_full_docs_v1.json (4 док.)",
            "s": "ok",
        },
        {
            "f": "2. Не обоснована методика разбивки текста, критерии и Harness Guide",
            "a": (
                f"Первоисточники зафиксированы в docs/methodology_sources/ (CUAD Labeling Handbook, LegalBench unfair_tos/contract_nli, "
                "152-ФЗ ст. 5/6/9/12/18.1/21, Рекомендации РКН 2017, ГК РФ ст. 310/401, ЗоЗПП ст. 16/17/32). "
                f"Методика обновлена до {METHODOLOGY_VERSION}: 25 канонических block_type, 9 критериев (добавлен consumer_unfair_terms и срок 30 дней по ч. 5 ст. 21), "
                "propertyOrdering, явный Judge (CORRECT | FIXABLE | NONSENSE) -> Fixer и карантин битых рёбер."
            ),
            "p": f"risk_methodology.py ({METHODOLOGY_VERSION}), pipeline.py; segmentation F1 {seg_f1}% vs rule {rule_f1}%, block_type acc {bt_acc}%",
            "s": "ok",
        },
        {
            "f": "3. Ставка на софт-обёртку не нужна — нужен понятный AI-пайплайн и схемы",
            "a": (
                "Реализован прозрачный 4-шаговый конвейер (pypdf layout + HTML cleanup -> типизированные смысловые блоки -> "
                "v4 критерии + Judge->Fixer -> гибридный отбор связей LLM + детерминированные перекрёстные ссылки)."
            ),
            "p": "Раздел «Схема AI-пайплайна» и docs/portal_submission_kit.md; 74 Python-теста + 3 UI-теста пройдены.",
            "s": "ok",
        },
        {
            "f": "4. Лично изучить рынок и провести честное живое сравнение с конкурентами",
            "a": (
                "Проведён браузерный аудит глобальных (Spellbook, Harvey, Luminance — Differential Validation & Context Graphs) и РФ-платформ "
                "(Doczilla Pro, Law2You, Контур.Фокус — timeout). Выполнен честный живой прогон с единым промптом на 3 кейсах (Case A, B, C) в AI Lawyer, Яндекс Нейроюристе и LegalTech v4."
            ),
            "p": "docs/competitor_audit.md и results/competitor-comparison-v2.json (Case B: 3/3 + противоречие п.2.2↔5.1; Case C: 0 ложных срабатываний против 8 рисков AI Lawyer).",
            "s": "ok",
        },
        {
            "f": "5. Обрабатывать сбои API, разделять техсбои и ошибки анализа, сравнивать модели",
            "a": (
                "В model_client.py и раннере внедрены ретраи 429/503/таймаутов и строгая фиксация модели в экспериментах. "
                "Проведено сравнение 5 провайдеров/моделей: стабильная работа google/gemini-3.5-flash-lite (F1=100% на подвыборке) и gemini-flash-lite-latest (F1=85.7%) при честной фиксации сбоя очереди Router и бюджетного гейта Gemma (3500 симв.)."
            ),
            "p": "results/model-comparison-v3.json; на realistic-pairs-v2-ab 32/32 кейсов завершены без техсбоев (F1: 80.0% -> 91.4%).",
            "s": "ok",
        },
        {
            "f": "6. Устранить баги парсинга/связей, разобрать ошибки и показать честные ограничения",
            "a": (
                "Внедрено извлечение pypdf extraction_mode='layout' (timeweb_cloud_privacy avg_line 6.7 -> 48.3), "
                "добавлены детерминированные кандидаты связей + Fixer/карантин: yandex_terms и yandex_pay_privacy перешли из status=failed/no_candidates в completed (13 связей на 5/6 полных документов, 0 partial)."
            ),
            "p": "clean-real-full-docs-e2e-v2.json (5/6 ok, 13 связей), bad-full-docs-e2e-v1.json (10/12 рисков; честно отмечена ошибка timeweb_cloud_privacy на дублях 2-колоночного PDF).",
            "s": "ok",
        },
        {
            "f": "7. Идти к юристу со своей методикой, реальными спорными кейсами и сильным отчётом",
            "a": (
                "Подготовлен обновлённый пакет для встречи с юристом (docs/lawyer_review_pack.md): 9 критериев, 25 block_type и спорные реальные/завуалированные кейсы (Case A, Stepik 11.5, Yandex Pay §8, Timeweb 2-col PDF)."
            ),
            "p": "docs/lawyer_review_pack.md; экспертная валидация юристом остаётся следующим шагом перед Этапом 4.",
            "s": "hyp",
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

    # Live competitor rows
    comp_rows = []
    sys_map = comp_v2.get("systems", {})
    for skey, sname in [
        ("ai_lawyer", "AI Lawyer (Free)"),
        ("yandex_neurolegal", "Яндекс Нейроюрист"),
        ("legaltech_v4", "LegalTech v4 (наша система)"),
    ]:
        sdata = sys_map.get(skey, {})
        cases_d = sdata.get("cases", {})
        ca = cases_d.get("case_a_timeweb_consent", {})
        cb = cases_d.get("case_b_subtle_contradiction", {})
        cc = cases_d.get("case_c_clean_control", {})
        if skey == "legaltech_v4":
            comp_rows.append({
                "sys": sname,
                "a": f"2/4 (КЭП + биометрия, {ca.get('blocks_count',0)} блоков; пропущены индекс 1420500 и ст. 12)",
                "b": f"3/3 + граф-связь contradiction п.2.2↔5.1 ({cb.get('blocks_count',0)} блоков, {cb.get('relations_count',0)} связь)",
                "c": f"0 ложных срабатываний ({cc.get('risks_count',0)} рисков, {cc.get('blocks_count',0)} блоков)",
                "struct": f"Да ({len(ALL_BLOCK_TYPES)} типов block_type + offsets + JSON)",
            })
        else:
            comp_rows.append({
                "sys": sname,
                "a": f"{round(100*(ca.get('rubric',{}).get('recall') or 0))}% целей ({ca.get('findings_count',0)} замечаний; {'нашёл' if not ca.get('rubric',{}).get('expected_findings_missed') else 'пропустил '+','.join(ca.get('rubric',{}).get('expected_findings_missed',[]))})",
                "b": f"{round(100*(cb.get('rubric',{}).get('recall') or 0))}% целей ({cb.get('findings_count',0)} замечаний; противоречие п.2.2↔5.1 найдено)",
                "c": f"{cc.get('rubric',{}).get('clean_control_overflags',0)} явных пересрабатываний ({cc.get('findings_count',0)} замечаний всего)",
                "struct": "Нет (чат-проза" + (" + таблица/Гарант)" if skey == "yandex_neurolegal" else ")"),
            })

    # Corpus rows (42 clean + failed from manifest)
    corpus_rows = [
        {
            "company": r.get("company", ""),
            "id": r.get("id", ""),
            "doc_type": r.get("doc_type", ""),
            "format": f"{r.get('format','')} ({r.get('method','')})",
            "chars": r.get("characters") or 0,
            "avg_line": r.get("avg_line_len") or 0,
            "status": "ok",
            "note": f"Очищен (удалено шумовых строк: {len(r.get('removed_noise', []))})",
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
                "note": (r.get("error") or "Ошибка доступа / антибот / TLS")[:95],
            })

    # Experiments summary rows (Phase 4 focus + historical progression)
    m3_models = model_v3.get("models", {})
    experiments_rows = [
        {
            "name": "1 · Бенчмарк сегментации (gold_segmentation_v1)",
            "dataset": f"{seg_sum.get('docs_count',0)} целых реальных документов (3.9–28.2 КБ)",
            "model": f"{seg_v1.get('provider','')}/{seg_v1.get('model','')}",
            "mode": "semantic_blocks + METHODOLOGY_GROUP_SCHEMA",
            "result": f"Boundary F1 (±50 симв.): {seg_f1}% (vs {rule_f1}% эвристика, 2.7×) · block_type acc={bt_acc}% · покрытие 100%",
            "errors": "Модель дробит крупные разделы детальнее (11–21 блок vs 6–9 в эталоне), что снижает precision при ~100% recall",
            "status": "ok",
        },
        {
            "name": "2 · Основной A/B без триггерных слов (realistic-pairs-v2-ab)",
            "dataset": f"{rp_v2.get('cases_count',0)} кейсов / 16 пар across 8 новых семейств",
            "model": f"{rp_v2.get('provider','')}/{rp_v2.get('model','')}",
            "mode": "semantic + relations (checklist vs risk-methodology-v4)",
            "result": f"checklist: F1={f1_chk}% (R={rec_chk}%, Sp={spec_chk}%) · v4: F1={f1_v4}% (R={rec_v4}%, Sp={spec_v4}%, subtle=100%/100%)",
            "errors": "0 тех. отказов (32/32); на 3 реальных контролях (Stepik 11.5, Rostelecom 7.1.3-4) v4 нашёл реальные/пограничные риски; abstention 1/3",
            "status": "ok",
        },
        {
            "name": "3 · Проблемные полные документы (bad-full-docs-e2e-v1)",
            "dataset": f"{bad_sum.get('docs_count',0)} полных проблемных документа (4.4–14 КБ)",
            "model": f"{bad_full.get('provider','')}/{bad_full.get('model','')}",
            "mode": "v4 полный пайплайн + гибридные связи",
            "result": f"Локализация вложенных скрытых рисков: {bad_sum.get('injected_risks_localized_hits',0)}/{bad_sum.get('injected_risks_total',0)} ({round(100*bad_sum.get('injected_risks_recall',0),1)}%) + 5 найденных связей (вкл. contradiction в bad_cloudru_terms)",
            "errors": "bad_timeweb_privacy завершился ошибкой неоднозначной цитаты (повтор на стыке 2-колоночного PDF); строгий needle-матч связей = 0/4 из-за иного разбиения цитаты",
            "status": "part",
        },
        {
            "name": "4 · Реальные длинные документы E2E (clean-real-full-docs-e2e-v2)",
            "dataset": f"{clean_sum.get('docs_count',0)} реальных документов (до 28.2 КБ yandex_terms)",
            "model": f"{clean_full.get('provider','')}/{clean_full.get('model','')}",
            "mode": "v4 + Judge->Fixer + карантин рёбер",
            "result": f"{clean_sum.get('completed_ok',0)}/{clean_sum.get('docs_count',0)} завершены без partial ({clean_sum.get('total_relations_found',0)} связей, {clean_sum.get('total_open_questions',0)} open_q, 4 риска); yandex_terms спасён карантином 1 ребра",
            "errors": "timeweb_cloud_privacy: ошибка неоднозначной цитаты на 2-колоночном PDF",
            "status": "ok",
        },
        {
            "name": "5 · Сравнение моделей v3 (model-comparison-v3)",
            "dataset": "6 стратифицированных кейсов (3 класса) + bad_skillbox_consent",
            "model": "3.5-flash-lite vs flash-lite-latest vs Router 3.6 vs Gemma-4-31b",
            "mode": "risk-methodology-v4",
            "result": (
                f"3.5-flash-lite: F1=100% (Sp=100%, abst=1/1, skillbox 4/4) · "
                f"flash-lite-latest: F1=85.7% (Sp=66.7%, abst=0/1, skillbox 4/4)"
            ),
            "errors": "router/gemini-3.6-flash: 0/6 (сбой очереди Router); google/gemma-4-31b-it: отклонён локальным гейтом бюджета 3500 симв.",
            "status": "part",
        },
    ]

    # Full bad & clean doc rows for E2E cards
    e2e_cards = []
    for d in clean_full.get("docs", []):
        if d.get("status") == "ok":
            rr = d.get("relation_review") or {}
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:var(--teal)"></div>'
                f'<h4>[Clean] {escape(d["id"])} <span class="chip">{escape(d["doc_type"])}</span></h4>'
                f'<p class="small muted">{d.get("text_len",0):,} симв. · {d.get("blocks_count",0)} блоков · '
                f'рисков: {d.get("risks_count",0)} · open_q: {d.get("open_questions_count",0)} · '
                f'связей: {d.get("relations_count",0)} (dropped: {rr.get("dropped_invalid_edges",0)}) · {d.get("latency_s",0)} с</p>'
                f'<p class="small" style="margin:0">Типы блоков: <code>{escape(", ".join(dict.fromkeys(b or "?" for b in d.get("block_types",[]))))}</code></p></div>'
            )
        else:
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:var(--red)"></div>'
                f'<h4>[Clean] {escape(d["id"])} <span class="badge fail">Ошибка</span></h4>'
                f'<p class="small">{escape(d.get("error",""))}</p></div>'
            )

    for d in bad_full.get("docs", []):
        if d.get("status") == "ok":
            hits = sum(1 for x in d.get("expected_risks_eval", []) if x.get("localized_hit"))
            tot = len(d.get("expected_risks_eval", []))
            rel_txt = "; ".join(
                f"{r.get('kind')}: {r.get('left_quote','')[:45]}…" for r in d.get("relations", [])
            ) or "нет"
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:var(--amber)"></div>'
                f'<h4>[Bad] {escape(d["id"])} <span class="chip r">{hits}/{tot} рисков</span></h4>'
                f'<p class="small muted">{d.get("text_len",0):,} симв. · {d.get("blocks_count",0)} блоков · '
                f'всего флагов: {d.get("risks_found",0)} · связей: {d.get("relations_found",0)} · {d.get("latency_s",0)} с</p>'
                f'<p class="small" style="margin:0">Найденные связи: {escape(rel_txt)}</p></div>'
            )
        else:
            e2e_cards.append(
                f'<div class="card"><div class="bar" style="background:var(--red)"></div>'
                f'<h4>[Bad] {escape(d["id"])} <span class="badge fail">Ошибка</span></h4>'
                f'<p class="small">{escape(d.get("error",""))}</p></div>'
            )

    # AB failure/nuance breakdown rows
    ab_detail_rows = []
    v4_cases = (rp_vars.get("risk-methodology-v4") or {}).get("cases", [])
    chk_cases_by_id = {c["id"]: c for c in (rp_vars.get("checklist") or {}).get("cases", [])}
    for c in v4_cases:
        cc = chk_cases_by_id.get(c["id"], {})
        if (not c["expected_target_present"] and c["risks_count"] > 0) or not cc.get("score", {}).get("matches_expected") or c.get("expect_open_question"):
            ab_detail_rows.append({
                "id": c["id"],
                "kind": c.get("kind", ""),
                "chk": f"hits={cc.get('score',{}).get('target_found')} risks={cc.get('risks_count')} oq={cc.get('open_questions_count')}",
                "v4": f"hits={c.get('score',{}).get('target_found')} risks={c.get('risks_count')} oq={c.get('open_questions_count')}",
                "note": (
                    (c.get("risks") or [{}])[0].get("reason", "")[:140]
                    or (c.get("open_questions") or [{}])[0].get("missing_fact", "")[:140]
                    or "Корректный чистый контроль / отказ от домысливания"
                ),
            })

    # Seg eval table rows
    seg_rows = [
        {
            "id": d["id"],
            "doc_type": d["doc_type"],
            "chars": d["text_len"],
            "blocks": f"{d['pred_blocks_count']} / {d['ref_blocks_count']}",
            "rule_f1": f"{round(100*d['rule_boundary_metrics']['f1'],1)}%",
            "sem_f1": f"{round(100*d['semantic_boundary_metrics']['f1'],1)}%",
            "bt_acc": f"{round(100*d['block_type_accuracy']['char_weighted_accuracy'],1)}%",
        }
        for d in seg_v1.get("docs", [])
    ]

    # Model v3 rows
    model_rows = []
    for mlabel, mdata in m3_models.items():
        ps = (mdata.get("pairs_subset") or {}).get("summary", {})
        bd = mdata.get("full_bad_doc_skillbox", {})
        model_rows.append({
            "model": mlabel,
            "ok": f"{ps.get('completed_ok',0)} / {ps.get('total',0)}",
            "f1": f"{round(100*ps.get('f1',0),1)}%" if ps.get("completed_ok") else "—",
            "spec": f"{round(100*ps.get('clean_control_specificity',0),1)}%" if ps.get("completed_ok") else "—",
            "abst": ps.get("abstention_with_open_question", "—"),
            "bad": f"{bd.get('localized_risks_hit')} ({bd.get('latency_s')}с)" if bd.get("status") == "ok" else bd.get("error", "error")[:80],
        })

    stamp = datetime.now(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M МСК")
    data_payload = json.dumps(
        {
            "feedback": feedback_rows,
            "comp": comp_rows,
            "criteria": criteria_rows,
            "seg": seg_rows,
            "experiments": experiments_rows,
            "ab_details": ab_detail_rows,
            "models": model_rows,
            "corpus": corpus_rows,
        },
        ensure_ascii=False,
    )

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Этап 3 (Финальная доработка v4) · Модульный конструктор договоров · ANTEI × ИТМО</title>
<style>
:root{{--black:#050504;--ink:#16140F;--text:#2B2924;--muted:#6E6A60;--line:#E4E0D6;--paper:#fff;--soft:#F6F4EF;--bg:#EDEAE3;
--amber:#E2A12B;--amber-deep:#B67A0E;--amber-wash:#FCF3E1;--amber-text:#7A5208;--teal:#1F8A7A;--teal-wash:#E6F4F1;--teal-text:#155F54;--slate:#3D4B63;--slate-wash:#EBEEF4;--red:#B3261E;--red-wash:#FBEAE8;--red-text:#8C1D17;
--sans:system-ui,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}}
*{{box-sizing:border-box}}
html{{scroll-behavior:smooth;scroll-padding-top:64px;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
body{{margin:0;background:var(--bg);color:var(--text);font:400 15.5px/1.6 var(--sans);overflow-wrap:break-word}}
h1,h2,h3,h4{{color:var(--ink);margin:0;letter-spacing:-.015em}}
h2{{font-size:clamp(22px,3vw,29px);line-height:1.12;font-weight:800}}
h3{{font-size:17.5px;line-height:1.25;font-weight:700;margin:18px 0 8px}}
h4{{font-size:15px;font-weight:700;margin-bottom:4px}}
p{{margin:0 0 10px}}a{{color:var(--amber-text)}}ul,ol{{margin:0 0 10px;padding-left:20px}}li{{margin-bottom:4px}}
code,.mono{{font-family:var(--mono);font-size:.87em}}
code{{background:var(--soft);padding:1px 6px;border-radius:5px}}
.muted{{color:var(--muted)}}.small{{font-size:13px}}
.wrap{{max-width:1180px;margin:0 auto;padding:0 18px}}
.hero{{background:var(--black);color:#EDE9DF;padding:42px 0 34px}}
.hero .wrap{{display:flex;flex-direction:column;gap:16px}}
.hero h1{{color:#fff;font-size:clamp(27px,4.5vw,44px);line-height:1.06;font-weight:800;letter-spacing:-.03em;max-width:980px}}
.hero .sub{{font-size:16px;color:#D6D1C4;max-width:900px;margin:0}}
.hero .meta{{display:flex;gap:10px;flex-wrap:wrap;font-size:13px;color:#C9C3B5}}
.hero .meta span{{border:1px solid #3a372e;border-radius:999px;padding:3px 12px}}
.eyebrow{{display:inline-flex;align-items:center;gap:10px;font-size:13px;font-weight:700;color:var(--amber)}}
.eyebrow::before{{content:"";width:28px;height:2px;background:var(--amber)}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:6px}}
.stat{{border-top:3px solid var(--amber);padding-top:10px}}
.stat b{{display:block;font:800 clamp(24px,3.6vw,36px)/1.05 var(--sans);color:#fff;letter-spacing:-.03em}}
.stat span{{font-size:13px;color:#D0CABC}}
.topnav{{position:sticky;top:0;z-index:30;background:rgba(255,255,255,.96);border-bottom:1px solid var(--line)}}
.topnav .wrap{{display:flex;gap:6px;align-items:center;overflow-x:auto;padding-top:8px;padding-bottom:8px}}
.topnav a{{white-space:nowrap;text-decoration:none;color:var(--muted);font-size:13px;font-weight:600;padding:5px 11px;border-radius:999px}}
.topnav a:hover{{color:var(--ink)}}.topnav a[aria-current=true]{{background:var(--ink);color:#fff}}
.topnav .sp{{flex:1}}
.btn{{font:600 13px var(--sans);border:1px solid var(--ink);background:#fff;color:var(--ink);border-radius:999px;padding:5px 13px;cursor:pointer;white-space:nowrap}}
.btn:hover{{background:var(--ink);color:#fff}}
main{{padding:22px 0 50px}}
section.sec{{background:var(--paper);border:1px solid var(--line);border-radius:14px;margin-bottom:16px;padding:22px 24px 24px}}
.stag{{display:flex;align-items:center;gap:8px;font-size:12.5px;font-weight:700;color:var(--amber-text);margin-bottom:5px}}
.stag::before{{content:"";width:22px;height:2px;background:var(--amber)}}
section.sec>header{{margin-bottom:14px}}
.take{{background:var(--amber-wash);border-left:3px solid var(--amber);border-radius:0 10px 10px 0;padding:10px 14px;margin:0 0 16px;font-size:14.8px}}
.take b{{color:#6b4a07}}
.lab{{display:inline-block;font:700 11px var(--mono);letter-spacing:.04em;text-transform:uppercase;border-radius:5px;padding:1px 7px;margin-right:6px;vertical-align:1px}}
.lab.fact{{background:var(--teal-wash);color:var(--teal-text)}}.lab.interp{{background:var(--slate-wash);color:var(--slate)}}.lab.hyp{{background:var(--amber-wash);color:var(--amber-text)}}
.grid{{display:grid;gap:14px}}.grid>*{{min-width:0}}.g2{{grid-template-columns:repeat(2,1fr)}}.g3{{grid-template-columns:repeat(3,1fr)}}
.card{{border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:#fff}}
.card .bar{{height:3px;width:34px;background:var(--amber);border-radius:2px;margin-bottom:8px}}
.panel{{background:var(--soft);border-radius:12px;padding:16px}}
.chip{{display:inline-block;font-size:11.5px;font-weight:600;padding:2px 9px;border-radius:999px;background:#fff;border:1px solid var(--line);white-space:nowrap}}
.chip.a{{background:var(--amber-wash);border-color:#F1D9A6;color:var(--amber-text)}}.chip.s{{background:var(--slate-wash);border-color:#CBD3E2;color:var(--slate)}}.chip.t{{background:var(--teal-wash);border-color:#BFE3DC;color:var(--teal-text)}}.chip.r{{background:var(--red-wash);border-color:#F0C5C1;color:var(--red-text)}}
.badge{{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:700;padding:2px 10px;border-radius:999px;white-space:nowrap}}
.badge::before{{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}}
.badge.ok{{background:var(--teal-wash);color:var(--teal-text)}}.badge.part{{background:var(--amber-wash);color:var(--amber-text)}}.badge.fail{{background:var(--red-wash);color:var(--red-text)}}.badge.hyp{{background:var(--slate-wash);color:var(--slate)}}
.filters{{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px;align-items:center}}
.fbtn{{font:600 12.5px var(--sans);border:1px solid var(--line);background:#fff;border-radius:999px;padding:4px 12px;cursor:pointer;color:var(--text)}}
.fbtn[aria-pressed=true]{{background:var(--ink);border-color:var(--ink);color:#fff}}
.tscroll{{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin-bottom:12px}}
table.t{{width:100%;border-collapse:collapse;font-size:13.3px;min-width:680px}}
table.t caption{{text-align:left;font-weight:700;color:var(--ink);padding:10px 12px;caption-side:top}}
table.t th{{text-align:left;background:var(--soft);font-weight:700;color:var(--ink);padding:9px 12px;border-bottom:2px solid var(--ink)}}
table.t td{{padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}}
table.t tr:last-child td{{border-bottom:0}}
figure{{margin:14px 0}}figcaption{{font-size:12.5px;color:var(--muted);margin-top:6px}}
svg{{max-width:100%;height:auto;display:block}}
.codewrap{{border:1px solid var(--line);border-radius:10px;overflow:hidden;margin:10px 0;background:#16140F;color:#ECE7DB}}
.codehead{{display:flex;justify-content:space-between;align-items:center;padding:8px 12px;background:#242119;font-size:12px;color:#C9C3B5}}
pre.code{{margin:0;padding:12px 14px;overflow-x:auto;font-size:12px;line-height:1.5;color:#ECE7DB}}
.foot{{font-size:12.5px;color:var(--muted);padding:18px 0 36px;border-top:1px solid var(--line)}}
@media(max-width:860px){{.stats{{grid-template-columns:repeat(2,1fr)}}.g2,.g3{{grid-template-columns:1fr}}}}
@media print{{.topnav{{display:none}}body{{background:#fff}}section.sec{{border:1px solid #ccc;break-inside:avoid}}}}
</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="eyebrow">PERFORMANCE ENGINEERING (ANTEI × ИТМО) · ЭТАП 3 · ПОВТОРНАЯ СДАЧА (V4)</div>
    <h1>Модульный конструктор договоров: корпус 42 документа, методика v4, сегментация и живой аудит конкурентов</h1>
    <p class="sub">Итоговый доказательный отчёт по закрытию всех 7 замечаний этапа 3: чистый корпус из 42 российских документов, первоисточники (CUAD / LegalBench / 152-ФЗ / ГК РФ / ЗоЗПП), Harness §07 Judge→Fixer, оценка декомпозиции на блоки и честные тесты на завуалированных формулировках.</p>
    <div class="meta">
      <span>Студент: Новиков Тимофей Витальевич</span>
      <span>Сформирован: {stamp}</span>
      <span>Методика: {METHODOLOGY_VERSION}</span>
      <span>Тесты: 74 Python + 3 UI пройдены</span>
    </div>
    <div class="stats">
      <div class="stat"><b>{len(clean_records)} док.</b><span>очищенный корпус ({by_type_clean['consent']} consent · {by_type_clean['privacy']} privacy · {by_type_clean['terms']} terms, {len(companies_clean)} компаний)</span></div>
      <div class="stat"><b>{f1_v4}% F1</b><span>на 32 сложных кейсах v2 (vs {f1_chk}% checklist; recall {rec_v4}%)</span></div>
      <div class="stat"><b>{seg_f1}% F1</b><span>точность границ блоков vs {rule_f1}% эвристика ({bt_acc}% типов)</span></div>
      <div class="stat"><b>{clean_sum.get('completed_ok',0)}/{clean_sum.get('docs_count',0)} ok</b><span>целых документов со связями (0 partial; 13 найденных связей)</span></div>
    </div>
  </div>
</header>

<nav class="topnav" aria-label="Разделы отчёта"><div class="wrap">
  <a href="#feedback">1. Отзыв</a>
  <a href="#market">2. Конкуренты</a>
  <a href="#method">3. Методика v4</a>
  <a href="#pipeline">4. AI-пайплайн</a>
  <a href="#corpus">5. Корпус 42</a>
  <a href="#seg">6. Декомпозиция</a>
  <a href="#tests">7. Эксперименты и E2E</a>
  <a href="#next">8. Ограничения и план</a>
  <span class="sp"></span><button class="btn" id="printBtn" type="button">Печать / PDF</button>
</div></nav>

<main class="wrap">

<section class="sec" id="feedback">
  <header><div class="stag">Сверка с замечаниями от 13.11.2026</div><h2>Закрытие замечаний этапа 3</h2></header>
  <p class="take"><b>Главный сдвиг доработки:</b> от ранних лёгких тестов с ключевыми словами и сбойных связей мы перешли к чистому корпусу из {len(clean_records)} реальных документов, живой проверке AI Lawyer и Яндекс Нейроюриста, измерению точности декомпозиции на канонические блоки, явной схеме <code>Judge → Fixer</code> (Harness §07) и нетривиальному бенчмарку <code>realistic-pairs-v2</code> без ключевых слов-маркеров.</p>
  <div class="filters" role="group" aria-label="Фильтр статусов">
    <button class="fbtn" type="button" data-f="all" aria-pressed="true">Все пункты</button>
    <button class="fbtn" type="button" data-f="ok" aria-pressed="false">Выполнено и доказано</button>
    <button class="fbtn" type="button" data-f="hyp" aria-pressed="false">На согласование юристу</button>
  </div>
  <div id="fbTable"></div>
  <p class="small muted"><span class="lab fact">Честная оговорка</span>Разметка остаётся авторской; экспертное ревью юристом вынесено в <a href="#next">пакет спорных кейсов</a>.</p>
</section>

<section class="sec" id="market">
  <header><div class="stag">Фаза 1 · Рынок и живой бенчмарк</div><h2>Анализ конкурентов и честный прогон на 3 одинаковых кейсах</h2></header>
  <p class="take"><b>Что показали аналоги:</b> глобальные лидеры (Spellbook, Harvey, Luminance) используют Playbooks, текстовые цитаты и <i>Panel of Judges + Grounded Critics</i>; РФ-сервисы (Doczilla Pro, Law2You, Яндекс Нейроюрист) сильны в шаблонах или чат-консультациях с СПС «Гарант», но ни один из протестированных чат-ассистентов не строит типизированную декомпозицию документа на переиспользуемые блоки и граф противоречий.</p>
  <div id="compTable"></div>
  <p class="small muted"><span class="lab fact">Условия теста</span>Единый нейтральный промпт без подсказок на 3 стандартизированных кейсах (<code>Case A</code> — реальный PDF Timeweb Cloud; <code>Case B</code> — политика с завуалированными рисками и противоречием п. 2.2 ↔ 5.1; <code>Case C</code> — чистый контроль с оговорками ст. 12 152-ФЗ и п. 4 ст. 401 ГК РФ). Подробности: <code>docs/competitor_audit.md</code>.</p>
</section>

<section class="sec" id="method">
  <header><div class="stag">Фаза 2 · Первоисточники и методика</div><h2>Методика {METHODOLOGY_VERSION}: первоисточники, 9 критериев и 25 типов блоков</h2></header>
  <p class="take"><b>Нормативная и исследовательская база:</b> 152-ФЗ (ст. 5, 6, 9, 12, 18.1, ч. 1/5 ст. 21), Рекомендации Роскомнадзора от 31.07.2017, ГК РФ (ст. 310, 400, 401), ст. 16/17/32 ЗоЗПП; правила самодостаточных спанов из <b>CUAD Labeling Handbook</b>; архитектура задач и разделение семейств без утечек из <b>LegalBench</b> (<code>unfair_tos</code>, <code>contract_nli</code>).</p>
  <div id="critTable"></div>
</section>

<section class="sec" id="pipeline">
  <header><div class="stag">Архитектура ИИ · Harness Guide §07</div><h2>Четырёхэтапный пайплайн: Judge → Fixer и гибридный отбор связей</h2></header>
  <figure>
    <svg viewBox="0 0 960 155" role="img" aria-label="Четыре шага AI-пайплайна LegalTech v4">
      <defs><marker id="arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z" fill="#6E6A60"/></marker></defs>
      <rect x="6" y="18" width="212" height="118" rx="10" fill="#F6F4EF" stroke="#E4E0D6" stroke-width="1.5"/>
      <text x="20" y="42" font-size="12" font-weight="700" fill="#7A5208">ШАГ 1 · LAYOUT + BLOCKS</text>
      <text x="20" y="64" font-size="14" font-weight="700" fill="#16140F">Очистка и декомпозиция</text>
      <text x="20" y="84" font-size="11.5" fill="#6E6A60">pypdf layout + split_blocks</text>
      <text x="20" y="102" font-size="11.5" fill="#6E6A60">semantic_blocks + block_type</text>
      <text x="20" y="120" font-size="11.5" fill="#155F54" font-weight="700">✓ Fixer при дырах покрытия</text>
      <path d="M218 77H246" stroke="#6E6A60" stroke-width="1.8" marker-end="url(#arr)"/>
      <rect x="248" y="18" width="222" height="118" rx="10" fill="#FCF3E1" stroke="#E2A12B" stroke-width="1.8"/>
      <text x="262" y="42" font-size="12" font-weight="700" fill="#7A5208">ШАГ 2 · МЕТОДИКА V4</text>
      <text x="262" y="64" font-size="14" font-weight="700" fill="#16140F">9 критериев и ЗоЗПП</text>
      <text x="262" y="84" font-size="11.5" fill="#2B2924">5 decision_checks до вердикта</text>
      <text x="262" y="102" font-size="11.5" fill="#2B2924">risks[] vs open_questions[]</text>
      <text x="262" y="120" font-size="11.5" fill="#7A5208" font-weight="700">✓ propertyOrdering в схеме</text>
      <path d="M470 77H498" stroke="#6E6A60" stroke-width="1.8" marker-end="url(#arr)"/>
      <rect x="500" y="18" width="212" height="118" rx="10" fill="#E6F4F1" stroke="#1F8A7A" stroke-width="1.6"/>
      <text x="514" y="42" font-size="12" font-weight="700" fill="#155F54">ШАГ 3 · HARNESS JUDGE</text>
      <text x="514" y="64" font-size="14" font-weight="700" fill="#16140F">Judge → Fixer</text>
      <text x="514" y="84" font-size="11.5" fill="#2B2924">CORRECT | FIXABLE | NONSENSE</text>
      <text x="514" y="102" font-size="11.5" fill="#2B2924">Exact offsets + «не/без»</text>
      <text x="514" y="120" font-size="11.5" fill="#155F54" font-weight="700">✓ Авторемонт до 2 попыток</text>
      <path d="M712 77H740" stroke="#6E6A60" stroke-width="1.8" marker-end="url(#arr)"/>
      <rect x="742" y="18" width="212" height="118" rx="10" fill="#EBEEF4" stroke="#3D4B63" stroke-width="1.5"/>
      <text x="756" y="42" font-size="12" font-weight="700" fill="#3D4B63">ШАГ 4 · ГРАФ СВЯЗЕЙ</text>
      <text x="756" y="64" font-size="14" font-weight="700" fill="#16140F">Гибридный поиск + Fixer</text>
      <text x="756" y="84" font-size="11.5" fill="#2B2924">LLM + regex «п. X.Y» пары</text>
      <text x="756" y="102" font-size="11.5" fill="#2B2924">Карантин битых рёбер</text>
      <text x="756" y="120" font-size="11.5" fill="#3D4B63" font-weight="700">✓ 0 partial на yandex_terms</text>
    </svg>
    <figcaption>Рис. 1. Конвейер этапа 3 v4 (`pipeline.py`, `risk_methodology.py`, `model_client.py`).</figcaption>
  </figure>
</section>

<section class="sec" id="corpus">
  <header><div class="stag">Фаза 3 · Расширенный корпус</div><h2>{len(clean_records)} очищенных документов ({len(companies_clean)} компаний) и качество извлечения</h2></header>
  <p class="take"><b>Исправление качества данных:</b> все тексты в <code>data/corpus/clean/</code> пересобраны через <code>pypdf(..., extraction_mode="layout")</code> и очистку HTML-навигации (исходные снимки <code>data/corpus/raw/</code> не перезаписаны). Длина строки у PDF-согласия Timeweb выросла с <code>7.0</code> до <code>39.6</code> симв., политики Selectel — с <code>7.3</code> до <code>61.6</code> симв.</p>
  <div class="filters" role="group" aria-label="Фильтр корпуса">
    <button class="fbtn mbtn" type="button" data-m="all" aria-pressed="true">Все ({len(corpus_rows)})</button>
    <button class="fbtn mbtn" type="button" data-m="ok" aria-pressed="false">В чистом корпусе ({len(clean_records)})</button>
    <button class="fbtn mbtn" type="button" data-m="fail" aria-pressed="false">Заблокированы / недоступны</button>
  </div>
  <div id="manTable"></div>
</section>

<section class="sec" id="seg">
  <header><div class="stag">Метрика 1 карточки проекта · gold_segmentation_v1</div><h2>Оценка точности декомпозиции на смысловые блоки</h2></header>
  <p class="take"><b>Результат на 6 реальных документах (3.9–28.2 КБ):</b> семантическая декомпозиция дала <b>{seg_f1}% Boundary F1</b> (±50 симв.) против <b>{rule_f1}%</b> у rule-based эвристики (рост 2.7×), 100% посимвольное покрытие на всех документах и <b>{bt_acc}%</b> посимвольной точности канонического <code>block_type</code> (до 85.4% на <code>yandex_terms</code>).</p>
  <div id="segTable"></div>
</section>

<section class="sec" id="tests">
  <header><div class="stag">Фаза 4 · Эксперименты и E2E</div><h2>Результаты A/B, полных документов и сравнения моделей</h2></header>
  <figure>
    <svg viewBox="0 0 820 190" role="img" aria-label="Сравнение checklist и risk-methodology-v4 на realistic-pairs-v2-ab">
      <text x="16" y="22" font-size="13" font-weight="700" fill="#16140F">realistic-pairs-v2-ab (32 сложных кейса без триггерных слов, 8 новых семейств)</text>
      <text x="16" y="58" font-size="12" fill="#2B2924">Локализация (Recall)</text>
      <rect x="260" y="42" width="420" height="16" rx="4" fill="#EBEEF4"/><rect x="260" y="42" width="{round(4.2*rec_chk)}" height="16" rx="4" fill="#3D4B63"/><text x="690" y="54" font-size="12" fill="#3D4B63">checklist: {rec_chk}%</text>
      <rect x="260" y="62" width="420" height="16" rx="4" fill="#E6F4F1"/><rect x="260" y="62" width="{round(4.2*rec_v4)}" height="16" rx="4" fill="#1F8A7A"/><text x="690" y="74" font-size="12" font-weight="700" fill="#155F54">v4: {rec_v4}%</text>
      <text x="16" y="106" font-size="12" fill="#2B2924">F1 (кейсовый уровень)</text>
      <rect x="260" y="90" width="420" height="16" rx="4" fill="#EBEEF4"/><rect x="260" y="90" width="{round(4.2*f1_chk)}" height="16" rx="4" fill="#3D4B63"/><text x="690" y="102" font-size="12" fill="#3D4B63">checklist: {f1_chk}%</text>
      <rect x="260" y="110" width="420" height="16" rx="4" fill="#E6F4F1"/><rect x="260" y="110" width="{round(4.2*f1_v4)}" height="16" rx="4" fill="#1F8A7A"/><text x="690" y="122" font-size="12" font-weight="700" fill="#155F54">v4: {f1_v4}%</text>
      <text x="16" y="154" font-size="12" fill="#2B2924">Чистые контроли (Sp.)</text>
      <rect x="260" y="138" width="420" height="16" rx="4" fill="#EBEEF4"/><rect x="260" y="138" width="{round(4.2*spec_chk)}" height="16" rx="4" fill="#3D4B63"/><text x="690" y="150" font-size="12" fill="#3D4B63">checklist: {spec_chk}%</text>
      <rect x="260" y="158" width="420" height="16" rx="4" fill="#E6F4F1"/><rect x="260" y="158" width="{round(4.2*spec_v4)}" height="16" rx="4" fill="#1F8A7A"/><text x="690" y="170" font-size="12" font-weight="700" fill="#155F54">v4: {spec_v4}%</text>
    </svg>
    <figcaption>Рис. 2. На завуалированном субнаборе <code>subtle_bureaucratic</code> методика v4 дала 100% полноты и 100% специфичности (8/8 и 8/8).</figcaption>
  </figure>
  <div id="expTable"></div>
  <h3>Разбор пограничных кейсов и срабатываний на контролях</h3>
  <div id="abTable"></div>
  <h3>Сравнение моделей v3</h3>
  <div id="modTable"></div>
  <h3>Сводка прогонов на полных документах (clean &amp; bad)</h3>
  <div class="grid g2">{"".join(e2e_cards)}</div>
</section>

<section class="sec" id="next">
  <header><div class="stag">Честные ограничения и план Этапа 4</div><h2>Что ещё не решено и вопросы для юриста</h2></header>
  <div class="grid g2">
    <div class="panel">
      <h4>Честно зафиксированные ограничения</h4>
      <ul class="small" style="margin-top:6px">
        <li><b>Нет экспертной юридической разметки:</b> все эталоны пока авторские (<code>docs/lawyer_review_pack.md</code>).</li>
        <li><b>2-колоночные PDF (<code>timeweb_cloud_privacy</code>):</b> дублирующиеся короткие строки/колонки всё ещё дают ошибку неоднозначной цитаты даже с <code>layout</code>.</li>
        <li><b>Детальность сегментации:</b> LLM делит длинные разделы на 11–21 подтему при 6–9 крупных секциях в эталоне; нужна калибровка гранулярности и <code>open_questions</code> (пока 1/3 чистых воздержаний).</li>
        <li><b>Доступность Router:</b> в пиковые окна <code>router/gemini-3.6-flash</code> возвращал ошибки очереди, а <code>gemini-3.5-flash-lite</code> упирается в 100 req/day.</li>
      </ul>
    </div>
    <div class="panel">
      <h4>Следующие шаги (Этап 4)</h4>
      <ol class="small" style="margin-top:6px">
        <li>Провести экспертное ревью с юристом-лидером проекта по пакету <code>docs/lawyer_review_pack.md</code>.</li>
        <li>Доработать предобработку 2-колоночных PDF и проверку фактических опечаток в реквизитах (кейс <code>1420500</code> vs <code>420500</code>).</li>
        <li>Реализовать модульный конструктор / редактор замены блоков (Этап 4) со стресс-тестом противоречий перед сохранением и экспортом DOCX/PDF.</li>
      </ol>
    </div>
  </div>
</section>

<footer class="foot">
  Артефакты: <code>data/corpus/clean/clean_manifest.json</code>, <code>results/competitor-comparison-v2.json</code>, <code>results/segmentation-eval-v1.json</code>, <code>results/realistic-pairs-v2-ab.json</code>, <code>results/bad-full-docs-e2e-v1.json</code>, <code>results/clean-real-full-docs-e2e-v2.json</code>, <code>results/model-comparison-v3.json</code>.<br>
  Репозиторий: github.com/nvtm03/LegalTech (ветка <code>stage3-revision</code>) · Автономный HTML без внешних зависимостей.
</footer>

</main>
<script>
(function(){{
const D={data_payload};
const $=s=>document.querySelector(s),$$=s=>Array.from(document.querySelectorAll(s));
const esc=s=>String(s).replace(/[&<>"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
const ST={{ok:['ok','Выполнено'],part:['part','Частично'],fail:['fail','Сбой/блок'],hyp:['hyp','К юристу']}};
const badge=s=>`<span class="badge ${{ST[s][0]}}">${{ST[s][1]}}</span>`;

function renderTable(host,cols,rows,cap){{
  host.innerHTML=`<div class="tscroll"><table class="t">${{cap?`<caption>${{esc(cap)}}</caption>`:''}}<thead><tr>${{cols.map(c=>`<th>${{esc(c.l)}}</th>`).join('')}}</tr></thead><tbody>${{rows.map(r=>`<tr>${{cols.map(c=>`<td>${{c.r?c.r(r):esc(r[c.k]??'')}}</td>`).join('')}}</tr>`).join('')||'<tr><td colspan="'+cols.length+'" class="muted">Нет записей</td></tr>'}}</tbody></table></div>`;
}}

const fbCols=[
  {{l:'Замечание преподавателя',r:x=>`<b>${{esc(x.f)}}</b>`}},
  {{l:'Что сделано по сути',r:x=>esc(x.a)}},
  {{l:'Где доказательства',r:x=>`<code>${{esc(x.p)}}</code>`}},
  {{l:'Статус',r:x=>badge(x.s)}}
];
renderTable($('#fbTable'),fbCols,D.feedback);
$$('#feedback .fbtn').forEach(b=>b.onclick=()=>{{
  $$('#feedback .fbtn').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  renderTable($('#fbTable'),fbCols,D.feedback.filter(r=>b.dataset.f==='all'||r.s===b.dataset.f));
}});

renderTable($('#compTable'),[
  {{l:'Система',r:x=>`<b>${{esc(x.sys)}}</b>`}},
  {{l:'Case A (Timeweb PDF)',k:'a'}},
  {{l:'Case B (Скрытые + противоречие)',k:'b'}},
  {{l:'Case C (Чистый контроль)',k:'c'}},
  {{l:'Типы блоков / JSON',k:'struct'}}
],D.comp,'Живой head-to-head тест на едином нейтральном промпте (03.12.2026)');

renderTable($('#critTable'),[
  {{l:'ID и категория',r:x=>`<code>${{esc(x.id)}}</code><br><span class="chip">${{esc(x.cat)}}</span> <span class="small muted">${{esc(x.types)}}</span>`}},
  {{l:'Критерий',k:'title'}},
  {{l:'Источник права',r:x=>`<b>${{esc(x.law)}}</b>`}},
  {{l:'Когда в open_questions',k:'gap'}}
],D.criteria,'9 критериев risk-methodology-v4 (docs/annotation_protocol.md)');

renderTable($('#segTable'),[
  {{l:'Документ',r:x=>`<code>${{esc(x.id)}}</code> <span class="chip">${{esc(x.doc_type)}}</span>`}},
  {{l:'Размер',r:x=>x.chars.toLocaleString('ru-RU')}},
  {{l:'Блоки (пред/эт)',k:'blocks'}},
  {{l:'Эвристика F1',k:'rule_f1'}},
  {{l:'Semantic F1',r:x=>`<b>${{esc(x.sem_f1)}}</b>`}},
  {{l:'block_type Acc',k:'bt_acc'}}
],D.seg);

renderTable($('#expTable'),[
  {{l:'Эксперимент',r:x=>`<b>${{esc(x.name)}}</b><br><span class="small muted">${{esc(x.dataset)}}</span>`}},
  {{l:'Модель / режим',r:x=>`<code>${{esc(x.model)}}</code><br><span class="small muted">${{esc(x.mode)}}</span>`}},
  {{l:'Измеренный результат',k:'result'}},
  {{l:'Ошибки и нюансы',k:'errors'}},
  {{l:'Статус',r:x=>badge(x.status)}}
],D.experiments);

renderTable($('#abTable'),[
  {{l:'Кейс',r:x=>`<code>${{esc(x.id)}}</code> <span class="chip">${{esc(x.kind)}}</span>`}},
  {{l:'checklist',r:x=>`<code>${{esc(x.chk)}}</code>`}},
  {{l:'methodology-v4',r:x=>`<code>${{esc(x.v4)}}</code>`}},
  {{l:'Пояснение',k:'note'}}
],D.ab_details);

renderTable($('#modTable'),[
  {{l:'Провайдер / модель',r:x=>`<code>${{esc(x.model)}}</code>`}},
  {{l:'Завершено',k:'ok'}},
  {{l:'F1 (6 кейсов)',k:'f1'}},
  {{l:'Чистые контроли',k:'spec'}},
  {{l:'Abstention open_q',k:'abst'}},
  {{l:'Полный bad_skillbox_consent',k:'bad'}}
],D.models);

const manCols=[
  {{l:'Компания',r:x=>`<b>${{esc(x.company)}}</b>`}},
  {{l:'ID / тип',r:x=>`<code>${{esc(x.id)}}</code> <span class="chip">${{esc(x.doc_type)}}</span>`}},
  {{l:'Формат',k:'format'}},
  {{l:'Симв.',r:x=>x.chars?x.chars.toLocaleString('ru-RU'):'—'}},
  {{l:'Ср. строка',r:x=>x.avg_line?x.avg_line:'—'}},
  {{l:'Статус',r:x=>badge(x.status)}},
  {{l:'Примечание',k:'note'}}
];
renderTable($('#manTable'),manCols,D.corpus);
$$('.mbtn').forEach(b=>b.onclick=()=>{{
  $$('.mbtn').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
  renderTable($('#manTable'),manCols,D.corpus.filter(r=>b.dataset.m==='all'||r.status===b.dataset.m));
}});

$('#printBtn').onclick=()=>window.print();
}})();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    out = ROOT / "reports/LegalTech-stage3-revision.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_report(), encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size} bytes)")
