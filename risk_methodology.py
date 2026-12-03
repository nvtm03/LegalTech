"""Versioned methodology criteria, sources, decision trees and calibrated examples (v3)."""
from __future__ import annotations

import json

METHODOLOGY_VERSION = "risk-methodology-v3"

CRITERIA_SPECS = (
    {
        "criterion_id": "purpose_open_ended",
        "category": "purpose_and_scope",
        "doc_types": ("consent", "privacy", "terms"),
        "title_ru": "Неограниченные или неопределённые цели и состав ПДн",
        "legal_source": "152-ФЗ, ст. 5 (ч. 2, 4, 5), ст. 9",
        "prompt_rule": (
            "purpose_open_ended (category=purpose_and_scope | legal_source='152-ФЗ, ст. 5 (ч. 2, 4, 5), ст. 9'): "
            "Trigger ONLY if text explicitly allows processing for undefined/arbitrary purposes or collecting any data unrelated to stated goals. "
            "Self-contained quote must include verb/permission + open-ended data or purpose. "
            "Exception: explicit bounded list of data/purposes or anonymized statistics. "
            "Insufficient context -> open_questions: reference to unprovided appendix ('Приложение № 1')."
        ),
        "insufficient_context_ru": "В отрывке дана отсылка к внешнему перечню целей/данных без его текста.",
    },
    {
        "criterion_id": "retention_indefinite",
        "category": "retention",
        "doc_types": ("consent", "privacy", "terms"),
        "title_ru": "Бессрочное хранение ПДн без связи с целью или законом",
        "legal_source": "152-ФЗ, ст. 5 (ч. 7), ст. 21 (ч. 4, 5)",
        "prompt_rule": (
            "retention_indefinite (category=retention | legal_source='152-ФЗ, ст. 5 (ч. 7), ст. 21 (ч. 4, 5)'): "
            "Trigger ONLY if text explicitly sets perpetual/indefinite storage of personal data regardless of achieving the goal. "
            "CRITICAL DISTINCTION: consent validity term ('согласие действует до отзыва') is NOT indefinite data retention after purpose ends. "
            "Exception: bounded by purpose completion, contract duration, or statutory retention requirements. "
            "Insufficient context -> open_questions: block omits retention period completely or defers to an unprovided archive policy."
        ),
        "insufficient_context_ru": "Срок хранения ПДн в представленном фрагменте не раскрыт или вынесен во внешний регламент.",
    },
    {
        "criterion_id": "third_parties_unrestricted",
        "category": "third_parties",
        "doc_types": ("consent", "privacy", "terms"),
        "title_ru": "Неограниченная передача ПДн третьим лицам",
        "legal_source": "152-ФЗ, ст. 6 (ч. 3), ст. 7, ст. 9 (ч. 4)",
        "prompt_rule": (
            "third_parties_unrestricted (category=third_parties | legal_source='152-ФЗ, ст. 6 (ч. 3), ст. 7, ст. 9 (ч. 4)'): "
            "Trigger ONLY if text explicitly authorizes disclosing/transferring personal data to arbitrary/any third parties or for unrelated purposes. "
            "CRITICAL DISTINCTION: mentioning partners in a purpose/analytics recital (e.g. receiving generalized analytics back from partners) does NOT prove personal-data disclosure. "
            "Self-contained quote must include BOTH the transfer/disclosure verb AND unbounded recipients/purposes. "
            "Exception: named recipients or commissioned processing strictly for stated service delivery under confidentiality. "
            "Insufficient context -> open_questions: text says recipient list is published on an external page not included here."
        ),
        "insufficient_context_ru": "Есть отсылка к внешнему перечню партнёров на сайте или неочевидно, передаются ли ПДн или только агрегаты.",
    },
    {
        "criterion_id": "cross_border_unbounded",
        "category": "cross_border",
        "doc_types": ("consent", "privacy", "terms"),
        "title_ru": "Трансграничная передача ПДн без границ объёма, стран или цели",
        "legal_source": "152-ФЗ, ст. 12, ст. 18 (ч. 5)",
        "prompt_rule": (
            "cross_border_unbounded (category=cross_border | legal_source='152-ФЗ, ст. 12, ст. 18 (ч. 5)'): "
            "Trigger ONLY if text explicitly allows cross-border transfer/foreign storage with undefined recipients/purposes/scope or bypasses localization. "
            "CRITICAL DISTINCTION: mere mention of cross-border transfer WITH explicit Art. 12 152-FZ compliance or a narrow concrete goal (e.g. answering a foreign support ticket) is NOT a risk. "
            "Self-contained quote MUST include subject/verb + foreign destination + lack of bounds (NEVER a short noun phrase like 'в любые зарубежные страны'). "
            "Insufficient context -> open_questions: foreign infrastructure mentioned without specifying safeguards, data scope, or RF primary storage."
        ),
        "insufficient_context_ru": "Упомянута трансграничная обработка без раскрытия состава данных, страны или соблюдения процедур ст. 12 152-ФЗ.",
    },
    {
        "criterion_id": "withdrawal_blocked_or_penalized",
        "category": "withdrawal",
        "doc_types": ("consent", "privacy", "terms"),
        "title_ru": "Запрет или несоразмерное затруднение отзыва согласия",
        "legal_source": "152-ФЗ, ст. 9 (ч. 2), ст. 21 (ч. 5)",
        "prompt_rule": (
            "withdrawal_blocked_or_penalized (category=withdrawal | legal_source='152-ФЗ, ст. 9 (ч. 2), ст. 21 (ч. 5)'): "
            "Trigger if text explicitly forbids withdrawal, preserves full identical consent-based processing after withdrawal, or imposes an excessive barrier (e.g. notarized statement / QES for an online form). "
            "Exception: continuing processing after withdrawal strictly on independent statutory grounds (Art. 6 / Art. 21(5) 152-FZ). "
            "Insufficient context -> open_questions: withdrawal right mentioned without explaining channel or post-withdrawal scope."
        ),
        "insufficient_context_ru": "Порядок или последствия отзыва согласия вынесены в другой документ или не раскрыты в фрагменте.",
    },
    {
        "criterion_id": "changes_no_notice",
        "category": "unilateral_changes",
        "doc_types": ("terms", "privacy"),
        "title_ru": "Одностороннее изменение условий без предварительного уведомления",
        "legal_source": "ГК РФ, ст. 310, ст. 450.1",
        "prompt_rule": (
            "changes_no_notice (category=unilateral_changes | legal_source='ГК РФ, ст. 310, ст. 450.1'): "
            "Trigger ONLY if material terms can change unilaterally immediately upon posting without prior notice to the user. "
            "CRITICAL DISTINCTION: evaluate notice separately from exit rights! Do NOT cite lack of exit mechanism under changes_no_notice. "
            "Exception: editorial updates only, or explicit reasonable advance notice before changes take effect."
        ),
        "insufficient_context_ru": "Упомянуто право менять условия, но срок и способ уведомления в фрагменте не указаны.",
    },
    {
        "criterion_id": "changes_no_exit",
        "category": "unilateral_changes",
        "doc_types": ("terms",),
        "title_ru": "Отсутствие права отказаться от договора при изменении условий",
        "legal_source": "ГК РФ, ст. 310, ст. 450.1",
        "prompt_rule": (
            "changes_no_exit (category=unilateral_changes | legal_source='ГК РФ, ст. 310, ст. 450.1'): "
            "Trigger ONLY if the supplied text EXPLICITLY forces changed material/paid terms on the user without an option to reject/cancel or imposes exit penalties. "
            "CRITICAL DISTINCTION (missing clause != risk): if an excerpt states a notice period for changes but simply does not mention termination/exit (which may sit in another section), DO NOT report changes_no_exit as a risk — emit an entry in open_questions instead. "
            "Exception: explicit right to stop using or terminate/disable auto-renewal before changes apply."
        ),
        "insufficient_context_ru": "Порядок изменения и уведомления указан, но право пользователя на отказ/расторжение в данном отрывке не раскрыто.",
    },
    {
        "criterion_id": "liability_intentional_excluded",
        "category": "liability",
        "doc_types": ("terms",),
        "title_ru": "Полное исключение ответственности, включая умышленное нарушение",
        "legal_source": "ГК РФ, ст. 401 (особенно п. 4), ст. 15",
        "prompt_rule": (
            "liability_intentional_excluded (category=liability | legal_source='ГК РФ, ст. 401 (п. 4), ст. 15'): "
            "Trigger ONLY if text broadly waives all liability or explicitly excludes responsibility even for intentional breach / willful misconduct. "
            "Exception: bounded liability cap or exclusion of indirect damages with explicit preservation of intentional breach or statutory liability. "
            "Insufficient context -> open_questions: vague reference 'в пределах закона' without specifying exceptions."
        ),
        "insufficient_context_ru": "Ограничение ответственности сформулировано общо без указания судьбы умышленного нарушения.",
    },
)

DOC_TYPE_GUIDANCE = {
    "consent": (
        "Document type: CONSENT (согласие на обработку ПДн). "
        "Focus on data scope, purposes, retention vs consent term distinction, recipients, cross-border transfers and withdrawal mechanism. "
        "Do NOT apply unilateral_changes or liability checks unless the text explicitly includes contract/offer terms."
    ),
    "privacy": (
        "Document type: PRIVACY POLICY (политика конфиденциальности / обработки ПДн). "
        "Focus on purposes/scope, retention, third-party sharing, cross-border transfer, withdrawal, and policy change notice rules."
    ),
    "terms": (
        "Document type: TERMS OF USE / OFFER (пользовательское соглашение / оферта). "
        "Focus on unilateral_changes (sub-signals changes_no_notice and changes_no_exit separately) and liability; "
        "apply PD criteria only to clauses that explicitly regulate personal data processing."
    ),
    "unknown": (
        "Document type: UNKNOWN. Apply only criteria clearly triggered by explicit clauses in the supplied blocks."
    ),
}

EXAMPLES = (
    {
        "input": {
            "document_type": "terms",
            "blocks": [
                {
                    "id": "b001",
                    "text": "1. Порядок изменения.\nИсполнитель вправе изменять условия Соглашения, предварительно уведомив Заказчика за 10 календарных дней до вступления изменений в силу.",
                }
            ],
        },
        "output": {
            "blocks": [
                {
                    "id": "b001",
                    "title": "Порядок изменения условий",
                    "summary": "Установлено предварительное уведомление об изменениях за 10 дней; порядок расторжения в отрывке не раскрыт.",
                }
            ],
            "open_questions": [
                {
                    "block_id": "b001",
                    "criterion_id": "changes_no_exit",
                    "category": "unilateral_changes",
                    "quote": "Исполнитель вправе изменять условия Соглашения, предварительно уведомив Заказчика за 10 календарных дней до вступления изменений в силу.",
                    "missing_fact": "В представленном отрывке не раскрыто право Заказчика отказаться от договора при несогласии с изменениями.",
                    "question_for_lawyer": "Предусмотрено ли в разделе о расторжении право Заказчика выйти из договора без штрафов до вступления изменений в силу (ст. 310 ГК РФ)?",
                }
            ],
            "risks": [],
        },
    },
    {
        "input": {
            "document_type": "consent",
            "blocks": [
                {
                    "id": "b001",
                    "text": "Согласие может быть отозвано субъектом в любой момент. После отзыва обработка продолжается исключительно при наличии самостоятельных оснований, предусмотренных ст. 6 Федерального закона № 152-ФЗ.",
                }
            ],
        },
        "output": {
            "blocks": [
                {
                    "id": "b001",
                    "title": "Отзыв согласия",
                    "summary": "Предусмотрен отзыв в любой момент; дальнейшая обработка ограничена законными основаниями.",
                }
            ],
            "open_questions": [],
            "risks": [],
        },
    },
    {
        "input": {
            "document_type": "privacy",
            "blocks": [
                {
                    "id": "b001",
                    "text": "2. Сервис может передавать все данные в любые зарубежные страны любым лицам для неопределённых целей.",
                }
            ],
        },
        "output": {
            "blocks": [
                {
                    "id": "b001",
                    "title": "Трансграничная передача данных",
                    "summary": "Закреплена неограниченная передача данных в зарубежные страны любым лицам.",
                }
            ],
            "open_questions": [],
            "risks": [
                {
                    "block_id": "b001",
                    "criterion_id": "cross_border_unbounded",
                    "category": "cross_border",
                    "legal_source": "152-ФЗ, ст. 12, ст. 18 (ч. 5)",
                    "decision_checks": {
                        "applies_to_block": True,
                        "explicit_adverse_trigger": True,
                        "not_mitigated_by_supplied_exception": True,
                        "context_sufficient": True,
                        "quote_includes_action_and_trigger": True,
                    },
                    "quote": "Сервис может передавать все данные в любые зарубежные страны любым лицам для неопределённых целей.",
                    "severity": "high",
                    "reason": "Формулировка допускает трансграничную передачу всех данных неопределённым получателям и для неопределённых целей без ограничивающих оговорок.",
                    "suggestion": "Указать конкретные цели, перечень передаваемых данных, круг получателей и соблюдение требований ст. 12 152-ФЗ.",
                    "related_block_ids": [],
                }
            ],
        },
    },
)


def criteria_for_doc_type(doc_type: str):
    """Return methodology criteria specs applicable to doc_type (all if unknown)."""
    if doc_type in ("consent", "privacy", "terms"):
        return [spec for spec in CRITERIA_SPECS if doc_type in spec["doc_types"]]
    return list(CRITERIA_SPECS)


def risk_instructions(doc_type: str) -> str:
    """Build Harness-Guide structured English prompt for the target doc_type."""
    specs = criteria_for_doc_type(doc_type)
    guidance = DOC_TYPE_GUIDANCE.get(doc_type, DOC_TYPE_GUIDANCE["unknown"])
    criteria_block = "\n".join("- " + spec["prompt_rule"] for spec in specs)
    examples_xml = "\n".join(
        "<example>" + json.dumps(ex, ensure_ascii=False) + "</example>" for ex in EXAMPLES
    )
    return (
        "<role>You are a strict Russian legal-tech drafting-risk extractor. Produce structured JSON with verifiable verbatim Russian quotes and Russian explanations.</role>\n"
        f"<doc_type_focus>\n{guidance}\n</doc_type_focus>\n"
        f"<criteria>\n{criteria_block}\n</criteria>\n"
        "<subsignal_boundaries>\n"
        "Separate distinct signals strictly:\n"
        "1. changes_no_notice != changes_no_exit. Notice alone without mentioning exit in a short excerpt is NEVER changes_no_exit; put it in open_questions if unclear.\n"
        "2. third_parties_unrestricted != purpose/analytics recital. Mentioning partners in analytical goals WITHOUT an explicit personal-data disclosure clause is NOT third_parties_unrestricted.\n"
        "3. retention_indefinite != consent validity term. Do not flag consent valid 'until withdrawal' unless data retention itself is declared perpetual regardless of purpose.\n"
        "4. WRONG quote: 'в любые зарубежные страны' (too short, misses verb and unbounded scope). CORRECT quote: complete clause/sentence showing action + adverse trigger.\n"
        "</subsignal_boundaries>\n"
        "<decision_tree>\n"
        "Follow these steps for EVERY candidate clause:\n"
        "1. Relevance check: Does the block regulate one of the criteria above? If NO -> skip.\n"
        "2. Explicit trigger vs silence: Does the literal wording establish the adverse trigger? If NO (only silence or external reference) -> skip OR route to open_questions if a sensitive gap exists.\n"
        "3. Qualifying exception check: Does the same block or another supplied block in this batch contain an explicit exception/statutory limit (e.g. Art. 6/12/21 152-FZ, prior notice, willful breach exclusion)? If it resolves the issue -> skip; if it narrows it -> cite related_block_ids.\n"
        "4. Sufficiency check: If conclusion depends on an external/missing clause -> put in open_questions (NOT risks). ВАЖНО: Никогда не выдумывай цитаты и не превращай отсутствие соседнего пункта в доказанный риск.\n"
        "5. Verbatim self-contained quote: Fill all 5 boolean decision_checks FIRST, then verify the quote is an exact substring containing BOTH action/subject and risk trigger.\n"
        "</decision_tree>\n"
        f"<examples>\n{examples_xml}\n</examples>\n"
        "<final_instruction>Use ONLY actual block IDs and exact verbatim quotes from <document_blocks>, NEVER copy quotes from <examples>. All 5 decision_checks in every risks[] item MUST be true; route uncertain items to open_questions.</final_instruction>"
    )
