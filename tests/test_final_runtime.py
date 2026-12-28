"""Bounded deterministic work on the maximum accepted input size."""
import subprocess
import sys
import unittest


class RuntimeTests(unittest.TestCase):
    def test_maximum_size_adversarial_inputs(self):
        code = r'''
import validators as v, pipeline as pl, product_review as pr, risk_methodology as rm
from sys import argv
motif = argv[1]
n = pl.MAX_DOCUMENT_CHARS
text = ("А" + motif * (n // len(motif) + 1))[:n]
blocks = pl.split_blocks(text, max_chars=2500)
v.drafting_errors(text)
v.run_deterministic_validators(blocks, doc_type="unknown")
pr._passages(blocks)
pr.has_inline_clauses(text)
pr._context(blocks, [dict(quote=text[:30])])
rm.classify_doc_type(text, product_review=True)
'''
        motifs = ("1 ", "1", " ", "\n ", "п. 1, 2, 3, ", "4.1 ", "1.1.",
                  "с 01.01.2025 до ", "1 (сто ", "4070 2810 1234 5678 ",
                  "адрес: ", "«", "а) ", "1. Условие.\n2. Текст.\nп. 9; ")
        for motif in motifs:
            with self.subTest(motif=motif):
                completed = subprocess.run([sys.executable, "-B", "-c", code, motif],
                                           capture_output=True, text=True, timeout=8)
                self.assertEqual(completed.returncode, 0, completed.stderr)
