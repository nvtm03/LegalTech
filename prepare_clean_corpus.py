"""Build clean corpus snapshots into data/corpus/clean/ without touching immutable raw files."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data/corpus/raw"
CLEAN_DIR = ROOT / "data/corpus/clean"
MANIFEST_PATH = ROOT / "data/corpus/manifest.json"

HTML_NOISE_PREFIXES = (
    "перейти к основному разделу",
    "подписка mail space",
    "почта и облако без рекламы",
    "используем cookies для",
    "используя сайт, вы соглашаетесь на обработку данных в cookies",
    "этот сайт использует файлы cookie",
    "мы используем файлы cookies",
    "в старых версиях браузеров",
    "политика конфиденциальности (утратила силу",
    "политика использования файлов cookie 2гис",
    "предыдущая версия от",
    "политика конфиденциальности - ",
)

HTML_NOISE_EXACT = {
    "перейти к основному разделу",
    "подписка mail space — попробуйте, с ней возможностей больше",
    "почта и облако без рекламы, много памяти для фото и видео",
    "компания",
    "политика обработки перс.данных",
    "войти",
    "регистрация",
    "подробнее",
    "понятно",
    "принять",
    "принимаю",
    "сохранить",
    "язык",
    "русский",
    "английский",
    "in english",
    "на сайте применяются рекомендательные технологии.",
    "политикой обработки персональных данных.",
    "скачать в pdf",
    "[en] personal data processing policy",
    "все сервисы рамблера",
    "перейти в профиль",
    "мы в сети",
    "вконтакте",
    "telegram",
    "discord",
    "vc.ru",
    "дзен",
    "youtube",
    "ищу работу",
    "ищу сотрудника",
    "сервисы",
    "помощь",
    "ещё",
    "поиск",
    "создать резюме",
    "вакансии",
    "специалисты",
    "курсы",
    "эксперты",
    "компании",
    "рейтинг",
    "зарплаты",
    "карта сайта",
    "редактору",
    "полная версия",
    "8. предыдущие версии",
}

NOISE_CLASS_RE = re.compile(
    r"(?:^|[\s_-])(cookie|gdpr|banner|popup|modal|breadcrumbs?|sidebar|social|share|t830|t396)(?:$|[\s_-])",
    re.IGNORECASE,
)


def _coalesce_stream_lines(raw_page: str) -> str:
    """Rejoin single-word line-wraps from stream-extracted PDFs while preserving paragraphs/headings."""
    tokens = [re.sub(r"[ \t\u00a0\u2009\u202f]+", " ", ln).strip() for ln in raw_page.splitlines()]
    tokens = [t for t in tokens if t]
    # Drop standalone page number only if it is the trailing token on the page
    if len(tokens) > 1 and re.fullmatch(r"\d{1,3}", tokens[-1]):
        tokens.pop()
    if not tokens:
        return ""
    lines = []
    cur = tokens[0]
    for tok in tokens[1:]:
        is_list_item = bool(re.match(r"^(?:\d+(?:\.\d+)*[.)]\s|[●•\-–]\s|\d+\.$)", tok))
        prev_is_bare_num = bool(re.fullmatch(r"\d+(?:\.\d+)*[.)]|[●•\-–]", cur.split()[-1])) if cur else False
        prev_sentence_end = bool(re.search(r"[.!?»)]$", cur)) and not prev_is_bare_num
        prev_colon = cur.endswith(":")
        starts_heading = bool(re.match(r"^[А-ЯЁA-Z][а-яёa-z]+", tok)) and prev_sentence_end
        if tok in (",", ".", ":", ";", ")", "»", "?", "!") or tok.startswith(","):
            cur = f"{cur}{tok}"
        elif not prev_is_bare_num and (is_list_item or prev_colon or starts_heading or (prev_sentence_end and len(cur) > 60)):
            lines.append(cur)
            cur = tok
        else:
            cur = f"{cur} {tok}"
    lines.append(cur)
    return "\n\n".join(lines)


def _has_two_column_interleaving(layout_text: str) -> bool:
    """Detect side-by-side column interleaving produced by pypdf layout mode."""
    return bool(
        re.search(r"Политика обработки\s+Приложение\s+\d|Введение\s+Мы\s+[–—-]", layout_text)
    )


def clean_pdf(source: Path | str | object) -> tuple[str, list[dict]]:
    """Extract PDF text cleanly, handling both single-column layout and 2-column sidebar PDFs."""
    reader = PdfReader(str(source) if isinstance(source, (str, Path)) else source)
    first_layout = reader.pages[0].extract_text(extraction_mode="layout") or "" if reader.pages else ""
    use_stream_coalesce = _has_two_column_interleaving(first_layout)

    pages = []
    page_map = []
    cursor = 0
    for idx, page in enumerate(reader.pages, 1):
        if use_stream_coalesce:
            text_page = _coalesce_stream_lines(page.extract_text() or "")
        else:
            raw_page = page.extract_text(extraction_mode="layout") or page.extract_text() or ""
            lines = []
            blank_run = 0
            for raw_line in raw_page.splitlines():
                compact = re.sub(r"[ \t\u00a0\u2009\u202f]{2,}", " ", raw_line).strip()
                if not compact:
                    blank_run += 1
                    if blank_run == 1 and lines:
                        lines.append("")
                    continue
                blank_run = 0
                if re.fullmatch(r"\d{1,3}", compact):
                    continue
                lines.append(compact)
            text_page = "\n".join(lines).strip()
        page_map.append({"page": idx, "start": cursor, "end": cursor + len(text_page)})
        pages.append(text_page)
        cursor += len(text_page) + 2
    return "\n\n".join(p for p in pages if p).strip(), page_map


def _normalize_line(line: str) -> str:
    cleaned = line.replace("\ufeff", "").replace("\xa0", " ").replace("\u2009", " ").replace("\u202f", " ")
    return re.sub(r"[ \t]+", " ", cleaned).strip()


def _strip_noise_lines(raw_text: str) -> tuple[str, list[str]]:
    removed = []
    raw_lines = [_normalize_line(l) for l in raw_text.replace("\r\n", "\n").splitlines()]
    kept = []
    for idx, norm in enumerate(raw_lines):
        low = norm.lower()
        if not norm:
            kept.append("")
            continue
        if low in HTML_NOISE_EXACT or any(low.startswith(p) for p in HTML_NOISE_PREFIXES):
            removed.append(norm)
            continue
        if idx < 4 and kept and kept[-1] == norm:
            removed.append(f"dup:{norm}")
            continue
        kept.append(norm)

    # Collapse blank lines and trim leading/trailing dangling short link/archive fragments
    out_lines = []
    blank_run = 0
    for line in kept:
        if not line:
            blank_run += 1
            if blank_run == 1 and out_lines:
                out_lines.append("")
            continue
        blank_run = 0
        out_lines.append(line)

    # Remove trailing Rambler/2GIS/Habr archive version links or 1-word breadcrumbs at very end
    while out_lines and (
        not out_lines[-1]
        or re.match(r"^\(утратила силу .*\)$", out_lines[-1], re.IGNORECASE)
        or re.match(r"^Политика конфиденциальности\s*[-–]\s*\d{1,2}\s+[а-яё]+\s+\d{4}", out_lines[-1], re.IGNORECASE)
    ):
        if out_lines[-1]:
            removed.append(out_lines[-1])
        out_lines.pop()

    return "\n".join(out_lines).strip(), removed


def clean_html_document(raw_html: str) -> tuple[str, list[str]]:
    """Extract main legal body from raw HTML via BeautifulSoup, stripping nav/header/footer/cookie junk."""
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "iframe", "textarea", "button"]):
        tag.decompose()
    for role in ("navigation", "banner", "contentinfo", "dialog"):
        for tag in soup.find_all(attrs={"role": role}):
            tag.decompose()
    body = soup.find("body") or soup
    body_text_len = len(body.get_text(" ", strip=True))
    for tag in list(soup.find_all(True)):
        if getattr(tag, "attrs", None) is None or tag.name in ("html", "body", "main", "article"):
            continue
        cls = " ".join(tag.get("class") or [])
        el_id = str(tag.get("id") or "")
        if NOISE_CLASS_RE.search(f"{cls} {el_id}"):
            txt_len = len(tag.get_text(" ", strip=True))
            if (txt_len < max(2500, 0.35 * body_text_len)) or "t830" in cls or "t396" in cls or "gdpr_bar" in cls:
                tag.decompose()
    body_text_len = len(body.get_text(" ", strip=True))

    chosen_text = ""
    for selector in (".post__content", "main", "article", "#content"):
        el = soup.select_one(selector)
        if el:
            el_text = el.get_text("\n", strip=True)
            if len(el_text) >= 1200 and (len(el_text) >= 0.15 * body_text_len or selector == ".post__content"):
                chosen_text = el_text
                break

    if not chosen_text:
        tilda_texts = [el.get_text("\n", strip=True) for el in soup.select(".t004 .t-text")]
        joined_tilda = "\n\n".join(t for t in tilda_texts if t)
        if len(joined_tilda) >= 1500:
            chosen_text = joined_tilda

    if not chosen_text:
        chosen_text = body.get_text("\n", strip=True)

    return _strip_noise_lines(chosen_text)


def clean_html_text(raw_text: str) -> tuple[str, list[str]]:
    """Fallback cleaner when only pre-extracted text is available (e.g. Kontur browser outputs)."""
    return _strip_noise_lines(raw_text)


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
        html_path = RAW_DIR / f"{doc_id}.html"
        txt_path = RAW_DIR / f"{doc_id}.txt"
        removed_notes: list[str] = []
        page_map = None

        if fmt == "pdf" and pdf_path.exists():
            cleaned, page_map = clean_pdf(pdf_path)
            method = "pypdf_stream_coalesced" if _has_two_column_interleaving(
                PdfReader(str(pdf_path)).pages[0].extract_text(extraction_mode="layout") or ""
            ) else "pypdf_layout"
        elif html_path.exists():
            cleaned, removed_notes = clean_html_document(html_path.read_text(encoding="utf-8", errors="replace"))
            method = "bs4_dom_cleanup"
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
        print(f"  {r['id']:26s} | {r['doc_type']:7s} | {r['method']:23s} | {r['characters']:6d} ch | avg_line={r['avg_line_len']:5.1f} | removed={len(r['removed_noise'])}")
