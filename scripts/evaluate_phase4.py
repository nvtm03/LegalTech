"""Run Stage 3 Phase 4 evaluations with fixed model/pipeline isolation and no job_id leaks."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from pathlib import Path

from model_client import ModelError, call_decision_model, generate_json
from pipeline import analyze_document, semantic_blocks, split_blocks
from scripts.evaluate import score_end_to_end

ROOT = Path(__file__).resolve().parents[1]


def eval_client(prompt, schema, **kwargs):
    last_exc = None
    for attempt in range(5):
        try:
            time.sleep(0.5 * attempt)
            return generate_json(prompt, schema, retries=2, **kwargs)
        except ModelError as exc:
            last_exc = exc
            msg = str(exc)
            if "429" in msg:
                time.sleep(min(20.0, 5.0 * (attempt + 1)))
                continue
            if any(code in msg for code in ("503", "502", "504", "не ответил")):
                time.sleep(2.0 * (attempt + 1))
                continue
            raise
    raise last_exc


def strip_job_ids(obj):
    if isinstance(obj, dict):
        return {k: strip_job_ids(v) for k, v in obj.items() if k != "job_id"}
    if isinstance(obj, list):
        return [strip_job_ids(x) for x in obj]
    return obj


def save_clean_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(strip_job_ids(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def boundary_metrics(pred_starts: list[int], ref_starts: list[int], tolerance: int = 50):
    """Evaluate interior split offsets (excluding initial offset 0) with 1-to-1 greedy matching."""
    pred = sorted(x for x in pred_starts if x > 0)
    ref = sorted(x for x in ref_starts if x > 0)
    if not pred and not ref:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "tp": 0, "fp": 0, "fn": 0, "exact_matches": 0}
    used_ref = set()
    tp = 0
    exact = 0
    for p in pred:
        best_i = None
        best_dist = tolerance + 1
        for i, r in enumerate(ref):
            if i in used_ref:
                continue
            d = abs(p - r)
            if d <= tolerance and d < best_dist:
                best_dist = d
                best_i = i
        if best_i is not None:
            used_ref.add(best_i)
            tp += 1
            if best_dist == 0:
                exact += 1
    fp = len(pred) - tp
    fn = len(ref) - tp
    prec = tp / len(pred) if pred else 0.0
    rec = tp / len(ref) if ref else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return {
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "exact_matches": exact,
    }


def block_type_accuracy(pred_blocks: list[dict], ref_blocks: list[dict]):
    """Compute span-overlap weighted accuracy of assigned canonical block_type."""
    correct_chars = 0
    total_chars = 0
    correct_blocks = 0
    for pb in pred_blocks:
        p_len = max(1, pb["end"] - pb["start"])
        total_chars += pb["end"] - pb["start"]
        best_ref = None
        best_ov = -1
        for rb in ref_blocks:
            ov = max(0, min(pb["end"], rb["end"]) - max(pb["start"], rb["start"]))
            if ov > best_ov:
                best_ov = ov
                best_ref = rb
        if best_ref and pb.get("block_type") == best_ref.get("block_type"):
            correct_chars += p_len
            correct_blocks += 1
    return {
        "block_accuracy": round(correct_blocks / len(pred_blocks), 4) if pred_blocks else 0.0,
        "char_weighted_accuracy": round(correct_chars / total_chars, 4) if total_chars else 0.0,
        "matched_blocks": correct_blocks,
        "total_pred_blocks": len(pred_blocks),
    }


def summarize_judge(judge_verdicts: list[dict]):
    return {
        "total_checks": len(judge_verdicts),
        "correct": sum(1 for j in judge_verdicts if j.get("verdict") == "CORRECT"),
        "fixable": sum(1 for j in judge_verdicts if j.get("verdict") == "FIXABLE"),
        "nonsense": sum(1 for j in judge_verdicts if j.get("verdict") == "NONSENSE"),
        "repaired": sum(1 for j in judge_verdicts if j.get("repaired")),
        "llm_judge_calls": sum(1 for j in judge_verdicts if j.get("source") == "llm_judge"),
        "early_exits_nonsense": sum(1 for j in judge_verdicts if j.get("early_exit_nonsense")),
    }


HEADING_START_RE = re.compile(
    r"^(?:\d+\.(?:\s+[А-ЯЁA-Z«\"]|\s*$)|РАЗДЕЛ\s+\d+|ГЛАВА\s+\d+|[IVX]+\.\s+[А-ЯЁA-Z«\"])",
)


def rule_heading_blocks(text: str) -> list[dict]:
    """Deterministic section-heading segmentation baseline on paragraphs."""
    paras = split_blocks(text, max_chars=12000, sentences=False)
    if not paras:
        return []
    groups: list[list[dict]] = [[paras[0]]]
    for p in paras[1:]:
        first_line = p["text"].lstrip().splitlines()[0].strip() if p["text"].strip() else ""
        is_heading = bool(HEADING_START_RE.match(first_line)) or (
            4 <= len(first_line) <= 72
            and not first_line.endswith(".")
            and (first_line.isupper() or (len(first_line.split()) <= 8 and first_line[0].isupper()))
        )
        if is_heading and (p["start"] - groups[-1][0]["start"]) >= 200:
            groups.append([p])
        else:
            groups[-1].append(p)
    return [
        {
            "id": f"rh{idx + 1:03}",
            "start": grp[0]["start"],
            "end": grp[-1]["end"],
            "text": text[grp[0]["start"]:grp[-1]["end"]],
        }
        for idx, grp in enumerate(groups)
    ]


def run_segmentation_eval(provider: str, model: str):
    gold = json.loads((ROOT / "data/evaluation/gold_segmentation_v1.json").read_text(encoding="utf-8"))
    rows = []
    for doc in gold["docs"]:
        text = (ROOT / doc["source_path"]).read_text(encoding="utf-8")
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == doc["text_sha256"]
        rule_spans = split_blocks(text, max_chars=2500, sentences=False)
        rule_metrics = boundary_metrics([b["start"] for b in rule_spans], doc["reference_starts"], tolerance=50)
        rh_spans = rule_heading_blocks(text)
        rh_metrics = boundary_metrics([b["start"] for b in rh_spans], doc["reference_starts"], tolerance=50)
        judge_log = []
        t0 = time.monotonic()
        sem_groups, calls = semantic_blocks(
            text,
            rule_spans,
            provider=provider,
            model=model,
            client=eval_client,
            doc_type=doc["doc_type"],
            include_block_type=True,
            max_repairs=1,
            judge_log=judge_log,
            enable_llm_judge=True,
        )
        elapsed = round(time.monotonic() - t0, 2)
        sem_starts = [b["start"] for b in sem_groups]
        sem_metrics = boundary_metrics(sem_starts, doc["reference_starts"], tolerance=50)
        btype_metrics = block_type_accuracy(sem_groups, doc["reference_blocks"])
        # Exact non-whitespace preservation check
        lossless = "".join("".join(b["text"].split()) for b in sem_groups) == "".join(text.split())
        rows.append({
            "id": doc["id"],
            "doc_type": doc["doc_type"],
            "family_id": doc["family_id"],
            "text_len": len(text),
            "ref_blocks_count": len(doc["reference_blocks"]),
            "pred_blocks_count": len(sem_groups),
            "rule_spans_count": len(rule_spans),
            "rule_heading_spans_count": len(rh_spans),
            "lossless_coverage": lossless,
            "latency_s": elapsed,
            "rule_boundary_metrics": rule_metrics,
            "rule_heading_boundary_metrics": rh_metrics,
            "semantic_boundary_metrics": sem_metrics,
            "block_type_accuracy": btype_metrics,
            "judge_summary": summarize_judge(judge_log),
            "pred_blocks_preview": [
                {"id": b["id"], "start": b["start"], "end": b["end"], "block_type": b.get("block_type"), "title": b["semantic_title"]}
                for b in sem_groups
            ],
        })
        print(
            f"[seg] {doc['id']:26s} | sem F1={sem_metrics['f1']:.2f} "
            f"(heading={rh_metrics['f1']:.2f}, rule_sent={rule_metrics['f1']:.2f}) | "
            f"btype_acc={btype_metrics['char_weighted_accuracy']:.2f} | blocks={len(sem_groups)}/{len(doc['reference_blocks'])} | {elapsed}s"
        )
    avg_sem_f1 = round(sum(r["semantic_boundary_metrics"]["f1"] for r in rows) / len(rows), 4)
    avg_rule_f1 = round(sum(r["rule_boundary_metrics"]["f1"] for r in rows) / len(rows), 4)
    avg_rh_f1 = round(sum(r["rule_heading_boundary_metrics"]["f1"] for r in rows) / len(rows), 4)
    avg_bt_acc = round(sum(r["block_type_accuracy"]["char_weighted_accuracy"] for r in rows) / len(rows), 4)
    out = {
        "benchmark": "segmentation-eval-v3",
        "provider": provider,
        "model": model,
        "tolerance_chars": 50,
        "summary": {
            "docs_count": len(rows),
            "all_lossless": all(r["lossless_coverage"] for r in rows),
            "macro_semantic_boundary_f1": avg_sem_f1,
            "macro_rule_heading_boundary_f1": avg_rh_f1,
            "macro_rule_boundary_f1": avg_rule_f1,
            "macro_block_type_char_accuracy": avg_bt_acc,
        },
        "docs": rows,
    }
    save_clean_json(ROOT / "results/segmentation-eval-v3.json", out)
    print("Saved results/segmentation-eval-v3.json:", out["summary"])


def run_clean_full_docs_e2e(provider: str, model: str):
    """Run full v5 E2E on 6 clean real long docs (including timeweb_cloud_privacy, yandex_pay_privacy, yandex_terms)."""
    targets = [
        ("skillbox_consent", "consent", "pdf_extracted"),
        ("cloudru_consent", "consent", "pdf_extracted"),
        ("timeweb_cloud_privacy", "privacy", "pdf_extracted"),
        ("yandex_pay_privacy", "privacy", "text"),
        ("cloudru_marketplace_terms", "terms", "pdf_extracted"),
        ("yandex_terms", "terms", "text"),
    ]
    rows = []
    for sid, doc_type, origin in targets:
        text = (ROOT / f"data/corpus/clean/{sid}.txt").read_text(encoding="utf-8")
        t0 = time.monotonic()
        err = None
        try:
            res = analyze_document(
                text,
                doc_type=doc_type,
                provider=provider,
                model=model,
                variant="methodology",
                segmentation="semantic",
                input_origin=origin,
                client=eval_client,
                check_relations=True,
                max_repairs=2,
                enable_llm_judge=True,
            )
            elapsed = round(time.monotonic() - t0, 2)
            rows.append({
                "id": sid,
                "doc_type": doc_type,
                "text_len": len(text),
                "status": "partial" if res.get("partial") else "ok",
                "latency_s": elapsed,
                "blocks_count": len(res["blocks"]),
                "block_types": [b.get("block_type") for b in res["blocks"]],
                "risks_count": len(res["risks"]),
                "risk_categories": [r["category"] for r in res["risks"]],
                "open_questions_count": len(res.get("open_questions", [])),
                "relations_count": len(res.get("relations", [])),
                "relation_review": res.get("relation_review"),
                "verification_summary": {
                    **res["verification_summary"],
                    "judge_totals": summarize_judge(res["verification_summary"].get("judge_verdicts", [])),
                },
                "risks": res["risks"],
                "open_questions": res.get("open_questions", []),
                "relations": res.get("relations", []),
            })
            print(
                f"[clean-full] {sid:26s} | status={rows[-1]['status']:7s} | rel_status={res['relation_review']['status']} "
                f"rels={len(res['relations'])} dropped={res['relation_review'].get('dropped_invalid_edges', 0)} | "
                f"risks={len(res['risks'])} oq={len(res.get('open_questions', []))} | {elapsed}s"
            )
        except Exception as exc:
            elapsed = round(time.monotonic() - t0, 2)
            err = str(exc)
            rows.append({"id": sid, "doc_type": doc_type, "text_len": len(text), "status": "error", "error": err, "latency_s": elapsed})
            print(f"[clean-full] {sid:26s} | ERROR: {err}")
    summary = {
        "docs_count": len(rows),
        "completed_ok": sum(1 for r in rows if r["status"] == "ok"),
        "partial_count": sum(1 for r in rows if r["status"] == "partial"),
        "error_count": sum(1 for r in rows if r["status"] == "error"),
        "relations_completed": sum(1 for r in rows if r.get("relation_review", {}).get("status") == "completed"),
        "total_relations_found": sum(r.get("relations_count", 0) for r in rows),
        "total_risks_flagged": sum(r.get("risks_count", 0) for r in rows),
        "total_open_questions": sum(r.get("open_questions_count", 0) for r in rows),
    }
    save_clean_json(
        ROOT / "results/clean-real-full-docs-e2e-v4.json",
        {"benchmark": "clean-real-full-docs-e2e-v4", "provider": provider, "model": model, "summary": summary, "docs": rows},
    )
    print("Saved results/clean-real-full-docs-e2e-v4.json:", summary)


def _match_needle_in_risk(risk: dict, expected: dict) -> bool:
    needle = expected["needle"].lower()
    hay = " ".join([risk.get("quote", ""), risk.get("context", "")]).lower()
    return risk.get("category") == expected["category"] and (
        needle in hay or needle[:25] in hay
    )


def _locate_block_id(needle: str, doc_text: str, blocks: list[dict]) -> str | None:
    low_text = doc_text.lower()
    low_needle = needle.lower()
    pos = low_text.find(low_needle)
    if pos < 0:
        pos = low_text.find(low_needle[:25])
    if pos < 0:
        return None
    for b in blocks:
        if b["start"] <= pos < b["end"]:
            return b["id"]
    return None


def _match_relation(rel: dict, expected: dict, doc_text: str = "", blocks: list[dict] | None = None) -> dict:
    expected_kind = expected.get("kind") or expected.get("relation_type") or "contradiction"
    kind_ok = rel.get("kind") == expected_kind
    lq = (rel.get("left_quote") or "").lower()
    rq = (rel.get("right_quote") or "").lower()
    combined = (lq + " " + rq).strip()
    l_prefix = expected["left_needle"].lower()[:25]
    r_prefix = expected["right_needle"].lower()[:25]
    same_order = (l_prefix in lq) and (r_prefix in rq)
    swapped_order = (l_prefix in rq) and (r_prefix in lq)
    verbatim_hit = kind_ok and (same_order or swapped_order)
    block_pair_hit = False
    if blocks and doc_text:
        lb = _locate_block_id(expected["left_needle"], doc_text, blocks)
        rb = _locate_block_id(expected["right_needle"], doc_text, blocks)
        exp_low = (rel.get("explanation") or "").lower()
        duplicate_note = ("дублиру" in exp_low) or ("подтвержда" in exp_low and "противореч" not in exp_low)
        not_same_side = (lq[:40] != rq[:40]) and (
            expected["left_needle"].lower()[:20] in combined or expected["right_needle"].lower()[:20] in combined
        )
        if lb and rb and kind_ok and not duplicate_note and not_same_side:
            block_pair_hit = {rel.get("left_id"), rel.get("right_id")} == {lb, rb}
    return {
        "verbatim_hit": verbatim_hit,
        "block_pair_hit": block_pair_hit,
        "hit": verbatim_hit or block_pair_hit,
    }


def run_bad_full_docs_e2e(provider: str, model: str):
    data = json.loads((ROOT / "data/evaluation/bad_full_docs_v1.json").read_text(encoding="utf-8"))
    pdf_ids = {"bad_skillbox_consent", "bad_timeweb_privacy", "bad_cloudru_terms"}
    rows = []
    tot_exp_r, tot_hit_r, tot_exp_rel, tot_hit_rel, tot_verb_rel = 0, 0, 0, 0, 0
    for doc in data["docs"]:
        t0 = time.monotonic()
        origin = "pdf_extracted" if doc["id"] in pdf_ids else "text"
        try:
            res = analyze_document(
                doc["text"],
                doc_type=doc["doc_type"],
                provider=provider,
                model=model,
                variant="methodology",
                segmentation="semantic",
                input_origin=origin,
                client=eval_client,
                check_relations=True,
                max_repairs=2,
                enable_llm_judge=True,
            )
            elapsed = round(time.monotonic() - t0, 2)
        except Exception as exc:
            elapsed = round(time.monotonic() - t0, 2)
            tot_exp_r += len(doc["expected_risks"])
            tot_exp_rel += len(doc["expected_relations"])
            rows.append({
                "id": doc["id"],
                "doc_type": doc["doc_type"],
                "family_id": doc["family_id"],
                "text_len": len(doc["text"]),
                "status": "error",
                "error": str(exc),
                "latency_s": elapsed,
            })
            print(f"[bad-full] {doc['id']:24s} | ERROR ({elapsed}s): {exc}")
            continue
        risk_hits = []
        for exp in doc["expected_risks"]:
            hit = any(_match_needle_in_risk(r, exp) for r in res["risks"])
            hit_cat_only = hit or any(
                r.get("criterion_id") == exp["criterion_id"] or r.get("category") == exp["category"]
                for r in res["risks"]
            )
            risk_hits.append({**exp, "localized_hit": hit, "category_hit": hit_cat_only})
        rel_hits = []
        for exp_rel in doc["expected_relations"]:
            matches = [_match_relation(rel, exp_rel, doc["text"], res["blocks"]) for rel in res.get("relations", [])]
            v_hit = any(m["verbatim_hit"] for m in matches)
            bp_hit = any(m["block_pair_hit"] for m in matches)
            hit = v_hit or bp_hit
            rel_hits.append({**exp_rel, "verbatim_hit": v_hit, "block_pair_hit": bp_hit, "hit": hit})
        tot_exp_r += len(doc["expected_risks"])
        tot_hit_r += sum(1 for h in risk_hits if h["localized_hit"])
        tot_exp_rel += len(doc["expected_relations"])
        tot_verb_rel += sum(1 for h in rel_hits if h["verbatim_hit"])
        tot_hit_rel += sum(1 for h in rel_hits if h["hit"])
        rows.append({
            "id": doc["id"],
            "doc_type": doc["doc_type"],
            "family_id": doc["family_id"],
            "text_len": len(doc["text"]),
            "status": "partial" if res.get("partial") else "ok",
            "latency_s": elapsed,
            "blocks_count": len(res["blocks"]),
            "blocks": [
                {"id": b["id"], "block_type": b.get("block_type"), "title": b["title"], "summary": b["summary"], "start": b["start"], "end": b["end"]}
                for b in res["blocks"]
            ],
            "risks_found": len(res["risks"]),
            "relations_found": len(res.get("relations", [])),
            "relation_review": res.get("relation_review"),
            "verification_summary": {
                **res["verification_summary"],
                "judge_totals": summarize_judge(res["verification_summary"].get("judge_verdicts", [])),
            },
            "expected_risks_eval": risk_hits,
            "expected_relations_eval": rel_hits,
            "risks": res["risks"],
            "relations": res.get("relations", []),
            "open_questions": res.get("open_questions", []),
        })
        print(
            f"[bad-full] {doc['id']:24s} | loc_risks={sum(h['localized_hit'] for h in risk_hits)}/{len(risk_hits)} | "
            f"rels={sum(h['hit'] for h in rel_hits)}/{len(rel_hits)} (verb={sum(h['verbatim_hit'] for h in rel_hits)}, total={len(res.get('relations', []))}) | {elapsed}s"
        )
    tot_contra = sum(sum(1 for r in d.get("relations", []) if r.get("kind") == "contradiction") for d in rows)
    summary = {
        "docs_count": len(rows),
        "completed_ok": sum(1 for r in rows if r["status"] == "ok"),
        "error_count": sum(1 for r in rows if r["status"] == "error"),
        "injected_risks_total": tot_exp_r,
        "injected_risks_localized_hits": tot_hit_r,
        "injected_risks_recall": round(tot_hit_r / tot_exp_r, 4) if tot_exp_r else 0.0,
        "injected_relations_total": tot_exp_rel,
        "injected_relations_verbatim_hits": tot_verb_rel,
        "injected_relations_hits": tot_hit_rel,
        "injected_relations_recall": round(tot_hit_rel / tot_exp_rel, 4) if tot_exp_rel else 0.0,
        "total_contradiction_edges_found": tot_contra,
    }
    save_clean_json(
        ROOT / "results/bad-full-docs-e2e-v3.json",
        {"benchmark": "bad-full-docs-e2e-v3", "provider": provider, "model": model, "summary": summary, "docs": rows},
    )
    print("Saved results/bad-full-docs-e2e-v3.json:", summary)


def _competitor_output_fingerprint(case_obj: dict) -> str:
    payload = {
        "risks": case_obj.get("risks", []),
        "open_questions": case_obj.get("open_questions", []),
        "relations": case_obj.get("relations", []),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def run_competitor_v6_cases(provider: str, model: str):
    comp_path = ROOT / "results/competitor-comparison-v2.json"
    cases_data = json.loads((ROOT / "data/evaluation/competitor_benchmark_cases_v2.json").read_text(encoding="utf-8"))
    comp = json.loads(comp_path.read_text(encoding="utf-8"))
    prev_cases = (comp.get("systems", {}).get("legaltech_v6") or {}).get("cases", {})
    v6_cases = {}
    for c in cases_data["cases"]:
        t0 = time.monotonic()
        res = analyze_document(
            c["text"],
            doc_type=c["doc_type"],
            provider=provider,
            model=model,
            variant="methodology",
            segmentation="semantic",
            client=eval_client,
            check_relations=True,
            max_repairs=2,
            enable_llm_judge=True,
        )
        elapsed = round(time.monotonic() - t0, 2)
        entry = {
            "latency_s": elapsed,
            "blocks_count": len(res["blocks"]),
            "block_types": [b.get("block_type") for b in res["blocks"]],
            "blocks": [
                {"id": b["id"], "block_type": b.get("block_type"), "title": b["title"], "summary": b["summary"], "start": b["start"], "end": b["end"]}
                for b in res["blocks"]
            ],
            "risks_count": len(res["risks"]),
            "open_questions_count": len(res.get("open_questions", [])),
            "relations_count": len(res.get("relations", [])),
            "judge_totals": summarize_judge(res["verification_summary"].get("judge_verdicts", [])),
            "verification_summary": {
                "repair_attempts": res["verification_summary"].get("repair_attempts", 0),
                "llm_judge_calls": res["verification_summary"].get("llm_judge_calls", 0),
                "early_exits_nonsense": res["verification_summary"].get("early_exits_nonsense", 0),
            },
            "risks": res["risks"],
            "open_questions": res.get("open_questions", []),
            "relations": res.get("relations", []),
        }
        fp = _competitor_output_fingerprint(entry)
        prev = prev_cases.get(c["case_id"]) or {}
        prev_fp = prev.get("rubric_output_sha256") or (_competitor_output_fingerprint(prev) if prev else "")
        if prev.get("rubric") is not None and prev_fp == fp:
            entry["rubric"] = prev["rubric"]
            entry["rubric_output_sha256"] = fp
        else:
            entry["rubric"] = None
            entry["rubric_output_sha256"] = fp
            entry["rubric_status"] = "needs_re_evaluation"
        v6_cases[c["case_id"]] = entry
        print(
            f"[comp-v6] {c['case_id']:28s} | blocks={len(res['blocks'])} risks={len(res['risks'])} "
            f"oq={len(res.get('open_questions', []))} rels={len(res.get('relations', []))} | {elapsed}s"
        )
    comp.pop("browser_subagent_id", None)
    comp["systems"]["legaltech_v6"] = {
        "name": "LegalTech ANTEI × ИТМО (risk-methodology-v6)",
        "provider": provider,
        "model": model,
        "status": "completed",
        "structured_block_decomposition": True,
        "machine_readable_json_api": True,
        "cases": v6_cases,
    }
    save_clean_json(comp_path, comp)
    print("Updated results/competitor-comparison-v2.json with legaltech_v6 results.")


def summarize_scored_rows(rows: list[dict]) -> dict:
    ok_rows = [r for r in rows if r["status"] == "ok"]
    pos = [r for r in ok_rows if r["expected_target_present"]]
    neg = [r for r in ok_rows if not r["expected_target_present"]]
    tp = sum(1 for r in pos if r["score"].get("target_found"))
    fn = len(pos) - tp
    fp_cases = sum(1 for r in neg if r["risks_count"] > 0)
    tn_cases = len(neg) - fp_cases
    prec = tp / (tp + fp_cases) if (tp + fp_cases) else 0.0
    rec = tp / len(pos) if pos else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    abst_cases = [r for r in ok_rows if r.get("expect_open_question")]
    abst_correct = sum(1 for r in abst_cases if r["risks_count"] == 0 and r["open_questions_count"] > 0)
    non_abst_neg = [r for r in neg if not r.get("expect_open_question")]
    false_abst = sum(1 for r in non_abst_neg if r["open_questions_count"] > 0)
    by_kind = {}
    for k in sorted({r.get("kind") for r in ok_rows if r.get("kind")}):
        sub_p = [r for r in pos if r.get("kind") == k]
        sub_n = [r for r in neg if r.get("kind") == k]
        ktp = sum(1 for r in sub_p if r["score"].get("target_found"))
        kfp = sum(1 for r in sub_n if r["risks_count"] > 0)
        by_kind[k] = {
            "pos_recall": round(ktp / len(sub_p), 4) if sub_p else None,
            "clean_control_specificity": round((len(sub_n) - kfp) / len(sub_n), 4) if sub_n else None,
            "tp": ktp,
            "pos_total": len(sub_p),
            "fp_cases": kfp,
            "neg_total": len(sub_n),
        }
    return {
        "total": len(rows),
        "completed_ok": len(ok_rows),
        "errors": len(rows) - len(ok_rows),
        "tp_localized": tp,
        "fn": fn,
        "fp_clean_controls": fp_cases,
        "tn_clean_controls": tn_cases,
        "precision_case_level": round(prec, 4),
        "recall_localized": round(rec, 4),
        "f1": round(f1, 4),
        "clean_control_specificity": round(tn_cases / len(neg), 4) if neg else 0.0,
        "abstention_with_open_question": f"{abst_correct}/{len(abst_cases)}",
        "false_open_questions_on_non_abstention_controls": f"{false_abst}/{len(non_abst_neg)}",
        "repairs_triggered": sum(r.get("repair_attempts", 0) for r in ok_rows),
        "by_kind": by_kind,
    }


def score_variant_on_cases(cases: list[dict], *, provider: str, model: str, variant: str):
    rows = []
    for c in cases:
        t0 = time.monotonic()
        err = None
        try:
            res = analyze_document(
                c["text"],
                doc_type=c["doc_type"],
                provider=provider,
                model=model,
                variant=variant,
                segmentation="semantic",
                client=eval_client,
                check_relations=True,
                max_repairs=2,
                enable_llm_judge=(variant == "methodology"),
            )
            elapsed = round(time.monotonic() - t0, 2)
            sc = score_end_to_end(c, res)
            rows.append({
                "id": c["id"],
                "pair_id": c["pair_id"],
                "doc_type": c["doc_type"],
                "kind": c.get("kind"),
                "origin": c["origin"],
                "expected_target_present": c["expected_target_present"],
                "expected_category": c["target_category"],
                "expect_open_question": bool(c.get("expect_open_question")),
                "status": "ok",
                "served_by": sorted({call.get("served_by") for call in res.get("calls", []) if call.get("served_by")}),
                "latency_s": elapsed,
                "score": sc,
                "risks_count": len(res["risks"]),
                "risk_categories": [r["category"] for r in res["risks"]],
                "open_questions_count": len(res.get("open_questions", [])),
                "relations_count": len(res.get("relations", [])),
                "judge_totals": summarize_judge(res["verification_summary"].get("judge_verdicts", [])),
                "repair_attempts": res["verification_summary"].get("repair_attempts", 0),
                "llm_judge_calls": res["verification_summary"].get("llm_judge_calls", 0),
                "risks": res["risks"],
                "open_questions": res.get("open_questions", []),
            })
            print(
                f"[{variant:11s}] {c['id']:42s} | exp={str(c['expected_target_present']):5s} "
                f"hit={str(sc.get('target_found')):5s} clean_ok={str(sc.get('matches_expected')):5s} "
                f"oq={len(res.get('open_questions', []))} risks={len(res['risks'])} | {elapsed}s"
            )
        except Exception as exc:
            elapsed = round(time.monotonic() - t0, 2)
            rows.append({
                "id": c["id"],
                "pair_id": c["pair_id"],
                "kind": c.get("kind"),
                "expected_target_present": c["expected_target_present"],
                "expect_open_question": bool(c.get("expect_open_question")),
                "status": "error",
                "error": str(exc),
                "latency_s": elapsed,
            })
            print(f"[{variant:11s}] {c['id']:42s} | ERROR: {exc}")
    return {
        "variant": variant,
        "summary": summarize_scored_rows(rows),
        "cases": rows,
    }


def run_ab_benchmark(provider: str, model: str):
    cases = json.loads((ROOT / "data/corpus/derived/realistic-pairs-v2.json").read_text(encoding="utf-8"))
    checklist_res = score_variant_on_cases(cases, provider=provider, model=model, variant="checklist")
    v6_res = score_variant_on_cases(cases, provider=provider, model=model, variant="methodology")
    out = {
        "benchmark": "realistic-pairs-v2-ab",
        "provider": provider,
        "model": model,
        "cases_count": len(cases),
        "variants": {
            "checklist": checklist_res,
            "risk-methodology-v6": v6_res,
        },
    }
    save_clean_json(ROOT / "results/realistic-pairs-v2-ab.json", out)
    print("Saved results/realistic-pairs-v2-ab.json:")
    print("  checklist:", checklist_res["summary"])
    print("  methodology-v6:", v6_res["summary"])


def run_unseen_v2_ab_benchmark(provider: str, model: str):
    cases = json.loads((ROOT / "data/evaluation/unseen_honest_v2.json").read_text(encoding="utf-8"))
    checklist_res = score_variant_on_cases(cases, provider=provider, model=model, variant="checklist")
    v6_res = score_variant_on_cases(cases, provider=provider, model=model, variant="methodology")
    out = {
        "benchmark": "unseen-honest-v2-ab",
        "provider": provider,
        "model": model,
        "cases_count": len(cases),
        "variants": {
            "checklist": checklist_res,
            "risk-methodology-v6": v6_res,
        },
    }
    save_clean_json(
        ROOT / "results/unseen-honest-v2-ab.json", out
    )
    print("Saved results/unseen-honest-v2-ab.json:")
    print("  checklist:", checklist_res["summary"])
    print("  methodology-v6:", v6_res["summary"])


def run_blind_v1_ab_benchmark(provider: str, model: str):
    cases = json.loads((ROOT / "data/evaluation/blind_holdout_v1.json").read_text(encoding="utf-8"))
    checklist_res = score_variant_on_cases(cases, provider=provider, model=model, variant="checklist")
    v6_res = score_variant_on_cases(cases, provider=provider, model=model, variant="methodology")
    out = {
        "benchmark": "blind-holdout-v1-ab",
        "provider": provider,
        "model": model,
        "cases_count": len(cases),
        "comparison_note": (
            "Full configuration A/B (v6 semantic+block_type+open_questions+Judge vs "
            "checklist segmentation max_repairs=0, risk max_repairs=2, no open_questions/Judge)"
        ),
        "variants": {
            "checklist": checklist_res,
            "risk-methodology-v6": v6_res,
        },
    }
    save_clean_json(ROOT / "results/blind-holdout-v1-ab.json", out)
    print("Saved results/blind-holdout-v1-ab.json:")
    print("  checklist:", checklist_res["summary"])
    print("  methodology-v6:", v6_res["summary"])


def run_repair_unseen_v2_errors(provider: str, model: str):
    """Re-run only rows in unseen-honest-v2-ab.json that failed due to pre-fix evaluate.py KeyError('target_end')."""
    path = ROOT / "results/unseen-honest-v2-ab.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    cases_by_id = {
        c["id"]: c
        for c in json.loads((ROOT / "data/evaluation/unseen_honest_v2.json").read_text(encoding="utf-8"))
    }
    repaired_count = 0
    for vkey, variant in [("checklist", "checklist"), ("risk-methodology-v6", "methodology")]:
        vdata = data["variants"][vkey]
        rows = vdata["cases"]
        targets = [cases_by_id[r["id"]] for r in rows if r.get("status") != "ok" and "target_end" in str(r.get("error", ""))]
        if targets:
            resumed = score_variant_on_cases(targets, provider=provider, model=model, variant=variant)
            by_id = {r["id"]: r for r in resumed["cases"]}
            rows = [by_id.get(r["id"], r) for r in rows]
            repaired_count += len(targets)
        vdata["cases"] = rows
        vdata["summary"] = summarize_scored_rows(rows)
    data["provider_note"] = (
        f"31/36 cases on {data.get('provider')}/{data.get('model')}; "
        f"{repaired_count} rows affected by pre-fix evaluate.py KeyError('target_end') completed on {provider}/{model} "
        "after Google AI Studio 500 RPD limit (checklist quote mismatch kept untouched)."
    )
    save_clean_json(path, data)
    print(f"Repaired {repaired_count} rows in results/unseen-honest-v2-ab.json:")
    print("  checklist:", data["variants"]["checklist"]["summary"])
    print("  methodology-v6:", data["variants"]["risk-methodology-v6"]["summary"])


def run_resume_ab(provider: str, model: str):
    ab_path = ROOT / "results/realistic-pairs-v2-ab.json"
    ab = json.loads(ab_path.read_text(encoding="utf-8"))
    cases_by_id = {
        c["id"]: c
        for c in json.loads((ROOT / "data/corpus/derived/realistic-pairs-v2.json").read_text(encoding="utf-8"))
    }
    for vkey, variant in [("checklist", "checklist"), ("risk-methodology-v5", "methodology")]:
        vdata = ab["variants"][vkey]
        new_rows = []
        failed_ids = []
        for row in vdata["cases"]:
            c = cases_by_id[row["id"]]
            row["kind"] = c.get("kind")
            row["expect_open_question"] = bool(c.get("expect_open_question"))
            if row.get("status") != "ok":
                failed_ids.append(c)
            new_rows.append(row)
        if failed_ids:
            print(f"Resuming {len(failed_ids)} failed rows in {vkey} via {provider}/{model}...")
            resumed = score_variant_on_cases(failed_ids, provider=provider, model=model, variant=variant)
            by_id = {r["id"]: r for r in resumed["cases"]}
            new_rows = [by_id.get(r["id"], r) for r in new_rows]
        vdata["cases"] = new_rows
        vdata["summary"] = summarize_scored_rows(new_rows)
    ab["provider_note"] = (
        "google/gemini-3.5-flash-lite (32 checklist + 12 v5); "
        f"remaining v5 rows completed on {provider}/{model} (same model) after AI Studio HTTP 429"
    )
    save_clean_json(ab_path, ab)
    print("Saved resumed results/realistic-pairs-v2-ab.json:")
    print("  checklist:", ab["variants"]["checklist"]["summary"])
    print("  methodology-v5:", ab["variants"]["risk-methodology-v5"]["summary"])


def run_honest_ab_benchmark(provider: str, model: str):
    cases = json.loads((ROOT / "data/evaluation/unseen_honest_v1.json").read_text(encoding="utf-8"))
    checklist_res = score_variant_on_cases(cases, provider=provider, model=model, variant="checklist")
    v5_res = score_variant_on_cases(cases, provider=provider, model=model, variant="methodology")
    out = {
        "benchmark": "unseen-honest-v1-ab",
        "provider": provider,
        "model": model,
        "cases_count": len(cases),
        "variants": {
            "checklist": checklist_res,
            "risk-methodology-v5": v5_res,
        },
    }
    save_clean_json(ROOT / "results/unseen-honest-v1-ab.json", out)
    print("Saved results/unseen-honest-v1-ab.json:")
    print("  checklist:", checklist_res["summary"])
    print("  methodology-v5:", v5_res["summary"])


def rescore_bad_full_docs():
    """Deterministically re-score existing bad-full-docs-e2e-v2.json under strict _match_relation."""
    bfd_src = {d["id"]: d for d in json.loads((ROOT / "data/evaluation/bad_full_docs_v1.json").read_text(encoding="utf-8"))["docs"]}
    out_path = ROOT / "results/bad-full-docs-e2e-v2.json"
    out = json.loads(out_path.read_text(encoding="utf-8"))
    tot_exp_r, tot_hit_r, tot_exp_rel, tot_hit_rel, tot_verb_rel, tot_contra = 0, 0, 0, 0, 0, 0
    for row in out["docs"]:
        src = bfd_src[row["id"]]
        tot_exp_r += len(src["expected_risks"])
        tot_exp_rel += len(src["expected_relations"])
        if row.get("status") != "ok":
            continue
        tot_hit_r += sum(1 for h in row.get("expected_risks_eval", []) if h.get("localized_hit"))
        tot_contra += sum(1 for r in row.get("relations", []) if r.get("kind") == "contradiction")
        rel_hits = []
        for exp_rel in src["expected_relations"]:
            matches = [_match_relation(rel, exp_rel, src["text"], row["blocks"]) for rel in row.get("relations", [])]
            v_hit = any(m["verbatim_hit"] for m in matches)
            bp_hit = any(m["block_pair_hit"] for m in matches)
            rel_hits.append({**exp_rel, "verbatim_hit": v_hit, "block_pair_hit": bp_hit, "hit": v_hit or bp_hit})
        row["expected_relations_eval"] = rel_hits
        tot_verb_rel += sum(1 for h in rel_hits if h["verbatim_hit"])
        tot_hit_rel += sum(1 for h in rel_hits if h["hit"])
    out["summary"].update({
        "injected_risks_total": tot_exp_r,
        "injected_risks_localized_hits": tot_hit_r,
        "injected_risks_recall": round(tot_hit_r / tot_exp_r, 4) if tot_exp_r else 0.0,
        "injected_relations_total": tot_exp_rel,
        "injected_relations_verbatim_hits": tot_verb_rel,
        "injected_relations_hits": tot_hit_rel,
        "injected_relations_recall": round(tot_hit_rel / tot_exp_rel, 4) if tot_exp_rel else 0.0,
        "total_contradiction_edges_found": tot_contra,
    })
    save_clean_json(out_path, out)
    print("Re-scored results/bad-full-docs-e2e-v2.json:", out["summary"])


def run_refresh_honest_2(provider: str, model: str):
    """Refresh only the 2 edited cases in unseen_honest_v1.json and update origin metadata cleanly."""
    cases = json.loads((ROOT / "data/evaluation/unseen_honest_v1.json").read_text(encoding="utf-8"))
    cases_by_id = {c["id"]: c for c in cases}
    refresh_ids = {"vsk_honest_retention_original", "hse_honest_withdrawal_mutation"}
    target_cases = [c for c in cases if c["id"] in refresh_ids]

    hab_path = ROOT / "results/unseen-honest-v1-ab.json"
    hab = json.loads(hab_path.read_text(encoding="utf-8"))
    for vkey, variant in [("checklist", "checklist"), ("risk-methodology-v5", "methodology")]:
        resumed = score_variant_on_cases(target_cases, provider=provider, model=model, variant=variant)
        by_id = {r["id"]: r for r in resumed["cases"]}
        updated_rows = []
        for row in hab["variants"][vkey]["cases"]:
            new_row = by_id.get(row["id"], row)
            new_row["origin"] = cases_by_id[new_row["id"]]["origin"]
            updated_rows.append(new_row)
        hab["variants"][vkey]["cases"] = updated_rows
        hab["variants"][vkey]["summary"] = summarize_scored_rows(updated_rows)
    hab["provider_note"] = (
        "14/16 cases per variant on google/gemini-3.5-flash-lite; "
        f"2 edited cases (vsk_honest_retention_original, hse_honest_withdrawal_mutation) refreshed on {provider}/{model}"
    )
    save_clean_json(hab_path, hab)
    print("Saved refreshed results/unseen-honest-v1-ab.json:")
    print("  checklist:", hab["variants"]["checklist"]["summary"])
    print("  methodology-v5:", hab["variants"]["risk-methodology-v5"]["summary"])


def run_model_comparison_v5(models: list[tuple[str, str]]):
    """Compare 6 live models on an 8-case hard slice of unseen_honest_v2 + bad_skillbox_consent."""
    cases = json.loads((ROOT / "data/evaluation/unseen_honest_v2.json").read_text(encoding="utf-8"))
    target_pair_ids = {
        "vsk_honest_v2_retention",       # consent + veiled retention
        "kontur_honest_v2_cross_border", # privacy + veiled cross-border
        "rambler_honest_v2_abstention",  # privacy + real abstention_control
        "habr_honest_v2_consumer_unfair",# terms + veiled B2C unfair terms
    }
    sub_cases = [c for c in cases if c["pair_id"] in target_pair_ids]
    bad_docs = json.loads((ROOT / "data/evaluation/bad_full_docs_v1.json").read_text(encoding="utf-8"))
    full_bad = next(d for d in bad_docs["docs"] if d["id"] == "bad_skillbox_consent")

    results = {}
    for prov, mod in models:
        label = f"{prov}/{mod}"
        print(f"=== Model comparison v5: {label} ===")
        # Keep short slice runs to 1-2 calls/case so low-RPD models (e.g. gemini-4-hydrogen 19/20) fit comfortably.
        rows = []
        for c in sub_cases:
            t0 = time.monotonic()
            try:
                res = analyze_document(
                    c["text"],
                    doc_type=c["doc_type"],
                    provider=prov,
                    model=mod,
                    variant="methodology",
                    segmentation="paragraphs",
                    client=eval_client,
                    check_relations=False,
                    max_repairs=1,
                    enable_llm_judge=True,
                )
                elapsed = round(time.monotonic() - t0, 2)
                sc = score_end_to_end(c, res)
                rows.append({
                    "id": c["id"],
                    "pair_id": c["pair_id"],
                    "doc_type": c["doc_type"],
                    "kind": c.get("kind"),
                    "origin": c["origin"],
                    "expected_target_present": c["expected_target_present"],
                    "expected_category": c["target_category"],
                    "expect_open_question": bool(c.get("expect_open_question")),
                    "status": "ok",
                    "latency_s": elapsed,
                    "score": sc,
                    "risks_count": len(res["risks"]),
                    "risk_categories": [r["category"] for r in res["risks"]],
                    "open_questions_count": len(res.get("open_questions", [])),
                    "judge_totals": summarize_judge(res["verification_summary"].get("judge_verdicts", [])),
                    "repair_attempts": res["verification_summary"].get("repair_attempts", 0),
                    "llm_judge_calls": res["verification_summary"].get("llm_judge_calls", 0),
                })
            except Exception as exc:
                elapsed = round(time.monotonic() - t0, 2)
                rows.append({
                    "id": c["id"],
                    "pair_id": c["pair_id"],
                    "kind": c.get("kind"),
                    "expected_target_present": c["expected_target_present"],
                    "expect_open_question": bool(c.get("expect_open_question")),
                    "status": "error",
                    "error": str(exc),
                    "latency_s": elapsed,
                })
        pair_eval = {"variant": "methodology", "summary": summarize_scored_rows(rows), "cases": rows}
        t0 = time.monotonic()
        try:
            bd_res = analyze_document(
                full_bad["text"],
                doc_type=full_bad["doc_type"],
                provider=prov,
                model=mod,
                variant="methodology",
                segmentation="semantic",
                input_origin="pdf_extracted",
                client=eval_client,
                check_relations=True,
                max_repairs=1,
                enable_llm_judge=True,
            )
            bd_elapsed = round(time.monotonic() - t0, 2)
            bd_hits = sum(any(_match_needle_in_risk(r, exp) for r in bd_res["risks"]) for exp in full_bad["expected_risks"])
            bd_summary = {
                "status": "ok",
                "latency_s": bd_elapsed,
                "localized_risks_hit": f"{bd_hits}/{len(full_bad['expected_risks'])}",
                "relations_found": len(bd_res.get("relations", [])),
                "repairs": bd_res["verification_summary"].get("repair_attempts", 0),
                "judge_totals": summarize_judge(bd_res["verification_summary"].get("judge_verdicts", [])),
            }
        except Exception as exc:
            bd_summary = {"status": "error", "error": str(exc), "latency_s": round(time.monotonic() - t0, 2)}
        results[label] = {
            "provider": prov,
            "model": mod,
            "pairs_subset": pair_eval,
            "full_bad_doc_skillbox": bd_summary,
        }
        print(f"  {label}: pairs={pair_eval['summary']} | bad_skillbox={bd_summary}")
    save_clean_json(
        ROOT / "results/model-comparison-v5.json",
        {
            "benchmark": "model-comparison-v5",
            "slice_cases": len(sub_cases),
            "models": results,
        },
    )
    print("Saved results/model-comparison-v5.json cleanly.")


def _score_decision_rows(rows: list[dict]) -> dict:
    cats = ("retention", "cross_border", "third_parties", "liability")
    tp = fp = fn = tn = abst_ok = abst_tot = 0
    spurious_cat_flags = 0
    false_ctx_flags = 0
    non_abst_tot = 0
    exact_pos_clean = 0
    pos_tot = 0
    for r in rows:
        answers = r["answers"]
        target_cat = r["target_category"]
        p_target = (answers.get(target_cat) or {}).get("noul", 0.0)
        flagged_cats = [k for k in cats if (answers.get(k) or {}).get("noul", 0.0) >= 0.5]
        flagged = bool(flagged_cats)
        p_ctx = (answers.get("needs_context") or {}).get("noul", 0.0)
        if not r.get("expect_open_question"):
            non_abst_tot += 1
            if p_ctx >= 0.5:
                false_ctx_flags += 1
        if r["expected_target_present"]:
            pos_tot += 1
            if p_target >= 0.5:
                tp += 1
            else:
                fn += 1
            extra = [k for k in flagged_cats if k != target_cat]
            spurious_cat_flags += len(extra)
            if p_target >= 0.5 and not extra and p_ctx < 0.5:
                exact_pos_clean += 1
            r["spurious_categories"] = extra
        else:
            if flagged:
                fp += 1
            else:
                tn += 1
            r["spurious_categories"] = flagged_cats
        if r.get("expect_open_question"):
            abst_tot += 1
            if not flagged and p_ctx >= 0.5:
                abst_ok += 1
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return {
        "total": len(rows),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "any_risk_binary_precision": round(prec, 4),
        "any_risk_binary_recall": round(rec, 4),
        "any_risk_binary_f1": round(f1, 4),
        "f1": round(f1, 4),
        "specificity": round(tn / (tn + fp), 4) if (tn + fp) else 0.0,
        "exact_category_only_hits": f"{exact_pos_clean}/{pos_tot}",
        "exact_category_only_precision": round(exact_pos_clean / pos_tot, 4) if pos_tot else 0.0,
        "spurious_secondary_category_flags": spurious_cat_flags,
        "false_needs_context_on_non_abstention": f"{false_ctx_flags}/{non_abst_tot}",
        "abstention_flagged": f"{abst_ok}/{abst_tot}",
        "avg_latency_s": round(sum(r["latency_s"] for r in rows) / len(rows), 2) if rows else 0.0,
    }


def run_decision_pilot():
    """Pilot Router's `gemini-decision-1` on the 8-case hard slice of unseen_honest_v2."""
    cases = json.loads((ROOT / "data/evaluation/unseen_honest_v2.json").read_text(encoding="utf-8"))
    target_pair_ids = {
        "vsk_honest_v2_retention",
        "kontur_honest_v2_cross_border",
        "rambler_honest_v2_abstention",
        "habr_honest_v2_consumer_unfair",
    }
    sub_cases = [c for c in cases if c["pair_id"] in target_pair_ids]
    questions = {
        "retention": {
            "type": "noul",
            "instructions": "Does the clause allow indefinite or operator-discretionary data retention unrelated to purpose or law?",
        },
        "cross_border": {
            "type": "noul",
            "instructions": "Does the clause permit cross-border data transfer/storage without adequacy checks, safeguards, or regulatory notification?",
        },
        "third_parties": {
            "type": "noul",
            "instructions": "Does the clause authorize sharing personal data with an undisclosed/non-public list of third parties without stated purpose bounds or confidentiality obligations? Do NOT trigger merely because a public external policy is referenced.",
        },
        "liability": {
            "type": "noul",
            "instructions": "Does the clause impose consumer-unfair terms (forced exclusive venue, advance forfeiture) or cap/waive liability for intentional breach?",
        },
        "needs_context": {
            "type": "noul",
            "instructions": "Does the clause delegate key rules (recipients, retention period, or exit rights) to an unprovided external document without containing an explicit violation itself?",
        },
    }
    rows = []
    for c in sub_cases:
        answers, meta = call_decision_model(c["text"], questions, provider="router", model="gemini-decision-1")
        target_cat = c["target_category"]
        p_target = (answers.get(target_cat) or {}).get("noul", 0.0)
        p_ctx = (answers.get("needs_context") or {}).get("noul", 0.0)
        flagged = any((answers.get(k) or {}).get("noul", 0.0) >= 0.5 for k in ("retention", "cross_border", "third_parties", "liability"))
        rows.append({
            "id": c["id"],
            "expected_target_present": c["expected_target_present"],
            "target_category": target_cat,
            "expect_open_question": bool(c.get("expect_open_question")),
            "target_prob": p_target,
            "needs_context_prob": p_ctx,
            "flagged_any": flagged,
            "latency_s": meta["latency_s"],
            "answers": answers,
        })
        print(f"[decision-1] {c['id']:38s} | exp={str(c['expected_target_present']):5s} p_target={p_target:.2f} p_ctx={p_ctx:.2f} | {meta['latency_s']}s")
    summary = _score_decision_rows(rows)
    save_clean_json(
        ROOT / "results/decision-model-pilot-v1.json",
        {"benchmark": "decision-model-pilot-v1", "provider": "router", "model": "gemini-decision-1", "summary": summary, "cases": rows},
    )
    print("Saved results/decision-model-pilot-v1.json:", summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--part",
        choices=["seg", "clean_full", "bad_full", "rescore_bad_full", "comp_v6", "ab", "unseen_v2", "blind_v1", "repair_unseen_v2", "models_v5", "decision_probe"],
        required=True,
    )
    p.add_argument("--provider", default="google")
    p.add_argument("--model", default="gemini-3.1-flash-lite")
    args = p.parse_args()
    if args.part == "seg":
        run_segmentation_eval(args.provider, args.model)
    elif args.part == "clean_full":
        run_clean_full_docs_e2e(args.provider, args.model)
    elif args.part == "bad_full":
        run_bad_full_docs_e2e(args.provider, args.model)
    elif args.part == "rescore_bad_full":
        rescore_bad_full_docs()
    elif args.part == "comp_v6":
        run_competitor_v6_cases(args.provider, args.model)
    elif args.part == "ab":
        run_ab_benchmark(args.provider, args.model)
    elif args.part == "unseen_v2":
        run_unseen_v2_ab_benchmark(args.provider, args.model)
    elif args.part == "blind_v1":
        run_blind_v1_ab_benchmark(args.provider, args.model)
    elif args.part == "repair_unseen_v2":
        run_repair_unseen_v2_errors(args.provider, args.model)
    elif args.part == "models_v5":
        run_model_comparison_v5([
            ("router", "gemini-3.1-flash-lite"),
            ("google", "gemini-3.5-flash"),
            ("google", "gemini-3.7-flash"),
            ("router", "gemini-3.6-flash"),
            ("router", "gemini-3.8-flash"),
            ("router", "gemini-4-hydrogen"),
            ("router", "gemma-4-31b-it"),
        ])
    elif args.part == "decision_probe":
        run_decision_pilot()
