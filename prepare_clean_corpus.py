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
CLEAN_V2_DIR = ROOT / "data/corpus/clean_v2"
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


def _extract_page_rows_xy(page) -> list[tuple[float, list[tuple[float, float, str]]]]:
    """Extract positioned text spans grouped into visual rows using true page matrix (cm × tm)."""
    spans: list[tuple[float, float, float, str]] = []

    def visitor(text, cm, tm, font_dict, font_size):
        raw = (text or "").replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
        stripped = re.sub(r"[ \t]+", " ", raw).strip()
        if not stripped:
            return
        px = cm[0] * tm[4] + cm[2] * tm[5] + cm[4]
        py = cm[1] * tm[4] + cm[3] * tm[5] + cm[5]
        fs = float(font_size) if font_size else 10.0
        scale = abs(tm[0]) if tm and abs(tm[0]) > 0.01 else 1.0
        width_est = max(4.0, len(stripped) * min(max(fs * scale, 6.0), 18.0) * 0.48)
        spans.append((px, px + width_est, py, stripped))

    page.extract_text(visitor_text=visitor)
    if not spans:
        return []
    spans.sort(key=lambda s: (-s[2], s[0]))
    rows: list[tuple[float, list[tuple[float, float, str]]]] = []
    for x0, x1, y, txt in spans:
        if rows and abs(rows[-1][0] - y) <= 3.5:
            rows[-1][1].append((x0, x1, txt))
        else:
            rows.append((y, [(x0, x1, txt)]))
    out: list[tuple[float, list[tuple[float, float, str]]]] = []
    for y, items in rows:
        items.sort(key=lambda s: s[0])
        out.append((y, items))
    return out


def _row_has_gutter(items: list[tuple[float, float, str]], split_x: float, half_pad: float = 12.0) -> bool:
    """Return True if no span starts in [split_x - half_pad, split_x + half_pad] and left/right don't run together."""
    lo, hi = split_x - half_pad, split_x + half_pad
    left = [it for it in items if it[0] < lo]
    mid = [it for it in items if lo <= it[0] <= hi]
    right = [it for it in items if it[0] > hi]
    if mid:
        return False
    if left and right:
        # Check whether the last left token visually touches the first right token (normal prose)
        left_end = max(it[1] for it in left)
        right_start = min(it[0] for it in right)
        if right_start - left_end < 14.0:
            return False
    return bool(left or right)


def _detect_two_column_split_x(all_page_rows: list[list[tuple[float, list[tuple[float, float, str]]]]]) -> float | None:
    """Detect a stable 2-column table gutter split_x across pages via bimodal x-distribution and aligned right column."""
    flat_rows = [items for page_rows in all_page_rows for _, items in page_rows if items]
    if len(flat_rows) < 6:
        return None
    best_x = None
    best_score = -1.0
    for cand in range(155, 365, 5):
        lo, hi = cand - 12.0, cand + 12.0
        gutter_ok = 0
        both_sides = 0
        left_only = 0
        right_only = 0
        right_starts: list[float] = []
        for items in flat_rows:
            if not _row_has_gutter(items, float(cand)):
                continue
            gutter_ok += 1
            has_l = any(it[0] < lo for it in items)
            r_items = [it for it in items if it[0] > hi]
            has_r = bool(r_items)
            if has_l and has_r:
                both_sides += 1
                right_starts.append(min(it[0] for it in r_items))
            elif has_l:
                left_only += 1
            elif has_r:
                right_only += 1
                right_starts.append(min(it[0] for it in r_items))
        frac = gutter_ok / len(flat_rows)
        # Require a true 2-column table: >=80% clean gutter rows, right column carries the body,
        # and right-column left margins are tightly aligned (p80 - p20 <= 45 pt).
        if (
            frac < 0.80
            or both_sides < 3
            or (both_sides + right_only) < max(5, left_only)
            or (both_sides + left_only) < 3
            or len(right_starts) < 5
        ):
            continue
        rs = sorted(right_starts)
        p20 = rs[int(0.20 * (len(rs) - 1))]
        p80 = rs[int(0.80 * (len(rs) - 1))]
        if (p80 - p20) > 45.0:
            continue
        score = frac * 2.0 + 0.05 * both_sides - 0.005 * (p80 - p20)
        if score > best_score:
            best_score = score
            best_x = float(cand)
    return best_x


def _join_cell_lines(lines: list[str]) -> str:
    """Join wrapped lines inside a table cell while preserving bullets and numbered items."""
    cleaned = [re.sub(r"[ \t]+", " ", ln).strip() for ln in lines if ln and ln.strip()]
    if not cleaned:
        return ""
    out: list[str] = []
    cur = cleaned[0]
    for ln in cleaned[1:]:
        is_bullet = bool(re.match(r"^(?:[●•◦▪■\-–—]\s|\d+(?:\.\d+)*[.)]\s)", ln))
        prev_ends_colon = cur.endswith(":")
        prev_ends_sent = bool(re.search(r"[.!?»)]$", cur)) and len(cur) > 70
        if is_bullet or prev_ends_colon or (prev_ends_sent and bool(re.match(r"^[А-ЯЁA-Z]", ln))):
            out.append(cur)
            cur = ln
        else:
            cur = f"{cur} {ln}"
    out.append(cur)
    return "\n".join(out)


def _format_two_column_pdf_pages(
    all_page_rows: list[list[tuple[float, list[tuple[float, float, str]]]]],
    split_x: float,
) -> list[str]:
    """Emit full-width preamble lines followed by table sections grouped by left-column heading blocks."""
    lo, hi = split_x - 12.0, split_x + 12.0
    page_blocks: list[list[str]] = [[] for _ in all_page_rows]
    active_left: list[str] = []
    active_right: list[str] = []
    active_page: int | None = None
    in_table = False
    prev_left_y: float | None = None
    prev_right_y: float | None = None

    def flush():
        nonlocal active_left, active_right, active_page, prev_left_y, prev_right_y
        if active_left or active_right:
            target_page = active_page if active_page is not None else 0
            parts = []
            left_text = _join_cell_lines(active_left)
            right_text = _join_cell_lines(active_right)
            if left_text:
                parts.append(left_text)
            if right_text:
                parts.append(right_text)
            page_blocks[target_page].append("\n".join(parts))
        active_left = []
        active_right = []
        active_page = None
        prev_left_y = None
        prev_right_y = None

    for p_idx, page_rows in enumerate(all_page_rows):
        prose_buf: list[str] = []
        # Reset per-page vertical tracking while keeping the active cell open for cross-page continuation
        page_prev_left_y: float | None = None
        page_prev_right_y: float | None = None
        for y, items in page_rows:
            has_gutter = _row_has_gutter(items, split_x)
            left_items = [it for it in items if it[0] < lo]
            right_items = [it for it in items if it[0] > hi]
            full_line = " ".join(it[2] for it in items).strip()

            if re.fullmatch(r"\d{1,3}", full_line):
                continue

            if not has_gutter:
                if in_table:
                    flush()
                    in_table = False
                prose_buf.append(full_line)
                continue

            if not in_table and left_items and not right_items:
                prose_buf.append(full_line)
                continue

            if prose_buf:
                page_blocks[p_idx].append(_join_cell_lines(prose_buf))
                prose_buf = []
            in_table = True

            left_line = " ".join(it[2] for it in left_items).strip()
            right_line = " ".join(it[2] for it in right_items).strip()

            if left_line:
                left_gap = (page_prev_left_y - y) if (page_prev_left_y is not None and y < page_prev_left_y) else 999.0
                # Start a new table section only when the left column jumps to a new cell (gap > 20 pt)
                if active_left and (left_gap > 20.0):
                    flush()
                    active_page = p_idx
                elif active_page is None:
                    active_page = p_idx
                active_left.append(left_line)
                page_prev_left_y = y
                prev_left_y = y

            if right_line:
                if active_page is None:
                    active_page = p_idx
                active_right.append(right_line)
                page_prev_right_y = y
                prev_right_y = y

        if prose_buf:
            page_blocks[p_idx].append(_join_cell_lines(prose_buf))

    flush()
    return ["\n\n".join(b for b in blocks if b).strip() for blocks in page_blocks]


def _normalize_header_footer_key(line: str) -> str:
    low = re.sub(r"[ \t\u00a0\u2009\u202f]+", " ", line).strip().lower()
    low = re.sub(r"страница\s+\d+\s+из\s+\d+", "страница # из #", low)
    low = re.sub(r"стр\.?\s*\d+\s*(?:из|/)\s*\d+", "стр # из #", low)
    return low


def _strip_repeated_headers_footers(pages: list[str]) -> tuple[list[str], list[str]]:
    """Strip repeating top/bottom margin lines on multi-page PDFs (>= 3 pages)."""
    if len(pages) < 3:
        return pages, []
    page_lines = [p.splitlines() for p in pages]
    top_counts: dict[str, int] = {}
    bot_counts: dict[str, int] = {}
    for lines in page_lines:
        nonempty = [ln for ln in lines if ln.strip()]
        top_keys = {_normalize_header_footer_key(ln) for ln in nonempty[:2]}
        bot_keys = {_normalize_header_footer_key(ln) for ln in nonempty[-2:]}
        for k in top_keys:
            if k:
                top_counts[k] = top_counts.get(k, 0) + 1
        for k in bot_keys:
            if k:
                bot_counts[k] = bot_counts.get(k, 0) + 1

    threshold = max(2, int(len(pages) * 0.5 + 0.4999))
    drop_top = {k for k, c in top_counts.items() if c >= threshold}
    drop_bot = {k for k, c in bot_counts.items() if c >= threshold}
    # Always treat standalone "Страница N из M" counters at edges as noise
    page_counter_re = re.compile(r"^(?:страница|стр\.?)\s*\d+\s*(?:из|/)\s*\d+$|^\d{1,3}$", re.IGNORECASE)

    removed_samples: list[str] = []
    cleaned_pages: list[str] = []
    for lines in page_lines:
        # Identify indices of top 2 and bottom 2 non-empty lines
        ne_idxs = [i for i, ln in enumerate(lines) if ln.strip()]
        edge_top = set(ne_idxs[:2])
        edge_bot = set(ne_idxs[-2:])
        kept: list[str] = []
        for idx, ln in enumerate(lines):
            stripped = ln.strip()
            key = _normalize_header_footer_key(ln)
            is_top_drop = idx in edge_top and (key in drop_top or bool(page_counter_re.fullmatch(stripped)))
            is_bot_drop = idx in edge_bot and (key in drop_bot or bool(page_counter_re.fullmatch(stripped)))
            if stripped and (is_top_drop or is_bot_drop):
                if stripped not in removed_samples:
                    removed_samples.append(stripped)
                continue
            kept.append(ln)
        # Collapse extra blank lines
        out_lines: list[str] = []
        blank_run = 0
        for ln in kept:
            if not ln.strip():
                blank_run += 1
                if blank_run == 1 and out_lines:
                    out_lines.append("")
                continue
            blank_run = 0
            out_lines.append(ln)
        cleaned_pages.append("\n".join(out_lines).strip())
    return cleaned_pages, removed_samples


def clean_pdf(source: Path | str | object, *, return_meta: bool = False):
    """Extract PDF text cleanly, handling single-column layout, 2-column sidebars, and 2-column tables via cm×tm."""
    reader = PdfReader(str(source) if isinstance(source, (str, Path)) else source)
    first_layout = reader.pages[0].extract_text(extraction_mode="layout") or "" if reader.pages else ""
    use_stream_coalesce = _has_two_column_interleaving(first_layout)

    method = "pypdf_layout"
    pages: list[str] = []
    removed_hf: list[str] = []

    if use_stream_coalesce:
        method = "pypdf_stream_coalesced"
        for page in reader.pages:
            pages.append(_coalesce_stream_lines(page.extract_text() or ""))
    else:
        all_page_rows: list[list[tuple[float, list[tuple[float, float, str]]]]] = []
        split_x = None
        if len(reader.pages) <= 8:
            try:
                all_page_rows = [_extract_page_rows_xy(page) for page in reader.pages]
                split_x = _detect_two_column_split_x(all_page_rows)
            except Exception:
                split_x = None
        if split_x is not None:
            method = f"pypdf_table_2col_x{int(split_x)}"
            pages = _format_two_column_pdf_pages(all_page_rows, split_x)
        else:
            for page in reader.pages:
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
                pages.append("\n".join(lines).strip())

    pages, removed_hf = _strip_repeated_headers_footers(pages)

    page_map = []
    cursor = 0
    nonempty_pages = []
    for idx, text_page in enumerate(pages, 1):
        if text_page:
            page_map.append({"page": idx, "start": cursor, "end": cursor + len(text_page)})
            nonempty_pages.append(text_page)
            cursor += len(text_page) + 2
        else:
            page_map.append({"page": idx, "start": cursor, "end": cursor})
    full_text = "\n\n".join(nonempty_pages).strip()
    if return_meta:
        return full_text, page_map, {"method": method, "removed_headers_footers": removed_hf}
    return full_text, page_map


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


def build_clean_corpus_v2() -> list[dict]:
    """Build Stage 4 clean corpus into data/corpus/clean_v2/ without modifying data/corpus/clean/."""
    CLEAN_V2_DIR.mkdir(parents=True, exist_ok=True)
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
            cleaned, page_map, meta = clean_pdf(pdf_path, return_meta=True)
            method = meta["method"]
            removed_notes = [f"hf:{ln}" for ln in meta.get("removed_headers_footers", [])]
        elif html_path.exists():
            cleaned, removed_notes = clean_html_document(html_path.read_text(encoding="utf-8", errors="replace"))
            method = "bs4_dom_cleanup"
        elif txt_path.exists():
            cleaned, removed_notes = clean_html_text(txt_path.read_text(encoding="utf-8"))
            method = "html_text_cleanup"
        else:
            continue

        out_path = CLEAN_V2_DIR / f"{doc_id}.txt"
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

    out_manifest = CLEAN_V2_DIR / "clean_manifest.json"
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
    import sys
    if "--v2" in sys.argv:
        recs = build_clean_corpus_v2()
        target = CLEAN_V2_DIR
    else:
        recs = build_clean_corpus()
        target = CLEAN_DIR
    print(f"Built {len(recs)} clean documents into {target}")
    for r in recs:
        print(f"  {r['id']:26s} | {r['doc_type']:7s} | {r['method']:23s} | {r['characters']:6d} ch | avg_line={r['avg_line_len']:5.1f} | removed={len(r['removed_noise'])}")
