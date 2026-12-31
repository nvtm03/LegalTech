"""Paired graph benchmark. Run from repository root, one process at a time.

Order: baseline, label the candidates, S, blind, dev-D, graphs-D, label D,
D, blind-D. The last short evaluation is run only once, on the eligible
variant. Cache misses require --live. Keep the private request ledger between
steps. Use requests to export aggregated counts without prompts or credentials.
"""
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import time

from scripts.evaluate_phase4 import _match_needle_in_risk, _match_relation, score_end_to_end, summarize_scored_rows
from model_client import ModelError, generate_json
from pipeline import analyze_document, review_contradictions

DATA = Path("data/evaluation")
CACHE = Path("data/runtime/stage4_cache_v8")
OLD = CACHE.with_name("stage4_cache")
LEDGER = CACHE / "requests.json"
MAIN = "gemini-3.1-flash-lite"
LONG = "gemini-3.5-flash-lite"
PROBE = DATA / "stage4_graph_probe_v1.json"


def read(path):
    return json.loads(path.read_text())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class LimitReached(RuntimeError):
    pass


def client_for(phase, doc, live=False):
    def call(prompt, schema, *, model=MAIN, system="", **kwargs):
        if phase.startswith("D"):
            from pipeline import described_schema
            schema = described_schema(schema)
        params = dict(p="google", m=model, s=system or "", u=prompt, sc=schema)
        key = digest(json.dumps(params, ensure_ascii=False, sort_keys=True).encode())[:20]
        path = CACHE / f"google_{model}_{key}.json"
        for p in (path, OLD / path.name):
            if p.exists():
                hit = read(p)
                if hit["meta"]["served_by"] != model:
                    raise ValueError("Unexpected cached model")
                return hit["parsed"], dict(hit["meta"], cached=True)
        # If the budget runs out within a long probe, preserve all completed
        # stages and record the serving model for every remaining call.
        if phase == "v7" and doc == "mango_service" and model == LONG:
            if not live:
                return call(prompt, schema, model=MAIN, system=system)
            today = datetime.now().date().isoformat()
            if LEDGER.exists() and sum(r["model"] == LONG and r["day"] == today
                                      for r in read(LEDGER)) >= 100:
                return call(prompt, schema, model=MAIN, system=system)
        if not live:
            raise RuntimeError(f"Cache miss {doc} {key}")
        for retry in range(3):
            log = read(LEDGER) if LEDGER.exists() else []
            day = datetime.now().date().isoformat()
            count = sum(x["day"] == day and x["model"] == model for x in log)
            if count >= (40 if model == "gemini-3.6-flash" else 100):
                raise LimitReached(model)
            row = dict(day=day, phase=phase, doc=doc, key=key, model=model, served_by=None)
            log.append(row)
            save(LEDGER, log)
            print(phase, doc, model, count + 1, flush=True)
            try:
                timeout = 60 if phase.startswith(("D", "blind", "F3")) else 240
                parsed, meta = generate_json(prompt, schema, provider="google", model=model,
                                             system=system, retries=0, timeout=timeout)
            except ModelError as exc:
                row["status"] = exc.http_status or "invalid"
                save(LEDGER, log)
                if retry == 2 or exc.http_status in (400, 401, 403, 404):
                    if phase in ("S", "D"):
                        raise
                    raise RuntimeError(f"Request failed: {row['status']}") from None
                time.sleep((25 if exc.http_status == 429 else 8) * (retry + 1))
                continue
            row["served_by"] = meta["served_by"]
            save(LEDGER, log)
            if meta["served_by"] != model:
                raise ValueError("Unexpected model")
            save(path, dict(parsed=parsed, meta={"served_by": model, "latency_s": meta.get("latency_s")}))
            return parsed, meta
    return call


def probes():
    if digest(PROBE.read_bytes()) != PROBE.with_suffix(".sha256").read_text().split()[0]:
        raise ValueError("Probe manifest changed")
    for d in read(PROBE)["docs"]:
        src = Path(d["source"]).read_bytes()
        if digest(src) != d["source_sha256"]:
            raise ValueError("Probe source changed")
        text = src.decode()
        ins = d["insertions"]
        for i in reversed(ins):
            k = i["source_offset"]
            text = text[:k] + i["text"] + text[k:]
        if digest(text.encode()) != d["modified_sha256"] or any(
                text[i["start"]:i["end"]] != i["text"] for i in ins):
            raise ValueError("Probe coordinates changed")
        pairs = [dict(left_needle=i["quote"], right_needle=j["quote"])
                 for i, j in zip(ins[:3], ins[3:])]
        yield dict(d, text=text, model=LONG, expected_relations=pairs[:2], exception=pairs[2])


def calibration():
    for d in read(DATA / "bad_full_docs_v2.json")["docs"]:
        pdf = d["id"] in ("bad_skillbox_consent", "bad_timeweb_privacy", "bad_cloudru_terms",
                          "bad_cloudru_marketplace_terms")
        yield dict(d, model=MAIN, input_origin="pdf_extracted" if pdf else "text")
    for d in read(Path("results/clean-real-full-docs-e2e-v5.json"))["docs"]:
        name = d["doc_id"]
        yield dict(d, id=name, text=Path(f"data/corpus/clean_v2/{name}.txt").read_text())


def candidates(d, phase, live):
    model = d["model"]
    result = analyze_document(d["text"], d["doc_type"], provider="google", model=model,
                              variant="methodology", input_origin=d.get("input_origin", "text"),
                              client=client_for(phase, d["id"], live), check_relations=True)
    if result.get("partial"):
        raise ValueError("Partial graph")
    edges = [e for e in result["relations"] if e["kind"] == "contradiction"]
    if "insertions" in d:
        for i, j in zip(d["insertions"][:3], d["insertions"][3:]):
            if any(i["quote"] in b["text"] and j["quote"] in b["text"] for b in result["blocks"]):
                raise ValueError("Both inserted clauses in a single block")
    save(CACHE / phase / (d["id"] + ".json"), result)
    print(d["id"], len(edges), "candidates", flush=True)
    return edges, result["risks"]


def signature(e):
    return digest(json.dumps([e[k] for k in ("left_id", "right_id", "left_quote", "right_quote")],
                             ensure_ascii=False).encode())


def measure(d, edges, labels):
    def hit(target):
        return any(_match_relation(e, target)["verbatim_hit"] for e in edges)

    counts = Counter(labels[signature(e)] for e in edges)
    return dict(emitted=len(edges), confirmed=counts["contradiction"],
                disputed=counts["disputed"], precision=counts["contradiction"]/len(edges) if edges else None,
                strict=sum(hit(t) for t in d.get("expected_relations", [])),
                exception=int("exception" in d and hit(d["exception"])))


def compare(phase="S", live=False):
    base = "v7" if phase == "S" else "D-base"
    annotation = DATA / f"graph_labels_{phase}.json"
    labels = read(annotation)["labels"]
    rows = []
    shared = {x["id"] for x in read(Path("results/clean-real-full-docs-e2e-v4.json"))["docs"]
              if x["status"] == "ok"}
    for d in [*probes(), *calibration()]:
        name = d["id"]
        edges, risks = candidates(d, base, False)
        truth = {r["edge"]: r["label"] for r in labels.get(name, [])}
        if set(truth) != {signature(e) for e in edges}:
            raise ValueError(f"Unlabelled candidates: {name}")
        before = measure(d, edges, truth)
        calls = []
        kept, records = review_contradictions(edges, client=client_for(phase, name, live),
                                              calls=calls, provider="google", model=MAIN)
        save(CACHE / phase / (name + ".json"), records)
        source = read(CACHE / base / (name + ".json"))
        served = Counter(c["served_by"] for c in source["calls"])
        rows.append(dict(doc=name, model=d["model"], served_by=served, judge=[c["served_by"] for c in calls],
                         sample="probe" if "exception" in d else "bad" if "expected_risks" in d
                         else "shared" if name in shared else "other",
                         risk_hits=sum(any(_match_needle_in_risk(r, t) for r in risks)
                                       for t in d.get("expected_risks", [])),
                         before=before, after=measure(d, kept, truth),
                         decisions=[dict(edge=signature(e), decision="deterministic_tool")
                                    for e in edges if e["source"] == "deterministic_tool"] +
                                   [dict(edge=signature(r), decision=r["decision"]) for r in records]))
    summary = {}
    for group in ("probe", "bad", "shared", "other"):
        subset = [r for r in rows if r["sample"] == group]
        item = dict(docs=len(subset), risk_hits=sum(r["risk_hits"] for r in subset))
        for mode in ("before", "after"):
            m = {k: sum(r[mode][k] for r in subset)
                 for k in ("emitted", "confirmed", "disputed", "strict", "exception")}
            item[mode] = dict(m, precision=m["confirmed"]/m["emitted"] if m["emitted"] else None)
        summary[group] = item
    save(Path(f"results/graph-{phase}-v8.json"), dict(phase=phase, probe=digest(PROBE.read_bytes()),
         labels=digest(annotation.read_bytes()), summary=summary, rows=rows))
    print(summary)


def blind(live=False, phase="blind-v7"):
    rows = []
    for case in read(DATA / "blind_holdout_v1.json"):
        result = analyze_document(case["text"], case["doc_type"], provider="google", model=MAIN,
                                  variant="methodology", client=client_for(phase, case["id"], live),
                                  check_relations=True, semantic_review=phase.startswith("D"))
        if result.get("partial"):
            raise ValueError("Partial blind run")
        row = {k: case[k] for k in ("id", "kind", "expected_target_present", "expect_open_question")}
        score = score_end_to_end(case, result)
        rows.append(dict(row, status="ok", score={"target_found": score["target_found"]},
                         served_by=sorted({c["served_by"] for c in result["calls"]}),
                         risks_count=len(result["risks"]), open_questions_count=len(result["open_questions"]),
                         repair_attempts=result["verification_summary"].get("repair_attempts", 0)))
    summary = summarize_scored_rows(rows)
    save(Path(f"results/{phase}-v8.json"), dict(summary=summary, rows=rows))
    print(summary)


def final_short(phase, live=False):
    """Run only once, after all other experiments. S has no changes on relation-free cases."""
    from scripts.evaluate_stage4 import _eval_cases_variant, _verify_frozen_truly_unseen
    from scripts.generate_stage4_report import counts, scored, scores

    frozen = _verify_frozen_truly_unseen()
    cases = read(DATA / "truly_unseen_v1.json")
    result = _eval_cases_variant(cases, provider="google", model=MAIN, variant_label="v7_unknown",
                                 variant="methodology", doc_type_mode="unknown", max_repairs=2,
                                 client=client_for(phase, "truly_unseen_v1", live and phase == "D"))
    if any(c.get("error") for c in result["cases"]):
        raise ValueError("Incomplete short benchmark")
    matrix = counts(scored(result).values(), True)
    p, r, f = scores(matrix)
    save(Path("results/short-unknown-v8.json"), dict(phase=phase, frozen=frozen, matrix=matrix,
         strict=dict(precision=p, recall=r, f1=f), summary=result["summary"],
         served_by=sorted({m for c in result["cases"] for m in c["served_by"]})))
    print(phase, len(cases), matrix, p, r, f)


def request_summary():
    log = read(LEDGER)
    summary = []
    for day, phase, model in dict.fromkeys((r["day"], r["phase"], r["model"]) for r in log):
        batch = [r for r in log if (r["day"], r["phase"], r["model"]) == (day, phase, model)]
        summary.append(dict(day=day, phase=phase, model=model, attempts=len(batch),
                            served_by=dict(Counter(r["served_by"] for r in batch if r["served_by"])),
                            without_response=sum(not r["served_by"] for r in batch)))
    save(Path("results/requests-v8.json"), dict(provider="google", batches=summary,
         limit_per_model=100, attempts=len(log), responses=sum(bool(r["served_by"]) for r in log)))
    print(summary)


def development(phase, live=False):
    """Match run_dev_val's criterion-first binary scoring, without writing to the v7 file."""
    from scripts.generate_stage4_report import counts, scores

    rows = []
    for case in read(DATA / "stage4_dev_val.json"):
        result = analyze_document(case["text"], case["doc_type"], provider="google", model=MAIN,
                                  variant="methodology", segmentation="paragraphs",
                                  client=client_for(phase, case["id"], live))
        key = "criterion_id" if case.get("target_criterion_id") else "category"
        hit = any(r.get(key) == case["target_" + key] for r in result["risks"])
        rows.append(dict(id=case["id"], expected_target_present=case["expected_target_present"],
                         target_hit=hit, served_by=sorted({c["served_by"] for c in result["calls"]})))
    matrix = counts(rows)
    p, r, f = scores(matrix)
    save(Path(f"results/dev-{phase.removesuffix('-dev')}-v8.json"), dict(matrix=matrix, n=len(rows), precision=p,
         recall=r, f1=f, rows=rows))
    print(phase, len(rows), matrix, p, r, f)


def samples(live=False, model="gemini-3.6-flash"):
    """Match the app's semantic segmentation, including auto-detection for the service videos."""
    from app import DEMO_SAMPLES, _extract_docx_bytes
    from docx_exporter import export_annotated_docx, export_clean_docx

    rows = []
    from scripts.evaluate_stage4 import original_editor_samples
    for sample in original_editor_samples(DEMO_SAMPLES):
        name = sample["id"]
        requested = "unknown" if name == "sample_service_contract" else sample["doc_type"]
        result = analyze_document(sample["text"], requested, provider="google", model=model,
                                  variant="methodology", check_relations=True, semantic_review=True,
                                  client=client_for("F3-samples", name, live))
        if result.get("partial"):
            raise ValueError(f"Incomplete demo graph: {name}")
        save(CACHE / "samples" / (name + ".json"), result)
        clean = export_clean_docx(result, title="Договор")
        report = export_annotated_docx(result, title="Проверка")
        relations = result["relations"]
        rows.append(dict(sample_id=name, requested=requested, detected=result["detected_doc_type"],
                         version=result["prompt_version"], blocks=len(result["blocks"]),
                         risks=len(result["risks"]), edges=len(relations),
                         contradictions=sum(e["kind"] == "contradiction" for e in relations),
                         postal_edge=any(e["source"] == "deterministic_tool" and
                                         all(x in e["left_quote"] + e["right_quote"]
                                             for x in ("1420500", "420500")) for e in relations),
                         editable_4_1=[b["id"] for b in result["blocks"] if "4.1." in b["text"]],
                         clean_roundtrip="".join(_extract_docx_bytes(clean).split()) == "".join(sample["text"].split()),
                         annotated_readable=bool(_extract_docx_bytes(report).strip()),
                         served_by=dict(Counter(c["served_by"] for c in result["calls"]))))
        print(rows[-1], flush=True)
    save(Path("results/app-samples-v8.json"), dict(model=model, samples=rows))


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["baseline", "S", "blind", "dev-D", "graphs-D", "D",
                                          "blind-D", "last-S", "last-D", "requests", "samples", "editor"])
    parser.add_argument("--live", action="store_true", help="Allow sequential cache misses")
    args = parser.parse_args()
    if args.step in ("baseline", "graphs-D"):
        phase = "v7" if args.step == "baseline" else "D-base"
        for d in [*probes(), *calibration()]:
            candidates(d, phase, args.live and (phase != "v7" or "exception" in d))
    elif args.step in ("S", "D"):
        compare(args.step, args.live)
    elif args.step.startswith("blind"):
        blind(args.live, "blind-v7" if args.step == "blind" else "D-blind")
    elif args.step == "dev-D":
        development("D-dev", args.live)
    elif args.step == "samples":
        samples(args.live)
    elif args.step == "editor":
        from scripts.evaluate_stage4 import run_block_edit_stress_test
        run_block_edit_stress_test(client=client_for("F3-edit", "editor", args.live), semantic_review=True)
    elif args.step == "requests":
        request_summary()
    else:
        final_short(args.step[-1], args.live)


if __name__ == "__main__":
    main()
