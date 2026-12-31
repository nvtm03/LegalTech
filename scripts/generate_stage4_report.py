"""Render the standalone Stage 4 report from local measurements."""
from collections import Counter, defaultdict
from html import escape
import json
from math import comb
from pathlib import Path

from scripts.evaluate_exam import summarize

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
EVAL = ROOT / "data/evaluation"
OUT_PATH = ROOT / "reports/LegalTech-stage4.html"


def load(name, directory=RESULTS):
    return json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))


def pct(x):
    return f"{100*x:.2f}%"


def table(columns, rows, *, interactive=False):
    """Use labelled rows on small screens so long findings stay readable."""
    headers = "".join(f"<th>{escape(title)}</th>" for title in columns)
    body = []
    for row in rows:
        status = f' data-status="{escape(row[-1])}"' if interactive else ""
        cells = "".join(f'<td data-label="{escape(title)}">{escape(str(value))}</td>'
                        for title, value in zip(columns, row, strict=True))
        body.append(f"<tr{status}>{cells}</tr>")
    return f'<div class="table-wrap"><table><thead><tr>{headers}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def chart(title, values, source):
    rows = "".join(f'<div class="bar"><span>{escape(label)}</span><i><b style="width:{pct(value)}"></b></i>'
                   f'<strong>{pct(value)}</strong></div>' for label, value in values)
    return f'<figure><h4>{title}</h4>{rows}<figcaption>Шкала от 0 до 100% · {escape(source)}</figcaption></figure>'


def section(title, takeaway, content):
    return (f'<details open><summary><h2>{title}</h2></summary>'
            f'<p class="lead"><strong>Вывод</strong> · {takeaway}</p>{content}</details>')


def scored(variant):
    return {c["id"]: c for c in variant["cases"] if not c.get("error") and not c["expect_open_question"]}


def counts(cases, strict=False):
    matrix = Counter()
    for case in cases:
        target = case["expected_target_present"]
        flag = case["target_hit"] if target or not strict else case["risk_count"] > 0
        matrix[("t" if target == flag else "f") + ("p" if flag else "n")] += 1
    return matrix


def scores(matrix):
    tp, fp, fn = (matrix[k] for k in ("tp", "fp", "fn"))
    return tp / (tp + fp or 1), tp / (tp + fn or 1), 2 * tp / (2 * tp + fp + fn or 1)


def paired_steps(steps):
    samples = [scored(step) for step in steps]
    common = set.intersection(*(set(sample) for sample in samples))
    rows, previous = [], None
    for sample in samples:
        correct = {i for i in common if sample[i]["target_hit"] == sample[i]["expected_target_present"]}
        change, p = "—", None
        if previous is not None:
            wins, losses = len(correct - previous), len(previous - correct)
            n = wins + losses
            p = min(1, 2 * sum(comb(n, k) for k in range(min(wins, losses) + 1)) / 2**n)
            change = f"{wins} / {losses}"
        matrix = counts(sample[i] for i in common)
        rows.append((len(sample), len(common), *scores(matrix), change, p))
        previous = correct
    return rows


def category_table(variants):
    rows = []
    for label in ("checklist_given", "v7_unknown"):
        groups = defaultdict(list)
        for case in scored(variants[label]).values():
            groups[case["target_category"]].append(case)
        for category, cases in sorted(groups.items()):
            matrix = counts(cases)
            rows.append((label, category, *(matrix[key] for key in ("tp", "fp", "fn", "tn")), counts(cases, True)["fp"]))
    return table(["Режим", "Категория", "TP", "FP", "FN", "TN", "FP строгие"], rows)


def build_report():
    test = load("truly-unseen-v1-eval")
    variants = test["variants"]
    auto = variants["v7_unknown"]["summary"]
    check = variants["checklist_given"]["summary"]
    base = variants["v6_compat_given"]["summary"]
    delta = (auto["f1"] - base["f1"]) * 100
    strict = scores(counts(scored(variants["v7_unknown"]).values(), True))
    raw = load("truly_unseen_v1", EVAL)
    dev = load("stage4-dev-val-v7")["summary"]
    ablation = load("ablation-stage4-v1")
    steps = paired_steps(ablation["steps"])
    common = steps[0][1]
    obs = load("stage4-observations")
    notes = load("stage4-notes-v8")
    first = notes["first_boundary_f1"]
    adr, prov, example = obs["addresses"], obs["provenance"], obs["edit_example"]
    seg3, seg4 = (load(f"segmentation-eval-v{n}") for n in (3, 4))
    old, new = seg3["summary"], seg4["summary"]
    trajectory = " → ".join(map(pct, [old["macro_semantic_boundary_f1"], sum(first.values())/len(first),
                                        new["macro_semantic_boundary_f1"]]))
    block_type = " → ".join(pct(v["macro_block_type_char_accuracy"]) for v in (old, new))
    bad = load("bad-full-docs-e2e-v4")
    prior = load("bad-full-docs-e2e-v3")["summary"]
    audit = load("full_docs_precision_audit_v1", EVAL)
    hist = bad["summary_all_v2"]
    fixed = bad["comparison"]["fixed_graph"]["summary_all_v2"]
    replay = bad["comparison"]["replay"]
    current = replay["summary_all_v2"]
    clean = load("clean-real-full-docs-e2e-v5")
    clean_old = load("clean-real-full-docs-e2e-v4")
    shared = {x["id"] for x in clean_old["docs"] if x["status"] == "ok"}
    clean_before = sum(edge["kind"] == "contradiction" for x in clean_old["docs"]
                       if x["id"] in shared for edge in x["relations"])
    subset = [x for x in clean["docs"] if x["doc_id"] in shared]
    original = [x for x in clean["docs"] if x["doc_id"] != "hh_terms"]
    tools = sum(x["tool_contradictions_count"] for x in original)
    noise = (f'{clean_before} → {sum(x["contradictions_count"] for x in subset)} → '
             f'{sum(x["post_t01"]["replay"]["contradictions_count"] for x in subset)}')
    cs = clean["comparison"]["replay"]["summary"]
    live = sum(d["post_t01"]["live_responses"] for d in clean["docs"] + bad["docs"])
    clean_total = sum(x["post_t01"]["replay"]["contradictions_count"] for x in original)
    completion = f'{len(shared)}/{len(original)} → {cs["orig6_completed"]}/{cs["orig6_total"]}'
    regression = (f'{prior["injected_relations_verbatim_hits"]}/{prior["injected_relations_total"]} → '
                  f'{replay["summary_v1_subset"]["injected_relations_verbatim_hits"]}/{replay["summary_v1_subset"]["injected_relations_total"]}')
    edit = load("block-editing-stress-test-v1")
    previous_edit = edit["summary"]
    product = load("product-v9")
    followup = load("product-recheck-v9")
    rerun = followup["demo"]["semantic"]
    callibri = followup["long"]
    rerun_services = sum(all(d.get(v, {}).get("complete", False) for v in ("v8", "v9")) for d in followup["services"])
    edit = product["editor"]
    contracts = product["services"]
    completed = sum(d.get("v8", {}).get("complete", False) for d in contracts)
    paired_services = [d for d in contracts if all(d.get(v, {}).get("complete") for v in ("v8", "v9"))]
    cards = 22 + sum(d.get("v8", {}).get("risks", 0) for d in contracts)
    contexts = product["context"]
    sample_v9 = product["demo"].get("semantic", {})
    demo_state = "полный" if sample_v9.get("complete") else "частичный"
    extras = product.get("supplemental_graph", [])
    old = [x for x in extras if x["doc"].startswith("bad_") and x["status"] == "completed"]
    graph_old = sum(x["before"][1] for x in old)
    graph_new = sum(x["after"][1] for x in old)
    before_n = sum(x["before"][0] for x in old)
    after_n = sum(x["after"][0] for x in old)
    clean_ids = {d["doc_id"] for d in clean["docs"]}
    clean_review = [x for x in extras if x["doc"] in clean_ids and x["status"] == "completed"]
    probe_ids = {d["doc"] for d in load("graph-S-v8")["rows"] if d["sample"] == "probe"}
    probe_review = [x for x in extras if x["doc"] in probe_ids and x["status"] == "completed"]
    rerun_context = [r for r in followup["context"] if r["targets"]]
    rerun_graph = [r for r in followup["graph"] if r["status"] == "completed"]
    first = [r for r in rerun_graph if r["doc"].startswith("bad_")]
    second = [r for r in rerun_graph if r["doc"] in probe_ids]
    unmodified = [r for r in rerun_graph if r["doc"] in clean_ids]
    new_edits = [(n, followup["demo"][n]) for n in ("2.1", "4.1") if n in followup["demo"]]
    demo = load("app-samples-v8")
    extra = load("final-checks-v8")
    responses = Counter()
    for batch in extra["batches"]:
        for model, count in batch["served_by"].items():
            label = {"F1": "Пересчёт графа", "F3-edit": "Редактор v8", "F3-samples": "Примеры"}[batch["step"]]
            responses[label, model] += count
    ed = edit["summary"]
    scenarios = edit["scenarios"]
    failed = load("failed-experiments-stage4-v1")
    experiments = failed["experiments"]
    graph_repeat = failed["comparison"]["replay"]
    paired = []
    for doc in graph_repeat["compared_docs"]:
        pair = [r for r in graph_repeat["results"] if r["doc_id"] == doc]
        before, after = sorted(pair, key=lambda x: x["max_pairs"])
        paired.append((doc, *(f"{before[k]} → {after[k]}" for k in
                              ("pairs_reviewed", "llm_calls", "contradictions_emitted")),
                       " → ".join("да" if x["target_verbatim_hit"] else "нет" for x in (before, after)),
                       " → ".join("да" if x["target_block_pair_hit"] else "нет" for x in (before, after))))
    keyword, expanded = experiments[:2]
    attempts = expanded["results"]
    complete = [x for x in attempts if not x["risk_anchored"] and x["doc_id"] in expanded["compared_docs"]]
    alt = complete[0]
    ref = next(x for x in attempts if x["doc_id"] == alt["doc_id"] and x["risk_anchored"])
    models = load("model-comparison-stage4-v1")
    rows = [
        ("Методика v7", "Сравнили автоопределение v7 с чек-листом и v6_compat при заданном типе.",
         f'{pct(auto["f1"])} на {auto["n_scored"]} против {pct(check["f1"])} на {check["n_scored"]}.',
         f"Лучше чек-листа, но прирост к прошлой методике составляет {delta:g} п.п. Короткий набор слишком лёгкий.", "частично"),
        ("Дерево решений", "Разделили условия и исключения в запросе.",
         f'{pct(steps[0][4])} → {pct(steps[1][4])}, p ≈ {steps[1][-1]:.3f}.',
         "Единственный шаг с p < 0.05 до поправки за несколько сравнений.", "сработало"),
        ("Judge и Fixer", "Добавили проверку и исправление ответа.",
         f'{pct(steps[1][4])} → {pct(steps[2][4])} на общих примерах (n = {common}).',
         "Повышения F1 на этом срезе нет.", "частично"),
        ("Проверки кодом", "Сопоставили реквизиты и сроки.",
         f'Найден индекс {adr["typo"]}. Устранены ложные связи между адресами разных компаний ({tools}).',
         "Два правильно записанных индекса одного оператора теперь не сравниваются.", "частично"),
        ("Склейка подпунктов", "Объединили части одного пункта после разбиения.",
         f'Границы {trajectory}. Тип блока {block_type}.', "На настроечных текстах точность типа упала.", "частично"),
        ("Полные документы", f'Разбили длинные тексты на части. Лимит {obs["max_chars"]} символов.',
         f'{completion}, отдельно hh_terms ({cs["hh_terms_chars"]} символов).',
         "Исторический прогон завершён. Полнота анализа требует отдельной оценки.", "сработало"),
        ("Граф с опорой на риски", f'При выборе до {ref["max_pairs"]} пар приоритет у рисков и ссылок.',
         f'Обе цитаты на прежних документах {regression}. На чистых текстах {noise}.',
         "После исправления правил число сигналов снизилось. Совпадений по обеим цитатам больше не стало.", "не сработало"),
        ("Граф без опоры", f'Подняли лимит до {alt["max_pairs"]} пар.',
         f'Сначала завершено {len(complete)}/{len({x["doc_id"] for x in attempts})} сравнений, после пересчёта {len(paired)}/{len({x["doc_id"] for x in attempts})}.',
         "Вызовов стало больше, строгих попаданий столько же.", "частично"),
        ("Ключевые слова", "Отсеяли тексты без слов-триггеров до модели.",
         f'Прошли {keyword["passed_filter"]} из {keyword["n_positive_cases"]}.',
         "Скрытые условия исчезают до анализа.", "не сработало"),
        ("Перепроверка графа v9", "Изменили пункт и пересмотрели связанные пары.",
         f'Риски {ed["total_risks_before"]} → {ed["total_risks_after"]}, противоречия {ed["total_contradictions_before"]} → {ed["total_contradictions_after"]}.',
         "В одном документе появилась дополнительная связь. Сумма скрывает это изменение.", "частично"),
        ("Экспорт DOCX", "Сопоставили выгрузку и повторно извлечённый текст.",
         f'{sum(x["docx_roundtrip_lossless"] for x in scenarios)}/{len(scenarios)} совпадений без учёта пробелов.',
         "Исходное форматирование и таблицы не восстанавливаются.", "сработало"),
    ]
    graph = load("graph-S-v8")
    metrics = graph["summary"]
    probe, calibration = metrics["probe"], metrics["bad"]
    before, after = probe["before"], probe["after"]
    ba, bb = calibration["before"], calibration["after"]
    old_pairs = load("blind-v7-v8")["summary"]
    described = load("dev-D-v8")
    requests = load("requests-v8")
    short = load("short-unknown-v8")
    noise_values = [("Прошлый этап", clean_before),
                    ("До правки", sum(x["contradictions_count"] for x in subset)),
                    ("Правила v7", metrics["shared"]["before"]["emitted"]),
                    ("Судья v8", metrics["shared"]["after"]["emitted"])]
    noise_chart = "".join(
        f'<div class="bar"><span>{name}</span><i><b style="width:{pct(count/max(1, max(v for _, v in noise_values)))}"></b></i>'
        f'<strong>{count}</strong></div>' for name, count in noise_values)
    steps_html = "".join(
        '<article><h3>' + escape(card["title"]) + '</h3>' +
        "".join(f'<p><b>{k}</b> · {escape(card[k])}</p>' for k in ("Что", "Как", "Почему", "Критерий")) +
        '</article>' for card in product["steps"])
    rows.append(("Смысловой судья", "Проверили совместимость условий по двум цитатам.",
                 f'На {probe["docs"]} текстах доля подтверждённых рёбер {pct(before["precision"])} → {pct(after["precision"])}.',
                 f'Выбран S (v8). На настроечных текстах потеряно верных рёбер — {ba["confirmed"]-bb["confirmed"]}.',
                 "сработало"))
    exam = summarize()
    ex = exam["groups"]
    def ratio(group, name):
        return f"{ex[group][name]}/{ex[group][name + '_total']} ({ex[group][name]/ex[group][name + '_total']:.0%})"
    rows[:0] = [
        ("Экзамен на девяти документах", "Ключ сохранили до запуска. Шесть документов сравнили на двух версиях, три добавили новыми.",
         f"Новые: риски {ratio('new','risks')}, противоречия {ratio('new','contradictions')}. Прежние: риски {ratio('known_after','risks')}, противоречия {ratio('known_after','contradictions')}.",
         "Важные риски находятся устойчиво. Цель 75% по противоречиям не достигнута.", "частично"),
        ("Поиск пар по темам v9", "Добавили пары о сроках, оплате и согласии к прежнему отбору.",
         f"Обе цитаты на восьми документах {graph_old}/8 → {graph_new}/8, на четырёх других {sum(x['before'][1] for x in probe_review)}/8 → {sum(x['after'][1] for x in probe_review)}/8.",
         f"Полнота выросла, на {len(clean_review)} текстах без вставок сигналов столько же.", "сработало"),
    ]
    content = f"""
    <header><small>ИТМО × ANTEI · Этап 4 · Тимофей Новиков</small>
    <h1>Проверка и правка договоров услуг</h1>
    <p>Цель этапа — добавить договоры услуг, проверить систему на новых данных и дать пользователю исправлять пункты с пересчётом последствий.
    На экзамене из девяти документов за два прогона найдено {ex['all_after']['risks']} из {ex['all_after']['risks_total']} заложенных рисков, на {ex['all_after']['controls']} проверок обычных пунктов ложных замечаний {ex['all_after']['false_alarms']}.
    На трёх новых документах результат скромнее: риски {ratio('new','risks')}, противоречия {ratio('new','contradictions')}.
    После правок в {ed['scenarios_risk_reduced']} из {len(scenarios)} сценариев рисков стало меньше, сумма противоречий не изменилась.
    Дальше — проверка на настоящих договорах, симуляция споров сторон и генерация договора.</p></header>
    <nav><button id="expand">Развернуть всё</button><button id="collapse">Свернуть всё</button><button id="print">Печать</button></nav>
    <section id="attempts"><h2>Что пробовали и что получилось</h2>
    <nav><label>Статус <select id="filter"><option value="">Все</option><option>сработало</option><option>частично</option><option>не сработало</option></select></label>
    <button id="sort">Сортировать по подходу ↕</button></nav>
    {table(["Подход","Что делали","Результат","Вывод","Статус"],rows,interactive=True)}
    <p class="lead"><strong>Вердикт</strong> · Редактор помогает сопоставлять версии. Каждую связь нужно читать вместе с обеими цитатами.
    Лучше всего работают поиск важных рисков и проверки кодом, слабее всего поиск противоречий.</p>
    <details><summary>Что означают v6, v7, v8 и v9</summary>
    {table(["Версия","Что в ней появилось"],[("v6","Методика прошлого этапа. В сравнениях v6_compat."),
      ("v7","Договоры услуг, дерево решений и проверки кодом."),
      ("v8 (вариант S)","Смысловой судья для противоречий. Запросы на поиск рисков прежние."),
      ("v9","Проверка оговорок, поиск пар по темам, обновлённый редактор. Эта версия работает на сайте."),
      ("D","Опыт с описаниями полей в схеме ответа. В приложение не включён.")])}
    <p>Полнота — доля найденных целей. Точность — доля верных среди всех сигналов. F1 объединяет обе величины.</p></details></section>"""
    missed_rows = []
    for doc, scores_ in exam["documents"].items():
        key = exam["key"][doc]
        miss = Counter(n for s in scores_ for n in s["missed"])
        pairs = Counter(n for s in scores_ for n in s["missed_pairs"])
        for n, times in sorted(miss.items()):
            missed_rows.append((EXAM_NAMES[doc], n, key["risks"][n], f"{times} из {len(scores_)}"))
        for n, times in sorted(pairs.items()):
            missed_rows.append((EXAM_NAMES[doc], n.replace("|", " и "), "Противоречие: " + key["contr"][n], f"{times} из {len(scores_)}"))
    kb, ka, kn = (ex[k] for k in ("known_before", "known_after", "new"))
    content += section("Экзамен 31 декабря", "На новых документах результат ниже, чем на знакомых. Это главная оценка этапа.", f"""
    <p>Факт · Девять документов четырёх видов: три договора услуг, по два согласия, политики и пользовательских соглашения.
    В семь внесены риски и противоречия, два полностью корректны. Для каждого отмечены и обычные пункты, на которых замечаний быть не должно.
    Набор синтетический: документы и ключ подготовлены с помощью ИИ до первого запуска, контрольная сумма сохранена. Каждый документ прошёл весь путь приложения с автоопределением типа.</p>
    {table(["Набор","Прогонов","Риски","Важные риски","Противоречия","Лишние связи","Ложные риски на обычных пунктах"],[
        (name, g["runs"], *(f"{g[k]}/{g[k+'_total']} ({g[k]/g[k+'_total']:.0%})" for k in ("risks","important","contradictions")), g["extra"], f"{g['false_alarms']} из {g['controls']}")
        for name, g in (("Шесть прежних, до исправлений", kb), ("Шесть прежних, после", ka), ("Три новых, после", kn))])}
    {chart("Полнота на экзамене", [(label, g[k]/g[k+"_total"]) for label, g, k in (
        ("Риски · прежние, до", kb, "risks"), ("Риски · прежние, после", ka, "risks"), ("Риски · новые", kn, "risks"),
        ("Противоречия · прежние, до", kb, "contradictions"), ("Противоречия · прежние, после", ka, "contradictions"), ("Противоречия · новые", kn, "contradictions"))],
        f'exam-2026-12-31 · {kb["runs"]}, {ka["runs"]} и {kn["runs"]} прогонов · Gemini 3.1 Flash Lite')}
    <p>Интерпретация · Между версиями расширили отбор: добавили пары о конфиденциальности и раскрытии, о единственной цели и другом использовании, соседние обязанности, одна из которых отменяет другую. Правила сравнения уточнили в запросе. Вклад каждого изменения отдельно не измерен.
    Эти документы уже использовались при исправлениях, поэтому переносимость показывают только три новых.
    Лишних связей на прежних стало {ka['extra']} за {ka['runs']} прогонов вместо {kb['extra']} за {kb['runs']}, на новых их {kn['extra']} за {kn['runs']}.</p>
    <h3>Что система пропустила</h3>
    {table(["Документ","Пункт","Что заложено","Пропущено прогонов"], missed_rows)}
    <p>Факт · Три риска не отмечены ни разу: запрет приостановить работу при неоплате, сбор сведений о здоровье, взглядах и детях, раскрытие данных о клиентах.
    Два последних по одному разу попали в вопросы. Часть остальных пропусков появилась только в одном прогоне из двух.</p>
    <p>Интерпретация · Причины этих пропусков разные. Запрет приостановки прямо описан в критерии о балансе оплаты, но модель его не применила.
    Для избыточного сбора сведений отдельного признака нет: критерий о целях проверяет их неопределённость, а анкета перечисляет данные конкретно. В договорах услуг нет критерия о раскрытии сведений заказчика.</p>
    <p>Гипотеза · Помогут отдельные критерии о составе данных и о конфиденциальности, а критерий оплаты нужно разбить на отдельные вопросы. Проверять нужно на новых документах.
    Нестабильные пропуски зависят от модели, их частоту нужно мерить не менее чем в трёх прогонах.</p>
    <p>Ограничения · Документы короткие, их всего девять. Две лишние связи при просмотре оказались похожи на настоящие конфликты, поэтому ключ мог быть неполным.
    Первый запуск новой версии остановили из-за ошибки в нашей схеме ответа и повторили после исправления. Ключ не менялся.
    После экзамена уточнили одну фразу запроса и отображение, повторно девять документов не запускали.</p>""")
    content += section("Что нового может пользователь", "Предложение можно отклонить без изменения договора.", """
    <p>Загрузите TXT, PDF или DOCX, укажите вид документа либо оставьте автоопределение. Добавлены договоры услуг.
    Нажмите на ребро графа, чтобы сопоставить цитаты. В блоке выберите «Предложить редакцию», проверьте разницу и заготовки в скобках.
    «Сохранить и перепроверить» проверяет пункт и известные пары. Для короткого текста граф строится целиком. «Вернуть прежнюю редакцию» повторяет проверку с прежним текстом.
    Доступны чистый DOCX и отчёт с журналом изменений.</p>""")
    content += section("Как работает анализ", "Каждую цитату программа ищет в исходном блоке.", """
    """ + SCHEME + """
    <div class="flow"><span>Пользователь</span> ↔ <span>Vue</span> ↔ <span>FastAPI</span> ↔ <span>SQLite и модель через сервер</span></div>
    <div class="flow narrow"><span>Текст и тип</span> → <span>Блоки</span> → <span>Риски и проверка цитат · Judge и Fixer</span> → <span>Правила</span> → <span>Выбор пар и связи</span> → <span>Смысловой судья</span> → <span>Редактор</span></div>
    <p>Связи из правил сохраняются. Для противоречий модели судья сопоставляет сторону, предмет, несовместимость и отсутствие исключения.
    Код требует четыре положительных ответа. При недоступности судьи связь остаётся с предупреждением до повторной проверки при следующей правке.
    Причины отклонения сохраняются в JSON.</p>
    <p>Модель проверяет спорные ответы и может исправить их. Если после повторной попытки цитата обрывает условие,
    программа отбрасывает этот риск. Правила отдельно проверяют реквизиты, сроки и внутренние ссылки.</p>
    <h3>Отсев адресных пар · validators.py</h3>
    <pre>if not is_typo_pair or (a["is_valid"] and b["is_valid"]):
    continue</pre>
    <h3>Фрагмент схемы ответа · pipeline.py</h3>
    <pre>"propertyOrdering": ["id", "title", "summary"]</pre>""")
    content += section("Данные и ограничения", "Короткие примеры проверяют реакцию на конкретную формулировку.", f"""
    <p>В корпусе {len(list((ROOT/'data/corpus/service_clean').glob('*.txt')))} публичных договоров услуг. Для настройки выделено {dev['n']} примеров,
    F1 на них {pct(dev['f1'])}. В замороженном truly_unseen_v1 — {len(raw)} примера, {len({x['family_id'] for x in raw})} компаний.
    Это синтетические контрастные пары по мотивам публичных документов. Метка real_clean_slice обозначает исходную сторону пары.
    После нормализации регистра, пробелов, пунктуации и «ё» в доступных источниках совпало {prov['matches']}/{prov['sentences']} предложений, целиком {prov['whole_matches']}/{prov['originals']} исходных текстов.
    Отсутствие совпадения само по себе не устанавливает причину различия.</p>
    <p>Для полной версии проверяются внесённые изменения в документах разных типов. Чистые документы не содержат намеренных вставок,
    но в них возможны реальные дефекты. Число сигналов на них характеризует нагрузку на читателя.</p>""")
    test_rows = []
    for label, variant in variants.items():
        v = variant["summary"]
        test_rows.append((label, v["n_scored"], *[pct(v[k]) for k in ("precision", "recall", "f1")],
                          *(pct(value) for value in scores(counts(scored(variant).values(), True)))))
    error_matrix = counts(scored(variants["checklist_given"]).values())
    missed = sum(bool(c["expected_target_present"]) for c in variants["checklist_given"]["cases"]
                 if c.get("error") and not c["expect_open_question"])
    error_matrix["fn"] += missed
    content += section("Результаты на коротких примерах", f"Прирост к v6_compat равен {delta:g} п.п.", f"""
    <p>Целевая проверка учитывает попадание в заданную категорию. В строгом режиме любой риск на отрицательном примере считается ложной тревогой.
    В обоих случаях на положительном нужен целевой флаг. P — доля верных сигналов, R — доля найденных целей, F1 — их гармоническое среднее.</p>
    {chart("Целевой F1 по режимам",[(k,v['summary']['f1']) for k,v in variants.items()],f'truly-unseen-v1-eval · n = {check["n_scored"]}–{auto["n_scored"]}')}
    {table(["Режим","n","P","R","F1","P строг.","R строг.","F1 строг."],test_rows)}
    <p>У чек-листа пропущено положительных случаев — {missed}. Если считать их пропусками, целевой F1 составит {pct(scores(error_matrix)[2])}.
    В режиме unknown правильный тип получен для {test['auto_classifier_correct']}/{test['auto_classifier_total']} текстов.
    Отдельно в {auto['abstention_oq_hit']}/{auto['abstention_total']} случаях нехватки контекста поставлен вопрос.
    На исходном примере Unisender лишний флаг о третьих лицах снизил строгий F1 при верной оценке целевой категории.</p>
    <h3>Повтор на шести старых парах</h3>
    <p>На blind_holdout_v1 у v7 кейсовый F1 {pct(old_pairs['f1'])}, как у v6.
    Найдено целей {old_pairs['tp_localized']}, пропущено {old_pairs['fn']}, ложных тревог {old_pairs['fp_clean_controls']}.
    Вопрос при нехватке данных {old_pairs['abstention_with_open_question']}, лишние вопросы на других контролях {old_pairs['false_open_questions_on_non_abstention_controls']}.
    Это проверка регрессии на знакомых источниках.</p>
    <h3>Confusion matrix по категориям рисков</h3>
    <p>TP и TN — верные срабатывания и верные отрицания, FP и FN — лишние флаги и пропуски.</p>{category_table(variants)}""")
    labels = ["Чек-лист", "+ дерево решений", "+ Judge/Fixer", "+ правила"]
    content += section("Вклад компонентов", "Без общего набора сравнение смешивает две причины изменения F1.", f"""
    <p>Источники — настройка ({ablation['dev_val_count']}) и часть замороженного набора ({ablation['frozen_slice_count']}).
    После исключения незавершённых случаев использовано пересечение идентификаторов.</p>
    {chart("Целевой F1 на общих примерах", [(label,row[4]) for label,row in zip(labels,steps)],f'ablation-stage4-v1 · n = {common}')}
    {table(["Шаг","Оценено","Общие","P","R","F1","Лучше / хуже","p"],[(label,n,k,pct(p),pct(r),pct(f1),change,"—" if prob is None else f"{prob:.3f}") for label,(n,k,p,r,f1,change,prob) in zip(labels,steps)])}
    <p>Точный двусторонний тест Мак-Немара сравнивает правильность ответов на одних примерах.
    Он не проверяет напрямую разность F1. Поправка за несколько сравнений не применялась, примеры одной пары зависимы.
    Прирост от правил обеспечил один настроечный пример Callibri.</p>""")
    full_rows = []
    for name, result in (("До правки", hist), ("Новые правила, граф фиксирован", fixed),
                         ("Пересчёт, все", current), ("Из них прежние", replay["summary_v1_subset"]),
                         ("Из них новые", replay["summary_new_4_docs"])):
        full_rows.append((name, result["docs_count"],
                          f'{result["injected_risks_hits"]}/{result["injected_risks_total"]}',
                          f'{result["injected_relations_verbatim_hits"]}/{result["injected_relations_total"]}',
                          result["emitted_contradictions_total"],
                          *(pct(result[k]) for k in ["target_risk_precision", "injected_risks_recall", "target_risk_f1",
                                                     "target_contradiction_precision","strict_both_quotes_recall","target_contradiction_f1"])))
    retrospective = []
    for key, name in (("risks","Риски"), ("contradictions","Противоречия")):
        tally = Counter(x["verdict"] for x in audit[key])
        retrospective.append((name,len(audit[key]),tally["TP"],tally["FP"],tally["disputed"],pct(tally["TP"]/len(audit[key]))))
    content += section("Полные документы и граф", "Строгий критерий требует найти обе цитаты.", f"""
    <p>Факт · {current['injected_relations_verbatim_hits']}/{current['injected_relations_total']} ({current['strict_both_quotes_recall']:.1%}) по цитатам.
    Проверка ищет первые {obs['quote_prefix_chars']} символов каждого эталонного фрагмента в двух разных цитатах одного ребра без учёта регистра.
    Нумерация пункта может повлиять на результат. По совпадению пары блоков результат изменился
    с {hist['injected_relations_block_pair_hits']}/{hist['injected_relations_total']} до {current['injected_relations_block_pair_hits']}/{current['injected_relations_total']}.
    Точность по внедрениям делит число найденных целей на число всех сигналов. Дополнительные сигналы могут указывать на другие реальные проблемы.</p>
    {table(["Набор","n","Риски","Цитаты","Рёбра","P риск","R риск","F1 риск","P граф","R граф","F1 граф"],full_rows)}
    <p>При фиксированном графе сохранены прежние ответы модели. В полном пересчёте на Timeweb правило убрало ложный срок,
    а модель при новом выборе пар выдала дополнительное противоречие и потеряла совпадение целевой пары.
    Число флагов риска изменилось с {hist['emitted_risks_total']} до {current['emitted_risks_total']}. Эффект замены правил и вариативность ответов модели разделить нельзя.</p>
    <p>На прежних текстах {regression}. В новых документах выше доля найденных целей, но они отличаются содержанием.
    Поиск пары и точный выбор цитат — разные задачи. Изменения в отборе пар делались после разбора части прежних текстов.</p>
    <h3>Проверка всех сигналов прошлого этапа</h3>
    <p>Разметка предварительная, сделана с помощью ИИ. Спорные случаи входят в знаменатель.</p>
    {table(["Тип","Всего","Подтверждено","Лишние","Спорно","P"],retrospective)}
    <h3>Документы без внедрений</h3>
    <p>Завершённость {completion}. Дополнительно обработан hh_terms другой моделью.
    Сопоставимые документы ({len(shared)}) дали динамику {noise}. На всех исходных документах до исправления было
    {sum(x['contradictions_count'] for x in original)} рёбер, после пересчёта — {clean_total}.
    При сохранении прежних ответов модели получилось столько же — {clean['comparison']['fixed_graph']['orig6_contradictions']}.</p>
    {table(["Документ","Модель","Символов","Было","Из них код","Фикс. граф","Пересчёт","Новых ответов"],[(x['doc_id'],', '.join(x['post_t01']['replay']['served_by']),x['chars'],x['contradictions_count'],x['tool_contradictions_count'],x['post_t01']['fixed_graph']['contradictions_count'],x['post_t01']['replay']['contradictions_count'],x['post_t01']['live_responses']) for x in clean['docs']])}
    <p>Соответствующие строки в JSON — post_t01.replay, сводки — comparison.replay. В дополнительных экспериментах использованы другие настройки.</p>""")
    content += section("Смысловая проверка графа · v8", "Вариант S прошёл четыре условия. На этих документах стало меньше сигналов при прежней полноте.", f"""
    <figure><h4>Число противоречий на пяти общих чистых документах</h4>
    {noise_chart}<figcaption>Количество рёбер · n = {len(shared)} · clean-real-full-docs-e2e-v4/v5 и graph-S-v8</figcaption></figure>
    <p>Порядок изменений на общих текстах — {noise} → {noise_values[-1][1]}. На всех семи текстах без вставок число спорных связей составило
    {metrics['other']['after']['emitted']+metrics['shared']['after']['emitted']}. Чистый текст не гарантирует отсутствия конфликта.</p>
    <p>Связи размечены с помощью ИИ до просмотра решений судьи. Всего их было {sum(x['before']['emitted'] for x in metrics.values())}.
    В знаменатель включены спорные и повторные связи. Настроечные данные отделены от четырёх проверочных документов.
    В каждый внесены два конфликта и одно допустимое исключение. Компании МТС, VK и Rambler встречались ранее.
    Каждый текст прошёл через граф один раз. В S сохранены те же кандидаты. Судья проверяет только рёбра модели. В Megagroup код сохранил расхождение индексов, которое ИИ при исходной разметке ошибочно счёл детализацией адреса. Разметка зафиксирована до эксперимента. Другое спорное ребро при пересчёте отклонено.</p>
    {table(["Выборка","Цитаты v7 → S","Рёбра v7 → S","Верные по разметке","Спорные"],[
        (name, f"{a['strict']} → {b['strict']}" if key in ('probe','bad') else "—",
         f"{a['emitted']} → {b['emitted']}", f"{a['confirmed']} → {b['confirmed']}", f"{a['disputed']} → {b['disputed']}")
        for key,name in [('probe','Проверка · 4'),('bad','Настройка · 8'),('shared','Чистые · 5'),('other','Ещё 2 чистых')]
        for a,b in [(metrics[key]['before'],metrics[key]['after'])]])}
    <p>На проверке сохранены все {before['confirmed']} подтверждённых ребра. Доля верных среди выданных
    {before['confirmed']}/{before['emitted']} → {after['confirmed']}/{after['emitted']}.
    Из восьми внедрений найдены {after['strict']}. В Mango оба целевых конфликта пропущены ещё до судьи.
    Из четырёх пар с исключениями до судьи дошло {before['exception']}. Эта проверка не измеряет его умение отклонять такие пары.</p>
    <p>На настроечных документах сохранились {bb['strict']}/{current['injected_relations_total']} строгих попаданий.
    Точность по внедрениям {pct(ba['strict']/ba['emitted'])} → {pct(bb['strict']/bb['emitted'])},
    F1 {pct(current['target_contradiction_f1'])} → {pct(2*bb['strict']/(bb['emitted']+current['injected_relations_total']))}.
    Проверка смысла каждого ребра даёт другой показатель — {bb['confirmed']}/{bb['emitted']} по предварительной разметке.</p>
    <h3>Модели и затраты</h3>
    <p>Google Gemini Flash Lite. Новые графы построены на 3.5, последние три пары Mango и их перепроверка на 3.1.
    Судья работал на 3.1. Ответы v7 для прежних графов взяты из кэша. В исходном эксперименте получено {requests['responses']} ответов, при повторной проверке графа, редактора и примеров ещё {extra['responses']}. Модели сверены по served_by.</p>
    {table(["Прогон","Модель","Ответы"],[(x["phase"],model,count) for x in requests['batches'] for model,count in x['served_by'].items()] + [(name,model,n) for (name,model),n in responses.items()])}
    <p>На {described['n']} настроечных примерах D с описаниями полей дал F1 {pct(described['f1'])} против {pct(dev['f1'])} у v7.
    Полного сравнения D нет, этот результат не использован при выборе версии. Строгий F1 S на коротких примерах
    {pct(short['strict']['f1'])} получен последним из кэша. В этом режиме граф отключён.</p>""")
    prev = {x["id"]: x for x in seg3["docs"]}
    detail = [(x["doc_id"],pct(prev[x["doc_id"]]["semantic_boundary_metrics"]["f1"]),
               *(pct(x["semantic_boundary"][k]) for k in ("precision","recall","f1")),
               pct(x["block_type_accuracy"]["char_weighted_accuracy"])) for x in seg4["docs"]]
    content += section("Сегментация и выбор модели", "Тексты для оценки границ использовались и для настройки.", f"""
    <p>Средний F1 границ при допуске {seg4['tolerance_chars']} символов по документам, n = {new['docs_count']}. Путь от v3 через первую попытку v4 до склейки — {trajectory}.
    Промежуточное значение — среднее {len(notes['first_boundary_f1'])} значений F1. Источник — {escape(notes['source'])}.
    У правил по заголовкам {pct(new['macro_rule_heading_boundary_f1'])}, у простого разбиения {pct(new['macro_rule_boundary_f1'])}.
    Доля символов в блоках верного типа {block_type}.</p>
    {table(["Документ","F1 v3","P v4","R v4","F1 v4","Тип v4"],detail)}
    <p>В двухколоночном PDF Timeweb восстановили порядок чтения по координатам. В новой версии выделено блоков — {seg4['timeweb_cloud_consent_clean_v2_check']['v2_blocks']}.</p>
    <h3>Сравнение моделей</h3><p>Для сравнения взяли по первой паре каждого типа, всего {models['hard_slice_size']} примеров.
    Для 3.8-flash роутер перенаправлял запросы на другие модели, поэтому сравнение исключено.</p>
    {table(["Фактическая модель","Оценено","P","R","F1","Время, с"],[(x['requested_model'],x['summary']['n_scored'],*(pct(x['summary'][k]) for k in ('precision','recall','f1')),x['total_latency_s']) for x in models['models'].values() if x.get('status')=='ok' and not x.get('fallback_occurred') and x.get('served_by_counts',{}).get(x['requested_model'])==models['hard_slice_size']])}""")
    content += section("Разбор ошибок", "Меньше предупреждений после правки ещё не означает, что устранено само условие.", f"""
    <h3>Редактор · пять правок в четырёх документах</h3>
    <p>В прежней версии после изменения блока эвристика могла пропустить известную пару. Поэтому старый счётчик нельзя использовать для оценки устранённых противоречий.
    При точечной замене штрафа известная связь сохранилась. Изменённые строки ИИ сверяются по номерам, остальные остаются дословными.</p>
    <p>Здесь изолировано исправление графа на исходных пяти сценариях с разбиением по абзацам. Сохранённые ответы 3.1 Flash Lite дополнены ответами 3.5 Flash Lite.
    Время суммировано по ответам, один договор использован дважды. Это не сравнение скорости моделей. У согласия связей стало на одну меньше, у политики на одну больше.</p>
    {table(["Версия","Риски","Противоречия","Полный, с","Перепроверка, с","С генерацией, с"],[(name, f"{r['total_risks_before']} → {r['total_risks_after']}",f"{r['total_contradictions_before']} → {r['total_contradictions_after']}",r["total_full_latency_s"],r["total_recheck_latency_s"],r["total_incremental_latency_s"]) for name,r in [("v7",previous_edit),("v9 · только граф",ed)]])}
    <p>До смены текста 4.1 отдельно проверены примеры приложения с разбиением по смыслу на {escape(demo['model'])}. В {sum(x["clean_roundtrip"] and x["annotated_readable"] for x in demo["samples"])} из {len(demo["samples"])} случаев текст договора совпал и отчёт прочитан. В договоре услуг сохранилась связь индексов.</p>
    <h3>Правки по пунктам после исправления графа</h3>
    {table(["Документ","Пункт","Риски","Противоречия","Полный, с","Перепроверка, с"],[(x['sample_id'],x['clause_marker'],f"{x['risks_before']} → {x['risks_after']}",f"{x['contradictions_before']} → {x['contradictions_after']}",x['full_rerun_latency_s'],x['recheck_latency_s']) for x in scenarios])}
    <p>Факт · В sample_consent срок сократился с {example['deadline_before']} до {example['deadline_after']} дней.
    ИИ-редакция сохранила требование электронной подписи, поэтому риск остался в том же блоке {example['block']}.</p>
    <p>Интерпретация · Сравнение адресов разных компаний породило ложные связи. После исправления на {adr['docs']} текстах
    при делении по абзацам осталось {adr['after']} из {adr['before']} противоречий кода. Сохранена находка {adr['typo']}.
    Это отдельная проверка валидатора без модели.</p>""")
    content += section("Что не получилось и почему", "Простое увеличение числа пар не помогло, помог отбор по темам.", f"""
    <h3>Противоречия ниже цели</h3>
    <p>Факт · На новых документах найдено {ratio('new','contradictions')} при цели 75%. Лишних связей {ex['new']['extra']} за {ex['new']['runs']} прогонов.
    В согласии на обработку данных система дважды сопоставила сроки хранения разных данных и приняла их за конфликт.</p>
    <p>Интерпретация · Судья видит разные сроки, но не всегда проверяет, что речь об одних и тех же сведениях. Простое правило в запросе это не исправило.</p>
    <h3>Потерянные связи Rambler</h3>
    <p>Факт · На настроечных документах верных рёбер по предварительной разметке стало {bb['confirmed']} вместо {ba['confirmed']}.
    В двух парах Rambler судья принял оговорку о приоритете бессрочного архива за достаточное исключение из требования уничтожить данные.
    Другие рёбра сохранили ту же цель. Полнота по целям скрывает эту потерю.</p>
    <h3>Увеличение лимита пар</h3>
    <p>В первом прогоне на Rambler число проверенных пар изменилось {ref['pairs_reviewed']} → {alt['pairs_reviewed']}, противоречий {ref['contradictions_emitted']} → {alt['contradictions_emitted']},
    время {ref['latency_s']} → {alt['latency_s']} с. Обе цитаты найдены в обоих режимах. Первое сравнение на Timeweb неполное, его время исключено.</p>
    <p>После исправления правил повторили оба режима на {escape(graph_repeat['results'][0]['served_by'][0])}.
    Слева от стрелки отбор с опорой на риски, справа — без неё. Время из кэша не измеряет длительность нового запуска.</p>
    {table(["Документ","Пары","Вызовы","Противоречия","Обе цитаты","Пара блоков"],paired)}
    <ul><li>Ключевые слова пропустили только {pct(keyword['prefilter_recall_ceiling'])} положительных случаев к модели. Такой фильтр исключили.</li>
    <li>На коротких документах потеря известных пар делала снижение счётчика ненадёжным. Теперь пара с прежними цитатами остаётся до явного решения судьи.</li>
    <li>Гипотеза · При объединении подпунктов модель присваивает разным условиям общий тип, что может объяснить падение точности типа. Нужен контроль на новых документах.</li></ul>""")
    content += section("Следующие шаги", "Сначала проверка на настоящих договорах, затем функции, которые отличают продукт: симуляция споров и генерация.",
                       f'<div class="cards">{steps_html}</div>')
    appendix = section("Повторная проверка после исправлений", "Промежуточная проверка 28 декабря на сохранённых ответах. Итоговый результат — в разделе об экзамене.", f"""
    <p>На учебном договоре о сроках оплаты модель повторно проверила полные цитаты. Противоречие сохранилось,
    хотя на вход проверки поступила укороченная версия одной цитаты. При редактуре соседний пункт на той же строке
    остался без изменений. Код отдельно нашёл ошибку в сумме с копейками и обратный порядок дат с обозначением года.</p>
    <p>На Sweb SLA первоначальный дополнительный поиск дал одно спорное противоречие.
    После чтения родительских пунктов 3.1 и 3.2 Gemma различила две службы.
    Число противоречий в этом документе при повторной проверке — {followup['sweb']['before']} → {followup['sweb']['after']}.
    На другом примере цитата из пункта 8 подтвердила исключение из ограничения ответственности.
    Примеры уже известны, по ним нельзя оценить точность на новых договорах.</p>
    <p>На документах со вставками сохранено {sum(d['hits'] for d in rerun_context)} из {sum(d['targets'] for d in rerun_context)} целевых рисков.
    У {sum(d['unchecked'] for d in rerun_context)} из {sum(d['after'] for d in rerun_context)} выданных сигналов проверка оговорок не завершена.
    Эти сигналы остались в выдаче. С учётом пяти договоров услуг непроверенными остались
    {sum(d['unchecked'] for d in followup['context'])} из {sum(d['after'] for d in followup['context'])} сигналов на {len(followup['context'])} документах.
    В первом наборе противоречий повтор завершён на {len(first)} из 8 документов,
    строгих совпадений на этом подмножестве — {sum(d['after'][1] for d in first)}.
    На втором наборе — {sum(d['after'][1] for d in second)} совпадений из 8 целей.
    На {len(unmodified)} текстах без вставок осталось {sum(d['after'][0] for d in unmodified)} сигнала.
    В отдельном учебном примере проверка области действия отклонила верную пару.
    Такие расхождения видны в интерфейсе в разделе «Спорные пары» с цитатами и обоснованиями обеих проверок.</p>
    <p>Отдельно проверен этап построения графа Callibri на одинаковых блоках с Gemma 4 26B.
    На {callibri['v9']['pairs']} парах число вызовов составило {callibri['v8']['count']} → {callibri['v9']['count']}.
    Одинаковые запросы использовали общие ответы. Удалось пропустить отдельный отбор кандидатов.
    При лимите 3500 байт объединить пары не получилось. Расчёт с лимитом 11 000 байт ниже относится к другой конфигурации.
    Ускорение всего анализа не измерялось.</p>
    <p>В обновлённом демо завершён смысловой разбор. Использованы два сохранённых ответа Gemini 4 Hydrogen
    и три ответа Gemma 4 26B. Выявлено рисков — {rerun['risks']}, противоречий — {rerun['contradictions']}.
    Обе правки начались с полного разбора по абзацам. Полностью проверено после правки — {sum(d["complete"] for _, d in new_edits)} из 2.</p>
    {table(["Пункт", "Риски после правки", "Из них без проверки оговорок", "Противоречия", "Соседние блоки сохранены", "Текст DOCX совпал без пробелов"],
           [[n, d['risks'], d['unchecked'], d['contradictions'], "Да" if d['neighbors_preserved'] else "Нет",
             "Да" if d['roundtrip'] else "Нет"] for n, d in new_edits])}
    <p>Полные парные разборы v8 и v9 доступны для {rerun_services} из {len(followup['services'])} договоров услуг.
    В журнале повтора подтверждено ответов модели — {followup['responses']}. Повторное чтение сохранённых ответов сюда не входит.
    Первоначальные измерения ниже сохранены для сопоставления.</p>""")
    appendix += section("Первоначальная проверка продукта v9", "Модель получает прежние инструкции v8. Новые проверки выполняются отдельно.", f"""
    <p>Программа распознала пять неподдерживаемых заголовков и ещё один пример аренды до обращения к модели.
    При неопределённом типе она просит выбрать его вручную. В режиме правил полного анализа нет.
    Сохранение прежнего типа проверено на 42 исходных текстах, их очищенных версиях и 15 договорах услуг.
    Это сравнение классификаторов, полная проверка договоров описана ниже.</p>
    <p>Импорт проверен на трёх документах из Word и отдельном примере с нумерацией, сноской и таблицей.
    Ошибки оформления видны отдельно. В загруженных текстах Beget отсутствует приложение № 1, у Megagroup нет пунктов 3.11 и 3.14.
    Это повод проверить комплектность исходников.</p>
    <p>Проверка оговорок сняла два замечания Callibri о потребителях и замечание об отсутствии права выхода.
    В HTML Academy пункт 6.5 разрешает отказ при соблюдении условий. После сопоставления с пунктом 6.1 предупреждение о полном запрете снято.
    В AdminVPS общий порядок возврата из пункта 1.3 нужно читать вместе с пунктами 6.13 и 13.22–13.25 о нарушениях.
    Проверка по пяти доступным разборам сократила число сигналов с {sum(d['before'] for d in product['issue_review'].values())} до {sum(d['after'] for d in product['issue_review'].values())}, включая объединённые повторы. Правильность снятых замечаний ещё нужно измерить.
    На документах со вставками после проверки сохранилось {sum(d['hits'] for d in contexts)} из {sum(d['total'] for d in contexts)} целевых рисков.
    Осталось непроверенных моделью сигналов — {sum(d['unchecked'] for d in contexts)}. Они сохранены в результате.
    Полнота графа на новых документах измерена позже, на экзамене 31 декабря.</p>
    <h3>Что дал дополнительный поиск по темам</h3>
    <p>На сохранённых графах v8 запустил поиск по срокам, оплате, согласию и другим темам. Сверял первые 25 символов каждой целевой цитаты.
    На {len(old)} документах с внедрениями полнота выросла с {graph_old}/8 до {graph_new}/8.
    Доля целевых попаданий среди всех сигналов изменилась с {graph_old}/{before_n} ({pct(graph_old/before_n)}) до {graph_new}/{after_n} ({pct(graph_new/after_n)}).
    Это доля заданных целей. Остальные связи требуют отдельной оценки. Для порога 6/8 на первом наборе не хватило одного попадания.</p>
    <p>На втором наборе из {len(probe_review)} документов полнота составила {sum(x['before'][1] for x in probe_review)}/8 → {sum(x['after'][1] for x in probe_review)}/8.
    Всего сигналов — {sum(x['before'][0] for x in probe_review)} → {sum(x['after'][0] for x in probe_review)}.
    На {len(clean_review)} из 7 текстов без внедрений число сигналов составило {sum(x['before'][0] for x in clean_review)} → {sum(x['after'][0] for x in clean_review)}.
    Без разметки нельзя считать каждую такую связь ошибкой.</p>
    <h3>Договоры услуг без вставок</h3>
    <p>По методике v8 полностью обработано {completed} из {len(contracts)} договоров.
    Использованы сохранённые результаты для пяти исходных текстов после сверки контрольных сумм. Один из этих результатов частичный.
    Лист разметки включает {cards} замечаний, из них 22 на семи прежних документах.
    Точность на этих текстах ещё не измерена.
    Время в таблице — сумма длительностей сохранённых ответов. У частичного результата граф не завершён.</p>
    {table(["Документ","Статус","Риски","Связи","Вызовы","Секунды"],[(d["document"],"готов" if d["v8"]["complete"] else "частично",d["v8"]["risks"],d["v8"]["edges"] if d["v8"]["complete"] else "—",d["v8"]["calls"],d["v8"]["seconds"]) for d in contracts if "v8" in d])}
    <p>Полное парное сравнение доступно для {len(paired_services)} из {len(contracts)} договоров.
    Вариант v9 использует те же исходные ответы v8, проверку оговорок и дополнительный поиск по темам при наличии пар.
    Разница в числе замечаний сама по себе не доказывает роста точности.</p>
    {table(["Документ","Риски v8 → v9","Противоречия v8 → v9","Доп. вызовы"],[(d["document"],f'{d["v8"]["risks"]} → {d["v9"]["risks"]}',f'{d["v8"]["contradictions"]} → {d["v9"]["contradictions"]}',d["v9"]["calls"]-d["v8"]["calls"]) for d in paired_services])}
    <p>На четырёх исходных договорах количество рисков снизилось с 12 до 6, а противоречий стало 2 вместо 1.
    Новая связь в Sweb SLA выглядит ложной. Пункт 3.1.3 относится к информационной поддержке в рабочее время,
    а 3.2.2 к круглосуточной технической поддержке. В исходных пунктах 3.1 и 3.2 указаны разные отделы.
    На семи прежних текстах такого роста не было.</p>
    <p>Пункт 4.1 в новом примере описывает расчёт за квартал. При первом запуске Gemini 4 Hydrogen отметила запрет досрочного выхода.
    Найдено рисков — {sample_v9.get('risks', '—')}, в том числе ошибка индекса. Статус анализа — {demo_state}.
    В двух отдельных сценариях по абзацам меняли 2.1 и 4.1. Каждый раз рисков стало {product['demo']['2.1']['risks']} вместо {product['demo']['paragraphs']['risks']}.
    При каждой правке сохранилась связь индексов и совпал текст DOCX без учёта пробелов. Правки выполнили Gemma 4 31B и 26B.
    Оба сценария начались с частичного анализа, поэтому снятие риска требует проверки по тексту.
    Таблица пяти правок ниже относится к исходным примерам.
    При проверке на блоках Callibri десять выбранных пар помещаются в восемь запросов вместо одиннадцати с отбором.
    Это расчёт числа запросов на построение графа без исправлений, дополнительных проверок и измерения задержки.</p>""")
    content += appendix.replace("<details open>", "<details>")
    content += section("Источники и как воспроизвести", "Автономная сборка читает локальные данные.", """
    <p>Исходные тексты — data/corpus/service_clean и clean_v2. Ссылки на источники примеров — data/evaluation/truly_unseen_v1.json.
    Разметка прошлого этапа — full_docs_precision_audit_v1.json.</p>
    <p>В results/ использованы truly-unseen-v1-eval, stage4-dev-val-v7, ablation-stage4-v1, bad-full-docs-e2e-v3/v4,
    clean-real-full-docs-e2e-v4/v5, segmentation-eval-v3/v4, block-editing-stress-test-v1,
    model-comparison-stage4-v1, failed-experiments-stage4-v1 и stage4-observations. В последнем файле указаны источники дополнительных наблюдений.</p>
    <p>Продуктовые проверки — product-v9 и product-recheck-v9. Сравнение версий — graph-S-v8, blind-v7-v8, requests-v8, dev-D-v8, short-unknown-v8, stage4-notes-v8, block-editing-v8, app-samples-v8 и final-checks-v8.
    Экзамен — exam-2026-12-31, документы и ключ в data/evaluation/exam_2026_12_31, подсчёт scripts/evaluate_exam.py.
    Набор и разметка — stage4_graph_probe_v1 и graph_labels_S в data/evaluation. Прогоны — scripts/evaluate_stage4_v8.py.</p>
    <pre>python -m unittest discover -s tests
python -m scripts.evaluate_exam
python -m scripts.generate_stage4_report</pre>
    <p>Для повторного получения ответов через scripts/evaluate_stage4.py понадобятся кэш или доступ к модели. Результаты нового запуска могут отличаться.</p>""")
    return HEAD + content + END


EXAM_NAMES = {"P_course_terms": "Соглашение онлайн-школы (новый)", "Q_marketing_service": "Договор маркетинга (новый)",
              "R_job_consent": "Согласие соискателя (новый)", "U_museum_fair": "Политика музея", "V_dental_consent": "Согласие клиники",
              "W_hotel_privacy": "Политика отеля", "X_photo_terms": "Соглашение фотосервиса", "Y_it_service": "Договор ИТ-поддержки",
              "Z_event_fair": "Договор на мероприятие"}


def scheme():
    """Draw the analysis path; narrow screens use the text chips below it."""
    top = ["Текст TXT, PDF, DOCX|тип документа", "Смысловые блоки|координаты в тексте", "Риски и вопросы|модель и критерии",
           "Проверка цитат|код, Judge, Fixer"]
    bottom = ["Проверки кодом|индексы, суммы, сроки", "Связи и темы|отбор пар блоков", "Смысловой судья|и проверка оговорок",
              "Редактор и Word|правка, перепроверка"]
    parts = []
    for y, names in ((20, top), (150, bottom)):
        for n, name in enumerate(names):
            x = 10 + n * 250
            title, note = name.split("|")
            parts.append(f'<rect x="{x}" y="{y}" width="205" height="78" rx="10"/><text x="{x+102}" y="{y+33}" class="t">{title}</text>'
                         f'<text x="{x+102}" y="{y+57}">{note}</text>')
            if n < 3:
                parts.append(f'<path d="M{x+207} {y+39}h38" marker-end="url(#a)"/>')
    parts.append('<path d="M862 100v24H112v22" marker-end="url(#a)"/><path d="M800 230v24H362v-22" marker-end="url(#a)" class="back"/>'
                 '<text x="581" y="272">после правки связи проверяются снова</text>')
    return ('<figure class="scheme"><h4>Путь договора от загрузки до правки</h4><svg viewBox="0 0 980 285" role="img" '
            'aria-label="Схема анализа договора"><defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            'orient="auto"><path d="M0 0 10 5 0 10z"/></marker></defs>' + "".join(parts) + '</svg></figure>')


SCHEME = scheme()

HEAD = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Этап 4 · Модульный конструктор договоров</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:clamp(12px,3vw,42px);max-width:1340px;background:#f4f4ef;
font:16px/1.55 system-ui,sans-serif;color:#1b322f;overflow-wrap:anywhere}
header,details,section,figure{padding:clamp(14px,3vw,34px);background:white;border:1px solid #d5dfd9;border-radius:14px;margin:12px 0}
header{background:#123d37;color:#fff}header p{max-width:85ch}small{color:#d8f294;letter-spacing:.08em}
h1,h2,h3,h4{line-height:1.16;margin:.3em 0 .6em}h1{font-size:clamp(28px,4vw,54px);max-width:24ch}
h2{font-size:clamp(22px,2.4vw,32px)}summary h2{display:inline}h3{margin-top:1.4em}
summary,button,select{cursor:pointer}nav,.flow{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:16px 0}
button,select,.flow span{font:inherit;max-width:100%;border:1px solid #bbcec5;border-radius:8px;background:#fff;color:#19483b;padding:8px 12px}
button:hover,.flow span{background:#edf5dd}table{width:100%;border-collapse:collapse;font-size:14px;table-layout:fixed}
td,th{padding:10px 6px;text-align:left;vertical-align:top;border-bottom:1px solid #d9e3dd}
th{background:#e8f1ec}tbody tr:nth-child(even){background:#f9faf7}
#attempts th:nth-child(2),#attempts th:nth-child(4){width:24%}#attempts td:last-child{font-weight:bold;color:#146148}
[data-status="частично"] td:last-child{color:#825615!important}[data-status="не сработало"] td:last-child{color:#a63626!important}
.lead,pre{background:#eef4df;padding:14px;border-left:4px solid #86a337}pre{white-space:pre-wrap;background:#173b35;color:white}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:16px}
article{border:1px solid #d8e5e0;border-radius:12px;padding:16px;break-inside:avoid}
article h3{margin-top:0;color:#19483b}article p:last-child{background:#eef4df;padding:10px;margin-bottom:0}
.scheme svg{width:100%;height:auto;display:block}.scheme rect{fill:#edf5dd;stroke:#86a337}
.scheme text{font:14px system-ui,sans-serif;text-anchor:middle;fill:#38524c}.scheme .t{font-weight:700;font-size:16px;fill:#173b35}
.scheme path{fill:none;stroke:#237765;stroke-width:2}.scheme marker path{fill:#237765;stroke:none}.scheme .back{stroke-dasharray:6 5}
section>details{padding:12px 16px}section>details>summary{font-weight:600}
li{margin:10px 0}figure{background:#f8faf8}.bar{display:grid;grid-template-columns:12rem 1fr 5rem;gap:10px;align-items:center;margin:14px 0}
.bar i,.bar b{height:15px;display:block;background:#d8e5e0;border-radius:3px}.bar b{background:#237765}
figcaption{font-size:14px;color:#425650}
@media screen and (max-width:1000px){
table,tbody,tr,td{display:block}thead{display:none}tr{margin:12px 0;border:1px solid #d8e5e0;border-radius:8px}
td{padding:7px 10px;display:grid;gap:6px;grid-template-columns:30% 1fr}td:before{content:attr(data-label);font-weight:600}
.bar{grid-template-columns:1fr auto}.bar i{grid-row:2;grid-column:1/-1}}
@media screen and (min-width:761px){.narrow{display:none}}@media screen and (max-width:760px){.scheme{display:none}}
@media screen and (max-width:450px){td{display:block}td:before{display:block;font-size:13px;color:#576b60}}
[hidden]{display:none!important}
@media print{.cards{display:block}body{padding:0;background:#fff;font-size:10pt}nav{display:none}
header,section,details,figure{border:none;padding:0}header,small,pre{color:#111;background:#fff}
table{font-size:8pt}td,th{padding:4px}tr,figure,pre{break-inside:avoid}h2,h3,summary{break-after:avoid}
.bar b{print-color-adjust:exact}details>summary{list-style:none}}
</style></head><body>"""

END = """<script>
const parts = [...document.querySelectorAll('details')]
const list = document.querySelector('#attempts tbody')
const filter = document.querySelector('#filter')
const show = state => parts.forEach(item => item.open = state)
document.querySelector('#expand').onclick = () => show(true)
document.querySelector('#collapse').onclick = () => show(false)
function applyFilter() {
  for (const row of list.rows) row.hidden = Boolean(filter.value && filter.value !== row.dataset.status)
}
filter.onchange = applyFilter
let direction = 1
document.querySelector('#sort').onclick = () => {
  const rows = [...list.rows]
  rows.sort((a,b) => direction * a.cells[0].textContent.localeCompare(b.cells[0].textContent, 'ru'))
  list.append(...rows)
  direction *= -1
}
let previous
window.onbeforeprint = () => {
  previous = parts.map(item => item.open)
  show(true)
  for (const row of list.rows) row.hidden = false
}
window.onafterprint = () => {
  parts.forEach((item, index) => item.open = previous[index])
  applyFilter()
}
document.querySelector('#print').onclick = () => window.print()
</script></body></html>
"""


if __name__ == "__main__":
    OUT_PATH.write_text(build_report(), encoding="utf-8")
    print(OUT_PATH.name)
