"""Run the same annotated synthetic pairs against two prompts on a fixed model."""
import argparse
from datetime import datetime, timezone
from functools import partial
import hashlib
import json
from pathlib import Path

from scripts.evaluate import score_end_to_end
from model_client import ModelError, generate_json
from pipeline import CATEGORIES, analyze_document

ROOT = Path(__file__).resolve().parents[1]
PAIRS = ROOT / "data/evaluation/methodology_pairs.json"
VARIANTS = ("checklist", "methodology")


def load_cases():
    pairs = json.loads(PAIRS.read_text(encoding="utf-8"))
    seen = set()
    for pair in pairs:
        pair_id = pair["id"]
        if pair_id in seen or pair["category"] not in CATEGORIES:
            raise ValueError(f"Повтор пары или неизвестная категория: {pair_id}")
        if pair["control"] == pair["mutation"]:
            raise ValueError(f"Контроль и мутация совпадают: {pair_id}")
        seen.add(pair_id)
        for variant in ("control", "mutation"):
            before, clause, after = pair["before"], pair[variant], pair["after"]
            clause_start = len(before) + 2
            start = clause_start + len("2. ") if clause.startswith("2. ") else clause_start
            end = clause_start + len(clause)
            yield {
                "id": f"{pair_id}_{variant}",
                "pair_id": pair_id,
                "doc_type": pair["doc_type"],
                "target_category": pair["category"],
                "expected_target_present": variant == "mutation",
                "target_start": start,
                "target_end": end,
                "reference_starts": [0, clause_start, end + 2],
                "text": "\n\n".join((before, clause, after)),
            }


def summarize(records):
    counts = {}
    for variant in VARIANTS:
        rows = [row for row in records if row["variant"] == variant]
        measured = [row for row in rows if row["ok"]]
        counts[variant] = {
            "assigned": len(rows),
            "valid_responses": len(measured),
            "localized_hits": sum(row["expected_target_present"] and row["target_found"] for row in measured),
            "clean_controls": sum(not row["expected_target_present"] and row["matches_expected"] for row in measured),
            "missed_mutations": sum(row["expected_target_present"] and not row["target_found"] for row in measured),
            "flagged_controls": sum(not row["expected_target_present"] and not row["matches_expected"] for row in measured),
            "technical_failures": len(rows) - len(measured),
            "repair_attempts_total": sum((row.get("verification_summary") or {}).get("repair_attempts", 0) for row in measured),
            "open_questions_total": sum(len(row.get("open_questions", [])) for row in measured),
            "non_target_findings_total": sum(len(row.get("non_target_findings", [])) for row in measured),
        }
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--provider", choices=("router", "google"), default="router")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--cases", type=Path, help="Use prepared source-derived cases from build_benchmark.py.")
    parser.add_argument("--pairs", type=int, help="Limit the number of complete pairs for a pilot.")
    args = parser.parse_args()
    if args.timeout <= 0 or (args.pairs is not None and args.pairs <= 0):
        parser.error("Таймаут и число пар должны быть положительными.")
    if args.output.exists():
        parser.error("Выберите новое имя файла.")
    cases = json.loads(args.cases.read_text(encoding="utf-8")) if args.cases else list(load_cases())
    if args.pairs is not None:
        cases = cases[: 2 * args.pairs]
    paths = (args.cases or PAIRS, ROOT / "pipeline.py", ROOT / "risk_methodology.py", ROOT / "model_client.py", ROOT / "scripts/evaluate.py", Path(__file__))
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": args.cases.stem if args.cases else "methodology-synthetic-pairs-v1",
        "annotation": "One scored pattern per case. Author labels; no legal compliance labels.",
        "model": args.model,
        "provider": args.provider,
        "segmentation": "paragraphs",
        "automatic_fallback": False,
        "timeout_seconds": args.timeout,
        "fingerprints": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths},
        "records": [],
    }
    client = partial(generate_json, timeout=args.timeout, retries=2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    partial_path = ROOT / "results/private" / f"{args.output.stem}.partial.json"
    partial_path.parent.mkdir(parents=True, exist_ok=True)
    for index, case in enumerate(cases):
        variants = VARIANTS if index % 2 == 0 else reversed(VARIANTS)
        for variant in variants:
            record = {key: value for key, value in case.items() if key not in {"text", "reference_starts"}}
            record["variant"] = variant
            try:
                result = analyze_document(case["text"], case["doc_type"], model=args.model,
                                          provider=args.provider, variant=variant, segmentation="paragraphs",
                                          input_origin=case.get("input_origin", "text"), client=client)
                record["served_by"] = sorted({call["served_by"] for call in result["calls"]})
                record["verification_summary"] = result.get("verification_summary")
                record["open_questions"] = [
                    {k: q[k] for k in ("block_id", "criterion_id", "category", "quote", "missing_fact")}
                    for q in result.get("open_questions", [])
                ]
                target_cat = case["target_category"]
                record["target_findings"] = [
                    {k: r.get(k) for k in ("block_id", "criterion_id", "category", "quote", "quote_start", "quote_end", "reason")}
                    for r in result["risks"] if r["category"] == target_cat
                ]
                record["non_target_findings"] = [
                    {k: r.get(k) for k in ("block_id", "criterion_id", "category", "quote", "reason")}
                    for r in result["risks"] if r["category"] != target_cat
                ]
                record.update(score_end_to_end(case, result))
            except ModelError as exc:
                record.update(score_end_to_end(case, None), error=str(exc))
            report["records"].append(record)
            partial_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(case["id"], variant, record["outcome"], flush=True)
    report["summary"] = summarize(report["records"])
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
