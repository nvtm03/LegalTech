"""Versioned instructions for locating reviewable drafting risks in Russian documents."""
import json

METHODOLOGY_VERSION = "risk-methodology-v2"

DATA_CHECKS = (
    "purpose_and_scope: Does the text authorize open-ended purposes or data beyond an "
    "identified purpose? Distinguish a bounded purpose from a generic recital.",
    "retention: Is continued storage explicitly indefinite or unrelated to a purpose or "
    "stated legal basis? Keep the consent term distinct from the data retention term.",
    "third_parties: Is disclosure unrestricted as to recipients or reasons? Distinguish "
    "processing on instructions for a defined task from disclosure at sole discretion.",
    "cross_border: Identify explicit overseas transfers with an undefined scope or purpose. "
    "A transfer alone is not evidence of a violation. Do not infer a destination from silence.",
    "withdrawal: Does the text forbid or obstruct withdrawal or make it ineffective? "
    "Distinguish withdrawal from limited further processing on a separate basis.",
)
TERMS_CHECKS = (
    "unilateral_changes: Can material terms change immediately without meaningful notice "
    "or a way out? Distinguish material terms from editorial updates. Consider any stated "
    "notice, effective date and exit mechanism.",
    "liability: Is all responsibility or a remedy broadly excluded, including intentional "
    "breach? Distinguish total exclusion from a bounded cap with explicit exceptions.",
)
CHECKS_BY_TYPE = {
    "consent": DATA_CHECKS,
    "privacy": DATA_CHECKS,
    "terms": TERMS_CHECKS + DATA_CHECKS,
}
TYPE_GUIDANCE = {
    "consent": "Identify the processing permission, consent term and withdrawal mechanism.",
    "privacy": "Identify what happens to data, who receives it and when processing ends.",
    "terms": "Identify the party affected by the condition. Apply data checks only if the "
             "terms contain a data-processing clause.",
}

EXAMPLES = (
    {
        "type": "terms",
        "id": "example-terms",
        "text": "Сервис вправе менять уже оплаченный тариф без предупреждения.",
        "title": "Изменение тарифа",
        "summary": "Предусмотрено изменение оплаченного тарифа.",
        "risks": [{
            "block_id": "example-terms",
            "category": "unilateral_changes",
            "severity": "medium",
            "quote": "менять уже оплаченный тариф без предупреждения",
            "reason": "Условие допускает изменение оплаченного тарифа без уведомления.",
            "suggestion": "Описать сохранение оплаченного тарифа и срок уведомления о будущих изменениях.",
            "related_block_ids": [],
        }],
    },
    {
        "type": "consent",
        "id": "example-consent",
        "text": "Согласие можно отозвать. После отзыва обработка продолжается только на самостоятельном законном основании.",
        "title": "Отзыв согласия",
        "summary": "После отзыва обработка возможна при наличии самостоятельного основания.",
        "risks": [],
    },
)


def risk_instructions(doc_type):
    checks = CHECKS_BY_TYPE.get(doc_type, DATA_CHECKS + TERMS_CHECKS)
    guidance = TYPE_GUIDANCE.get(doc_type, "Apply only the checks supported by the supplied text.")
    examples = []
    for example in EXAMPLES:
        block_id = example["id"]
        entry = {
            "input": {"document_type": example["type"], "blocks": [{"id": block_id, "text": example["text"]}]},
            "output": {
                "blocks": [{"id": block_id, "title": example["title"], "summary": example["summary"]}],
                "risks": example["risks"],
            },
        }
        examples.append("<example>" + json.dumps(entry, ensure_ascii=False) + "</example>")
    checklist = "\n".join("- " + check for check in checks)
    return (
        "<role>Locate reviewable drafting risks and return verifiable quotes.</role>\n"
        f"{guidance}\n<checklist>\n{checklist}\n</checklist>\n"
        "<decision_tree>\n"
        "1. Is the check relevant to a clause in this batch? If no, skip it.\n"
        "2. Does the language itself create a plausible adverse effect? If no, skip it. "
        "An unprovided appendix, unidentified legal basis or unanswered fact is not evidence by itself.\n"
        "3. Does another supplied clause clearly limit the same effect for the same party, action and scope? "
        "If it resolves the concern, skip it. If it narrows the concern, explain what remains and cite the related block ID.\n"
        "4. Can you quote the condition as a unique verbatim span? If yes, report the specific effect and an actionable review step. "
        "If no, omit the finding. Code verifies exact source evidence.\n"
        "</decision_tree>\n" + "\n".join(examples)
    )
