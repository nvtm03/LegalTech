"""Run full 4-stage pipeline (semantic + methodology-v3 + Fixer + relations) on complete real unseen documents."""
import argparse
from datetime import datetime, timezone
from functools import partial
import hashlib
import json
from pathlib import Path

from model_client import ModelError, generate_json
from pipeline import analyze_document, split_blocks

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_FULL_DOCS = [
    {"id": "rostelecom_hr_consent", "doc_type": "consent", "family_id": "rostelecom", "input_origin": "text"},
    {"id": "timeweb_cloud_consent", "doc_type": "consent", "family_id": "timeweb_cloud", "input_origin": "pdf_extracted"},
    {"id": "timeweb_cloud_privacy", "doc_type": "privacy", "family_id": "timeweb_cloud", "input_origin": "pdf_extracted"},
    {"id": "yandex_pay_privacy", "doc_type": "privacy", "family_id": "yandex", "input_origin": "text"},
    {"id": "yandex_terms", "doc_type": "terms", "family_id": "yandex", "input_origin": "text"},
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--provider", choices=("router", "google"), default="router")
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--variant", choices=("methodology", "checklist"), default="methodology")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Выберите новое имя результата: файл уже существует.")

    client = partial(generate_json, timeout=args.timeout, retries=2)
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "heldout-full-real-docs-v1",
        "families": sorted({d["family_id"] for d in DEFAULT_FULL_DOCS}),
        "model": args.model,
        "provider": args.provider,
        "variant": args.variant,
        "segmentation": "semantic",
        "check_relations": True,
        "annotation": "Unmodified public documents from unseen families; model outputs require legal expert review.",
        "fingerprints": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ("pipeline.py", "risk_methodology.py", "model_client.py", "scripts/evaluate_full_docs.py")
        },
        "records": [],
    }
    private_dir = ROOT / "results/private" / args.output.stem
    private_dir.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    for spec in DEFAULT_FULL_DOCS:
        raw_path = ROOT / "data/corpus/raw" / f"{spec['id']}.txt"
        text = raw_path.read_text(encoding="utf-8")
        paragraph_spans = split_blocks(
            text,
            max_chars=1000 if args.model.startswith("gemma") else 3500,
            sentences=True,
        )
        record = {
            **spec,
            "characters": len(text),
            "source_text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "raw_sentence_spans": len(paragraph_spans),
        }
        try:
            res = analyze_document(
                text,
                spec["doc_type"],
                provider=args.provider,
                model=args.model,
                variant=args.variant,
                segmentation="semantic",
                input_origin=spec["input_origin"],
                client=client,
                check_relations=True,
            )
            (private_dir / f"{spec['id']}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            # Deterministic lossless character-coverage check across semantic blocks:
            covered_nonws = "".join("".join(b["text"].split()) for b in res["blocks"])
            lossless_coverage = covered_nonws == "".join(text.split())
            record.update(
                ok=True,
                served_by=sorted({c.get("served_by") for c in res["calls"]}),
                semantic_blocks=len(res["blocks"]),
                compression_ratio=round(len(paragraph_spans) / max(1, len(res["blocks"])), 2),
                lossless_coverage=lossless_coverage,
                calls_count=len(res["calls"]),
                total_latency_s=round(sum(c.get("latency_s", 0) for c in res["calls"]), 2),
                verification_summary=res.get("verification_summary"),
                risks_count=len(res["risks"]),
                risk_categories=sorted({r["category"] for r in res["risks"]}),
                risks=[
                    {
                        "block_id": r["block_id"],
                        "criterion_id": r.get("criterion_id"),
                        "category": r["category"],
                        "severity": r["severity"],
                        "quote_match": r.get("quote_match"),
                        "quote": r["quote"],
                        "reason": r["reason"],
                        "context_status": r.get("context_status"),
                    }
                    for r in res["risks"]
                ],
                open_questions_count=len(res.get("open_questions", [])),
                open_questions=[
                    {
                        "block_id": q["block_id"],
                        "criterion_id": q.get("criterion_id"),
                        "category": q["category"],
                        "quote": q["quote"],
                        "missing_fact": q["missing_fact"],
                    }
                    for q in res.get("open_questions", [])
                ],
                relations_count=len(res.get("relations", [])),
                relation_review=res.get("relation_review"),
                relations=[
                    {
                        "id": e["id"],
                        "left_id": e["left_id"],
                        "right_id": e["right_id"],
                        "kind": e["kind"],
                        "explanation": e["explanation"],
                    }
                    for e in res.get("relations", [])
                ],
                partial=res.get("partial", False),
            )
            print(
                f"{spec['id']}: ok blocks={len(res['blocks'])} risks={len(res['risks'])} open_q={len(res.get('open_questions', []))} rel={len(res.get('relations', []))} latency={record['total_latency_s']}s",
                flush=True,
            )
        except ModelError as exc:
            record.update(ok=False, error=str(exc), retry_action=exc.retry_action)
            print(f"{spec['id']}: FAIL {exc}", flush=True)
        report["records"].append(record)
        (private_dir / "_partial_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    ok_rows = [r for r in report["records"] if r["ok"]]
    report["summary"] = {
        "documents_total": len(report["records"]),
        "documents_succeeded": len(ok_rows),
        "technical_failures": len(report["records"]) - len(ok_rows),
        "lossless_coverage_all": all(r.get("lossless_coverage") for r in ok_rows),
        "total_semantic_blocks": sum(r.get("semantic_blocks", 0) for r in ok_rows),
        "total_risks": sum(r.get("risks_count", 0) for r in ok_rows),
        "total_open_questions": sum(r.get("open_questions_count", 0) for r in ok_rows),
        "total_relations": sum(r.get("relations_count", 0) for r in ok_rows),
        "total_repairs": sum((r.get("verification_summary") or {}).get("repair_attempts", 0) for r in ok_rows),
    }
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
