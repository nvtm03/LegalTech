"""Score the stored 31 December exam runs against the answer key, without model calls."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
EXAM = ROOT / "data/evaluation/exam_2026_12_31"
RUNS = ROOT / "results/exam-2026-12-31.json"
NEW_DOCS = ("P_course_terms", "Q_marketing_service", "R_job_consent")


def key_checksum():
    """Hash documents and key in the order used before the first run."""
    digest = hashlib.sha256()
    for path in [*sorted((EXAM / "docs").glob("*.txt")), EXAM / "key.json"]:
        digest.update(path.read_bytes())
    return digest.hexdigest()


def clause_spans(text):
    starts = list(re.finditer(r"(?m)^(\d+\.\d+)\. ", text))
    ends = [m.start() for m in starts[1:]] + [len(text)]
    return [(m[1], m.start(), end) for m, end in zip(starts, ends)]


def clauses_of(text, quote):
    """Return the numbers of all clauses touched by the quote."""
    pattern = r"\s+".join(map(re.escape, (quote or "").split()))
    match = re.search(pattern, text) if pattern else None
    if not match:
        return set()
    return {number for number, start, end in clause_spans(text) if start < match.end() and match.start() < end}


def score_run(run, key, text):
    found, false_alarms = set(), 0
    for risk in run["risks"]:
        numbers = clauses_of(text, risk["quote"])
        hits = numbers & set(key["risks"])
        found |= hits
        if not hits and not numbers & {*key["soft"], *key.get("drafting", {})} and numbers & set(key["traps"]):
            false_alarms += 1
    pairs, extra = set(), 0
    for edge in run["contradictions"]:
        left, right = clauses_of(text, edge["left_quote"]), clauses_of(text, edge["right_quote"])
        hits = {pair for pair in key["contr"] for a, b in [pair.split("|")]
                if (a in left and b in right) or (b in left and a in right)}
        pairs |= hits
        extra += not hits
    return {"risks": len(found), "risks_total": len(key["risks"]),
            "important": len(found & set(key["high"])), "important_total": len(key["high"]),
            "contradictions": len(pairs), "contradictions_total": len(key["contr"]),
            "false_alarms": false_alarms, "controls": len(key["traps"]), "extra": extra, "runs": 1,
            "missed": sorted(set(key["risks"]) - found), "missed_pairs": sorted(set(key["contr"]) - pairs)}


def summarize(data=None):
    data = data or json.loads(RUNS.read_text(encoding="utf-8"))
    key = json.loads((EXAM / "key.json").read_text(encoding="utf-8"))
    groups, documents = {}, {}
    for run in data["runs"]:
        text = (EXAM / f"docs/{run['doc']}.txt").read_text(encoding="utf-8")
        score = score_run(run, key[run["doc"]], text)
        stage = "before" if run["version"] == "f17a8d6" else "after"
        numbers = Counter({name: value for name, value in score.items() if isinstance(value, int)})
        group = "new" if run["doc"] in NEW_DOCS else f"known_{stage}"
        groups.setdefault(group, Counter()).update(numbers)
        if stage == "after":
            groups.setdefault("all_after", Counter()).update(numbers)
            documents.setdefault(run["doc"], []).append(score)
    return {"groups": groups, "documents": documents, "key": key}


if __name__ == "__main__":
    for name, values in summarize()["groups"].items():
        print(name, dict(values))
