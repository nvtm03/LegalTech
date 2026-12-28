import difflib
import json
from pathlib import Path
import re
import unittest

from app import DEMO_SAMPLES
from risk_methodology import EXAMPLES


def sentences(text):
    for line in re.split(r"(?<=[.;])\s+|\n", text):
        words = re.findall(r"[а-яa-z0-9]+", line.casefold().replace("ё", "е"))
        if len(words) >= 9:
            yield words


class DemoTests(unittest.TestCase):
    def test_examples_are_not_repeated_in_demo_or_evaluation(self):
        examples = [words for e in EXAMPLES for b in e["input"]["blocks"] for words in sentences(b["text"])]
        docs = list(DEMO_SAMPLES)
        for name in ("truly_unseen_v1", "stage4_dev_val", "bad_full_docs_v2", "stage4_graph_probe_v1"):
            data = json.loads(Path(f"data/evaluation/{name}.json").read_text())
            docs.extend(data if isinstance(data, list) else data.get("docs", data.get("cases", [])))
        for doc in docs:
            for words in sentences(doc.get("text", json.dumps(doc, ensure_ascii=False))):
                for example in examples:
                    matcher = difflib.SequenceMatcher(None, example, words, autojunk=False)
                    if matcher.quick_ratio() >= .85:
                        self.assertLess(matcher.ratio(), .85, doc.get("id"))
