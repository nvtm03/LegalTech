"""Pure-Python deterministic legal validators (no model calls)."""
from __future__ import annotations

import re

_SUPPORTED_152FZ_DOC_TYPES = ("consent", "privacy", "terms", "unknown")

_SENTENCE_SPLIT_RE = re.compile(r"[.!?](?:[ \t]+|\n+)|\n\s*\n")
_SENTENCE_TAIL_RE = re.compile(r"[.!?](?=\s|$)|\n\s*\n")

_INN_RE = re.compile(r"(?<![А-ЯЁа-яёA-Za-z])ИНН(?:\s*/\s*КПП)?\s*[:№]?\s*(\d{8,14})(?!\d)")
_OGRN_RE = re.compile(r"(?<![А-ЯЁа-яёA-Za-z])(ОГРНИП|ОГРН)\s*[:№]?\s*(\d{11,17})(?!\d)")

_POSTAL_CANDIDATE_RE = re.compile(
    r"(?<![\dA-Za-zА-ЯЁа-яё+/])(?<!\d[.,\-])(\d{5,8})(?![\dA-Za-zА-ЯЁа-яё/])(?![.,\-]\d)(?!\s*-\s*(?:ФЗ|фз|ФКЗ|фкз))"
)

_REQUISITE_PREFIX_RE = re.compile(
    r"(?:"
    r"ИНН|ОГРНИП|ОГРН|КПП|БИК|ОКПО|ОКТМО|ОКАТО|ИНН/КПП|ОГРН/ИНН|"
    r"р/с|к/с|расч[её]тн[а-яё]*\s+сч[её]т[а-яё]*|корр[а-яё]*\s+сч[её]т[а-яё]*|сч[её]т[ауе]?\b|сч\.|"
    r"тел\.?|телефон[а-яё]*|факс[а-яё]*|моб\.?|whatsapp|telegram|"
    r"№|#|id|договор[а-яё]*\s*(?:№|от)?|заказ[а-яё]*\s*№|"
    r"номер\s+(?:сч[её]та|телефона|карты|договора|заказа|лицензии|паспорта|регистрац[а-яё]*|рег\.?)|"
    r"код\s+(?:подтвержд[а-яё]*|операции|товара|оквэд|подраздел[а-яё]*)|"
    r"паспорт[а-яё]*|сери[яи]|снилс|лицензи[а-яё]*|кадастров[а-яё]*|"
    r"\+7[\s\-()]*|8\s*\(\d{3}\)\s*[\d\s\-()]*|"
    r"(?<!\d)\d{3,5}\s+"
    r")\s*[:№\-]?\s*$",
    re.IGNORECASE,
)

_PHONE_PREFIX_RE = re.compile(r"(?:\+7|(?<!\d)8)\s*[\d\s\-()]*[()\-][\d\s\-()]*$")

_MONEY_OR_UNIT_SUFFIX_RE = re.compile(
    r"^\s*(?:"
    r"₽|\$|€|"
    r"(?:руб\.?|рублей|рубля|р\.|rub|usd|eur|тыс\.?|млн\.?|млрд\.?|коп\.?|"
    r"чел\.?|шт\.?|экз\.?|байт|кб|мб|гб|процент[а-яё]*|"
    r"дн(?:я|ей|ям)?|сут(?:ок|ки)?|час(?:а|ов)?|мин(?:ут)?|сек(?:унд)?|"
    r"лет|год(?:а|ов)?|мес(?:яц|яцев)?|м²|кв\.?\s*м|км|кг|тонн|квт|гц|фз)\b|"
    r"\d{3,5}(?!\d)"
    r")",
    re.IGNORECASE,
)

_ADDRESS_TOKEN_RE = re.compile(
    r"(?<![А-ЯЁа-яёA-Za-z])(?:"
    r"(?:г|ул|д|оф|обл|просп|пр-кт|пр|пер|пом|стр|корп|лит|б-р|наб|пл|ш|кв|мкр|пос|с|р-н)\.|"
    r"(?:город[ауе]?|улиц[аыеу]|дом[ауе]?|офис[ауе]?|почт[а-яё]*|адрес[ауе]?|"
    r"республик[аиеу]|област[ьию]|кра[йяю]|индекс[ауе]?|"
    r"росси[яию]|российск[а-яё]+\s+федераци[а-яё]*|рф|"
    r"шоссе|проезд|бульвар|переулок|помещени[еяю]|строени[еяю]|корпус[ауе]?|"
    r"литер[аыеу]|квартир[аыеу]|этаж[ауе]?|район[ауе]?|а/я)\b"
    r")",
    re.IGNORECASE,
)

_NON_POSTAL_ADDRESS_PHRASE_RE = re.compile(
    r"(?:электронн[а-яё]*|ip|айпи|сетев[а-яё]*|web|веб|сайт[а-яё]*)[-\s]+адрес[а-яё]*",
    re.IGNORECASE,
)

_CUSTOMER_ROLE_RE = re.compile(
    r"\b(?:заказчик[а-яё]*|клиент[а-яё]*|покупател[а-яё]*|пользовател[а-яё]*|лицензиат[а-яё]*|арендатор[а-яё]*)\b",
    re.IGNORECASE,
)
_CONTRACTOR_ROLE_RE = re.compile(
    r"\b(?:исполнител[а-яё]*|подрядчик[а-яё]*|продавец|продавц[а-яё]*|поставщик[а-яё]*|лицензиар[а-яё]*|арендодател[а-яё]*)\b",
    re.IGNORECASE,
)
_OPERATOR_ROLE_RE = re.compile(
    r"\b(?:оператор[а-яё]*|правообладател[а-яё]*|администраци[а-яё]*|обществ[а-яё]*|сервис[а-яё]*|компани[а-яё]*)\b",
    re.IGNORECASE,
)

_WITHDRAWAL_TRIGGER_RE = re.compile(
    r"(?:"
    r"отзыв[а-яё]*(?:\s+(?:настоящ[а-яё]+|данн[а-яё]+|тако[а-яё]+|указанн[а-яё]+|свое[а-яё]+|субъектом|пользователем|клиентом))*\s+согласи[а-яё]*|"
    r"отозва[а-яё]+(?:\s+(?:настоящ[а-яё]+|данн[а-яё]+|тако[а-яё]+|указанн[а-яё]+|свое[а-яё]+))*\s+согласи[а-яё]*|"
    r"согласи[а-яё]*\s+может\s+быть\s+отозван[оаы]"
    r")",
    re.IGNORECASE,
)

# A bare "отзыва" can refer back to consent, but also to customer feedback.
_WITHDRAWAL_REFERENCE_RE = re.compile(
    r"(?:прекраща[а-яё]+\s+обработк[а-яё]*|уничтожа[а-яё]+\s+(?:персональн[а-яё]+\s+)?данн[а-яё]*)[^.\n]{0,110}"
    r"\b(?:после|с\s+(?:даты|момента|дня))\s+(?:получения\s+)?отзыва\s*[.!?]?$",
    re.IGNORECASE,
)

_CEASE_TRIGGER_RE = re.compile(
    r"(?:"
    r"требован[а-яё]*(?:\s+(?:субъект[а-яё]*|пользовател[а-яё]*|гражданин[а-яё]*|клиент[а-яё]*)){0,2}\s+(?:о\s+)?прекращ[а-яё]*\s+обработк[а-яё]*|"
    r"прекрат[а-яё]+\s+обработк[а-яё]*\s+(?:по\s+требовани[а-яё]*|в\s+течение|не\s+позднее)|"
    r"обяз[а-яё]+\s+прекрат[а-яё]+\s+обработк[а-яё]*"
    r")",
    re.IGNORECASE,
)

_DURATION_RE = re.compile(
    r"(?<![.\d])(\d{1,3})\s*(?:\([^)]{1,35}\)\s*)?"
    r"(календарн[а-яё]+\s+дн[а-яё]*|рабоч[а-яё]+\s+дн[а-яё]*|дн[а-яё]*|сут(?:ок|ки|ках)?|месяц[а-яё]*|мес\.?)(?![а-яёA-Za-z])",
    re.IGNORECASE,
)

_FOREIGN_ADDRESS_RE = re.compile(
    r"\b(?:Казахстан\w*|Алматы|Румыни\w*|Бухарест\w*|Серби\w*|Белград\w*|Германи\w*|"
    r"Germany|Ingolstadt|Belgrade|Serbia|Romania|Kazakhstan|Беларус\w*|Кыргызстан\w*|Узбекистан\w*)\b",
    re.IGNORECASE,
)
_DOMESTIC_ADDRESS_RE = re.compile(
    r"\b(?:РФ|Российск(?:ая|ой|ую) федераци[яию]|Росси(?:я|и|ю|ей)|Татарстан\w*|Иннополис\w*|"
    r"Москв[аыеу]|(?:Санкт-)?Петербург[аеу]?|Казан[ьию]|Новосибирск[аеу]?|Екатеринбург[аеу]?|"
    r"Нижн(?:ий|его|ему|ем)\s+Новгород[аеу]?|Самар[аыеу]|Омск[аеу]?|Челябинск[аеу]?|"
    r"Ростов[аеу]?-на-Дону|Уф[аыеу]|Красноярск[аеу]?|Воронеж[аеу]?|Перм[ьию]|Волгоград[аеу]?|"
    r"Краснодар[аеу]?|Саратов[аеу]?|Тюмен[ьию]|Тольятти|Ижевск[аеу]?|Барнаул[аеу]?|"
    r"Ульяновск[аеу]?|Иркутск[аеу]?|Хабаровск[аеу]?|Ярославл[ьяю]|Владивосток[аеу]?|"
    r"Томск[аеу]?|Оренбург[аеу]?|Рязан[ьию]|Астрахан[ьию]|Пенз[аыеу]|Липецк[аеу]?|"
    r"Калининград[аеу]?|Тул[аыеу]|Курск[аеу]?|Ставропол[ьяю]|Сочи|Твер[ьию]|Брянск[аеу]?)\b",
    re.I,
)
_REGISTRATION_NUMBER_RE = re.compile(r"регистрационн\w*\s+(?:номер|№)\s*[:№–—-]?\s*$", re.I)
_LISTED_DESTINATION_RE = re.compile(
    r"\b(?:стран\w*|государств\w*)\s*,?\s*(?:"
    r"включ[её]нн\w*\s+в\s+перечень|из\s+перечня|"
    r"обеспечива\w*\s+адекватную\s+защиту)",
    re.I,
)

_DURATION_VALIDITY_PREFIX_RE = re.compile(
    r"(?:срок\s+действия|действует(?:\s+(?:в\s+течение|на\s+срок))?|хранит(?:ся|ься)\s+(?:в\s+архиве\s+)?в\s+течение)\s*$",
    re.IGNORECASE,
)

_EXTENSION_CARVEOUT_RE = re.compile(
    r"(?:продл[а-яё]*|увеличен[а-яё]*)[^.\n]{0,60}5\s*(?:\([^)]{1,20}\)\s*)?рабоч[а-яё]*\s+дн",
    re.IGNORECASE,
)
_REASONED_NOTICE_RE = re.compile(r"мотивирован[а-яё]*", re.IGNORECASE)

_CROSS_BORDER_NON_PRIOR_PATTERNS = (
    re.compile(r"либо\s+после\s+направления\s+(?:соответствующего\s+)?уведомлени[а-яё]*", re.IGNORECASE),
    re.compile(r"после\s+начала\s+(?:осуществления\s+)?трансграничн[а-яё]*", re.IGNORECASE),
    re.compile(r"после\s+(?:фактической\s+)?передачи[^.\n]{0,60}уведомлен[а-яё]*", re.IGNORECASE),
    re.compile(r"в\s+течение\s+\d+\s+[^.\n]{0,25}после\s+(?:начала\s+)?(?:трансграничн|передачи)", re.IGNORECASE),
    re.compile(r"уведомлен[а-яё]*[^.\n]{0,40}направля[а-яё]*[^.\n]{0,30}после\s+(?:начала|передачи)", re.IGNORECASE),
)

_NEGATED_PREFIX_RE = re.compile(
    r"(?:не\s+(?:допускается|осуществляется|производится|направляется|может\s+направляться)|запрещается|нельзя)\s+$",
    re.IGNORECASE,
)

_NEGATED_SUFFIX_RE = re.compile(
    r"^[^.,;!\n]{0,40}\b(?:не\s+(?:допускается|осуществляется|производится|разрешается|допустим[оа]?|применяется)|запрещен[оа]?|запрещается)\b",
    re.IGNORECASE,
)

_PRIOR_SAFEGUARD_RE = re.compile(
    r"до\s+начала\s+(?:осуществления\s+)?(?:трансграничн[а-яё]*\s+)?передач[а-яё]*",
    re.IGNORECASE,
)

_SECTION_HEADING_RE = re.compile(r"(?:^|\n)[ \t]*(РАЗДЕЛ|Раздел)\s+(\d+)(?=\b|\.)")
_ANNEX_HEADING_RE = re.compile(r"(?:^|\n)[ \t]*(ПРИЛОЖЕНИЕ|Приложение)\s*(?:№\s*)?(\d+)(?=\b|\.)")
_CLAUSE_HEADING_RE = re.compile(r"(?:^|\n)[ \t]*(\d+(?:\.\d+)*)\.(?:\s|$)")

_INTERNAL_REF_RE = re.compile(
    r"(?<![А-ЯЁа-яёA-Za-z])(п\.|пп\.|пункт[а-яё]*|раздел[а-яё]*|приложени[а-яё]*)\s*(?:№\s*)?(\d+(?:\.\d+)*)(?!\d)",
    re.IGNORECASE,
)

_EXTERNAL_STATUTE_AFTER_RE = re.compile(
    r"^(?:\s*,?\s*(?:п\.|пп\.|пункт[а-яё]*|ч\.|част[а-яё]*|абз\.|подп\.|ст\.|стать[а-яё]*)\s*\d+(?:\.\d+)*)*"
    r"(?:\s*,?\s*(?:ст\.|стать[а-яё]*|ч\.|част[а-яё]*|абз\.|подп\.|ФЗ|фз|ФКЗ|фкз|ГК|КоАП|ЗоЗПП|НК|ТК|АПК|ГПК|УК|УПК|РФ|"
    r"Федерального\s+закона|Закона\s+РФ|Конституции)\b|\s*-\s*(?:ФЗ|фз|ФКЗ|фкз))",
)

_EXTERNAL_STATUTE_BEFORE_RE = re.compile(
    r"(?:ст\.|стать[а-яё]*|ч\.|част[а-яё]*)\s*\d+(?:\.\d+)*\s*$",
    re.IGNORECASE,
)

_ALL_FIVE_CHECKS_TRUE = {
    "applies_to_block": True,
    "explicit_adverse_trigger": True,
    "not_mitigated_by_supplied_exception": True,
    "context_sufficient": True,
    "quote_includes_action_and_trigger": True,
}


def _sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    sentence_starts = [0] + [m.end() for m in _SENTENCE_SPLIT_RE.finditer(text)]
    context_start = max(x for x in sentence_starts if x <= start)
    tail = _SENTENCE_TAIL_RE.search(text[end:])
    context_end = end + tail.end() if tail else len(text)
    if end and end <= len(text) and text[end - 1] in ".!?":
        context_end = end
    return context_start, context_end


def _build_evidence(block: dict, start: int, end: int) -> dict:
    source = block["text"]
    quote = source[start:end]
    context_start, context_end = _sentence_bounds(source, start, end)
    offset = block.get("start", 0)
    return {
        "quote_original": quote,
        "quote": quote,
        "quote_start": offset + start,
        "quote_end": offset + end,
        "quote_match": "exact",
        "context": source[context_start:context_end],
        "context_start": offset + context_start,
        "context_end": offset + context_end,
    }


def _make_risk(
    block: dict,
    start: int,
    end: int,
    *,
    criterion_id: str,
    category: str,
    legal_source: str,
    severity: str,
    reason: str,
    suggestion: str,
    related_block_ids: list[str] | None = None,
) -> dict:
    evidence = _build_evidence(block, start, end)
    return {
        "block_id": block["id"],
        "criterion_id": criterion_id,
        "category": category,
        "legal_source": legal_source,
        "severity": severity,
        "source": "deterministic_tool",
        **evidence,
        "reason": reason,
        "suggestion": suggestion,
        "related_block_ids": list(related_block_ids or []),
        "review_status": "verified_by_tool",
        "decision_checks": dict(_ALL_FIVE_CHECKS_TRUE),
    }


def _make_relation(
    left_block: dict,
    left_start: int,
    left_end: int,
    right_block: dict,
    right_start: int,
    right_end: int,
    *,
    explanation: str,
    kind: str = "contradiction",
) -> dict:
    left_offset = left_block.get("start", 0)
    right_offset = right_block.get("start", 0)
    return {
        "left_id": left_block["id"],
        "right_id": right_block["id"],
        "kind": kind,
        "source": "deterministic_tool",
        "left_quote": left_block["text"][left_start:left_end],
        "left_start": left_offset + left_start,
        "left_end": left_offset + left_end,
        "right_quote": right_block["text"][right_start:right_end],
        "right_start": right_offset + right_start,
        "right_end": right_offset + right_end,
        "explanation": explanation,
        "review_status": "verified_by_tool",
    }


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _detect_party_role(block: dict, pos: int) -> str | None:
    """Identify whether a postal occurrence belongs to customer, contractor, or operator."""
    text = block["text"]
    local = text[max(0, pos - 140) : pos]
    candidates = []
    for role, pattern in (
        ("customer", _CUSTOMER_ROLE_RE),
        ("contractor", _CONTRACTOR_ROLE_RE),
    ):
        matches = list(pattern.finditer(local))
        if matches:
            candidates.append((matches[-1].end(), role))
    if candidates:
        candidates.sort()
        return candidates[-1][1]
    header = (block.get("semantic_title") or "") + " " + text[:120]
    has_cust = bool(_CUSTOMER_ROLE_RE.search(header))
    has_contr = bool(_CONTRACTOR_ROLE_RE.search(header))
    if has_cust and not has_contr:
        return "customer"
    if has_contr and not has_cust:
        return "contractor"
    if _OPERATOR_ROLE_RE.search(local) or _OPERATOR_ROLE_RE.search(header):
        return "operator"
    return None


def _expand_postal_snippet(text: str, start: int, end: int, max_len: int = 90) -> tuple[int, int]:
    """Expand a postal code match to a clean readable address snippet inside the same line/clause."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)
    sent_start, sent_end = _sentence_bounds(text, start, end)
    while sent_end < len(text) and re.search(r"\b(?:г|ул|д|корп|стр|оф|пом|кв)\.$", text[start:sent_end].rstrip(), re.I):
        _, next_end = _sentence_bounds(text, start, min(sent_end + 1, len(text)))
        if next_end <= sent_end:
            break
        sent_end = next_end
    seg_start = max(line_start, sent_start)
    seg_end = min(line_end, sent_end)
    if seg_end - seg_start <= max_len:
        s, e = seg_start, seg_end
    else:
        s = max(seg_start, start - 25)
        e = min(seg_end, end + 45)
        if s > seg_start:
            sp = text.find(" ", s, start)
            if sp != -1:
                s = sp + 1
        if e < seg_end:
            sp = text.rfind(" ", end, e)
            if sp != -1:
                e = sp
    while s < start and text[s].isspace():
        s += 1
    while e > end and text[e - 1].isspace():
        e -= 1
    return s, e


def _is_valid_rf_postal(code: str) -> bool:
    return len(code) == 6 and code.isascii() and code.isdigit() and code[0] in "123456"


def _has_address_context(text: str, start: int, end: int) -> bool:
    """Return True if an address token appears near the match without crossing paragraph breaks."""
    left_limit = max(0, start - 60)
    para_break = text.rfind("\n\n", left_limit, start)
    if para_break >= 0:
        left_limit = para_break + 2
    right_limit = min(len(text), end + 80)
    para_break_r = text.find("\n\n", end, right_limit)
    if para_break_r >= 0:
        right_limit = para_break_r
    window = text[left_limit:start] + " " + text[end:right_limit]
    cleaned = _NON_POSTAL_ADDRESS_PHRASE_RE.sub(" ", window)
    return bool(_ADDRESS_TOKEN_RE.search(cleaned))


def validate_inn(inn: str) -> bool:
    """Validate Russian INN (10-digit legal entity or 12-digit individual/IE) checksum."""
    if not isinstance(inn, str):
        return False
    inn = inn.strip()
    if not inn.isascii() or not inn.isdigit() or set(inn) == {"0"}:
        return False
    digits = [int(ch) for ch in inn]
    if len(digits) == 10:
        weights = (2, 4, 10, 3, 5, 9, 4, 6, 8)
        check = (sum(d * w for d, w in zip(digits[:9], weights)) % 11) % 10
        return check == digits[9]
    if len(digits) == 12:
        w11 = (7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
        w12 = (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
        c11 = (sum(d * w for d, w in zip(digits[:10], w11)) % 11) % 10
        c12 = (sum(d * w for d, w in zip(digits[:11], w12)) % 11) % 10
        return c11 == digits[10] and c12 == digits[11]
    return False


def validate_ogrn(ogrn: str) -> bool:
    """Validate Russian OGRN (13-digit) or OGRNIP (15-digit) checksum."""
    if not isinstance(ogrn, str):
        return False
    ogrn = ogrn.strip()
    if not ogrn.isascii() or not ogrn.isdigit() or set(ogrn) == {"0"}:
        return False
    if len(ogrn) == 13:
        return (int(ogrn[:12]) % 11) % 10 == int(ogrn[12])
    if len(ogrn) == 15:
        return (int(ogrn[:14]) % 13) % 10 == int(ogrn[14])
    return False


def check_requisites_and_postal_codes(blocks) -> tuple[list[dict], list[dict]]:
    """Detect invalid INN/OGRN checksums, malformed RF postal codes, and cross-block postal mismatches."""
    risks: list[dict] = []
    relations: list[dict] = []
    seen_spans: set[tuple[str, int, int]] = set()
    postal_occurrences: list[dict] = []

    for block in blocks:
        text = block["text"]
        block_id = block["id"]

        for m in _INN_RE.finditer(text):
            digits = m.group(1)
            if not validate_inn(digits):
                span_key = (block_id, m.start(), m.end())
                if span_key in seen_spans:
                    continue
                seen_spans.add(span_key)
                reason = (
                    f"Некорректный ИНН «{digits}» (длина {len(digits)} цифр): не проходит проверку длины или контрольной суммы."
                )
                suggestion = "Проверьте реквизит ИНН по выписке ЕГРЮЛ/ЕГРИП (10 цифр для юрлица, 12 цифр для ИП/физлица) и исправьте опечатку."
                risks.append(
                    _make_risk(
                        block,
                        m.start(),
                        m.end(),
                        criterion_id="requisites_or_postal_defect",
                        category="other",
                        legal_source="Реквизиты документа; ГК РФ, ст. 54; 152-ФЗ, ст. 9 (ч. 4)",
                        severity="medium",
                        reason=reason,
                        suggestion=suggestion,
                    )
                )

        for m in _OGRN_RE.finditer(text):
            label = m.group(1).upper()
            digits = m.group(2)
            expected_len = 15 if label == "ОГРНИП" else 13
            if len(digits) != expected_len or not validate_ogrn(digits):
                span_key = (block_id, m.start(), m.end())
                if span_key in seen_spans:
                    continue
                seen_spans.add(span_key)
                reason = (
                    f"Некорректный {label} «{digits}» (длина {len(digits)} цифр, ожидается {expected_len}): "
                    "не проходит проверку длины или контрольного разряда."
                )
                suggestion = f"Сверьте {label} с актуальной выпиской ЕГРЮЛ/ЕГРИП и исправьте номер."
                risks.append(
                    _make_risk(
                        block,
                        m.start(),
                        m.end(),
                        criterion_id="requisites_or_postal_defect",
                        category="other",
                        legal_source="Реквизиты документа; ГК РФ, ст. 54; 152-ФЗ, ст. 9 (ч. 4)",
                        severity="medium",
                        reason=reason,
                        suggestion=suggestion,
                    )
                )

        for m in _POSTAL_CANDIDATE_RE.finditer(text):
            code = m.group(1)
            prefix = text[max(0, m.start() - 40) : m.start()]
            suffix = text[m.end() : min(len(text), m.end() + 25)]
            if _REQUISITE_PREFIX_RE.search(prefix) or _REGISTRATION_NUMBER_RE.search(prefix):
                continue
            if _PHONE_PREFIX_RE.search(prefix):
                continue
            if _MONEY_OR_UNIT_SUFFIX_RE.search(suffix):
                continue
            if not _has_address_context(text, m.start(), m.end()):
                continue

            # Keep city abbreviations such as "г." inside the address.
            start, end = _sentence_bounds(text, m.start(), m.end())
            if re.search(r"\bг\.$", text[m.end():end].rstrip(), re.I):
                _, end = _sentence_bounds(text, m.start(), min(end + 1, len(text)))
            # A sentence may list offices in several countries. Prefer the closest explicit marker.
            def nearest(pattern):
                return min((max(m.start() - place.end(), place.start() - m.end(), 0)
                            for place in pattern.finditer(text, start, end)), default=float("inf"))

            # A country list before the address label does not override its explicit location.
            label = re.search(r"\bадрес\s*:\s*$", text[start:m.start()], re.I)
            if label and (_DOMESTIC_ADDRESS_RE.search(text, m.end(), end) or
                          _FOREIGN_ADDRESS_RE.search(text, m.end(), end)):
                start = m.start()
            if nearest(_FOREIGN_ADDRESS_RE) < nearest(_DOMESTIC_ADDRESS_RE):
                continue
            is_valid = _is_valid_rf_postal(code)
            snip_start, snip_end = _expand_postal_snippet(text, m.start(), m.end())
            occ = {
                "block": block,
                "block_id": block_id,
                "code": code,
                "is_valid": is_valid,
                "start": m.start(),
                "end": m.end(),
                "snip_start": snip_start,
                "snip_end": snip_end,
                "role": _detect_party_role(block, m.start()),
            }
            postal_occurrences.append(occ)

            if not is_valid:
                span_key = (block_id, m.start(), m.end())
                if span_key in seen_spans:
                    continue
                seen_spans.add(span_key)
                if len(code) != 6:
                    reason = (
                        f"В адресном контексте указан некорректный почтовый индекс РФ «{code}» "
                        f"({len(code)} цифр вместо 6 — вероятная опечатка)."
                    )
                else:
                    reason = (
                        f"В адресном контексте указан несуществующий почтовый индекс РФ «{code}» "
                        "(допустимые первые цифры индекса РФ — от 1 до 6)."
                    )
                suggestion = "Уточните и исправьте 6-значный почтовый индекс РФ, чтобы адрес для уведомлений и корреспонденции был однозначным."
                risks.append(
                    _make_risk(
                        block,
                        snip_start,
                        snip_end,
                        criterion_id="requisites_or_postal_defect",
                        category="other",
                        legal_source="Реквизиты документа; ГК РФ, ст. 54; 152-ФЗ, ст. 9 (ч. 4)",
                        severity="medium",
                        reason=reason,
                        suggestion=suggestion,
                    )
                )

    seen_rel: set[tuple[str, str, str, str]] = set()
    invalid_risk_links: dict[tuple[str, int, int], set[str]] = {}
    for i, a in enumerate(postal_occurrences):
        for b in postal_occurrences[i + 1 :]:
            if a["block_id"] == b["block_id"] or a["code"] == b["code"]:
                continue
            code_a, code_b = a["code"], b["code"]
            is_typo_pair = (
                code_a in code_b
                or code_b in code_a
                or _levenshtein(code_a, code_b) <= 2
            )
            distinct_bilateral = (
                a["role"] in ("customer", "contractor")
                and b["role"] in ("customer", "contractor")
                and a["role"] != b["role"]
            )
            if distinct_bilateral:
                continue
            if not is_typo_pair or (a["is_valid"] and b["is_valid"]):
                continue

            left, right = a, b
            rel_key = (
                min(left["block_id"], right["block_id"]),
                max(left["block_id"], right["block_id"]),
                min(code_a, code_b),
                max(code_a, code_b),
            )
            if rel_key in seen_rel:
                continue
            seen_rel.add(rel_key)

            explanation = (
                f"Расхождение почтового индекса между блоками: «{code_a}» и «{code_b}». "
                "Проверьте формат и возможную опечатку в адресе."
            )
            relations.append(
                _make_relation(
                    left["block"],
                    left["snip_start"],
                    left["snip_end"],
                    right["block"],
                    right["snip_start"],
                    right["snip_end"],
                    explanation=explanation,
                )
            )
            if not left["is_valid"]:
                invalid_risk_links.setdefault((left["block_id"], left["start"], left["end"]), set()).add(right["block_id"])
            if not right["is_valid"]:
                invalid_risk_links.setdefault((right["block_id"], right["start"], right["end"]), set()).add(left["block_id"])

    if invalid_risk_links:
        for risk in risks:
            for (bid, pos_s, pos_e), targets in invalid_risk_links.items():
                if risk["block_id"] == bid:
                    offset = next((b.get("start", 0) for b in blocks if b["id"] == bid), 0)
                    if risk["quote_start"] <= offset + pos_s and offset + pos_e <= risk["quote_end"]:
                        risk["related_block_ids"] = sorted(set(risk["related_block_ids"]) | targets)

    return risks, relations


def _classify_duration_unit(raw_unit: str) -> str:
    unit = raw_unit.lower()
    if "рабоч" in unit:
        return "business_days"
    if "мес" in unit:
        return "months"
    return "calendar_days"


def check_statutory_deadlines_152fz(blocks, doc_type: str = "unknown") -> list[dict]:
    """Check 152-FZ Art. 21(5) consent withdrawal and Art. 21(5.1) cease-processing deadlines."""
    if doc_type not in _SUPPORTED_152FZ_DOC_TYPES:
        return []
    risks: list[dict] = []
    seen: set[tuple[str, int, int, str]] = set()

    for block in blocks:
        text = block["text"]
        block_id = block["id"]

        previous_withdrawal = False
        retention_start = None
        for sent_m in re.finditer(r"[^.!?\n]+(?:[.!?]+|$)", text):
            sent_start, sent_end = sent_m.start(), sent_m.end()
            sentence = text[sent_start:sent_end]
            if not sentence.strip():
                continue

            # "До отзыва согласия" describes retention, not a deadline after withdrawal.
            linked_start = retention_start if re.match(
                r"\s*после этого\s+(?:(?:оператор|компания|исполнитель|администрация)\s+)?"
                r"(?:(?:персональные )?данные\s+)?(?:удаля|уничтож)\w*\b", sentence, re.I
            ) else None
            retention_start = sent_start if re.search(
                r"\bдо\s+(?:момента\s+)?отзыва\s+согласия[.!?]*\s*$", sentence, re.I
            ) else None
            explicit_withdrawal = any(
                not re.search(r"\bдо\s+(?:момента\s+)?$", sentence[:match.start()], re.I)
                for match in _WITHDRAWAL_TRIGGER_RE.finditer(sentence)
            )
            after_withdrawal = next((
                match.end() for match in _WITHDRAWAL_TRIGGER_RE.finditer(sentence)
                if re.search(r"\bдо\s+(?:момента\s+)?$", sentence[:match.start()], re.I)
                and re.match(r"\s*[,;]?\s*(?:после чего|затем|далее)\b", sentence[match.end():], re.I)
            ), None)
            direct_withdrawal = linked_start is not None or explicit_withdrawal or (
                previous_withdrawal and bool(_WITHDRAWAL_REFERENCE_RE.search(sentence))
            )
            previous_withdrawal = explicit_withdrawal
            has_cease = bool(_CEASE_TRIGGER_RE.search(sentence))
            if not direct_withdrawal and after_withdrawal is None and not has_cease:
                continue

            durations = list(_DURATION_RE.finditer(sentence))
            if not durations:
                continue

            has_extension_carveout = bool(
                _EXTENSION_CARVEOUT_RE.search(sentence) and _REASONED_NOTICE_RE.search(sentence)
            )

            for dm in durations:
                has_withdrawal = direct_withdrawal or (
                    after_withdrawal is not None and
                    re.search(r"уничтож|удал[ияе]|прекра[тщ]", sentence[after_withdrawal:dm.start()], re.I)
                )
                d_prefix = sentence[max(0, dm.start() - 35) : dm.start()]
                if _DURATION_VALIDITY_PREFIX_RE.search(d_prefix):
                    continue
                value = int(dm.group(1))
                unit_kind = _classify_duration_unit(dm.group(2))
                raw_dur = dm.group(0).strip()

                q_start = sent_start if linked_start is None else linked_start
                q_end = sent_end
                while q_start < q_end and text[q_start].isspace():
                    q_start += 1
                while q_end > q_start and text[q_end - 1].isspace():
                    q_end -= 1

                if has_withdrawal:
                    violated = (
                        (unit_kind == "calendar_days" and value > 30)
                        or (unit_kind == "business_days" and value > 21)
                        or (unit_kind == "months" and value >= 2)
                    )
                    if violated:
                        legal_source = "152-ФЗ, ст. 21 (ч. 5)"
                        key = (block_id, q_start, q_end, legal_source)
                        if key not in seen:
                            seen.add(key)
                            risks.append(
                                _make_risk(
                                    block,
                                    q_start,
                                    q_end,
                                    criterion_id="withdrawal_blocked_or_penalized",
                                    category="withdrawal",
                                    legal_source=legal_source,
                                    severity="high",
                                    reason=(
                                        f"Срок реагирования на отзыв согласия ({raw_dur}) превышает предел 30 календарных дней, "
                                        "установленный ч. 5 ст. 21 152-ФЗ."
                                    ),
                                    suggestion=(
                                        "Сократите срок прекращения обработки и уничтожения ПДн после отзыва согласия "
                                        "до не более чем 30 календарных дней (с сохранением только законных оснований)."
                                    ),
                                )
                            )
                        continue

                if has_cease and not has_withdrawal:
                    if unit_kind == "business_days":
                        if value <= 10:
                            continue
                        if has_extension_carveout and value <= 15:
                            continue
                        violated = True
                    elif unit_kind == "calendar_days":
                        violated = value > 14
                    else:
                        violated = value >= 1

                    if violated:
                        legal_source = "152-ФЗ, ст. 21 (ч. 5.1)"
                        key = (block_id, q_start, q_end, legal_source)
                        if key not in seen:
                            seen.add(key)
                            risks.append(
                                _make_risk(
                                    block,
                                    q_start,
                                    q_end,
                                    criterion_id="withdrawal_blocked_or_penalized",
                                    category="withdrawal",
                                    legal_source=legal_source,
                                    severity="high",
                                    reason=(
                                        f"Срок прекращения обработки по требованию субъекта ({raw_dur}) превышает "
                                        "установленные ч. 5.1 ст. 21 152-ФЗ 10 рабочих дней без оговорки о продлении "
                                        "не более чем на 5 рабочих дней с мотивированным уведомлением."
                                    ),
                                    suggestion=(
                                        "Приведите срок к 10 рабочим дням с момента получения требования; при необходимости "
                                        "укажите право продления не более чем на 5 рабочих дней с направлением мотивированного уведомления."
                                    ),
                                )
                            )

    return risks


def check_cross_border_notice_152fz(blocks, doc_type: str = "unknown") -> list[dict]:
    """Detect non-prior Roskomnadzor notification wording for cross-border transfers (Art. 12 152-FZ)."""
    if doc_type not in _SUPPORTED_152FZ_DOC_TYPES:
        return []
    risks: list[dict] = []
    seen_spans: set[tuple[str, int, int]] = set()

    for block in blocks:
        text = block["text"]
        block_id = block["id"]
        matched_ranges: list[tuple[int, int]] = []

        for pattern in _CROSS_BORDER_NON_PRIOR_PATTERNS:
            for m in pattern.finditer(text):
                prefix = text[max(0, m.start() - 35) : m.start()]
                suffix = text[m.end() : min(len(text), m.end() + 65)]
                if _NEGATED_PREFIX_RE.search(prefix) or _NEGATED_SUFFIX_RE.search(suffix):
                    continue
                s_start, s_end = _sentence_bounds(text, m.start(), m.end())
                sentence = text[s_start:s_end]
                if (pattern is _CROSS_BORDER_NON_PRIOR_PATTERNS[0]
                        and _LISTED_DESTINATION_RE.search(sentence)
                        and not re.search(r"\bдо\b[^,.;]{0,40}\bлибо\s+после", sentence, re.I)):
                    continue
                if (
                    pattern is not _CROSS_BORDER_NON_PRIOR_PATTERNS[0]
                    and _PRIOR_SAFEGUARD_RE.search(sentence)
                    and "либо после" not in sentence.lower()
                    and "или после" not in sentence.lower()
                ):
                    continue
                if any(max(s_start, rs) < min(s_end, re_) for rs, re_ in matched_ranges):
                    continue
                matched_ranges.append((s_start, s_end))
                q_start, q_end = s_start, s_end
                while q_start < q_end and text[q_start].isspace():
                    q_start += 1
                while q_end > q_start and text[q_end - 1].isspace():
                    q_end -= 1
                span_key = (block_id, q_start, q_end)
                if span_key in seen_spans:
                    continue
                seen_spans.add(span_key)
                risks.append(
                    _make_risk(
                        block,
                        q_start,
                        q_end,
                        criterion_id="cross_border_unbounded",
                        category="cross_border",
                        legal_source="152-ФЗ, ст. 12 (ч. 3, ч. 8–10)",
                        severity="high",
                        reason=(
                            "Формулировка допускает уведомление Роскомнадзора после начала или фактической "
                            "трансграничной передачи ПДн, тогда как ст. 12 152-ФЗ требует предварительного уведомления до начала передачи."
                        ),
                        suggestion=(
                            "Исключите возможность уведомления после начала/передачи и закрепите обязанность направить "
                            "уведомление в Роскомнадзор строго до начала осуществления трансграничной передачи ПДн."
                        ),
                    )
                )

    return risks


def extract_cross_references(blocks) -> list[dict]:
    """Extract and resolve internal cross-references (п./раздел/приложение), excluding external statutes."""
    section_owners: dict[str, tuple[str, int, int]] = {}

    for block in blocks:
        text = block["text"]
        block_id = block["id"]
        base = block.get("start", 0)

        for m in _SECTION_HEADING_RE.finditer(text):
            label_start = m.start(1)
            label_end = m.end(2)
            num = m.group(2)
            section_owners.setdefault(f"section:{num}", (block_id, base + label_start, base + label_end))
            section_owners.setdefault(num, (block_id, base + label_start, base + label_end))

        for m in _ANNEX_HEADING_RE.finditer(text):
            label_start = m.start(1)
            label_end = m.end(2)
            num = m.group(2)
            section_owners.setdefault(f"annex:{num}", (block_id, base + label_start, base + label_end))

        for m in _CLAUSE_HEADING_RE.finditer(text):
            num = m.group(1)
            label_start = m.start(1)
            label_end = m.end(1)
            section_owners.setdefault(num, (block_id, base + label_start, base + label_end))

    refs: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    for block in blocks:
        text = block["text"]
        block_id = block["id"]
        base = block.get("start", 0)

        for m in _INTERNAL_REF_RE.finditer(text):
            prefix = m.group(1)
            key = m.group(2)
            after = text[m.end() : m.end() + 45]
            before = text[max(0, m.start() - 35) : m.start()]

            if _EXTERNAL_STATUTE_AFTER_RE.search(after):
                continue
            if _EXTERNAL_STATUTE_BEFORE_RE.search(before):
                continue

            prefix_low = prefix.lower()
            if prefix_low.startswith("приложени"):
                owner = section_owners.get(f"annex:{key}")
            elif prefix_low.startswith("раздел"):
                owner = section_owners.get(f"section:{key}") or section_owners.get(key)
            else:
                owner = section_owners.get(key)

            if not owner:
                continue
            owner_block_id, owner_start, owner_end = owner
            if owner_block_id == block_id:
                continue

            ref_label = re.sub(r"\s+", " ", m.group(0).strip())
            dedup_key = (block_id, owner_block_id, ref_label)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            refs.append(
                {
                    "left_id": block_id,
                    "right_id": owner_block_id,
                    "ref_label": ref_label,
                    "left_start": base + m.start(),
                    "left_end": base + m.end(),
                    "right_start": owner_start,
                    "right_end": owner_end,
                }
            )

    return refs


def run_deterministic_validators(blocks, doc_type: str = "unknown") -> dict:
    """Run all pure-Python deterministic validators and return combined risks, relations, and cross-references."""
    req_risks, req_relations = check_requisites_and_postal_codes(blocks)
    deadline_risks = check_statutory_deadlines_152fz(blocks, doc_type=doc_type)
    cross_border_risks = check_cross_border_notice_152fz(blocks, doc_type=doc_type)
    cross_references = extract_cross_references(blocks)
    return {
        "risks": req_risks + deadline_risks + cross_border_risks,
        "relations": req_relations,
        "cross_references": cross_references,
    }


# v9 drafting checks run on the original text, independently of model risk metrics.
_RU_UNITS = dict(zip("ноль один два три четыре пять шесть семь восемь девять десять одиннадцать "
                     "двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать "
                     "восемнадцать девятнадцать".split(), range(20)))
_RU_UNITS.update(одна=1, одно=1, две=2)
_RU_UNITS.update(zip("двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split(),
                     range(20, 100, 10)))
_RU_UNITS.update(zip("сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот".split(),
                     range(100, 1000, 100)))


def _written_amount(value):
    total = part = 0
    for word in value.casefold().split():
        if word in _RU_UNITS:
            part += _RU_UNITS[word]
        elif re.fullmatch(r"тысяч[аи]?|миллион(?:а|ов)?|миллиард(?:а|ов)?", word):
            scale = 1000 if word.startswith("тысяч") else 10**6 if word.startswith("миллион") else 10**9
            total += (part or 1) * scale
            part = 0
        else:
            return None
    return total + part


_DRAFT_NUM = r"\d+(?:\.\d+)*"
_DRAFT_REF_LIST = re.compile(
    rf"(?<![А-ЯЁа-яёA-Za-z])(подп\.|подпункт[а-яё]*|п\.\s*п\.|пп\.|п\.|пункт[а-яё]*|раздел[а-яё]*|приложени[а-яё]*)"
    rf"[ \t\u00a0]*(?:№[ \t\u00a0]*)?({_DRAFT_NUM}(?:[ \t\u00a0]*(?:,|и\b|или\b|а также\b)"
    rf"[ \t\u00a0]*(?:№[ \t\u00a0]*)?{_DRAFT_NUM})*)", re.I
)
_RUBLES = r"(?:руб(?:л(?:ей|я|ь))?\.?(?!\w)|₽)"
_MONEY_GAP = r"[ \t\u00a0\u202f]{0,20}"
_AMOUNT_PATTERN = re.compile(
    rf"(?<![\d.,])(?<!\d[ \u00a0\u202f])(?P<digits>\d[\d \u00a0\u202f]{{0,39}})(?:[.,]\d{{1,2}})?"
    rf"{_MONEY_GAP}(?P<rub_before>{_RUBLES})?{_MONEY_GAP}\((?P<words>[а-яё0-9 \u00a0\u202f]{{1,180}})\)"
    rf"{_MONEY_GAP}(?P<rub_after>{_RUBLES})?", re.I
)
_MONTHS = {name: i for i, name in enumerate(
    "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split(), 1)}
_DATE_WORDS = rf'[«"]?\d{{1,2}}[»"]?\s+(?:{"|".join(_MONTHS)})\s+\d{{4}}'
_DATE_TOKEN = rf"(\d{{1,2}}\.\d{{1,2}}\.\d{{4}}|{_DATE_WORDS})(?:\s*(?:г\.|года\b))?"
_DATE_RANGES = (
    re.compile(rf"\bс\s+{_DATE_TOKEN}\s+(?:до|по)\s+{_DATE_TOKEN}(?!\w)", re.I),
    re.compile(rf"\bдата\s+начала\s*[:–—-]?\s*{_DATE_TOKEN}\s*[,;/]?\s*(?:и\s+)?"
               rf"дата\s+окончания\s*[:–—-]?\s*{_DATE_TOKEN}(?!\w)", re.I),
    re.compile(rf"\bвступает\s+в\s+силу\s+(?:с\s+)?{_DATE_TOKEN}\s+и\s+действует\s+(?:до|по)\s+{_DATE_TOKEN}(?!\w)", re.I),
    re.compile(rf"\b(?:период|срок(?:\s+действия)?)\s*:\s*{_DATE_TOKEN}\s*[–—-]\s*{_DATE_TOKEN}(?!\w)", re.I),
)
_POSTAL_FORMS = (
    re.compile(r"\b(?:адрес|индекс)\s*:\s*\d{7,8}(?!\d),\s*(?:(?:г\.|город)\s*)?[А-ЯЁ][а-яё-]+", re.I),
    re.compile(r"\b(?:г\.|город)\s*[А-ЯЁ][а-яё-]+,\s*\d{7,8}(?!\d)", re.I),
)
_WITHDRAWAL = r"(?:после|со\s+дня|с\s+(?:даты|момента))\s+(?:получения\s+)?отзыва\s+(?:(?:настоящего|указанного)\s+)?согласия"
_WITHDRAWAL_SHORT = (
    r"(?:после|со\s+дня|с\s+(?:даты|момента))\s+(?:получения\s+)?отзыва"
    r"(?:\s+(?:(?:настоящего|указанного)\s+)?согласия|\s+(?:субъект\w*|пользовател\w*))?"
    r"(?=[.,;:\n]|$)"
)
_PD_OR_CONSENT_RE = re.compile(r"согласи\w*|персональн\w+\s+данн\w*|\bпдн\b", re.I)
_DATA_ACTION = (r"(?:оператор\s+)?(?:(?:персональн\w+\s+)?данн\w*\s+(?:удаля\w*|уничтожа\w*)|"
                r"(?:удаля\w*|уничтожа\w*)\s+(?:их|(?:персональн\w+\s+)?данн\w*)|"
                r"прекраща\w*\s+обработк\w*|прекращени\w*\s+обработк\w*)")
_DAYS = r"(?:в\s+течение|не\s+позднее|в\s+срок(?:\s+(?:до|не\s+более|не\s+превышающ\w*))?)\s+(\d{1,4})\s+(?:календарных\s+)?дней"
_DEADLINE_FORMS = (
    re.compile(rf"\bданные[^.!?\n]{{0,100}}до (?:момента )?отзыва согласия\.\s+"
               rf"(?:после этого\s+)?оператор (?:удаляет|уничтожает) их {_DAYS}", re.I),
    re.compile(rf"\b{_WITHDRAWAL}[^.!?\n]{{0,60}}?{_DATA_ACTION}[^.!?\n]{{0,80}}?{_DAYS}", re.I),
    re.compile(rf"\b{_DATA_ACTION}[^.!?\n]{{0,80}}?{_DAYS}[^.!?\n]{{0,60}}?{_WITHDRAWAL_SHORT}", re.I),
    re.compile(rf"\b{_DAYS}\s+{_WITHDRAWAL}", re.I),
    re.compile(rf"\b{_DAYS}\s+{_WITHDRAWAL_SHORT}", re.I),
)


def _draft_date(value):
    from datetime import datetime
    if "." in value:
        return datetime.strptime(value, "%d.%m.%Y")
    day, month, year = value.casefold().split()
    return datetime(int(year), _MONTHS[month], int(day.strip('«»"')))


def drafting_errors(text):
    errors = []

    def add_span(start, end, kind, reason):
        errors.append(dict(kind=kind, quote=text[start:end], start=start, end=end, reason=reason))

    def add(m, kind, reason):
        add_span(m.start(), m.end(), kind, reason)

    clauses = set(re.findall(r"(?m)^[ \t]*(\d+(?:\.\d+)*)[.)](?=\s|[А-ЯЁ])", text))
    clauses.update(re.findall(r"(?m)^[ \t]*(\d+(?:\.\d+)+)(?=\s)", text))
    sections = {m[2] for m in _SECTION_HEADING_RE.finditer(text)}
    annexes = {m[2] for m in _ANNEX_HEADING_RE.finditer(text)}
    if len(clauses | sections) >= 2:
        split_heading_numbers = set(re.findall(r"(?m)^[А-ЯЁ][а-яё ]{2,40} (\d+)\. [А-ЯЁ][а-яё ]{2,40}$", text))
        for m in _DRAFT_REF_LIST.finditer(text):
            prefix = m[1].lower()
            after = text[m.end():m.end()+70]
            before = text[max(0, m.start()-60):m.start()]
            if ("\n" in m[0] or re.match(r"[а-яёА-ЯЁA-Za-z]", after)
                    or re.match(r"\.?\s*(?:приказ|условий оказания|федерального закона)", after, re.I)):
                continue
            if (_EXTERNAL_STATUTE_AFTER_RE.search(after) or _EXTERNAL_STATUTE_BEFORE_RE.search(before)
                    or re.match(r"\s*(?:стать|правил|положения|политики|регламента|кодекса|закона)", after, re.I)):
                continue
            for match in re.finditer(_DRAFT_NUM, m[2]):
                n = match[0]
                if n in split_heading_numbers:
                    continue
                if prefix.startswith("приложени"):
                    found = n in annexes
                elif prefix.startswith("раздел"):
                    found = n in sections | clauses
                else:
                    found = n in clauses
                if not found:
                    start = m.start() if match.start() == 0 else m.start(2) + match.start()
                    add_span(start, m.start(2) + match.end(), "reference",
                             "В переданном тексте не найден адресат ссылки. Проверьте комплектность документа.")

    # Compare the ruble part of figures and words, including currency before
    # or inside parentheses. Bound all free-form amount fields.
    for m in _AMOUNT_PATTERN.finditer(text):
        written = m["words"].strip()
        money = re.fullmatch(rf"([а-яё \u00a0\u202f]+?)(?:\s+({_RUBLES}))?(?:\s+\d{{1,2}}\s+коп(?:еек|ейки|ейка)?\.?)?",
                             written, re.I)
        if not money or not (m["rub_before"] or m["rub_after"] or money[2]):
            continue
        words = _written_amount(money[1])
        if words is not None and words != int("".join(m["digits"].split())):
            add(m, "amount", "Суммы цифрами и прописью различаются.")
    for pattern in _DATE_RANGES:
        for m in pattern.finditer(text):
            try:
                begin, end = [_draft_date(value) for value in m.groups()]
            except ValueError:
                continue
            if begin > end:
                add(m, "dates", "Дата окончания раньше даты начала.")
    for pattern in _POSTAL_FORMS:
        for m in pattern.finditer(text):
            # A foreign country mentioned elsewhere in a clause does not
            # change the locality of the address itself.
            if not _FOREIGN_ADDRESS_RE.search(m[0]):
                add(m, "postal", "Сверьте индекс. Для адреса в РФ требуется шесть цифр.")
    seen_deadlines = set()
    for pattern in _DEADLINE_FORMS:
        for m in pattern.finditer(text):
            if int(m[1]) <= 30:
                continue
            window = text[max(0, m.start() - 220):min(len(text), m.end() + 120)]
            if not _PD_OR_CONSENT_RE.search(window):
                continue
            span = (m.start(), m.end())
            if span in seen_deadlines:
                continue
            seen_deadlines.add(span)
            add(m, "deadline", "Срок удаления после отзыва больше 30 дней. Проверьте основания хранения.")
    return sorted(errors, key=lambda e: e["start"])
