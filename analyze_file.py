"""Run the same pipeline as the app on a local .txt, .pdf, or .docx document."""
import argparse
from functools import partial
import json
from pathlib import Path

from app import _extract_file_text
from model_client import generate_json
from pipeline import analyze_document


def _strip_job_ids(obj):
    if isinstance(obj, dict):
        return {k: _strip_job_ids(v) for k, v in obj.items() if k not in ("job_id", "router_job_id")}
    if isinstance(obj, list):
        return [_strip_job_ids(x) for x in obj]
    return obj


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--doc-type", default="unknown", choices=["consent", "privacy", "terms", "unknown"])
    parser.add_argument("--provider", default="router", choices=["router", "google"])
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--input-origin", choices=["text", "pdf_extracted", "docx_extracted"], default=None)
    parser.add_argument("--variant", choices=["checklist", "baseline", "methodology"], default="methodology")
    parser.add_argument("--router-fallback", action="store_true", help="Разрешить штатную замену Gemini 3.8/3.6/4-hydrogen на Router.")
    parser.add_argument("--fallback-models", nargs="*", default=None, help="Резервные модели при отказе основной.")
    parser.add_argument("--retries", type=int, default=2, help="Число автоматических повторов при временных сбоях API.")
    parser.add_argument("--skip-relations", action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Выберите новое имя результата: файл уже существует.")
    if args.router_fallback and args.model not in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-4-hydrogen"):
        parser.error("Штатная замена Router доступна для gemini-3.8-flash, gemini-3.6-flash и gemini-4-hydrogen.")

    suffix = args.input.suffix.lower()
    if suffix in (".pdf", ".docx"):
        doc_text, detected_origin = _extract_file_text(args.input.name, args.input.read_bytes())
    else:
        doc_text = args.input.read_text(encoding="utf-8")
        detected_origin = "text"
    origin = args.input_origin or detected_origin

    result = analyze_document(
        doc_text,
        args.doc_type,
        provider=args.provider,
        model=args.model,
        input_origin=origin,
        variant=args.variant,
        check_relations=not args.skip_relations,
        enable_llm_judge=(args.variant == "methodology"),
        client=partial(
            generate_json,
            timeout=args.timeout,
            router_fallback=args.router_fallback,
            retries=args.retries,
            fallback_models=args.fallback_models,
        ),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(_strip_job_ids(result), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "blocks": len(result["blocks"]),
                "risks": len(result["risks"]),
                "open_questions": len(result.get("open_questions", [])),
                "relations": len(result.get("relations", [])),
                "calls": len(result["calls"]),
                "segmentation": result["segmentation_version"],
                "prompt_version": result["prompt_version"],
            },
            ensure_ascii=False,
        )
    )
