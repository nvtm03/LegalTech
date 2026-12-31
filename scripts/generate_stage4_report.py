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


BADGES = {"сработало": ("ok", "Сработало"), "частично": ("part", "Частично"), "не сработало": ("fail", "Не сработало")}


def table(columns, rows, *, interactive=False):
    """Render a sortable table that scrolls inside its card on small screens."""
    headers = "".join(f'<th scope="col">{escape(title)}<span class="si">⇅</span></th>' for title in columns)
    body = []
    for row in rows:
        status = f' data-status="{escape(row[-1])}"' if interactive else ""
        cells = "".join(f"<td>{escape(str(value))}</td>" for value in (row[:-1] if interactive else row))
        if interactive:
            kind, label = BADGES[row[-1]]
            cells = cells.replace("<td>", '<td class="name">', 1) + f'<td><span class="badge {kind}">{label}</span></td>'
        assert len(row) == len(columns)
        body.append(f"<tr{status}>{cells}</tr>")
    return f'<div class="table-wrap tscroll"><table class="t"><thead><tr>{headers}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def bars(title, values, caption, *, maximum=1, form=pct):
    """Horizontal bars with a shared axis; each value may name its colour class."""
    rows = "".join(f'<div class="bar"><span>{escape(item[0])}</span><i><b class="{item[2] if len(item) > 2 else "teal"}" '
                   f'style="width:{pct(item[1] / maximum)}"></b></i><strong>{form(item[1])}</strong></div>' for item in values)
    ticks = "".join(f"<em>{form(maximum * part / 4) if maximum != 1 else f'{25 * part}%'}</em>" for part in range(5))
    return (f'<figure class="svgbox"><h4>{title}</h4>{rows}<div class="bar axis"><span></span><div>{ticks}</div><strong></strong></div>'
            f'<figcaption>{escape(caption)}</figcaption></figure>')


def chart(title, values, source):
    return bars(title, values, f"Проценты (%) · {source}")


def takeaway_line(text):
    first = text[0].lower() if text[1:2].islower() or text[1:2] == " " else text[0]
    return f'<p class="take"><b>Вывод:</b> {first}{text[1:]}</p>'


def section(sid, title, takeaway, content):
    return (f'<details class="sec" id="{sid}" open><summary><div><h2>{title}</h2></div><span class="chev"></span></summary>'
            f'{takeaway_line(takeaway)}{content}</details>')


def part(title, takeaway, content, opened=False):
    """Nested block inside a numbered section."""
    return (f'<details class="sub"{" open" if opened else ""}><summary><h3>{title}</h3><span class="chev"></span></summary>'
            f'{takeaway_line(takeaway)}{content}</details>')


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
        ("Методика v7", "Сравнил автоопределение v7 с чек-листом и v6_compat при заданном типе.",
         f'{pct(auto["f1"])} на {auto["n_scored"]} против {pct(check["f1"])} на {check["n_scored"]}.',
         f"Лучше чек-листа, но прирост к прошлой методике составляет {delta:g} п.п. Короткий набор слишком лёгкий.", "частично"),
        ("Дерево решений", "Разделил условия и исключения в запросе.",
         f'{pct(steps[0][4])} → {pct(steps[1][4])}, p ≈ {steps[1][-1]:.3f}.',
         "Единственный шаг с p < 0.05 до поправки за несколько сравнений.", "сработало"),
        ("Judge и Fixer", "Добавил проверку и исправление ответа.",
         f'{pct(steps[1][4])} → {pct(steps[2][4])} на общих примерах (n = {common}).',
         "Повышения F1 на этом срезе нет.", "частично"),
        ("Проверки кодом", "Сопоставил реквизиты и сроки.",
         f'Найден индекс {adr["typo"]}. Устранены ложные связи между адресами разных компаний ({tools}).',
         "Два правильно записанных индекса одного оператора теперь не сравниваются.", "частично"),
        ("Склейка подпунктов", "Объединил части одного пункта после разбиения.",
         f'Границы {trajectory}. Тип блока {block_type}.', "На настроечных текстах точность типа упала.", "частично"),
        ("Полные документы", f'Разбил длинные тексты на части. Лимит {obs["max_chars"]} символов.',
         f'{completion}, отдельно hh_terms ({cs["hh_terms_chars"]} символов).',
         "Исторический прогон завершён. Полнота анализа требует отдельной оценки.", "сработало"),
        ("Граф с опорой на риски", f'При выборе до {ref["max_pairs"]} пар приоритет у рисков и ссылок.',
         f'Обе цитаты на прежних документах {regression}. На чистых текстах {noise}.',
         "После исправления правил число сигналов снизилось. Совпадений по обеим цитатам больше не стало.", "не сработало"),
        ("Граф без опоры", f'Поднял лимит до {alt["max_pairs"]} пар.',
         f'Сначала завершено {len(complete)}/{len({x["doc_id"] for x in attempts})} сравнений, после пересчёта {len(paired)}/{len({x["doc_id"] for x in attempts})}.',
         "Вызовов стало больше, строгих попаданий столько же.", "частично"),
        ("Ключевые слова", "Отсеял тексты без слов-триггеров до модели.",
         f'Прошли {keyword["passed_filter"]} из {keyword["n_positive_cases"]}.',
         "Скрытые условия исчезают до анализа.", "не сработало"),
        ("Перепроверка графа v9", "Изменил пункт и пересмотрел связанные пары.",
         f'Риски {ed["total_risks_before"]} → {ed["total_risks_after"]}, противоречия {ed["total_contradictions_before"]} → {ed["total_contradictions_after"]}.',
         "В одном документе появилась дополнительная связь. Сумма скрывает это изменение.", "частично"),
        ("Экспорт DOCX", "Сопоставил выгрузку и повторно извлечённый текст.",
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
    colours = ("slate", "red", "amber", "teal")
    noise_chart = bars("Число противоречий на пяти общих чистых документах", [(name, count, colour) for (name, count), colour in zip(noise_values, colours)],
                       f"Количество связей, меньше — лучше · n = {len(shared)} · clean-real-full-docs-e2e-v4/v5 и graph-S-v8",
                       maximum=max(v for _, v in noise_values), form=lambda value: f"{value:g}")
    steps_html = "".join(
        '<article class="card"><div class="bar3"></div><h3>' + escape(card["title"]) + '</h3>' +
        "".join(f'<p><b>{k}</b> · {escape(card[k])}</p>' for k in ("Что", "Как", "Почему", "Критерий")) +
        '</article>' for card in product["steps"])
    rows.append(("Смысловой судья", "Проверил совместимость условий по двум цитатам.",
                 f'На {probe["docs"]} текстах доля подтверждённых рёбер {pct(before["precision"])} → {pct(after["precision"])}.',
                 f'Выбран S (v8). На настроечных текстах потеряно верных рёбер — {ba["confirmed"]-bb["confirmed"]}.',
                 "сработало"))
    exam = summarize()
    ex = exam["groups"]
    def ratio(group, name):
        return f"{ex[group][name]}/{ex[group][name + '_total']} ({ex[group][name]/ex[group][name + '_total']:.0%})"
    rows[:0] = [
        ("Экзамен на девяти документах", "Ключ сохранил до запуска. Шесть документов сравнил на двух версиях, три добавил новыми.",
         f"Новые: риски {ratio('new','risks')}, противоречия {ratio('new','contradictions')}. Прежние: риски {ratio('known_after','risks')}, противоречия {ratio('known_after','contradictions')}.",
         "Важные риски находятся устойчиво. Цель 75% по противоречиям не достигнута.", "частично"),
        ("Поиск пар по темам v9", "Добавил пары о сроках, оплате и согласии к прежнему отбору.",
         f"Обе цитаты на восьми документах {graph_old}/8 → {graph_new}/8, на четырёх других {sum(x['before'][1] for x in probe_review)}/8 → {sum(x['after'][1] for x in probe_review)}/8.",
         f"Полнота выросла, на {len(clean_review)} текстах без вставок сигналов столько же.", "сработало"),
    ]
    corpus_size = len(list((ROOT / "data/corpus/clean_v2").glob("*.txt"))) + (services_size := len(list((ROOT / "data/corpus/service_clean").glob("*.txt"))))
    P = {}
    content = f"""
    <header class="hero"><div class="wrap">
    <div class="eyebrow">Performance Engineering, ANTEI × ИТМО. Этап 4</div>
    <h1>Модульный конструктор договоров</h1>
    <p class="sub">Договоры услуг, правка пунктов с перепроверкой и экзамен на новых документах.</p>
    <div class="meta"><span>Студент: Новиков Тимофей Витальевич</span></div>
    <div class="stats">
    <div class="stat"><b>{corpus_size}</b><span>полных документов в корпусе, из них {services_size} новых договоров услуг</span></div>
    <div class="stat"><b>{current['injected_risks_hits']} из {current['injected_risks_total']}</b><span>внесённых рисков найдено в {current['docs_count']} полных документах</span></div>
    <div class="stat"><b>{ex['new']['contradictions']} из {ex['new']['contradictions_total']}</b><span>противоречий найдено на новых документах экзамена · цель 75%</span></div>
    </div>
    <div class="tldr"><b>Кратко.</b> Я добавил договоры услуг и редактор: пользователь исправляет пункт, а система сразу перепроверяет связанные условия.
    На экзамене из девяти документов за два прогона найдено {ex['all_after']['risks']} из {ex['all_after']['risks_total']} заложенных рисков, на {ex['all_after']['controls']} проверках обычных пунктов ложных замечаний {ex['all_after']['false_alarms']}.
    На трёх новых документах результат скромнее: риски {ratio('new','risks')}, противоречия {ratio('new','contradictions')}.
    После правок в {ed['scenarios_risk_reduced']} из {len(scenarios)} сценариев рисков стало меньше, сумма противоречий не изменилась.
    Дальше — разметка настоящих договоров, симуляция споров сторон и генерация договора.</div>
    </div></header>
    <nav class="topnav" aria-label="Разделы отчёта"><div class="wrap">{NAV}<span class="sp"></span>
    <button class="btn pri" id="print" type="button">Печать / PDF</button></div></nav>
    <main class="wrap">
    <div class="tools filters"><button class="btn" id="expand" type="button">Развернуть всё</button><button class="btn" id="collapse" type="button">Свернуть всё</button></div>
    <section class="sec" id="attempts"><h2>Что пробовали и что получилось</h2>
    <div class="filters" role="group" aria-label="Фильтр статусов"><button class="fbtn" type="button" data-f="" aria-pressed="true">Все ({len(rows)})</button>
    <button class="fbtn" type="button" data-f="сработало" aria-pressed="false">Сработало</button><button class="fbtn" type="button" data-f="частично" aria-pressed="false">Частично</button>
    <button class="fbtn" type="button" data-f="не сработало" aria-pressed="false">Не сработало</button><span class="small muted">Клик по заголовку столбца сортирует таблицу</span></div>
    {table(["Подход","Что делали","Результат","Вывод","Статус"],rows,interactive=True)}
    <div class="verdict"><b>Вердикт:</b> Редактор помогает сопоставлять версии. Каждую связь нужно читать вместе с обеими цитатами.
    Лучше всего работают поиск важных рисков и проверки кодом, слабее всего поиск противоречий.</div>
    <details class="panel small"><summary><b>Что означают v6, v7, v8 и v9</b></summary>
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
    P["exam"] = section("exam", "3. Экзамен 31 декабря", "На новых документах результат ниже, чем на знакомых. Это главная оценка этапа.", f"""
    <p>Факт · Девять документов четырёх видов: три договора услуг, по два согласия, политики и пользовательских соглашения.
    В семь внесены риски и противоречия, два полностью корректны. Для каждого отмечены и обычные пункты, на которых замечаний быть не должно.
    Набор синтетический: документы и ключ подготовлены с помощью ИИ до первого запуска, контрольная сумма сохранена. Каждый документ прошёл весь путь приложения с автоопределением типа.</p>
    {table(["Набор","Прогонов","Риски","Важные риски","Противоречия","Лишние связи","Ложные риски на обычных пунктах"],[
        (name, g["runs"], *(f"{g[k]}/{g[k+'_total']} ({g[k]/g[k+'_total']:.0%})" for k in ("risks","important","contradictions")), g["extra"], f"{g['false_alarms']} из {g['controls']}")
        for name, g in (("Шесть прежних, до исправлений", kb), ("Шесть прежних, после", ka), ("Три новых, после", kn))])}
    {chart("Полнота на экзамене", [(label, g[k]/g[k+"_total"], colour) for label, g, k, colour in (
        ("Риски · прежние, до", kb, "risks", "slate"), ("Риски · прежние, после", ka, "risks", "teal"), ("Риски · новые", kn, "risks", "amber"),
        ("Противоречия · прежние, до", kb, "contradictions", "slate"), ("Противоречия · прежние, после", ka, "contradictions", "teal"), ("Противоречия · новые", kn, "contradictions", "amber"))],
        f'exam-2026-12-31 · {kb["runs"]}, {ka["runs"]} и {kn["runs"]} прогонов · Gemini 3.1 Flash Lite')}
    <p>Интерпретация · Между версиями расширил отбор: добавил пары о конфиденциальности и раскрытии, о единственной цели и другом использовании, соседние обязанности, одна из которых отменяет другую. Правила сравнения уточнил в запросе. Вклад каждого изменения отдельно не измерен.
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
    Первый запуск новой версии остановил из-за ошибки в своей схеме ответа и повторил после исправления. Ключ не менялся.
    После экзамена уточнил одну фразу запроса и отображение, повторно девять документов не запускал.</p>""")
    P["data"] = part("Состав наборов и ограничения", "Короткие примеры проверяют реакцию на конкретную формулировку.", f"""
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
    P["short"] = part("Короткие примеры", f"Прирост к v6_compat равен {delta:g} п.п.", f"""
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
    P["ablation"] = part("Вклад каждого компонента", "Без общего набора сравнение смешивает две причины изменения F1.", f"""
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
    P["full"] = part("Полные документы и поиск противоречий", f"Внесённые риски найдены почти все, {current['injected_risks_hits']} из {current['injected_risks_total']}. Противоречия искать труднее: {graph_old} из 8 в v8 и {graph_new} из 8 в v9.", f"""
    <p>Факт · {current['injected_relations_verbatim_hits']}/{current['injected_relations_total']} ({current['strict_both_quotes_recall']:.1%}) противоречий с обеими верными цитатами у v7, ниже подробности этого прогона.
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
    P["judge"] = part("Смысловая проверка противоречий · v8", "Вариант S прошёл четыре условия. На этих документах стало меньше сигналов при прежней полноте.", f"""
    {noise_chart}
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
    P["segmentation"] = part("Качество разбивки и выбор модели", "Склейка вернула качество границ к прежнему уровню, но точность типов упала. Тексты использовались и для настройки.", f"""
    <p>Средний F1 границ при допуске {seg4['tolerance_chars']} символов по документам, n = {new['docs_count']}. Путь от v3 через первую попытку v4 до склейки — {trajectory}.
    Промежуточное значение — среднее {len(notes['first_boundary_f1'])} значений F1. Источник — {escape(notes['source'][0].lower() + notes['source'][1:])}.
    У правил по заголовкам {pct(new['macro_rule_heading_boundary_f1'])}, у простого разбиения {pct(new['macro_rule_boundary_f1'])}.
    Доля символов в блоках верного типа {block_type}.</p>
    {table(["Документ","F1 v3","P v4","R v4","F1 v4","Тип v4"],detail)}
    <p>В двухколоночном PDF Timeweb восстановили порядок чтения по координатам. В новой версии выделено блоков — {seg4['timeweb_cloud_consent_clean_v2_check']['v2_blocks']}.</p>
    <h3>Сравнение моделей</h3><p>Для сравнения взяли по первой паре каждого типа, всего {models['hard_slice_size']} примеров.
    Для 3.8-flash роутер перенаправлял запросы на другие модели, поэтому сравнение исключено.</p>
    {table(["Фактическая модель","Оценено","P","R","F1","Время, с"],[(x['requested_model'],x['summary']['n_scored'],*(pct(x['summary'][k]) for k in ('precision','recall','f1')),x['total_latency_s']) for x in models['models'].values() if x.get('status')=='ok' and not x.get('fallback_occurred') and x.get('served_by_counts',{}).get(x['requested_model'])==models['hard_slice_size']])}""")
    P["editor"] = part("Редактор: пять правок в четырёх документах", "Меньше предупреждений после правки ещё не означает, что устранено само условие.", f"""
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
    P["failed"] = section("failed", "7. Что не получилось и почему", "Простое увеличение числа пар не помогло, помог отбор по темам.", f"""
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
    P["next"] = section("next", "8. Следующие шаги", "Сначала проверка на настоящих договорах, затем функции, которые отличают продукт: симуляция споров и генерация.",
                       f'<div class="grid g2">{steps_html}</div>')
    P["recheck"] = part("Повторная проверка после исправлений", "Промежуточная проверка 28 декабря на сохранённых ответах. Итоговый результат — в разделе об экзамене.", f"""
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
    P["first"] = part("Первоначальная проверка продукта v9", "Модель получает прежние инструкции v8. Новые проверки выполняются отдельно.", f"""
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
    P["sources"] = section("sources", "Использованные материалы и источники", "Отчёт собирается из файлов репозитория одной командой.", """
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
    P["feedback"] = section("feedback", "1. Что изменилось после отзыва от 17 декабря",
        "Анализ теперь показывает причины и пропуски, а у каждого следующего шага есть способ, причина и критерий.",
        table(["Что требовалось", "Что сделано", "Где посмотреть"], [
            ("Отзыв: плохо проанализированы результаты", "В основных опытах отделил факты от предположений, назвал причины и ограничения. Отдельно перечислены все пропуски экзамена и опыты, после которых стало хуже.", "Разделы 3, 6 и 7"),
            ("Отзыв: плохо описаны следующие шаги", f"{len(product['steps'])} шагов: что сделать, как, почему и по какому числу понять, что готово.", "Раздел 8"),
            ("Задание: расширить датасеты", f"Добавлены {services_size} публичных договоров услуг, полные документы с внесёнными нарушениями и экзамен из девяти документов.", "Разделы 3 и 5"),
            ("Задание: улучшить функции для пользователя", "Появились редактор с перепроверкой, выгрузка в Word, проверки кодом и схема связей.", "Раздел 2"),
            ("Задание: опыты на новых данных и по новым методикам", "Версии сравнены на одних и тех же документах, вклад компонентов измерен по шагам.", "Раздел 6"),
            ("Задание: продумать план", "В план вошли симуляция споров, генерация договора и договоры купли-продажи из карточки проекта.", "Раздел 8")]))
    card = lambda title, what, why: f'<div class="card"><div class="bar3"></div><h3>{title}</h3><p>{what}</p><p class="muted"><b>Зачем:</b> {why}</p></div>'
    P["features"] = section("features", "2. Что нового может пользователь",
        "Проблемный пункт можно исправить в приложении и сразу увидеть последствия для остального договора.",
        '<div class="grid g2">' + "".join((
            card("Редактор с перепроверкой", f"ИИ предлагает редакцию, экран показывает «было — стало». После сохранения система заново проверяет пункт и его связи. В пяти сценариях рисков стало {ed['total_risks_after']} вместо {ed['total_risks_before']}. Прежний текст можно вернуть.", "черновик не меняет договор, решение остаётся за пользователем."),
            card("Экспорт в Word", f"Скачиваются чистый договор и отчёт с рисками, нормами и журналом правок. Текст совпал в {sum(x['docx_roundtrip_lossless'] for x in scenarios)} из {len(scenarios)} выгрузок без учёта пробелов.", "дальше с договором работают в Word, второй стороне нужно обоснование правок."),
            card("Проверки кодом", f"Без модели находятся неверные суммы, даты, ссылки на пункты, индексы, ИНН и ОГРН. На {adr['docs']} документах ложных связей стало {adr['after']} вместо {adr['before']}.", "точные признаки надёжнее проверять программой."),
            card("Договоры услуг и схема связей", "Вид документа определяется автоматически. Нажатие на линию схемы открывает обе связанные цитаты.", "последствия условия часто зависят от другого пункта."))) + "</div>")
    P["pipeline"] = section("pipeline", "4. От документа к результату",
        "Каждую цитату программа ищет в исходном тексте, а противоречие модели подтверждает отдельная проверка.", """
    <div class="filters" role="group" aria-label="Выбор схемы">
    <button class="fbtn pbtn" type="button" data-m="overview" aria-pressed="true">Общая схема</button><button class="fbtn pbtn" type="button" data-m="seg" aria-pressed="false">Разбивка на блоки</button>
    <button class="fbtn pbtn" type="button" data-m="risks" aria-pressed="false">Проверка рисков</button><button class="fbtn pbtn" type="button" data-m="rels" aria-pressed="false">Поиск связей</button>
    <button class="fbtn pbtn" type="button" data-m="edit" aria-pressed="false">Правка пункта</button></div>
    <div class="svgbox scrollx"><svg id="arch" viewBox="0 0 960 144" role="img" aria-label="Схема анализа договора"></svg></div>
    <div class="panel small" id="archInfo">Выберите шаг на схеме, чтобы увидеть его условия.</div>
    <h3>Кто и что решает</h3>
    <ul><li><b>Код</b> сверяет цитаты, координаты, реквизиты, суммы и даты. Его находки модель не удаляет.</li>
    <li><b>Модель</b> ищет риски по критериям и сравнивает условия. Для противоречия нужны четыре положительных ответа: та же сторона, тот же предмет, условия несовместимы, исключения нет.</li>
    <li><b>Пользователь</b> принимает или отклоняет правку. Непроверенная связь остаётся с пометкой.</li></ul>
    <div class="grid g2"><div class="codewrap"><div class="codehead"><span>validators.py · отсев адресных пар</span><button class="copy-btn" type="button">Копировать</button></div>
    <pre class="code">if not is_typo_pair or (a["is_valid"] and b["is_valid"]):
    continue</pre></div>
    <div class="codewrap"><div class="codehead"><span>pipeline.py · четыре вопроса судьи</span><button class="copy-btn" type="button">Копировать</button></div>
    <pre class="code">"same_party", "same_subject",
"incompatible", "no_exception"</pre></div></div>""")
    P["corpus"] = section("corpus", "5. Данные и качество разбивки",
        f"В корпусе {corpus_size} полных документов. Разбивка стала целостнее для редактора, но средний F1 почти не вырос.",
        P["segmentation"].replace('<details class="sub">', '<details class="sub" open>', 1) + P["data"])
    P["tests"] = section("tests", "6. Результаты экспериментов",
        "Сильнее всего помогли дерево решений и отбор пар по темам. Поиск противоречий остаётся слабым местом.",
        P["full"].replace('<details class="sub">', '<details class="sub" open>', 1) + P["short"] + P["ablation"] + P["judge"] + P["editor"] + P["recheck"] + P["first"])
    content += "".join(P[key] for key in ("feedback", "features", "exam", "pipeline", "corpus", "tests", "failed", "next", "sources"))
    content += '<footer class="foot">Модульный конструктор договоров · Этап 4 · Новиков Тимофей Витальевич</footer></main>'
    labels = {"Факт": "fact", "Интерпретация": "interp", "Гипотеза": "hyp", "Ограничения": "limit"}
    for name, kind in labels.items():
        content = content.replace(f">{name} · ", f'><span class="lab {kind}">{name}</span> ')
    return HEAD + content + END


EXAM_NAMES = {"P_course_terms": "Соглашение онлайн-школы (новый)", "Q_marketing_service": "Договор маркетинга (новый)",
              "R_job_consent": "Согласие соискателя (новый)", "U_museum_fair": "Политика музея", "V_dental_consent": "Согласие клиники",
              "W_hotel_privacy": "Политика отеля", "X_photo_terms": "Соглашение фотосервиса", "Y_it_service": "Договор ИТ-поддержки",
              "Z_event_fair": "Договор на мероприятие"}


NAV = "".join(f'<a href="#{sid}">{label}</a>' for sid, label in (
    ("attempts", "Итоги"), ("feedback", "1. Доработки"), ("features", "2. Функции"), ("exam", "3. Экзамен"), ("pipeline", "4. Архитектура"),
    ("corpus", "5. Данные"), ("tests", "6. Эксперименты"), ("failed", "7. Неудачи"), ("next", "8. Дальше"), ("sources", "Источники")))

HEAD = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Этап 4 · Модульный конструктор договоров</title>
<style>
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
.topnav .wrap{overflow-x:auto;scrollbar-width:none}.topnav .wrap::-webkit-scrollbar{display:none}
.tools{margin:16px 0 12px;justify-content:flex-end}section.sec>h2{margin-bottom:12px}td.name{font-weight:700;color:var(--ink);min-width:150px}
.lab.limit{background:var(--red-wash);color:var(--red-text)}
details.sub{border:1px solid var(--line);border-radius:12px;padding:12px 16px;margin:0 0 12px;background:#fff}
details.sub>summary{list-style:none;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:12px}details.sub>summary::-webkit-details-marker{display:none}
details.sub>summary h3{margin:0}details.sub[open]>summary{margin-bottom:12px}
.chev{flex-shrink:0;font-size:12px;font-weight:700;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:3px 10px;background:var(--soft)}
details.sub[open]>summary .chev::after{content:"Свернуть ▲"}details.sub:not([open])>summary .chev::after{content:"Развернуть ▼"}
details.panel{margin-top:14px}details.panel>summary{cursor:pointer}details.panel .tscroll{margin-top:12px;background:#fff}
.card h3{margin-top:0}.card p:last-child{margin-bottom:0}.bar3{height:3px;width:34px;background:var(--amber);border-radius:2px;margin-bottom:8px}
.bar{display:grid;grid-template-columns:13rem 1fr 4.5rem;gap:10px;align-items:center;margin:9px 0;font-size:13.2px}
.bar i{height:14px;background:var(--soft);border-radius:3px;display:block}.bar b{height:14px;display:block;border-radius:3px;min-width:2px}
.bar b.teal{background:var(--teal)}.bar b.slate{background:var(--slate)}.bar b.amber{background:var(--amber)}.bar b.red{background:var(--red)}
.axis div{display:flex;justify-content:space-between;border-top:1px solid var(--text);padding-top:3px}.axis em{font-style:normal;font-size:11px;color:var(--muted)}
.scrollx{overflow-x:auto}.scrollx svg{min-width:760px}pre{white-space:pre-wrap}#archInfo{margin-bottom:14px}
[hidden]{display:none!important}
@media(max-width:860px){.bar{grid-template-columns:1fr auto}.bar i{grid-row:2;grid-column:1/-1}.axis div{grid-column:1/-1}.axis span,.axis strong{display:none}}
@media(max-width:560px){.stats{grid-template-columns:1fr}}
@media print{.topnav,.filters,.copy-btn,.chev{display:none!important}details.sec{break-inside:auto}table.t{min-width:0;font-size:8.5pt}table.t td,table.t th{padding:4px 5px;white-space:normal}.tscroll{overflow:visible}.scrollx svg{min-width:0}tr{break-inside:avoid}h2,h3,summary{break-after:avoid}.hero{padding:18px 0}}
</style></head><body>"""

END = """<script>
(() => {
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)]
const press = (all, one) => all.forEach(b => b.setAttribute('aria-pressed', String(b === one)))
const list = $('#attempts tbody'), filters = $$('#attempts .fbtn')
let chosen = ''
const applyFilter = () => { for (const row of list.rows) row.hidden = Boolean(chosen && chosen !== row.dataset.status) }
filters.forEach(b => b.onclick = () => { chosen = b.dataset.f; press(filters, b); applyFilter() })
$$('table.t th').forEach(th => { let dir = 1; th.onclick = () => {
  const body = th.closest('table').tBodies[0], n = th.cellIndex
  const rows = [...body.rows].sort((a, b) => dir * a.cells[n].textContent.localeCompare(b.cells[n].textContent, 'ru', {numeric: true}))
  body.append(...rows); dir *= -1 } })
const S = {
overview: [['1. Текст', 'TXT, PDF, DOCX', 'вид документа', 'Сервер извлекает текст и определяет вид документа. Если уверенности мало, тип выбирает пользователь.'],
 ['2. Блоки', 'Смысловые разделы', 'координаты в тексте', 'Модель группирует фрагменты, код следит, чтобы текст не потерялся.'],
 ['3. Риски и связи', 'Критерии и темы', 'две проверки', 'Риски подтверждаются цитатой и сверяются с оговорками. Противоречия проходят смысловую проверку. Точные ошибки ищет код.'],
 ['4. Правка', 'Редактор и Word', 'журнал изменений', 'После правки перепроверяются пункт и его связи. Договор и отчёт выгружаются в Word.']],
seg: [['1. Фрагменты', 'Абзацы и пункты', 'точные координаты', 'Код делит текст на фрагменты и запоминает место каждого.'],
 ['2. Группировка', 'Модель', 'по смыслу', 'Соседние фрагменты об одном условии собираются в блок.'],
 ['3. Проверка', 'Код', 'полнота и порядок', 'Если фрагмент пропущен или повторён, группировка запрашивается снова.'],
 ['4. Склейка', 'Код', 'подпункты вместе', 'Короткие подпункты одного условия объединяются, чтобы править его целиком.']],
risks: [['1. Критерий', 'Вопросы да или нет', 'для вида документа', 'Модель отвечает, есть ли явное условие, исключение и достаточно ли контекста.'],
 ['2. Цитата', 'Код', 'дословно в тексте', 'Программа ищет цитату в исходном блоке. Не найдена — ответ идёт на проверку.'],
 ['3. Исправление', 'Judge и Fixer', 'до двух попыток', 'Judge решает, можно ли исправить ответ, Fixer исправляет. Безнадёжный ответ отбрасывается.'],
 ['4. Оговорки', 'Весь договор', 'снять или оставить', 'Риск сверяется с другими пунктами. Причина снятия видна пользователю.']],
rels: [['1. Отбор пар', 'Риски, ссылки, темы', 'короткий текст целиком', 'Короткий договор сравнивается сразу весь. В длинном отбираются пары пунктов.'],
 ['2. Сравнение', 'Модель', 'две цитаты', 'Для связи нужны точные цитаты из обоих пунктов.'],
 ['3. Судья', 'Четыре вопроса', 'сторона, предмет, конфликт', 'Противоречие остаётся, только если все четыре ответа положительные.'],
 ['4. Схема', 'Линии и карточки', 'спорные отдельно', 'Подтверждённые связи видны на схеме, спорные пары показаны отдельно.']],
edit: [['1. Черновик', 'Модель', 'договор не меняется', 'Предлагается новая редакция строк с риском, номера пунктов сверяет код.'],
 ['2. Сравнение', 'Пользователь', 'было — стало', 'Черновик можно исправить, принять или отклонить.'],
 ['3. Перепроверка', 'Пункт и связи', 'при сбое без изменений', 'Проверяются изменённый пункт и все известные связи с ним.'],
 ['4. Журнал', 'Две версии', 'можно вернуть', 'Возврат прежней редакции проходит ту же проверку.']]}
const C = [['#F6F4EF', '#CFC9BA', '#6E6A60'], ['#EBEEF4', '#CBD3E2', '#3D4B63'], ['#FCF3E1', '#F1D9A6', '#7A5208'], ['#E6F4F1', '#BFE3DC', '#155F54']]
const draw = mode => {
  const svg = $('#arch'); let out = '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 10 5 0 10z" fill="#6E6A60"/></marker></defs>'
  S[mode].forEach(([tag, name, note], i) => { const x = 4 + i * 243, [bg, line, ink] = C[i]
    out += `<g class="node" tabindex="0" data-i="${i}"><rect x="${x}" y="14" width="218" height="112" rx="10" fill="${bg}" stroke="${line}" stroke-width="1.6"/>
    <text x="${x + 14}" y="42" font-size="12.5" font-weight="700" fill="${ink}">${tag}</text><text x="${x + 14}" y="70" font-size="15" font-weight="700" fill="#16140F">${name}</text>
    <text x="${x + 14}" y="98" font-size="12.5" fill="#4A463E">${note}</text></g>`
    if (i < 3) out += `<path d="M${x + 220} 70h20" stroke="#6E6A60" stroke-width="1.8" marker-end="url(#arr)"/>` })
  svg.innerHTML = out
  const act = i => { $$('#arch .node').forEach((g, n) => g.classList.toggle('act', n === i)); $('#archInfo').innerHTML = `<b>${S[mode][i][0]}:</b> ${S[mode][i][3]}` }
  $$('#arch .node').forEach((g, i) => { g.onclick = g.onmouseenter = g.onfocus = () => act(i) }); act(0) }
const modes = $$('.pbtn'); modes.forEach(b => b.onclick = () => { press(modes, b); draw(b.dataset.m) }); draw('overview')
$$('.copy-btn').forEach(b => b.onclick = () => { const text = b.closest('.codewrap').querySelector('pre').textContent
  const done = () => { b.textContent = 'Скопировано ✓'; setTimeout(() => b.textContent = 'Копировать', 1500) }
  try { navigator.clipboard.writeText(text).then(done).catch(() => {}) } catch (_) {} })
const all = $$('main details'), show = state => all.forEach(d => d.open = state)
$('#expand').onclick = () => show(true); $('#collapse').onclick = () => show(false); $('#print').onclick = () => window.print()
let previous
window.onbeforeprint = () => { previous = all.map(d => d.open); show(true); for (const row of list.rows) row.hidden = false }
window.onafterprint = () => { all.forEach((d, i) => d.open = previous[i]); applyFilter() }
const links = $$('.topnav a'), targets = links.map(a => $(a.getAttribute('href')))
const mark = id => links.forEach(a => a.setAttribute('aria-current', String(a.getAttribute('href') === '#' + id)))
links.forEach((a, i) => a.onclick = e => { e.preventDefault(); if (targets[i].tagName === 'DETAILS') targets[i].open = true
  targets[i].scrollIntoView({behavior: 'smooth', block: 'start'}); mark(targets[i].id) })
if ('IntersectionObserver' in window) { const io = new IntersectionObserver(es => es.forEach(e => e.isIntersecting && mark(e.target.id)), {rootMargin: '-35% 0px -55% 0px'}); targets.forEach(s => io.observe(s)) }
mark('attempts')
})()
</script></body></html>
"""


if __name__ == "__main__":
    OUT_PATH.write_text(build_report(), encoding="utf-8")
    print(OUT_PATH.name)
