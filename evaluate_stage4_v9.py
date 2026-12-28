"""Resumable, one-process service corpus benchmark. Run offline unless --live is supplied."""
import argparse
from collections import Counter
from datetime import date
import hashlib
from html import escape
import json
from pathlib import Path

from model_client import generate_json, ModelError
from pipeline import analyze_document
from product_review import find_conflicts, review_risk_context

CACHE = Path("data/runtime/stage4_cache_v9")
RUN = CACHE / "services"
CORPUS = Path("data/corpus/service_clean")
LIMITS = {"gemini-3.1-flash-lite": 100, "gemini-3.5-flash-lite": 100, "gemini-3.6-flash": 40,
          "gemini-3.8-flash": 40, "gemini-4-hydrogen": 20, "gemma-4-31b-it": 200, "gemma-4-26b-a4b-it": 200}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Pause(RuntimeError):
    pass


def tracked_client(model, provider, budget, prior, phase):
    ledger = RUN / "requests.json"
    today = date.today().isoformat()
    rows = read(ledger) if ledger.exists() else []

    def client(prompt, schema, *, system="", **kwargs):
        nonlocal budget
        key = sha(json.dumps([model, provider, system, prompt, schema], sort_keys=True, ensure_ascii=False))
        path = RUN / "answers" / (key + ".json")
        if path.exists():
            answer, meta = read(path)
            return answer, dict(meta, cached=True)
        pending = RUN / "pending" / (key + ".json")
        previous = read(pending) if pending.exists() else None
        if previous:
            row = rows[previous["index"]]
            if row["key"] != key:
                raise Pause("checkpoint mismatch")
        else:
            used = sum(r["day"] == today and r["model"] == model for r in rows)
            if budget <= 0 or prior + used >= LIMITS[model] or date.today().isoformat() != today:
                raise Pause("budget")
            budget -= 1
            row = dict(day=today, model=model, provider=provider, phase=phase, key=key, served_by=None)
            rows.append(row)
            save(ledger, rows)

        def checkpoint(payload, value=None):
            if value is None:
                if previous and previous["payload"] != payload:
                    raise Pause("payload changed")
                return previous["job"] if previous else None
            index = previous["index"] if previous else len(rows) - 1
            save(pending, dict(index=index, payload=payload, job=value))

        try:
            answer, meta = generate_json(prompt, schema, model=model, system=system, provider=provider,
                                         retries=0, router_fallback=False, timeout=180,
                                         checkpoint=checkpoint if provider == "router" else None)
        except ModelError as error:
            row["error"] = error.http_status or ("transport" if error.transient else "invalid")
            if pending.exists() and read(pending)["job"]["status"] not in ("queued", "running"):
                pending.unlink()
            save(ledger, rows)
            raise Pause(str(row["error"])) from None
        row.pop("error", None)
        row["served_by"] = meta["served_by"]
        save(ledger, rows)
        print(phase, len(rows), row["served_by"], flush=True)
        if row["served_by"] != model:
            pending.unlink(missing_ok=True)
            raise Pause("unexpected model")
        meta = {k: meta[k] for k in ("served_by", "provider", "model", "latency_s")}
        save(path, [answer, meta])
        pending.unlink(missing_ok=True)
        return answer, meta
    return client


def summary(r):
    calls = r["calls"]
    reviews = r.get("verification_summary", {}).get("semantic_reviews", [])
    return dict(complete=not r.get("partial") and r.get("relation_review", {}).get("status") == "completed"
                and not any(x["decision"] == "unchecked" for x in reviews)
                and r.get("topic_review") != "unchecked"
                and not any(x["decision"] == "unchecked" for x in r.get("context_reviews", [])),
                risks=len(r["risks"]), edges=len(r["relations"]),
                contradictions=sum(e["kind"] == "contradiction" for e in r["relations"]),
                calls=len(calls), served_by=dict(Counter(c["served_by"] for c in calls)),
                seconds=round(sum(c.get("latency_s", 0) for c in calls), 2))


def labels(document, text, risks):
    for r in risks:
        a, b = r["quote_start"], r["quote_end"]
        if text[a:b] != r["quote"]:
            raise ValueError(f"Quote mismatch in {document}")
        yield dict(id=sha(f'{document}:{a}:{b}:{r["criterion_id"]}')[:20], document=document,
                   before=text[max(0, a-250):a], quote=text[a:b], after=text[b:b+250],
                   norm=r.get("legal_source") or "Нет ссылки", reason=r["reason"])


def write_sheet(rows, dest):
    cards = []
    for i, row in enumerate(rows, 1):
        d = {k: escape(str(row[k])) for k in ("id", "document", "before", "quote", "after", "norm", "reason")}
        cards.append(f"""<article data-id="{d['id']}"><h2>{i}. {d['document']}</h2>
<p>{d['before']}<mark>{d['quote']}</mark>{d['after']}</p><small>{d['norm']}</small>
<p>{d['reason']}</p><label>Оценка <select><option value="">Выберите</option><option>верно</option>
<option>неверно</option><option>не уверен</option></select></label>
<label>Комментарий<textarea rows="2"></textarea></label></article>""")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Проверка условий</title>
<style>body{max-width:820px;margin:auto;padding:16px;background:#eff4f5;font:17px/1.5 system-ui;color:#172e35}
article,header{padding:20px;margin-bottom:16px;border-radius:12px;background:white;overflow-wrap:anywhere}
header{position:sticky;top:0;border-bottom:3px solid #197266}h2{font-size:19px;margin-top:0}
mark{background:#ffdf91}select,button,textarea{font:inherit;padding:8px}button{background:#145e57;color:white;border:0}
label{display:block;margin:10px 0}textarea{width:100%;box-sizing:border-box}</style>
<h1>Проверка условий</h1><p>Оцените, подтверждает ли выделенный фрагмент замечание с учётом соседних условий.
Если сведений недостаточно, выберите «не уверен». Перед закрытием выгрузите оценки.</p>
<header><button id="save">Скачать JSON</button> <span id="progress"></span></header>""" +
                    "".join(cards) + """
<script>
const cards = [...document.querySelectorAll('article')];
const answers = () => cards.map(c => ({id:c.dataset.id, label:c.querySelector('select').value,
                                       comment:c.querySelector('textarea').value}));
function count(){document.getElementById('progress').textContent =
  answers().filter(r=>r.label).length + ' из ' + cards.length}
document.addEventListener('change',count);count();
document.getElementById('save').onclick = () => {
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify(answers(),null,2)],{type:'application/json'}));
  a.download='labels.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
</script></html>""", encoding="utf-8")


def export(sheet=None):
    rows, docs = {}, []
    if sheet:
        for doc in read(Path("results/clean-real-full-docs-e2e-v5.json"))["docs"]:
            name = doc["doc_id"]
            text = Path(f"data/corpus/clean_v2/{name}.txt").read_text()
            previous = read(CACHE.parent / "stage4_cache_v8/v7" / (name + ".json"))
            for entry in labels(name, text, previous["risks"]):
                rows[entry["id"]] = entry
        if len(rows) != 22:
            raise ValueError("Check prior review population")
    for path in sorted(CORPUS.glob("*.txt")):
        text = path.read_text().strip()
        item = dict(document=path.stem, sha256=sha(text))
        for version in ("v8", "v9"):
            result = RUN / version / (path.stem + ".json")
            if result.exists():
                r = read(result)
                if r["document_sha256"] != item["sha256"]:
                    raise ValueError("Document changed")
                item[version] = summary(r)
                for entry in labels(path.stem, text, r["risks"]):
                    rows[entry["id"]] = entry
        docs.append(item)
    save(RUN / "summary.json", docs)
    if sheet:
        write_sheet(list(rows.values()), sheet)
    print("complete", {v: sum(d.get(v, {}).get("complete", False) for d in docs) for v in ("v8", "v9")},
          "cards", len(rows), flush=True)


def supplement(path, client):
    baseline = RUN / "v8" / (path.stem + ".json")
    if not baseline.exists():
        return None
    r = read(baseline)
    if r["document_sha256"] != sha(path.read_text().strip()):
        raise ValueError("Document changed")
    if not summary(r)["complete"]:
        return None
    r["product_version"] = "v9"
    review_risk_context(r, client=client)
    find_conflicts(r, client=client)
    return r


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--model", choices=LIMITS, default="gemini-3.1-flash-lite")
    parser.add_argument("--provider", choices=("router", "google"), default="router")
    parser.add_argument("--budget", type=int, default=0)
    parser.add_argument("--prior", type=int, default=0, help="Calls outside this benchmark today")
    parser.add_argument("--sheet", type=Path)
    parser.add_argument("--phase", choices=("v8", "v9"), default="v8")
    args = parser.parse_args()
    if args.live:
        if args.prior < 0 or args.budget < 1:
            parser.error("Supply a positive budget and non-negative prior calls")
        client = tracked_client(args.model, args.provider, args.budget, args.prior, args.phase)
        for path in sorted(CORPUS.glob("*.txt"), key=lambda p: p.stat().st_size):
            target = RUN / args.phase / (path.stem + ".json")
            if target.exists() and summary(read(target))["complete"]:
                continue
            print(path.stem, flush=True)
            try:
                if args.phase == "v8":
                    r = analyze_document(path.read_text().strip(), "unknown", provider=args.provider,
                                         model=args.model, variant="methodology", client=client,
                                         check_relations=True, semantic_review=True)
                else:
                    r = supplement(path, client)
                    if r is None:
                        continue
                save(target, r)
                export(args.sheet)
            except (Pause, ModelError, ValueError) as error:
                print("paused", str(error) if isinstance(error, Pause) else type(error).__name__)
                break
    export(args.sheet)


if __name__ == "__main__":
    main()
