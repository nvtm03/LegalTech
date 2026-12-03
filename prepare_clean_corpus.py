"""Build clean corpus snapshots into data/corpus/clean/ without touching immutable raw files."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data/corpus/raw"
CLEAN_DIR = ROOT / "data/corpus/clean"
MANIFEST_PATH = ROOT / "data/corpus/manifest.json"

HTML_NOISE_PREFIXES = (
    "перейти к основному разделу",
    "подписка mail space",
    "почта и облако без рекламы",
    "компания\nполитика обработки перс.данных",
    "политика обработки перс.данных",
)

HTML_NOISE_LINES = {
    "перейти к основному разделу",
    "подписка mail space — попробуйте, с ней возможностей больше",
    "почта и облако без рекламы, много памяти для фото и видео",
    "компания",
    "войти",
    "регистрация",
    "подробнее",
}


def clean_pdf(pdf_path: Path) -> tuple[str, list[dict]]:
    """Extract PDF text with pypdf layout mode and normalize horizontal spacing."""
    reader = PdfReader(str(pdf_path))
    pages = []
    page_map = []
    cursor = 0
    for idx, page in enumerate(reader.pages, 1):
        raw_page = page.extract_text(extraction_mode="layout") or page.extract_text() or ""
        lines = []
        blank_run = 0
        for raw_line in raw_page.splitlines():
            compact = re.sub(r"[ \t\u00a0]{2,}", " ", raw_line).strip()
            if not compact:
                blank_run += 1
                if blank_run == 1 and lines:
                    lines.append("")
                continue
            blank_run = 0
            # Skip standalone page numbers
            if re.fullmatch(r"\d{1,3}", compact):
                continue
            lines.append(compact)
        text_page = "\n".join(lines).strip()
        page_map.append({"page": idx, "start": cursor, "end": cursor + len(text_page)})
        pages.append(text_page)
        cursor += len(text_page) + 2
    return "\n\n".join(p for p in pages if p).strip(), page_map


def clean_html_text(raw_text: str) -> tuple[str, list[str]]:
    """Remove leading navigation/promo lines and normalize whitespace runs."""
    removed = []
    lines = []
    blank_run = 0
    for idx, line in enumerate(raw_text.replace("\r\n", "\n").splitlines()):
        norm = re.sub(r"[ \t\u00a0]+", " ", line).strip()
        low = norm.lower()
        if idx < 12 and (low in HTML_NOISE_LINES or any(low.startswith(p) for p in HTML_NOISE_PREFIXES)):
            removed.append(norm)
            continue
        # Remove duplicate consecutive title lines right at top
        if idx < 4 and lines and lines[-1] == norm:
            removed.append(f"dup:{norm}")
            continue
        if not norm:
            blank_run += 1
            if blank_run == 1 and lines:
                lines.append("")
            continue
        blank_run = 0
        lines.append(norm)
    return "\n".join(lines).strip(), removed


def build_clean_corpus() -> list[dict]:
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    clean_records = []
    for entry in manifest:
        if entry.get("status") != "downloaded":
            continue
        doc_id = entry["id"]
        fmt = entry.get("format", "html")
        pdf_path = RAW_DIR / f"{doc_id}.pdf"
        txt_path = RAW_DIR / f"{doc_id}.txt"
        removed_notes: list[str] = []
        page_map = None

        if fmt == "pdf" and pdf_path.exists():
            cleaned, page_map = clean_pdf(pdf_path)
            method = "pypdf_layout"
        elif txt_path.exists():
            cleaned, removed_notes = clean_html_text(txt_path.read_text(encoding="utf-8"))
            method = "html_text_cleanup"
        else:
            continue

        out_path = CLEAN_DIR / f"{doc_id}.txt"
        out_path.write_text(cleaned, encoding="utf-8")
        lines = [l for l in cleaned.splitlines() if l.strip()]
        avg_line = round(sum(len(l) for l in lines) / max(1, len(lines)), 1)
        clean_records.append(
            {
                "id": doc_id,
                "doc_type": entry["doc_type"],
                "company": entry["company"],
                "format": fmt,
                "method": method,
                "characters": len(cleaned),
                "lines": len(lines),
                "avg_line_len": avg_line,
                "text_sha256": hashlib.sha256(cleaned.encode("utf-8")).hexdigest(),
                "removed_noise": removed_notes,
                **({"pages": len(page_map)} if page_map is not None else {}),
            }
        )

    out_manifest = CLEAN_DIR / "clean_manifest.json"
    out_manifest.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "count": len(clean_records),
                "records": clean_records,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return clean_records


if __name__ == "__main__":
    recs = build_clean_corpus()
    print(f"Built {len(recs)} clean documents into {CLEAN_DIR}")
    for r in recs:
        print(f"  {r['id']:26s} | {r['doc_type']:7s} | {r['method']:17s} | {r['characters']:6d} ch | avg_line={r['avg_line_len']:5.1f} | removed={len(r['removed_noise'])}")
