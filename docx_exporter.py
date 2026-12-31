"""Pure-stdlib OpenXML (.docx) exporter for clean contracts and annotated reports."""
from __future__ import annotations

from datetime import datetime, timezone
import io
import re
from typing import Any
from xml.sax.saxutils import escape as _xml_escape
import zipfile

_XML_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")

_DOC_TYPE_LABELS = {
    "consent": "Согласие на обработку ПДн",
    "privacy": "Политика конфиденциальности",
    "terms": "Пользовательское соглашение / оферта",
    "service_contract": "Договор возмездного оказания услуг",
    "sale_contract": "Договор купли-продажи",
    "unknown": "Не указан",
}

_CATEGORY_LABELS = {
    "purpose_and_scope": "Цели и объём",
    "retention": "Сроки хранения",
    "third_parties": "Третьи лица",
    "cross_border": "Трансграничная передача",
    "withdrawal": "Отзыв согласия",
    "unilateral_changes": "Односторонние изменения",
    "liability": "Ответственность",
    "acceptance_and_quality": "Приёмка и качество",
    "payment_and_penalties": "Оплата и неустойки",
    "requisites": "Реквизиты",
    "other": "Прочее",
}

_CRITERION_LABELS = {
    "service_refusal_blocked_782": "Отказ от договора",
}

_SEVERITY_STYLES: dict[str, tuple[str, str, str]] = {
    # severity -> (Russian label, background hex, text hex)
    "critical": ("Критический", "FADBD8", "922B21"),
    "high": ("Высокий", "FDEBD0", "9C4A1A"),
    "medium": ("Средний", "FCF3CF", "7D6608"),
    "low": ("Низкий", "D5F5E3", "1E6B3A"),
}

_RELATION_STYLES: dict[str, tuple[str, str, str]] = {
    "contradiction": ("Противоречие", "FADBD8", "922B21"),
    "exception": ("Исключение", "FCF3CF", "7D6608"),
    "dependency": ("Зависимость", "D6EAF8", "1B4F72"),
    "cross_reference": ("Перекрёстная ссылка", "E8DAEF", "5B2C6F"),
}

_TOOLS_MARKERS = {
    "tools",
    "tool",
    "code",
    "deterministic",
    "rule",
    "rules",
    "python",
    "validator",
    "validators",
    "tools_veto",
    "regex",
}

_HEADER_BG = "1C2926"
_HEADER_FG = "FFFFFF"
_BORDER_COLOR = "CFD8D3"
_ZEBRA_BG = "F7F9F7"
_MUTED_COLOR = "5A6660"
_TEXT_COLOR = "1C2926"
_ACCENT_COLOR = "2D5A3D"


def _sanitize_text(value: Any) -> str:
    """Convert any value to string and strip XML 1.0 illegal control characters."""
    if value is None:
        return ""
    text = str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _XML_ILLEGAL_RE.sub("", text)


def _esc(value: Any) -> str:
    """Sanitize and escape text/attribute content for XML."""
    return _xml_escape(_sanitize_text(value), {'"': "&quot;"})


def _text_runs(
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    color: str | None = None,
    size_half_pt: int | None = None,
) -> str:
    """Render sanitized text into OOXML <w:r> elements, handling tabs and newlines."""
    clean = _sanitize_text(text)
    if not clean:
        return ""

    rpr_parts: list[str] = []
    if bold:
        rpr_parts.append("<w:b/>")
    if italic:
        rpr_parts.append("<w:i/>")
    if color:
        rpr_parts.append(f'<w:color w:val="{_esc(color)}"/>')
    if size_half_pt:
        rpr_parts.append(f'<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/>')
    rpr = f"<w:rPr>{''.join(rpr_parts)}</w:rPr>" if rpr_parts else ""

    lines = clean.split("\n")
    out: list[str] = []
    for line_idx, line in enumerate(lines):
        if line_idx > 0:
            out.append(f"<w:r>{rpr}<w:br/></w:r>")
        if not line:
            continue
        segments = line.split("\t")
        for seg_idx, seg in enumerate(segments):
            if seg_idx > 0:
                out.append(f"<w:r>{rpr}<w:tab/></w:r>")
            if not seg:
                continue
            needs_preserve = (
                seg[0].isspace()
                or seg[-1].isspace()
                or "  " in seg
            )
            space_attr = ' xml:space="preserve"' if needs_preserve else ""
            escaped_seg = _xml_escape(seg, {'"': "&quot;"})
            out.append(f"<w:r>{rpr}<w:t{space_attr}>{escaped_seg}</w:t></w:r>")
    return "".join(out)


def _paragraph(
    text: str = "",
    *,
    style: str | None = None,
    bold: bool = False,
    italic: bool = False,
    color: str | None = None,
    size_half_pt: int | None = None,
    space_before: int | None = None,
    space_after: int | None = None,
    line_spacing: int | None = None,
    shading: str | None = None,
    left_border: str | None = None,
    indent_left: int | None = None,
    keep_next: bool = False,
) -> str:
    ppr_parts: list[str] = []
    if style:
        ppr_parts.append(f'<w:pStyle w:val="{_esc(style)}"/>')
    if keep_next:
        ppr_parts.append("<w:keepNext/>")
    spacing_attrs: list[str] = []
    if space_before is not None:
        spacing_attrs.append(f'w:before="{space_before}"')
    if space_after is not None:
        spacing_attrs.append(f'w:after="{space_after}"')
    if line_spacing is not None:
        spacing_attrs.append(f'w:line="{line_spacing}" w:lineRule="auto"')
    if spacing_attrs:
        ppr_parts.append(f"<w:spacing {' '.join(spacing_attrs)}/>")
    if indent_left is not None:
        ppr_parts.append(f'<w:ind w:left="{indent_left}"/>')
    if left_border:
        ppr_parts.append(
            "<w:pBdr>"
            f'<w:left w:val="single" w:sz="18" w:space="6" w:color="{_esc(left_border)}"/>'
            "</w:pBdr>"
        )
    if shading:
        ppr_parts.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{_esc(shading)}"/>')
    ppr = f"<w:pPr>{''.join(ppr_parts)}</w:pPr>" if ppr_parts else ""
    runs = _text_runs(text, bold=bold, italic=italic, color=color, size_half_pt=size_half_pt)
    if not ppr and not runs:
        return "<w:p/>"
    return f"<w:p>{ppr}{runs}</w:p>"


def _source_label(item: dict[str, Any]) -> str:
    """Classify risk or relation origin as deterministic Tools vs LLM."""
    if item.get("deterministic") is True or item.get("from_tools") is True or item.get("is_deterministic") is True:
        return "Проверка кодом"
    item_id = _sanitize_text(item.get("id", "")).strip().lower()
    if item_id.startswith("tool-"):
        return "Проверка кодом"
    for key in ("source", "origin", "detector", "detected_by", "validation_source"):
        raw = item.get(key)
        if not raw:
            continue
        val = _sanitize_text(raw).strip().lower()
        if (
            val in _TOOLS_MARKERS
            or val.startswith("tools")
            or val.startswith("deterministic")
            or val.startswith("code")
            or "tools" in val and "llm" not in val
        ):
            return "Проверка кодом"
    return "ИИ-анализ"


def _doc_type_label(result: dict[str, Any]) -> str:
    raw = _sanitize_text(result.get("detected_doc_type") or result.get("doc_type") or "unknown").strip() or "unknown"
    ru = _DOC_TYPE_LABELS.get(raw)
    if ru and raw != "unknown":
        return f"{ru} ({raw})"
    if ru:
        return ru
    return raw


def _category_label(category: Any, criterion_id: Any = None) -> str:
    cid = _sanitize_text(criterion_id or "").strip()
    if cid in _CRITERION_LABELS:
        return _CRITERION_LABELS[cid]
    raw = _sanitize_text(category or "other").strip() or "other"
    return _CATEGORY_LABELS.get(raw, raw)


def _cell(
    text: str,
    width_twips: int,
    *,
    bold: bool = False,
    italic: bool = False,
    color: str = _TEXT_COLOR,
    bg: str | None = None,
    size_half_pt: int = 17,
) -> str:
    shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{_esc(bg)}"/>' if bg else ""
    tcpr = (
        "<w:tcPr>"
        f'<w:tcW w:w="{width_twips}" w:type="dxa"/>'
        f"{shd}"
        '<w:tcMar>'
        '<w:top w:w="70" w:type="dxa"/>'
        '<w:left w:w="95" w:type="dxa"/>'
        '<w:bottom w:w="70" w:type="dxa"/>'
        '<w:right w:w="95" w:type="dxa"/>'
        '</w:tcMar>'
        '<w:vAlign w:val="top"/>'
        "</w:tcPr>"
    )
    paras: list[str] = []
    lines = _sanitize_text(text).split("\n")
    if not lines:
        lines = [""]
    for line in lines:
        paras.append(
            _paragraph(
                line,
                bold=bold,
                italic=italic,
                color=color,
                size_half_pt=size_half_pt,
                space_before=0,
                space_after=20,
                line_spacing=240,
            )
        )
    return f"<w:tc>{tcpr}{''.join(paras)}</w:tc>"


def _table(
    headers: list[str],
    col_widths: list[int],
    rows_xml: list[str],
) -> str:
    total_w = sum(col_widths)
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in col_widths)
    tblpr = (
        "<w:tblPr>"
        f'<w:tblW w:w="{total_w}" w:type="dxa"/>'
        '<w:tblLayout w:type="fixed"/>'
        "<w:tblBorders>"
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{_BORDER_COLOR}"/>'
        f'<w:left w:val="single" w:sz="6" w:space="0" w:color="{_BORDER_COLOR}"/>'
        f'<w:bottom w:val="single" w:sz="8" w:space="0" w:color="{_HEADER_BG}"/>'
        f'<w:right w:val="single" w:sz="6" w:space="0" w:color="{_BORDER_COLOR}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{_BORDER_COLOR}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{_BORDER_COLOR}"/>'
        "</w:tblBorders>"
        "</w:tblPr>"
    )
    header_cells = "".join(
        _cell(h, w, bold=True, color=_HEADER_FG, bg=_HEADER_BG, size_half_pt=17)
        for h, w in zip(headers, col_widths)
    )
    header_row = f"<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>{header_cells}</w:tr>"
    return f"<w:tbl>{tblpr}<w:tblGrid>{grid}</w:tblGrid>{header_row}{''.join(rows_xml)}</w:tbl>"


def _content_types_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/docProps/core.xml" '
        'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        "</Types>"
    )


def _root_rels_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
        'Target="docProps/core.xml"/>'
        "</Relationships>"
    )


def _document_rels_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )


def _core_props_xml(title: str, created_iso: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties '
        'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{_esc(title)}</dc:title>"
        "<dc:creator>LegalTech</dc:creator>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{_esc(created_iso)}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{_esc(created_iso)}</dcterms:modified>'
        "</cp:coreProperties>"
    )


def _styles_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:docDefaults>"
        "<w:rPrDefault><w:rPr>"
        '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" w:eastAsia="Calibri"/>'
        '<w:sz w:val="21"/><w:szCs w:val="21"/>'
        f'<w:color w:val="{_TEXT_COLOR}"/>'
        '<w:lang w:val="ru-RU"/>'
        "</w:rPr></w:rPrDefault>"
        '<w:pPrDefault><w:pPr><w:spacing w:after="100" w:line="260" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
        "</w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:qFormat/>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading1">'
        '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:keepNext/><w:spacing w:before="80" w:after="120"/></w:pPr>'
        f'<w:rPr><w:b/><w:sz w:val="34"/><w:szCs w:val="34"/><w:color w:val="{_HEADER_BG}"/></w:rPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading2">'
        '<w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:keepNext/><w:spacing w:before="240" w:after="100"/>'
        f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="4" w:color="{_BORDER_COLOR}"/></w:pBdr>'
        "</w:pPr>"
        f'<w:rPr><w:b/><w:sz w:val="26"/><w:szCs w:val="26"/><w:color w:val="{_ACCENT_COLOR}"/></w:rPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading3">'
        '<w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:keepNext/><w:spacing w:before="180" w:after="60"/></w:pPr>'
        f'<w:rPr><w:b/><w:sz w:val="22"/><w:szCs w:val="22"/><w:color w:val="{_HEADER_BG}"/></w:rPr>'
        "</w:style>"
        "</w:styles>"
    )


def _wrap_document_xml(body_inner: str, *, landscape: bool = False) -> str:
    if landscape:
        sect_pr = (
            "<w:sectPr>"
            '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
            '<w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720" '
            'w:header="400" w:footer="400" w:gutter="0"/>'
            "</w:sectPr>"
        )
    else:
        sect_pr = (
            "<w:sectPr>"
            '<w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1134" w:right="850" w:bottom="1134" w:left="1440" '
            'w:header="567" w:footer="567" w:gutter="0"/>'
            "</w:sectPr>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document '
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<w:body>{body_inner}{sect_pr}</w:body>"
        "</w:document>"
    )


def _build_docx_package(document_xml: str, title: str) -> bytes:
    created_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _content_types_xml().encode("utf-8"))
        zf.writestr("_rels/.rels", _root_rels_xml().encode("utf-8"))
        zf.writestr("word/_rels/document.xml.rels", _document_rels_xml().encode("utf-8"))
        zf.writestr("word/styles.xml", _styles_xml().encode("utf-8"))
        zf.writestr("docProps/core.xml", _core_props_xml(title, created_iso).encode("utf-8"))
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))
    return buf.getvalue()


def export_clean_docx(result: dict, title: str = "Договор") -> bytes:
    """Export clean contract text from result['blocks'] for lossless round-trip.

    The title is stored in core metadata (docProps/core.xml) rather than inside
    word/document.xml so re-importing via _extract_docx_bytes reproduces the
    exact non-whitespace contract text without cover/header pollution.
    """
    blocks = result.get("blocks") or []
    source_texts: list[str] = [
        str(b.get("text", ""))
        for b in blocks
        if isinstance(b, dict) and b.get("text") is not None
    ]
    if not any(t.strip() for t in source_texts):
        fallback = result.get("text")
        if isinstance(fallback, str) and fallback:
            source_texts = [fallback]

    paragraphs: list[str] = []
    for raw_text in source_texts:
        sanitized = _sanitize_text(raw_text)
        for line in sanitized.split("\n"):
            if line.strip():
                paragraphs.append(
                    _paragraph(
                        line,
                        space_before=0,
                        space_after=80,
                        line_spacing=260,
                    )
                )

    if not paragraphs:
        paragraphs.append("<w:p/>")

    doc_xml = _wrap_document_xml("".join(paragraphs), landscape=False)
    return _build_docx_package(doc_xml, title=title)


def export_annotated_docx(result: dict, title: str = "Отчёт анализа договора") -> bytes:
    """Export a styled Russian Word report with risks, relations, edits, and annotated blocks."""
    blocks = [b for b in (result.get("blocks") or []) if isinstance(b, dict)]
    risks = [r for r in (result.get("risks") or []) if isinstance(r, dict)]
    relations = [r for r in (result.get("relations") or []) if isinstance(r, dict)]
    open_questions = [q for q in (result.get("open_questions") or []) if isinstance(q, dict)]
    edit_history = [e for e in (result.get("edit_history") or []) if isinstance(e, dict)]

    block_labels = {_sanitize_text(b.get("id")): f"Блок {i}" for i, b in enumerate(blocks, 1)}

    def block_label(block_id):
        return block_labels.get(_sanitize_text(block_id), "Блок (не указан)")

    contradictions_count = sum(1 for r in relations if r.get("kind") == "contradiction")
    exported_at = datetime.now(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
    prompt_version = _sanitize_text(result.get("prompt_version") or "—")

    parts: list[str] = []

    # Title & metadata
    parts.append(_paragraph(title, style="Heading1", space_before=0, space_after=80))
    meta_line = (
        f"Тип документа: {_doc_type_label(result)}   |   "
        f"Методика: {prompt_version}   |   "
        f"Дата выгрузки: {exported_at}"
    )
    parts.append(_paragraph(meta_line, color=_MUTED_COLOR, size_half_pt=18, space_after=40))
    counts_line = (
        f"Блоков: {len(blocks)}   |   "
        f"Рисков: {len(risks)}   |   "
        f"Противоречий: {contradictions_count} (всего связей: {len(relations)})   |   "
        f"Вопросов для уточнения: {len(open_questions)}"
    )
    parts.append(
        _paragraph(counts_line, bold=True, color=_HEADER_BG, size_half_pt=19, space_after=140, shading="EEF3EE")
    )

    if result.get("scope_notice"):
        parts.append(_paragraph(str(result["scope_notice"]), color="9C4A1A"))
    if result.get("rules_only"):
        parts.append(_paragraph("Выполнена только проверка правил кодом. Юридический анализ ИИ не проводился."))
    elif result.get("partial"):
        parts.append(_paragraph("Анализ завершён частично. Не все этапы проверки выполнены.", color="9C4A1A"))
    if result.get("topic_review") == "unchecked":
        parts.append(_paragraph("Дополнительная проверка противоречий не завершена.", color="9C4A1A"))
    if any(r.get("context_review") == "unchecked" for r in risks):
        parts.append(_paragraph("Оговорки не проверены у части рисков. Сверьте связанные пункты.", color="9C4A1A"))

    # Independent drafting checks are distinct from the legal risk count.
    drafting = result.get("drafting_errors") or []
    if drafting:
        parts.append(_paragraph("Ошибки оформления и сроков", style="Heading2"))
        for issue in drafting:
            parts.append(_paragraph(issue.get("quote") or "—", italic=True))
            parts.append(_paragraph(issue.get("reason") or "—"))

    # 1. Risks summary table (landscape printable width = 15398 twips)
    parts.append(_paragraph("Сводная таблица рисков", style="Heading2"))
    if risks:
        risk_headers = ["Уровень", "Категория", "Источник", "Норма", "Цитата", "Причина", "Рекомендация"]
        risk_widths = [1500, 1600, 1300, 1700, 3298, 3000, 3000]
        risk_rows: list[str] = []
        for idx, risk in enumerate(risks):
            sev_key = _sanitize_text(risk.get("severity", "")).strip().lower()
            sev_label, sev_bg, sev_fg = _SEVERITY_STYLES.get(sev_key, (sev_key or "—", "EAECEE", _TEXT_COLOR))
            row_bg = _ZEBRA_BG if idx % 2 == 1 else None
            src_label = _source_label(risk)
            norm_text = _sanitize_text(risk.get("legal_source") or risk.get("criterion_id") or "—")
            cells = [
                _cell(sev_label, risk_widths[0], bold=True, color=sev_fg, bg=sev_bg, size_half_pt=16),
                _cell(_category_label(risk.get("category"), risk.get("criterion_id")), risk_widths[1], bg=row_bg, size_half_pt=16),
                _cell(src_label, risk_widths[2], bold=src_label == "Проверка кодом", color=_ACCENT_COLOR if src_label == "Проверка кодом" else _TEXT_COLOR, bg=row_bg, size_half_pt=16),
                _cell(norm_text, risk_widths[3], bg=row_bg, size_half_pt=16),
                _cell(_sanitize_text(risk.get("quote") or "—"), risk_widths[4], italic=True, bg=row_bg, size_half_pt=16),
                _cell(_sanitize_text(risk.get("reason") or "—") + (
                    " Оговорки не проверены." if risk.get("context_review") == "unchecked" else "") + (
                    f" {_sanitize_text(risk['context_note'])}" if risk.get("context_note") else "") + (
                    f" Связанный пункт: «{_sanitize_text(risk['related_clause_quote'])}»" if risk.get("related_clause_quote") else ""),
                      risk_widths[5], bg=row_bg, size_half_pt=16),
                _cell(_sanitize_text(risk.get("suggestion") or "—"), risk_widths[6], bg=row_bg, size_half_pt=16),
            ]
            risk_rows.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{''.join(cells)}</w:tr>")
        parts.append(_table(risk_headers, risk_widths, risk_rows))
    else:
        parts.append(_paragraph("Выявленные риски отсутствуют.", italic=True, color=_MUTED_COLOR))

    # 2. Relations / contradictions table
    parts.append(_paragraph("Связи и противоречия между блоками", style="Heading2"))
    if relations:
        rel_headers = ["Тип связи", "Источник", "Блоки", "Цитата 1", "Цитата 2", "Пояснение"]
        rel_widths = [1500, 1300, 1800, 3599, 3599, 3600]
        rel_rows: list[str] = []
        for idx, edge in enumerate(relations):
            kind_key = _sanitize_text(edge.get("kind", "")).strip().lower()
            kind_label, kind_bg, kind_fg = _RELATION_STYLES.get(kind_key, (kind_key or "—", "EAECEE", _TEXT_COLOR))
            row_bg = _ZEBRA_BG if idx % 2 == 1 else None
            left_id = _sanitize_text(edge.get("left_id") or "—")
            right_id = _sanitize_text(edge.get("right_id") or "—")
            pair_label = (block_label(left_id) if left_id == right_id else
                          f"{block_label(left_id)} ↔ {block_label(right_id)}")
            src_label = _source_label(edge)
            cells = [
                _cell(kind_label, rel_widths[0], bold=True, color=kind_fg, bg=kind_bg, size_half_pt=16),
                _cell(src_label, rel_widths[1], bold=src_label == "Проверка кодом", color=_ACCENT_COLOR if src_label == "Проверка кодом" else _TEXT_COLOR, bg=row_bg, size_half_pt=16),
                _cell(pair_label, rel_widths[2], bg=row_bg, size_half_pt=16),
                _cell(_sanitize_text(edge.get("left_quote") or "—"), rel_widths[3], italic=True, bg=row_bg, size_half_pt=16),
                _cell(_sanitize_text(edge.get("right_quote") or "—"), rel_widths[4], italic=True, bg=row_bg, size_half_pt=16),
                _cell(_sanitize_text(edge.get("explanation") or "—") + (
                    " Смысл не проверен." if edge.get("semantic_status") == "unchecked" else ""),
                      rel_widths[5], bg=row_bg, size_half_pt=16),
            ]
            rel_rows.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{''.join(cells)}</w:tr>")
        parts.append(_table(rel_headers, rel_widths, rel_rows))
    else:
        parts.append(_paragraph("Связи и противоречия не зафиксированы.", italic=True, color=_MUTED_COLOR))

    removed = [r for r in (result.get("context_reviews") or []) if r.get("decision") == "remove"]
    if removed:
        parts.append(_paragraph("Снятые замечания по контексту", style="Heading2"))
        for item in removed:
            sev_key = _sanitize_text(item.get("severity") or "").strip().lower()
            if sev_key in _SEVERITY_STYLES:
                sev_label, _, sev_fg = _SEVERITY_STYLES[sev_key]
                parts.append(_paragraph(f"Уровень: {sev_label}", bold=True, color=sev_fg))
            parts.append(_paragraph(item.get("quote") or "—", italic=True))
            parts.append(_paragraph(item.get("reason") or "—"))
            if item.get("evidence"):
                parts.append(_paragraph("Основание: " + item["evidence"], color=_MUTED_COLOR))

    disputed = [r for r in (result.get("topic_scope_reviews") or []) if r.get("same_obligation") is False]
    disputed += [r for r in (result.get("verification_summary") or {}).get("semantic_reviews", [])
                 if r.get("decision") in ("tension", "not_related")]
    if disputed:
        parts.append(_paragraph("Спорные пары (не включены в подтверждённые противоречия)", style="Heading2"))
        for pair in disputed:
            parts.append(_paragraph(pair.get("left_quote") or "—", italic=True))
            parts.append(_paragraph(pair.get("right_quote") or "—", italic=True))
            if pair.get("explanation"):
                parts.append(_paragraph(pair["explanation"]))
            parts.append(_paragraph(pair.get("reason") or "—", color=_MUTED_COLOR))

    # 3. Open questions (optional)
    if open_questions:
        parts.append(_paragraph("Вопросы для уточнения", style="Heading2"))
        q_headers = ["Блок", "Категория", "Недостающий факт", "Вопрос", "Цитата"]
        q_widths = [1600, 2000, 3400, 4199, 4199]
        q_rows: list[str] = []
        for idx, q in enumerate(open_questions):
            row_bg = _ZEBRA_BG if idx % 2 == 1 else None
            q_text = _sanitize_text(q.get("question_for_lawyer") or q.get("question") or "—")
            cells = [
                _cell(block_label(q.get("block_id")), q_widths[0], bold=True, bg=row_bg, size_half_pt=16),
                _cell(_category_label(q.get("category"), q.get("criterion_id")), q_widths[1], bg=row_bg, size_half_pt=16),
                _cell(_sanitize_text(q.get("missing_fact") or "—"), q_widths[2], bg=row_bg, size_half_pt=16),
                _cell(q_text, q_widths[3], bg=row_bg, size_half_pt=16),
                _cell(_sanitize_text(q.get("quote") or "—"), q_widths[4], italic=True, bg=row_bg, size_half_pt=16),
            ]
            q_rows.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{''.join(cells)}</w:tr>")
        parts.append(_table(q_headers, q_widths, q_rows))

    # 4. Edit history (optional)
    if edit_history:
        parts.append(_paragraph("Журнал правок (Было → Стало)", style="Heading2"))
        diff_headers = ["Было", "Стало"]
        diff_widths = [7699, 7699]
        for idx, entry in enumerate(edit_history, start=1):
            block_id = _sanitize_text(entry.get("block_id") or "—")
            rb = entry.get("risks_before", "—")
            ra = entry.get("risks_after", "—")
            cb = entry.get("contradictions_before", "—")
            ca = entry.get("contradictions_after", "—")
            header_line = (
                f"Правка #{idx} · {block_label(block_id)}   |   "
                f"Риски: {rb} → {ra}   |   "
                f"Противоречия: {cb} → {ca}"
            )
            parts.append(_paragraph(header_line, style="Heading3", space_before=140, space_after=40))
            diff_row = (
                "<w:tr><w:trPr><w:cantSplit/></w:trPr>"
                + _cell(_sanitize_text(entry.get("old_text") or "—"), diff_widths[0], bg="FDF2F0", size_half_pt=16)
                + _cell(_sanitize_text(entry.get("new_text") or "—"), diff_widths[1], bg="F0F9F2", size_half_pt=16)
                + "</w:tr>"
            )
            parts.append(_table(diff_headers, diff_widths, [diff_row]))

    # 5. Full text by semantic blocks
    parts.append(_paragraph("Полный текст по смысловым блокам", style="Heading2"))
    risks_by_block: dict[str, list[dict[str, Any]]] = {}
    for r in risks:
        bid = _sanitize_text(r.get("block_id") or "")
        risks_by_block.setdefault(bid, []).append(r)

    questions_by_block: dict[str, list[dict[str, Any]]] = {}
    for q in open_questions:
        bid = _sanitize_text(q.get("block_id") or "")
        questions_by_block.setdefault(bid, []).append(q)

    if blocks:
        for block in blocks:
            bid = _sanitize_text(block.get("id") or "—")
            btitle = _sanitize_text(block.get("title") or "")
            heading_parts = [block_label(bid)]
            if btitle and btitle != bid and not re.fullmatch(r"b\d+", btitle, re.I):
                heading_parts.append(btitle)
            heading_text = " — ".join(heading_parts)
            parts.append(_paragraph(heading_text, style="Heading3"))

            summary = _sanitize_text(block.get("summary") or "").strip()
            if summary:
                parts.append(
                    _paragraph(
                        f"Краткое содержание: {summary}",
                        italic=True,
                        color=_MUTED_COLOR,
                        size_half_pt=18,
                        space_after=60,
                    )
                )

            raw_text = _sanitize_text(block.get("text") or "")
            lines = [ln for ln in raw_text.split("\n") if ln.strip()]
            for line in lines:
                parts.append(_paragraph(line, size_half_pt=19, space_before=0, space_after=50, line_spacing=240))

            for r in risks_by_block.get(bid, []):
                sev_key = _sanitize_text(r.get("severity", "")).strip().lower()
                sev_label, sev_bg, sev_fg = _SEVERITY_STYLES.get(sev_key, (sev_key or "—", "EAECEE", _TEXT_COLOR))
                src_label = _source_label(r)
                norm = _sanitize_text(r.get("legal_source") or r.get("criterion_id") or "")
                norm_suffix = f" ({norm})" if norm else ""
                marker_text = (
                    f"[Риск · {sev_label} · {src_label}] "
                    f"{_category_label(r.get('category'), r.get('criterion_id'))}{norm_suffix}: "
                    f"{_sanitize_text(r.get('reason') or '')}"
                    + (" Оговорки не проверены." if r.get("context_review") == "unchecked" else "")
                )
                parts.append(
                    _paragraph(
                        marker_text,
                        bold=False,
                        color=sev_fg,
                        size_half_pt=17,
                        space_before=30,
                        space_after=30,
                        shading=sev_bg,
                        left_border=sev_fg,
                        indent_left=180,
                    )
                )

            for q in questions_by_block.get(bid, []):
                q_text = _sanitize_text(q.get("question_for_lawyer") or q.get("question") or q.get("missing_fact") or "")
                marker_text = f"[Вопрос · {_category_label(q.get('category'), q.get('criterion_id'))}] {q_text}"
                parts.append(
                    _paragraph(
                        marker_text,
                        color="1B4F72",
                        size_half_pt=17,
                        space_before=30,
                        space_after=30,
                        shading="EBF5FB",
                        left_border="1B4F72",
                        indent_left=180,
                    )
                )
    else:
        parts.append(_paragraph("Блоки документа отсутствуют.", italic=True, color=_MUTED_COLOR))

    doc_xml = _wrap_document_xml("".join(parts), landscape=True)
    return _build_docx_package(doc_xml, title=title)
