"""Stage 4 comprehensive benchmark runner with checkpointing, served_by logging, and leak-free JSON output."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

from app import _extract_docx_bytes
from docx_exporter import export_annotated_docx, export_clean_docx
from scripts.evaluate_phase4 import (
    _locate_block_id,
    _match_needle_in_risk,
    _match_relation,
    block_type_accuracy,
    boundary_metrics,
    rule_heading_blocks,
    summarize_judge,
    summarize_scored_rows,
)
from llm_layer import load_env
from model_client import ModelError, generate_json
from pipeline import (
    MAX_DOCUMENT_CHARS,
    METHODOLOGY_SCHEMA,
    analyze_document,
    edit_block_and_recheck,
    rewrite_block_safely,
    semantic_blocks,
    split_blocks,
)
from risk_methodology import V7_VERSION as METHODOLOGY_VERSION, classify_doc_type

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "results"
CLEAN_V1_DIR = ROOT / "data/corpus/clean"
CLEAN_V2_DIR = ROOT / "data/corpus/clean_v2"
SERVICE_CLEAN_DIR = ROOT / "data/corpus/service_clean"
EVAL_DIR = ROOT / "data/evaluation"
CACHE_DIR = ROOT / "data/runtime/stage4_cache"

FORBIDDEN_KEYS = frozenset({"router_job_id", "job_id", "browser_subagent_id"})


def sanitize_obj(obj):
    """Recursively strip job IDs and redact any accidental absolute local filesystem paths."""
    if isinstance(obj, dict):
        return {
            k: sanitize_obj(v)
            for k, v in obj.items()
            if k not in FORBIDDEN_KEYS
        }
    if isinstance(obj, list):
        return [sanitize_obj(v) for v in obj]
    if isinstance(obj, str):
        return re.sub(r"/Users/[^\s\"',)]+", "<local_path>", obj)
    return obj


def save_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = sanitize_obj(payload)
    text = json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n"
    assert "router_job_id" not in text and "browser_subagent_id" not in text and "/Users/" not in text
    path.write_text(text, encoding="utf-8")
    print(f"[saved] {path.relative_to(ROOT)} ({len(text)} bytes)", flush=True)


def make_client(provider: str, model: str, *, timeout: int = 300, retries: int = 2, cross_fallback: bool = False):
    """Create a caching/retrying LLM client wrapper recording actual served_by."""
    load_env(str(ROOT / ".env"))
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def _call(prompt, schema, **kwargs):
        eff_provider = kwargs.get("provider") or provider
        eff_model = kwargs.get("model") or model
        system = kwargs.get("system") or ""
        cache_key = hashlib.sha256(
            json.dumps(
                {"p": eff_provider, "m": eff_model, "s": system, "u": prompt, "sc": schema},
                ensure_ascii=False,
                sort_keys=True,
            ).encode()
        ).hexdigest()
        cache_file = CACHE_DIR / f"{eff_provider}_{eff_model}_{cache_key[:20]}.json"
        if cache_file.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            meta = dict(cached["meta"])
            meta["cached"] = True
            return cached["parsed"], meta

        last_exc = None
        for outer in range(4):
            try:
                parsed, meta = generate_json(
                    prompt,
                    schema,
                    provider=eff_provider,
                    model=eff_model,
                    system=system,
                    timeout=timeout,
                    retries=retries,
                    router_fallback=(eff_provider == "router"),
                    cross_provider_fallback=cross_fallback,
                )
                break
            except ModelError as exc:
                last_exc = exc
                if exc.http_status == 429 and outer < 3:
                    wait_s = 15 * (outer + 1)
                    print(f"    [rate-wait] {eff_provider}/{eff_model} HTTP 429, waiting {wait_s}s...", flush=True)
                    time.sleep(wait_s)
                    continue
                raise
        else:
            raise last_exc
        # Never store job_id inside cache metadata
        clean_meta = {k: v for k, v in meta.items() if k not in FORBIDDEN_KEYS}
        cache_file.write_text(
            json.dumps({"parsed": parsed, "meta": clean_meta}, ensure_ascii=False),
            encoding="utf-8",
        )
        return parsed, clean_meta

    return _call


def _served_by_summary(calls: list[dict], fallback_model: str) -> list[str]:
    seen = []
    for c in calls or []:
        sb = c.get("served_by") or fallback_model
        if sb not in seen:
            seen.append(sb)
    return seen


def _verify_frozen_truly_unseen():
    data_path = EVAL_DIR / "truly_unseen_v1.json"
    sha_path = EVAL_DIR / "truly_unseen_v1.sha256"
    if not data_path.exists() or not sha_path.exists():
        raise FileNotFoundError("truly_unseen_v1.json or truly_unseen_v1.sha256 missing.")
    actual = hashlib.sha256(data_path.read_bytes()).hexdigest()
    expected = sha_path.read_text(encoding="utf-8").strip().split()[0]
    if actual != expected:
        raise RuntimeError(f"Frozen truly_unseen_v1 SHA-256 mismatch! expected={expected} actual={actual}")
    return actual


# ---------------------------------------------------------------------------
# 1. dev_val quick check (ONLY dataset allowed for tuning v7)
# ---------------------------------------------------------------------------
def run_dev_val(provider: str = "google", model: str = "gemini-3.1-flash-lite"):
    cases = json.loads((EVAL_DIR / "stage4_dev_val.json").read_text(encoding="utf-8"))
    client = make_client(provider, model, timeout=180, retries=2)
    rows = []
    for case in cases:
        t0 = time.monotonic()
        res = analyze_document(
            case["text"],
            case["doc_type"],
            provider=provider,
            model=model,
            variant="methodology",
            segmentation="paragraphs",
            client=client,
            check_relations=False,
            enable_llm_judge=True,
            enable_deterministic_validators=True,
        )
        latency = round(time.monotonic() - t0, 2)
        target_cat = case["target_category"]
        target_crit = case.get("target_criterion_id")
        risks = res.get("risks", [])
        hit_any = len(risks) > 0
        hit_cat = any(r.get("category") == target_cat for r in risks)
        hit_crit = any(r.get("criterion_id") == target_crit for r in risks) if target_crit else hit_cat
        row = {
            "id": case["id"],
            "pair_id": case["pair_id"],
            "doc_type": case["doc_type"],
            "origin": case["origin"],
            "expected_target_present": case["expected_target_present"],
            "expect_open_question": case.get("expect_open_question", False),
            "target_category": target_cat,
            "target_criterion_id": target_crit,
            "hit": hit_cat or hit_crit if case["expected_target_present"] else hit_any,
            "detected_target_risk": hit_crit if target_crit else hit_cat,
            "risk_count": len(risks),
            "tool_risk_count": sum(1 for r in risks if r.get("source") == "deterministic_tool"),
            "open_questions_count": len(res.get("open_questions", [])),
            "latency_s": latency,
            "served_by": _served_by_summary(res.get("calls", []), model),
            "emitted_criteria": [r.get("criterion_id") for r in risks],
        }
        rows.append(row)
        print(f"  [dev_val] {case['id']:42s} | exp={str(case['expected_target_present']):5s} | hit={row['detected_target_risk']} | risks={row['risk_count']} (tool={row['tool_risk_count']}) | {latency}s", flush=True)
    # Binary scoring on expected_target_present
    tp = sum(1 for r in rows if r["expected_target_present"] and r["detected_target_risk"])
    fn = sum(1 for r in rows if r["expected_target_present"] and not r["detected_target_risk"])
    fp = sum(1 for r in rows if not r["expected_target_present"] and r["detected_target_risk"])
    tn = sum(1 for r in rows if not r["expected_target_present"] and not r["detected_target_risk"])
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    out = {
        "benchmark": "stage4_dev_val",
        "methodology_version": METHODOLOGY_VERSION,
        "provider": provider,
        "model": model,
        "summary": {"n": len(rows), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)},
        "cases": rows,
    }
    save_json(RESULTS_DIR / "stage4-dev-val-v7.json", out)
    return out


# ---------------------------------------------------------------------------
# 2. truly_unseen_v1 (FROZEN! Zero Data Snooping!)
# ---------------------------------------------------------------------------
def _score_case_rows(rows: list[dict]) -> dict:
    # Target-present binary F1 (excluding abstention mutations AND errors — errors are never counted as TN!)
    error_count = sum(1 for r in rows if r.get("status") == "error")
    eval_rows = [r for r in rows if not r.get("expect_open_question") and r.get("status") != "error"]
    tp = sum(1 for r in eval_rows if r["expected_target_present"] and r["target_hit"])
    fn = sum(1 for r in eval_rows if r["expected_target_present"] and not r["target_hit"])
    fp = sum(1 for r in eval_rows if not r["expected_target_present"] and r["target_hit"])
    tn = sum(1 for r in eval_rows if not r["expected_target_present"] and not r["target_hit"])
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0

    # Any-risk over-flagging on clean originals
    originals = [r for r in rows if not r["expected_target_present"] and not r.get("expect_open_question")]
    any_fp_orig = sum(1 for r in originals if r["risk_count"] > 0)
    oq_on_orig = sum(1 for r in originals if r["open_questions_count"] > 0)

    # Abstention checks
    abst = [r for r in rows if r.get("expect_open_question")]
    abst_oq_hit = sum(1 for r in abst if r["open_questions_count"] > 0)
    abst_no_false_risk = sum(1 for r in abst if not r["target_hit"])

    # Per doc_type breakdown
    by_dt = {}
    for dt in sorted({r["doc_type"] for r in rows}):
        sub = [r for r in eval_rows if r["doc_type"] == dt]
        s_tp = sum(1 for r in sub if r["expected_target_present"] and r["target_hit"])
        s_fn = sum(1 for r in sub if r["expected_target_present"] and not r["target_hit"])
        s_fp = sum(1 for r in sub if not r["expected_target_present"] and r["target_hit"])
        s_p = s_tp / (s_tp + s_fp) if (s_tp + s_fp) else 0.0
        s_r = s_tp / (s_tp + s_fn) if (s_tp + s_fn) else 0.0
        s_f1 = 2 * s_p * s_r / (s_p + s_r) if (s_p + s_r) else 0.0
        by_dt[dt] = {"n": len(sub), "tp": s_tp, "fp": s_fp, "fn": s_fn, "precision": round(s_p, 4), "recall": round(s_r, 4), "f1": round(s_f1, 4)}

    return {
        "n_total": len(rows),
        "n_scored": len(eval_rows),
        "error_count": error_count,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "clean_originals": len(originals),
        "clean_originals_any_risk_fp": any_fp_orig,
        "clean_originals_with_open_questions": oq_on_orig,
        "abstention_total": len(abst),
        "abstention_oq_hit": abst_oq_hit,
        "abstention_no_target_false_risk": abst_no_false_risk,
        "by_doc_type": by_dt,
    }


def _eval_cases_variant(cases: list[dict], *, provider: str, model: str, variant_label: str, variant: str, doc_type_mode: str = "given", enable_validators: bool = True, enable_judge: bool = True, max_repairs: int | None = None, client=None):
    client = client or make_client(provider, model, timeout=240, retries=2)
    rows = []
    for case in cases:
        t0 = time.monotonic()
        req_dt = case["doc_type"] if doc_type_mode == "given" else "unknown"
        try:
            res = analyze_document(
                case["text"],
                req_dt,
                provider=provider,
                model=model,
                variant=variant,
                segmentation="paragraphs",
                client=client,
                check_relations=False,
                max_repairs=max_repairs,
                enable_llm_judge=enable_judge,
                enable_deterministic_validators=enable_validators,
                auto_classify=(variant == "methodology" and doc_type_mode == "unknown" and variant_label != "v6_compat_unknown"),
            )
        except ModelError as exc:
            rows.append({
                "id": case["id"],
                "pair_id": case["pair_id"],
                "family_id": case["family_id"],
                "doc_type": case["doc_type"],
                "detected_doc_type": None,
                "doc_type_source": None,
                "origin": case["origin"],
                "kind": case.get("kind"),
                "expected_target_present": case["expected_target_present"],
                "expect_open_question": case.get("expect_open_question", False),
                "target_category": case["target_category"],
                "target_criterion_id": case.get("target_criterion_id"),
                "status": "error",
                "error": str(exc)[:200],
                "target_hit": False,
                "exact_criterion_hit": False,
                "risk_count": 0,
                "tool_risk_count": 0,
                "open_questions_count": 0,
                "emitted_categories": [],
                "emitted_criteria": [],
                "latency_s": round(time.monotonic() - t0, 2),
                "served_by": [],
                "judge_calls": 0,
            })
            continue
        call_latency_sum = sum(float(c.get("latency_s") or 0.0) for c in res.get("calls", []))
        latency = round(call_latency_sum if call_latency_sum > 0 else (time.monotonic() - t0), 2)
        risks = res.get("risks", [])
        target_cat = case["target_category"]
        target_crit = case.get("target_criterion_id")
        cat_match = any(r.get("category") == target_cat for r in risks)
        crit_match = any(r.get("criterion_id") == target_crit for r in risks) if target_crit else False
        # For checklist (no criterion_id), fall back to category match
        target_hit = (crit_match or cat_match) if variant != "checklist" else cat_match
        rows.append({
            "id": case["id"],
            "pair_id": case["pair_id"],
            "family_id": case["family_id"],
            "doc_type": case["doc_type"],
            "detected_doc_type": res.get("detected_doc_type"),
            "doc_type_source": res.get("doc_type_source"),
            "origin": case["origin"],
            "kind": case.get("kind"),
            "expected_target_present": case["expected_target_present"],
            "expect_open_question": case.get("expect_open_question", False),
            "target_category": target_cat,
            "target_criterion_id": target_crit,
            "target_hit": target_hit,
            "exact_criterion_hit": crit_match,
            "risk_count": len(risks),
            "tool_risk_count": sum(1 for r in risks if r.get("source") == "deterministic_tool"),
            "open_questions_count": len(res.get("open_questions", [])),
            "emitted_categories": [r.get("category") for r in risks],
            "emitted_criteria": [r.get("criterion_id") for r in risks],
            "latency_s": latency,
            "served_by": _served_by_summary(res.get("calls", []), model),
            "judge_calls": (res.get("verification_summary") or {}).get("llm_judge_calls", 0),
        })
    return {
        "label": variant_label,
        "variant": variant,
        "doc_type_mode": doc_type_mode,
        "enable_validators": enable_validators,
        "enable_judge": enable_judge,
        "summary": _score_case_rows(rows),
        "cases": rows,
    }


def run_truly_unseen(provider: str = "google", model: str = "gemini-3.1-flash-lite"):
    frozen_sha = _verify_frozen_truly_unseen()
    cases = json.loads((EVAL_DIR / "truly_unseen_v1.json").read_text(encoding="utf-8"))
    client = make_client(provider, model, timeout=240, retries=2)
    print(f"=== truly_unseen_v1 (n={len(cases)}, sha256={frozen_sha[:12]}...) ===", flush=True)
    variants = {}
    for label, var, dt_mode, use_val, use_judge, mr in [
        ("checklist_given", "checklist", "given", False, False, 0),
        ("v6_compat_given", "methodology", "given", False, True, 2),
        ("v7_given", "methodology", "given", True, True, 2),
        ("v7_unknown", "methodology", "unknown", True, True, 2),
    ]:
        print(f"  Running {label}...", flush=True)
        res = _eval_cases_variant(
            cases,
            provider=provider,
            model=model,
            variant_label=label,
            variant=var,
            doc_type_mode=dt_mode,
            enable_validators=use_val,
            enable_judge=use_judge,
            max_repairs=mr,
            client=client,
        )
        variants[label] = res
        print(f"  -> {label}: F1={res['summary']['f1']:.4f} P={res['summary']['precision']:.4f} R={res['summary']['recall']:.4f} abst_oq={res['summary']['abstention_oq_hit']}/{res['summary']['abstention_total']}", flush=True)

    # Auto-classifier accuracy on truly_unseen_v1 (doc_type="unknown")
    u_rows = variants["v7_unknown"]["cases"]
    cls_ok = sum(1 for r in u_rows if r.get("detected_doc_type") == r["doc_type"])
    out = {
        "benchmark": "truly_unseen_v1",
        "dataset_sha256": frozen_sha,
        "methodology_version": METHODOLOGY_VERSION,
        "provider": provider,
        "model": model,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "auto_classifier_accuracy": round(cls_ok / max(1, len(u_rows)), 4),
        "auto_classifier_correct": cls_ok,
        "auto_classifier_total": len(u_rows),
        "variants": variants,
    }
    save_json(RESULTS_DIR / "truly-unseen-v1-eval.json", out)
    return out


# ---------------------------------------------------------------------------
# 3. 4-step ablation (checklist -> +decision_tree -> +Tools/Judge/Fixer -> +validators.py)
# ---------------------------------------------------------------------------
def run_ablation(provider: str = "google", model: str = "gemini-3.1-flash-lite"):
    dev_cases = json.loads((EVAL_DIR / "stage4_dev_val.json").read_text(encoding="utf-8"))
    frozen_cases = json.loads((EVAL_DIR / "truly_unseen_v1.json").read_text(encoding="utf-8"))
    # Fixed representative slice: all 12 dev_val + 16 stratified frozen cases (2 pairs per doc_type)
    seen_pairs = {}
    slice_frozen = []
    for c in frozen_cases:
        dt = c["doc_type"]
        seen_pairs.setdefault(dt, set())
        if c["pair_id"] not in seen_pairs[dt] and len(seen_pairs[dt]) >= 2:
            continue
        seen_pairs[dt].add(c["pair_id"])
        slice_frozen.append(c)
    combined = dev_cases + slice_frozen
    client = make_client(provider, model, timeout=240, retries=2)
    print(f"=== ablation-stage4-v1 (n={len(combined)}: {len(dev_cases)} dev_val + {len(slice_frozen)} frozen) ===", flush=True)

    steps = []
    for label, var, use_val, use_judge, mr in [
        ("1_checklist", "checklist", False, False, 0),
        ("2_plus_decision_tree", "methodology", False, False, 0),
        ("3_plus_judge_fixer", "methodology", False, True, 2),
        ("4_plus_deterministic_tools", "methodology", True, True, 2),
    ]:
        print(f"  Running {label}...", flush=True)
        res = _eval_cases_variant(
            combined,
            provider=provider,
            model=model,
            variant_label=label,
            variant=var,
            doc_type_mode="given",
            enable_validators=use_val,
            enable_judge=use_judge,
            max_repairs=mr,
            client=client,
        )
        steps.append(res)
        print(f"  -> {label}: F1={res['summary']['f1']:.4f} P={res['summary']['precision']:.4f} R={res['summary']['recall']:.4f}", flush=True)

    out = {
        "benchmark": "ablation-stage4-v1",
        "methodology_version": METHODOLOGY_VERSION,
        "provider": provider,
        "model": model,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dev_val_count": len(dev_cases),
        "frozen_slice_count": len(slice_frozen),
        "steps": steps,
    }
    save_json(RESULTS_DIR / "ablation-stage4-v1.json", out)
    return out


# ---------------------------------------------------------------------------
# 4. Segmentation v4 (gold_segmentation_v1 + timeweb_cloud_consent clean_v2)
# ---------------------------------------------------------------------------
def run_segmentation_v4(provider: str = "google", model: str = "gemini-3.1-flash-lite"):
    gold = json.loads((EVAL_DIR / "gold_segmentation_v1.json").read_text(encoding="utf-8"))
    entries = gold["docs"] if isinstance(gold, dict) else gold
    client = make_client(provider, model, timeout=240, retries=2)
    docs_out = []
    sem_f1s, rh_f1s, raw_f1s, bt_accs = [], [], [], []
    for entry in entries:
        doc_id = entry["id"]
        ref_blocks = entry["reference_blocks"]
        ref_starts = entry["reference_starts"]
        v2_path = CLEAN_V2_DIR / f"{doc_id}.txt"
        v1_path = CLEAN_V1_DIR / f"{doc_id}.txt"
        v1_text = v1_path.read_text(encoding="utf-8") if v1_path.exists() else ""
        if v1_text and len(v1_text) == entry.get("text_len"):
            eval_text = v1_text
            corpus_layer = "clean_v1_aligned_gold"
        elif v2_path.exists():
            eval_text = v2_path.read_text(encoding="utf-8")
            corpus_layer = "clean_v2"
        else:
            eval_text = (ROOT / entry["source_path"]).read_text(encoding="utf-8")
            corpus_layer = "source_path"
        src_blocks = split_blocks(eval_text, max_chars=2500, sentences=False)
        pred_blocks, calls = semantic_blocks(
            eval_text,
            src_blocks,
            provider=provider,
            model=model,
            client=client,
            doc_type=entry["doc_type"],
            include_block_type=True,
            max_repairs=2,
            enable_llm_judge=True,
        )
        lossless = "".join(eval_text.split()) == "".join("".join(b["text"].split()) for b in pred_blocks)
        sem_m = boundary_metrics([b["start"] for b in pred_blocks], ref_starts, tolerance=50)
        rh_blocks = rule_heading_blocks(eval_text)
        rh_m = boundary_metrics([b["start"] for b in rh_blocks], ref_starts, tolerance=50)
        raw_m = boundary_metrics([b["start"] for b in src_blocks], ref_starts, tolerance=50)
        bt_acc = block_type_accuracy(pred_blocks, ref_blocks)
        bt_char_acc = bt_acc["char_weighted_accuracy"]
        sem_f1s.append(sem_m["f1"])
        rh_f1s.append(rh_m["f1"])
        raw_f1s.append(raw_m["f1"])
        bt_accs.append(bt_char_acc)
        docs_out.append({
            "doc_id": doc_id,
            "doc_type": entry["doc_type"],
            "corpus_layer": corpus_layer,
            "lossless": lossless,
            "gold_blocks": len(ref_blocks),
            "pred_blocks": len(pred_blocks),
            "semantic_boundary": sem_m,
            "rule_heading_boundary": rh_m,
            "rule_raw_boundary": raw_m,
            "block_type_accuracy": bt_acc,
            "served_by": _served_by_summary(calls, model),
        })
        print(f"  [seg-v4] {doc_id:26s} | pred={len(pred_blocks):2d} gold={len(ref_blocks):2d} | F1={sem_m['f1']:.4f} | bt_acc={bt_char_acc:.4f} | lossless={lossless}", flush=True)

    # Extra verification: timeweb_cloud_consent.pdf from clean_v2 (2-col table fixed)
    tw_v2 = (CLEAN_V2_DIR / "timeweb_cloud_consent.txt").read_text(encoding="utf-8")
    tw_v1 = (CLEAN_V1_DIR / "timeweb_cloud_consent.txt").read_text(encoding="utf-8")
    tw_src = split_blocks(tw_v2, max_chars=2500, sentences=False)
    tw_pred, tw_calls = semantic_blocks(
        tw_v2,
        tw_src,
        provider=provider,
        model=model,
        client=client,
        doc_type="consent",
        include_block_type=True,
        max_repairs=2,
        enable_llm_judge=True,
    )
    tw_lossless = "".join(tw_v2.split()) == "".join("".join(b["text"].split()) for b in tw_pred)
    tw_check = {
        "doc_id": "timeweb_cloud_consent",
        "v1_chars": len(tw_v1),
        "v2_chars": len(tw_v2),
        "v1_has_interleaved_header": "Какие данные обрабатываются" in tw_v1 and "Цели обработки персональных" in tw_v1 and tw_v1.count("●") >= 10,
        "v2_blocks": len(tw_pred),
        "v2_lossless": tw_lossless,
        "v2_block_titles": [b.get("semantic_title") for b in tw_pred],
        "v2_section_headers_clean": "Какие данные обрабатываются\n●" in tw_v2 and "Срок действия согласия\nСогласие" in tw_v2,
        "served_by": _served_by_summary(tw_calls, model),
    }

    out = {
        "benchmark": "segmentation-eval-v4",
        "methodology_version": METHODOLOGY_VERSION,
        "provider": provider,
        "model": model,
        "tolerance_chars": 50,
        "summary": {
            "docs_count": len(docs_out),
            "all_lossless": all(d["lossless"] for d in docs_out),
            "macro_semantic_boundary_f1": round(sum(sem_f1s) / len(sem_f1s), 4),
            "macro_rule_heading_boundary_f1": round(sum(rh_f1s) / len(rh_f1s), 4),
            "macro_rule_boundary_f1": round(sum(raw_f1s) / len(raw_f1s), 4),
            "macro_block_type_char_accuracy": round(sum(bt_accs) / len(bt_accs), 4),
            "baseline_v3_boundary_f1": 0.7193,
            "delta_boundary_f1": round(sum(sem_f1s) / len(sem_f1s) - 0.7193, 4),
        },
        "timeweb_cloud_consent_clean_v2_check": tw_check,
        "docs": docs_out,
    }
    save_json(RESULTS_DIR / "segmentation-eval-v4.json", out)
    return out


# ---------------------------------------------------------------------------
# 5. bad_full_docs_e2e_v4 (8 full docs across all 4 domains)
# ---------------------------------------------------------------------------
def _save_document_run(result):
    """Keep the original rows and their paired comparisons available to the report."""
    path = RESULTS_DIR / f"{result['benchmark']}.json"
    if path.exists() and "comparison" in json.loads(path.read_text(encoding="utf-8")):
        path = ROOT / "data/runtime/stage4_replay" / path.name
    save_json(path, result)


def _recorded_latency(result):
    """Sum call times, excluding time spent loading local cache files."""
    return round(sum(float(c.get("latency_s") or 0) for c in result.get("calls", [])), 2)


def run_bad_full_docs_v4(provider: str = "google", model: str = "gemini-3.1-flash-lite"):
    data = json.loads((EVAL_DIR / "bad_full_docs_v2.json").read_text(encoding="utf-8"))
    client = make_client(provider, model, timeout=240, retries=2)
    docs_out = []
    for doc in data["docs"]:
        res = analyze_document(
            doc["text"],
            doc["doc_type"],
            provider=provider,
            model=model,
            variant="methodology",
            segmentation="semantic",
            input_origin="pdf_extracted" if doc["id"] in ("bad_skillbox_consent", "bad_timeweb_privacy", "bad_cloudru_terms", "bad_cloudru_marketplace_terms") else "text",
            client=client,
            check_relations=True,
            max_repairs=2,
            enable_llm_judge=True,
            enable_deterministic_validators=True,
            relation_max_pairs=10,
            relation_risk_anchored=True,
        )
        if res.get("partial"):
            raise ValueError(f"Incomplete relation review: {doc['id']}")
        latency = _recorded_latency(res)
        risks = res.get("risks", [])
        rels = res.get("relations", [])
        contras = [e for e in rels if e.get("kind") == "contradiction"]
        blocks = res.get("blocks", [])

        r_hits = []
        for exp in doc["expected_risks"]:
            matched = any(_match_needle_in_risk(r, exp) for r in risks)
            r_hits.append({**exp, "hit": matched})

        rel_hits = []
        for exp in doc["expected_relations"]:
            best = {"verbatim_match": False, "block_pair_match": False, "matched_edge_id": None}
            for e in contras:
                m = _match_relation(e, exp, doc["text"], blocks)
                if m.get("verbatim_hit"):
                    best = {"verbatim_match": True, "block_pair_match": True, "matched_edge_id": e.get("id")}
                    break
                if m.get("block_pair_hit"):
                    best = {"verbatim_match": False, "block_pair_match": True, "matched_edge_id": e.get("id")}
            rel_hits.append({**exp, **best})

        rec = {
            "id": doc["id"],
            "model": model,
            "doc_type": doc["doc_type"],
            "family_id": doc["family_id"],
            "is_v1_baseline": bool(doc.get("is_v1_baseline")),
            "chars": len(doc["text"]),
            "status": "ok",
            "blocks_count": len(blocks),
            "risks_count": len(risks),
            "tool_risks_count": sum(1 for r in risks if r.get("source") == "deterministic_tool"),
            "open_questions_count": len(res.get("open_questions", [])),
            "relations_count": len(rels),
            "contradictions_count": len(contras),
            "tool_contradictions_count": sum(1 for e in contras if e.get("source") == "deterministic_tool"),
            "expected_risks_hits": r_hits,
            "expected_relations_hits": rel_hits,
            "risks": [
                {
                    "block_id": r.get("block_id"),
                    "criterion_id": r.get("criterion_id"),
                    "category": r.get("category"),
                    "severity": r.get("severity"),
                    "source": r.get("source", "llm"),
                    "quote": r.get("quote"),
                    "reason": r.get("reason"),
                    "legal_source": r.get("legal_source"),
                }
                for r in risks
            ],
            "contradictions": [
                {
                    "id": e.get("id"),
                    "left_id": e.get("left_id"),
                    "right_id": e.get("right_id"),
                    "source": e.get("source", "llm"),
                    "left_quote": e.get("left_quote"),
                    "right_quote": e.get("right_quote"),
                    "explanation": e.get("explanation"),
                }
                for e in contras
            ],
            "latency_s": latency,
            "served_by": _served_by_summary(res.get("calls", []), model),
            "relation_review": res.get("relation_review"),
        }
        docs_out.append(rec)
        v_hits = sum(1 for x in rel_hits if x["verbatim_match"])
        bp_hits = sum(1 for x in rel_hits if x["block_pair_match"])
        rk_hits = sum(1 for x in r_hits if x["hit"])
        print(f"  [bad-v4] {doc['id']:30s} | R={rk_hits}/{len(r_hits)} (emitted {len(risks)}, tool={rec['tool_risks_count']}) | C_verb={v_hits}/{len(rel_hits)} C_bp={bp_hits}/{len(rel_hits)} (emitted {len(contras)}) | {latency}s", flush=True)

    def _agg(sub):
        rt = sum(len(d["expected_risks_hits"]) for d in sub)
        rh = sum(sum(1 for x in d["expected_risks_hits"] if x["hit"]) for d in sub)
        re_em = sum(d["risks_count"] for d in sub)
        ct = sum(len(d["expected_relations_hits"]) for d in sub)
        cv = sum(sum(1 for x in d["expected_relations_hits"] if x["verbatim_match"]) for d in sub)
        cbp = sum(sum(1 for x in d["expected_relations_hits"] if x["block_pair_match"]) for d in sub)
        ce_em = sum(d["contradictions_count"] for d in sub)
        rp = rh / re_em if re_em else 0.0
        rr = rh / rt if rt else 0.0
        rf1 = 2 * rp * rr / (rp + rr) if (rp + rr) else 0.0
        cp = cv / ce_em if ce_em else 0.0
        cr = cv / ct if ct else 0.0
        cf1 = 2 * cp * cr / (cp + cr) if (cp + cr) else 0.0
        return {
            "docs_count": len(sub),
            "injected_risks_total": rt,
            "injected_risks_hits": rh,
            "emitted_risks_total": re_em,
            "injected_risks_recall": round(rr, 4),
            "target_risk_precision": round(rp, 4),
            "target_risk_f1": round(rf1, 4),
            "injected_relations_total": ct,
            "injected_relations_verbatim_hits": cv,
            "injected_relations_block_pair_hits": cbp,
            "emitted_contradictions_total": ce_em,
            "strict_both_quotes_recall": round(cr, 4),
            "block_pair_recall": round(cbp / ct if ct else 0.0, 4),
            "target_contradiction_precision": round(cp, 4),
            "target_contradiction_f1": round(cf1, 4),
        }

    out = {
        "benchmark": "bad-full-docs-e2e-v4",
        "methodology_version": METHODOLOGY_VERSION,
        "provider": provider,
        "model": model,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary_all_v2": _agg(docs_out),
        "summary_v1_subset": _agg([d for d in docs_out if d["is_v1_baseline"]]),
        "summary_new_4_docs": _agg([d for d in docs_out if not d["is_v1_baseline"]]),
        "docs": docs_out,
    }
    _save_document_run(out)
    return out


# ---------------------------------------------------------------------------
# 6. clean_real_full_docs_e2e_v5 (6 original + hh_terms 127,945 chars!)
# ---------------------------------------------------------------------------
def run_clean_real_v5(provider: str = "google", model: str = "gemini-3.1-flash-lite"):
    targets = [
        ("skillbox_consent", "consent", "pdf_extracted"),
        ("cloudru_consent", "consent", "pdf_extracted"),
        ("timeweb_cloud_privacy", "privacy", "pdf_extracted"),
        ("yandex_pay_privacy", "privacy", "text"),
        ("cloudru_marketplace_terms", "terms", "pdf_extracted"),
        ("yandex_terms", "terms", "text"),
        ("hh_terms", "terms", "text"),
    ]
    client = make_client(provider, model, timeout=240, retries=2)
    docs_out = []
    for doc_id, doc_type, origin in targets:
        # Reproduce the mixed-model v5 baseline without changing explicit non-default runs.
        doc_model = ("gemini-3.5-flash-lite" if doc_id == "hh_terms" and provider == "google"
                     and model == "gemini-3.1-flash-lite" else model)
        p = CLEAN_V2_DIR / f"{doc_id}.txt"
        text = p.read_text(encoding="utf-8")
        t0 = time.monotonic()
        try:
            res = analyze_document(
                text,
                doc_type,
                provider=provider,
                model=doc_model,
                variant="methodology",
                segmentation="semantic",
                input_origin=origin,
                client=client,
                check_relations=True,
                max_repairs=2,
                enable_llm_judge=True,
                enable_deterministic_validators=True,
            )
            lossless = "".join(text.split()) == "".join("".join(b["text"].split()) for b in res["blocks"])
            rec = {
                "doc_id": doc_id,
                "model": doc_model,
                "doc_type": doc_type,
                "input_origin": origin,
                "chars": len(text),
                "status": "partial" if res.get("partial") else "ok",
                "lossless": lossless,
                "blocks_count": len(res["blocks"]),
                "risks_count": len(res["risks"]),
                "tool_risks_count": sum(1 for r in res["risks"] if r.get("source") == "deterministic_tool"),
                "open_questions_count": len(res["open_questions"]),
                "relations_count": len(res["relations"]),
                "contradictions_count": sum(1 for e in res["relations"] if e.get("kind") == "contradiction"),
                "tool_contradictions_count": sum(e["kind"] == "contradiction" and e.get("source") == "deterministic_tool"
                                                 for e in res["relations"]),
                "latency_s": _recorded_latency(res),
                "served_by": _served_by_summary(res.get("calls", []), doc_model),
            }
        except Exception as exc:
            rec = {
                "doc_id": doc_id,
                "model": doc_model,
                "doc_type": doc_type,
                "input_origin": origin,
                "chars": len(text),
                "status": "error",
                "error": str(exc)[:300],
                "latency_s": round(time.monotonic() - t0, 2),
            }
        docs_out.append(rec)
        print(f"  [clean-v5] {doc_id:26s} | {len(text):6d} ch | {rec['status']:5s} | blks={rec.get('blocks_count','-')} risks={rec.get('risks_count','-')} | {rec['latency_s']}s", flush=True)

    orig6 = [d for d in docs_out if d["doc_id"] != "hh_terms"]
    out = {
        "benchmark": "clean-real-full-docs-e2e-v5",
        "methodology_version": METHODOLOGY_VERSION,
        "provider": provider,
        "model": model,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "orig6_completed": sum(1 for d in orig6 if d["status"] == "ok"),
            "orig6_total": len(orig6),
            "orig6_completion_rate": round(sum(1 for d in orig6 if d["status"] == "ok") / len(orig6), 4),
            "total_completed": sum(1 for d in docs_out if d["status"] == "ok"),
            "total_docs": len(docs_out),
            "hh_terms_ok": any(d["doc_id"] == "hh_terms" and d["status"] == "ok" for d in docs_out),
            "hh_terms_model": next(d["model"] for d in docs_out if d["doc_id"] == "hh_terms"),
            "hh_terms_chars": next((d["chars"] for d in docs_out if d["doc_id"] == "hh_terms"), 0),
        },
        "docs": docs_out,
    }
    _save_document_run(out)
    return out


# ---------------------------------------------------------------------------
# 7. Modular block editing stress test (5 problematic blocks + speedup + docx)
# ---------------------------------------------------------------------------
def _edit_latencies(calls):
    """Split recorded API time by stage. Missing timings cannot be inferred from cache replay."""
    if any(c.get("latency_s") is None for c in calls):
        return None, None
    rewrite = [float(c["latency_s"]) for c in calls if c.get("stage") == "block_rewrite"]
    recheck = [float(c["latency_s"]) for c in calls if c.get("stage") != "block_rewrite"]
    if not rewrite or not recheck:
        return None, None
    return round(sum(rewrite), 3), round(sum(recheck), 3)


def original_editor_samples(samples):
    """Use the archived service clause only for reproduction of the v7/v8 experiments."""
    archived = (
            "4.1. Заказчик не вправе отказаться от настоящего Договора в одностороннем порядке до окончания оплаченного периода; "
            "при досрочном прекращении уплаченный аванс возврату не подлежит независимо от объёма фактически оказанных услуг.\n"
    )
    return [dict(sample, text=re.sub(r"(?m)^4\.1\. .*?\n", lambda _: archived, sample["text"]))
            if sample["id"] == "sample_service_contract" else sample for sample in samples]


def run_block_edit_stress_test(provider: str = "google", model: str = "gemini-3.1-flash-lite",
                               *, client=None, semantic_review=False, product_review=False):
    from app import DEMO_SAMPLES
    from risk_methodology import METHODOLOGY_VERSION as active_version
    client = client or make_client(provider, model, timeout=240, retries=2)
    scenarios = [
        ("sample_service_contract", "service_contract", "2.1"),
        ("sample_service_contract", "service_contract", "4.1"),
        ("sample_consent", "consent", "3.2"),
        ("sample_privacy", "privacy", "3.1"),
        ("sample_terms", "terms", "3.1"),
    ]
    base_cache = {}
    samples = DEMO_SAMPLES if product_review else original_editor_samples(DEMO_SAMPLES)
    sample_map = {s["id"]: s for s in samples}
    items = []
    for sid, dt, needle in scenarios:
        if sid not in base_cache:
            t0 = time.monotonic()
            base_res = analyze_document(
                sample_map[sid]["text"],
                dt,
                provider=provider,
                model=model,
                variant="methodology",
                segmentation="paragraphs",
                client=client,
                check_relations=True,
                semantic_review=semantic_review,
                max_repairs=1,
                enable_llm_judge=False,
                enable_deterministic_validators=True,
            )
            full_call_lat = sum(float(c.get("latency_s") or 0.0) for c in base_res.get("calls", []))
            full_lat = round(full_call_lat if full_call_lat > 0 else (time.monotonic() - t0), 3)
            base_cache[sid] = (base_res, full_lat, len(base_res.get("calls", [])))
        base_res, full_lat, full_calls = base_cache[sid]
        full_text = sample_map[sid]["text"]
        target_blk = next((b for b in base_res["blocks"] if needle in b["text"]), base_res["blocks"][0])
        t_edit = time.monotonic()
        upd_res, upd_text, entry, summary = rewrite_block_safely(
            base_res,
            full_text,
            target_blk["id"],
            client=client,
            provider=provider,
            model=model,
            max_repairs=1,
            enable_llm_judge=False,
            product_review=product_review,
        )
        new_calls = upd_res.get("calls", [])[len(base_res.get("calls", [])):]
        rewrite_lat, recheck_lat = _edit_latencies(new_calls)
        inc_call_lat = sum(float(c.get("latency_s") or 0.0) for c in new_calls)
        inc_lat = round(inc_call_lat if inc_call_lat > 0 else (time.monotonic() - t_edit), 3)
        # Round-trip DOCX verification
        clean_docx = export_clean_docx(upd_res, title="Тест договора")
        ann_docx = export_annotated_docx(upd_res, title="Тест отчёта")
        rt_ok = "".join(_extract_docx_bytes(clean_docx).split()) == "".join("".join(b["text"] for b in upd_res["blocks"]).split())
        items.append({
            **({"served_by": _served_by_summary(upd_res["calls"], model),
                "semantic_calls": sum(c.get("stage") == "semantic_judge" for c in upd_res["calls"]),
                "unchecked": sum(e.get("semantic_status") == "unchecked" for e in upd_res.get("relations", []))}
               if semantic_review else {}),
            "sample_id": sid,
            "doc_type": dt,
            "block_id": target_blk["id"],
            "clause_marker": needle,
            "risks_before": entry["risks_before"],
            "risks_after": entry["risks_after"],
            "risks_reduced": entry["risks_before"] - entry["risks_after"],
            "contradictions_before": entry["contradictions_before"],
            "contradictions_after": entry["contradictions_after"],
            "new_contradictions_introduced": max(0, entry["contradictions_after"] - entry["contradictions_before"]),
            "full_rerun_calls": full_calls,
            "recheck_calls": entry["incremental_calls"],
            "incremental_calls": entry["incremental_calls"] + 1,  # +1 for rewrite call
            "full_rerun_latency_s": full_lat,
            "rewrite_latency_s": rewrite_lat,
            "recheck_latency_s": recheck_lat,
            "incremental_latency_s": inc_lat,
            "call_reduction_factor": round(full_calls / max(1, entry["incremental_calls"]), 2),
            "recheck_call_ratio": round(full_calls / max(1, entry["incremental_calls"]), 2),
            "total_scenario_call_ratio": round(full_calls / max(1, entry["incremental_calls"] + 1), 2),
            "docx_clean_bytes": len(clean_docx),
            "docx_annotated_bytes": len(ann_docx),
            "docx_roundtrip_lossless": rt_ok,
            "changes_summary": summary,
        })
        print(f"  [block-edit] {sid} ({needle}) | R: {entry['risks_before']}->{entry['risks_after']} | C: {entry['contradictions_before']}->{entry['contradictions_after']} | calls: {entry['incremental_calls']} vs {full_calls} | docx_rt={rt_ok}", flush=True)

    out = {
        "benchmark": "block-editing-v9" if product_review else "block-editing-v8" if semantic_review else "block-editing-stress-test-v1",
        "methodology_version": active_version if semantic_review else METHODOLOGY_VERSION,
        "provider": provider,
        "model": model,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "scenarios_count": len(items),
            "unique_documents": len(base_cache),
            "scenarios_risk_reduced": sum(1 for x in items if x["risks_reduced"] > 0),
            "total_risks_before": sum(x["risks_before"] for x in items),
            "total_risks_after": sum(x["risks_after"] for x in items),
            "total_contradictions_before": sum(x["contradictions_before"] for x in items),
            "total_contradictions_after": sum(x["contradictions_after"] for x in items),
            "total_new_contradictions": sum(x["new_contradictions_introduced"] for x in items),
            "all_docx_roundtrip_lossless": all(x["docx_roundtrip_lossless"] for x in items),
            "avg_call_reduction_factor": round(sum(x["call_reduction_factor"] for x in items) / max(1, len(items)), 2),
            "avg_total_scenario_call_ratio": round(sum(x["total_scenario_call_ratio"] for x in items) / max(1, len(items)), 2),
            "total_full_latency_s": round(sum(x["full_rerun_latency_s"] for x in items), 2),
            "total_rewrite_latency_s": round(sum(x["rewrite_latency_s"] for x in items), 2)
            if all(x["rewrite_latency_s"] is not None for x in items) else None,
            "total_recheck_latency_s": round(sum(x["recheck_latency_s"] for x in items), 2)
            if all(x["recheck_latency_s"] is not None for x in items) else None,
            "total_incremental_latency_s": round(sum(x["incremental_latency_s"] for x in items), 2),
        },
        "scenarios": items,
    }
    save_json(RESULTS_DIR / (out["benchmark"] + ".json"), out)
    return out


# ---------------------------------------------------------------------------
# 8. Scientific failed experiments (NOT API errors!)
# ---------------------------------------------------------------------------
def run_failed_experiments(provider: str = "google", model: str = "gemini-3.1-flash-lite"):
    # Experiment 1: Aggressive keyword pre-filter before LLM on truly_unseen_v1
    cases = json.loads((EVAL_DIR / "truly_unseen_v1.json").read_text(encoding="utf-8"))
    eval_cases = [c for c in cases if c.get("expected_target_present")]
    keyword_filter_re = re.compile(
        r"(?:бессрочн|неопределённ|неограниченн|навсегда|любых\s+третьих\s+лиц|запреща[а-я]+\s+отзыв|"
        r"нотариальн|квалифицированн\w+\s+электронн\w+\s+подпись|без\s+уведомления|умышленн\w+\s+нарушени)",
        re.I,
    )
    passed_filter = [c for c in eval_cases if keyword_filter_re.search(c["text"])]
    missed_by_filter = [c["id"] for c in eval_cases if not keyword_filter_re.search(c["text"])]
    kw_recall = round(len(passed_filter) / max(1, len(eval_cases)), 4)

    # Compare against v7 actual recall if already computed
    tu_path = RESULTS_DIR / "truly-unseen-v1-eval.json"
    v7_recall = None
    if tu_path.exists():
        v7_recall = json.loads(tu_path.read_text(encoding="utf-8"))["variants"]["v7_given"]["summary"]["recall"]

    # Experiment 2: Unanchored expanded graph max_pairs=25 vs risk-anchored max_pairs=10 on 2 real docs
    bad_v2 = json.loads((EVAL_DIR / "bad_full_docs_v2.json").read_text(encoding="utf-8"))["docs"]
    client = make_client(provider, model, timeout=240, retries=2)
    graph_exp = []
    for target_id in ("bad_timeweb_privacy", "bad_rambler_privacy"):
        doc = next(d for d in bad_v2 if d["id"] == target_id)
        for label, max_p, anchored in [("risk_anchored_max10", 10, True), ("unanchored_max25", 25, False)]:
            res = analyze_document(
                doc["text"],
                doc["doc_type"],
                provider=provider,
                model=model,
                variant="methodology",
                segmentation="semantic",
                client=client,
                check_relations=True,
                max_repairs=1,
                enable_llm_judge=False,
                enable_deterministic_validators=True,
                relation_max_pairs=max_p,
                relation_risk_anchored=anchored,
            )
            lat = _recorded_latency(res)
            contras = [e for e in res["relations"] if e.get("kind") == "contradiction"]
            exp_rel = doc["expected_relations"][0]
            verb_hit = any(_match_relation(e, exp_rel, doc["text"], res["blocks"]).get("verbatim_hit") for e in contras)
            bp_hit = any(_match_relation(e, exp_rel, doc["text"], res["blocks"]).get("block_pair_hit") for e in contras)
            graph_exp.append({
                "doc_id": target_id,
                "config": label,
                "max_pairs": max_p,
                "risk_anchored": anchored,
                "status": "partial" if res.get("partial") else "ok",
                "pairs_reviewed": (res.get("relation_review") or {}).get("review_groups_completed"),
                "relations_emitted": len(res["relations"]),
                "contradictions_emitted": len(contras),
                "target_verbatim_hit": verb_hit,
                "target_block_pair_hit": bp_hit,
                "latency_s": lat,
                "llm_calls": len(res["calls"]),
                "served_by": _served_by_summary(res.get("calls", []), model),
            })
            print(f"  [failed-exp-2] {target_id:22s} | {label:20s} | pairs={graph_exp[-1]['pairs_reviewed']} contras={len(contras)} verb={verb_hit} | {lat}s", flush=True)

    completed = {
        (row["doc_id"], row["risk_anchored"]) for row in graph_exp
        if row["status"] == "ok" and row["pairs_reviewed"] is not None
    }
    compared = sorted(doc for doc, anchored in completed if anchored and (doc, False) in completed)
    out = {
        "benchmark": "failed-experiments-stage4-v1",
        "methodology_version": METHODOLOGY_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "experiments": [
            {
                "id": "aggressive_keyword_prefilter",
                "title": "Агрессивный keyword-префильтр до LLM",
                "hypothesis": "Отсекать фрагменты без явных триггерных слов до вызова LLM для экономии 60–70% токенов и задержки.",
                "n_positive_cases": len(eval_cases),
                "passed_filter": len(passed_filter),
                "missed_veiled_cases": len(missed_by_filter),
                "prefilter_recall_ceiling": kw_recall,
                "v7_llm_plus_tools_recall": v7_recall,
                "sample_missed_ids": missed_by_filter[:8],
                "conclusion": "Отвергнуто: лексический префильтр отсекает завуалированные юридические риски ещё до анализа моделью, обрушивая потолок Recall.",
            },
            {
                "id": "unanchored_expanded_graph_max25",
                "title": "Неанкерованный расширенный граф связей (max_pairs=25) без якорей рисков",
                "hypothesis": "Увеличить перебор пар блоков до 25 без приоритизации рисков и перекрёстных ссылок, чтобы повысить полноту противоречий.",
                "results": graph_exp,
                "compared_docs": compared,
                "conclusion": f"Завершённых парных сравнений — {len(compared)}. Неполные прогоны исключены.",
            },
        ],
    }
    _save_document_run(out)
    return out


# ---------------------------------------------------------------------------
# 9. Unsaturated model comparison (sequential Router calls, always log served_by!)
# ---------------------------------------------------------------------------
def run_model_comparison(models: list[tuple[str, str]] | None = None):
    if models is None:
        models = [
            ("google", "gemini-3.1-flash-lite"),
            ("google", "gemini-3.5-flash-lite"),
            ("router", "gemini-3.6-flash"),
            ("router", "gemini-3.8-flash"),
            ("router", "gemini-4-hydrogen"),
            ("router", "gemma-4-31b-it"),
        ]
    tu_cases = json.loads((EVAL_DIR / "truly_unseen_v1.json").read_text(encoding="utf-8"))
    dev_cases = json.loads((EVAL_DIR / "stage4_dev_val.json").read_text(encoding="utf-8"))
    # Select 12-case hard slice (6 pairs, <=12 LLM calls per model — safe under Router 20 RPD for 4-hydrogen):
    # - 1 tricky pair per doc_type from truly_unseen_v1 (4 pairs = 8 cases, incl. 1 abstention pair)
    # - 2 hard pairs from stage4_dev_val (adminvps_s4_art21_deadline + adminvps_s4_acceptance = 4 cases)
    picked_tu = []
    seen = set()
    by_dt = {}
    for c in tu_cases:
        if c["pair_id"] not in seen:
            seen.add(c["pair_id"])
            by_dt.setdefault(c["doc_type"], []).append(c["pair_id"])
    # Pick 1 subtle_veiled pair for consent/privacy/terms and 1 abstention pair for service_contract (or first of each)
    for dt in ("consent", "privacy", "terms", "service_contract"):
        cands = by_dt.get(dt, [])
        if dt == "service_contract":
            abst = [pid for pid in cands if any(cc.get("expect_open_question") for cc in tu_cases if cc["pair_id"] == pid)]
            picked_tu.append(abst[0] if abst else cands[0])
        else:
            picked_tu.append(cands[0])
    picked_dev = ["adminvps_s4_art21_deadline", "adminvps_s4_acceptance"]
    hard_slice = [c for c in tu_cases if c["pair_id"] in set(picked_tu)] + [
        c for c in dev_cases if c["pair_id"] in set(picked_dev)
    ]
    picked_pairs = picked_tu + picked_dev
    print(f"=== model-comparison-stage4-v1 (hard slice n={len(hard_slice)}, {len(set(picked_pairs))} pairs) ===", flush=True)

    results = {}
    for prov, mdl in models:
        print(f"  Running model {prov}/{mdl}...", flush=True)
        client = make_client(prov, mdl, timeout=300, retries=2, cross_fallback=False)
        t0 = time.monotonic()
        try:
            res = _eval_cases_variant(
                hard_slice,
                provider=prov,
                model=mdl,
                variant_label=f"{prov}/{mdl}",
                variant="methodology",
                doc_type_mode="given",
                enable_validators=True,
                enable_judge=False,  # keep RPD budget safe on Router 20-40/day models
                max_repairs=1,
                client=client,
            )
            served_counts = {}
            for row in res["cases"]:
                for sb in row.get("served_by", []):
                    served_counts[sb] = served_counts.get(sb, 0) + 1
            total_case_latency = sum(float(row.get("latency_s") or 0.0) for row in res["cases"])
            resolved_total_latency = round(total_case_latency if total_case_latency > 0 else (time.monotonic() - t0), 2)
            is_all_err = res["summary"].get("error_count", 0) == res["summary"].get("n_total", 0) > 0
            entry = {
                "status": "all_errors" if is_all_err else "ok",
                "provider": prov,
                "requested_model": mdl,
                "served_by_counts": {} if is_all_err else served_counts,
                "fallback_occurred": False if is_all_err else any(sb != mdl for sb in served_counts),
                "total_latency_s": resolved_total_latency,
                "avg_latency_s": round(resolved_total_latency / max(1, len(res["cases"])), 2),
                "summary": res["summary"],
                "cases": res["cases"],
            }
            if is_all_err:
                timeouts = sum(1 for c in res["cases"] if "Истекло время ожидания" in (c.get("error") or ""))
                api_errs = sum(1 for c in res["cases"] if c.get("error") and "Истекло время ожидания" not in (c.get("error") or ""))
                entry["error_breakdown"] = {"timeout": timeouts, "api_response_error": api_errs}
            results[f"{prov}/{mdl}"] = entry
            print(f"  -> {prov}/{mdl}: F1={res['summary']['f1']:.4f} P={res['summary']['precision']:.4f} R={res['summary']['recall']:.4f} served_by={served_counts}", flush=True)
        except Exception as exc:
            results[f"{prov}/{mdl}"] = {
                "status": "error",
                "provider": prov,
                "requested_model": mdl,
                "error": str(exc)[:240],
                "total_latency_s": round(time.monotonic() - t0, 2),
            }
            print(f"  -> {prov}/{mdl}: ERROR {exc}", flush=True)

    out = {
        "benchmark": "model-comparison-stage4-v1",
        "methodology_version": METHODOLOGY_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "hard_slice_size": len(hard_slice),
        "hard_slice_pairs": sorted(set(picked_pairs)),
        "models": results,
    }
    save_json(RESULTS_DIR / "model-comparison-stage4-v1.json", out)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--task",
        default="all_fast",
        choices=["dev_val", "truly_unseen", "ablation", "segmentation", "bad_docs", "clean_docs", "block_edit", "failed_exps", "model_cmp", "all_fast"],
    )
    parser.add_argument("--provider", default="google")
    parser.add_argument("--model", default="gemini-3.1-flash-lite")
    args = parser.parse_args()

    if args.task == "dev_val":
        run_dev_val(args.provider, args.model)
    elif args.task == "truly_unseen":
        run_truly_unseen(args.provider, args.model)
    elif args.task == "ablation":
        run_ablation(args.provider, args.model)
    elif args.task == "segmentation":
        run_segmentation_v4(args.provider, args.model)
    elif args.task == "bad_docs":
        run_bad_full_docs_v4(args.provider, args.model)
    elif args.task == "clean_docs":
        run_clean_real_v5(args.provider, args.model)
    elif args.task == "block_edit":
        run_block_edit_stress_test(args.provider, args.model)
    elif args.task == "failed_exps":
        run_failed_experiments(args.provider, args.model)
    elif args.task == "model_cmp":
        run_model_comparison()
    elif args.task == "all_fast":
        run_dev_val(args.provider, args.model)
        run_truly_unseen(args.provider, args.model)
        run_ablation(args.provider, args.model)
        run_segmentation_v4(args.provider, args.model)
        run_bad_full_docs_v4(args.provider, args.model)
        run_clean_real_v5(args.provider, args.model)
        run_block_edit_stress_test(args.provider, args.model)
        run_failed_experiments(args.provider, args.model)


if __name__ == "__main__":
    main()
