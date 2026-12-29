import unittest

import pipeline as pl
from tests.test_recheck_context import Q1, Q2, T, fake, run


class EditGraphTests(unittest.TestCase):
    def recheck(self, long=False):
        edge = dict(left_id="b001", right_id="b003", kind="contradiction",
                    left_quote=Q1, right_quote=T.split("3. ")[1], explanation="Спорные условия")
        original = run(fake([], [edge]))
        original["verification_summary"]["semantic_reviews"] = []
        groups = []

        def client(prompt, schema, **kw):
            if schema == pl.SEMANTIC_SCHEMA:
                raise TimeoutError
            if schema == pl.RELATION_SCHEMA:
                groups.append([b["id"] for b in original["blocks"] if b["id"] in prompt])
            return fake([], [])(prompt, schema, **kw)

        new = "1. " + ("Подробнее. " * (1400 if long else 1)) + Q1
        updated, text, history = pl.edit_block_and_recheck(original, T, "b001", new, client=client)
        if long:
            self.assertIn(["b001", "b003"], groups)
        else:
            self.assertEqual(groups, [["b001", "b002", "b003"]])
        self.assertEqual(history["contradictions_after"], 1)
        edge = updated["relations"][0]
        self.assertEqual(edge["semantic_status"], "unchecked")
        self.assertEqual(text[edge["left_start"]:edge["left_end"]], Q1)

    def test_short_document_one_group(self):
        self.recheck()

    def test_known_pair_mandatory_even_without_new_anchor(self):
        self.recheck(long=True)


class ScopeTests(unittest.TestCase):
    def test_out_of_scope_before_model(self):
        for title in ("Агентский договор", "Договор поставки", "Договор займа", "Трудовой договор",
                      "Договор аренды склада", "Договор купли-продажи", "Договор строительного подряда",
                      "Соглашение о неразглашении", "NDA"):
            text = title + " № 10\nРаботник даёт согласие на обработку персональных данных."
            with self.subTest(title=title):
                r = pl.analyze_document(text, variant="methodology", product_review=True,
                                        client=lambda *a, **k: self.fail("unexpected model call"))
                self.assertEqual(r["detected_doc_type"], "unsupported")
                self.assertTrue(r["rules_only"])
                self.assertFalse(r["calls"])

    def test_uncertain_type_asks_user(self):
        r = pl.analyze_document("Стороны определяют дальнейший порядок работы.", variant="methodology",
                                product_review=True, client=lambda *a, **k: (dict(doc_type="terms", confidence=.3), {}))
        self.assertEqual(r["detected_doc_type"], "unknown")
        self.assertIn("Выберите", r["scope_notice"])


class ContextTests(unittest.TestCase):
    def test_scoped_removal_and_retry(self):
        from tests.test_recheck_context import risk
        base = run(fake([risk(Q1)], []))
        def review(prompt, schema, **kwargs):
            self.assertIn(Q2, prompt)
            return {"reviews": [{"index": 0, "decision": "remove", "reason": "Есть исключение",
                                 "evidence": Q2}]}, {}
        pl.review_risk_context(base, client=review)
        self.assertFalse(base["risks"])
        self.assertEqual(len(base["risk_candidates"]), 1)
        pl.review_risk_context(base, client=lambda *a, **k: ({}, {}))
        self.assertEqual(base["risks"][0]["context_review"], "unchecked")

    def test_duplicates_asked_once_and_unverified_removal_is_ignored(self):
        from tests.test_recheck_context import risk
        base = run(fake([risk(Q1)], []))
        base["risks"] *= 2
        for decision in ("ask", "remove"):
            def review(*args, **kwargs):
                return {"reviews": [{"index": 0, "decision": decision, "reason": "Уточнить предмет",
                                      "evidence": "Несуществующая оговорка"}]}, {}
            pl.review_risk_context(base, client=review)
            self.assertEqual(len(base["open_questions"]), int(decision == "ask"))
            self.assertEqual(len(base["risks"]), int(decision == "remove"))


class ConflictSearchTests(unittest.TestCase):
    def test_conflict_without_risk_anchor(self):
        blocks = pl.split_blocks("1. Подписка продлевается только по заявлению.\n\n"
                                 "2. Подписка автоматически продлевается без заявления.")
        calls = []
        def check(prompt, schema, **kw):
            self.assertIn("автоматически", prompt)
            return {"conflicts": [{"left": 0, "right": 1, "same_scope": True, "no_exception": True,
                                   "incompatible": True, "reason": "Разный порядок продления."}]}, {}
        r = dict(blocks=blocks, relations=[], calls=calls)
        pl.find_conflicts(r, client=check)
        self.assertEqual(len(r["relations"]), 1)
        self.assertEqual(r["relations"][0]["right_quote"], blocks[1]["text"])
        pl.find_conflicts(r, client=check)
        self.assertEqual(len(r["relations"]), 1)

    def test_out_of_bounds_or_exception_is_not_a_conflict(self):
        blocks = pl.split_blocks("1. Подписка продлевается только по заявлению.\n\n"
                                 "2. Подписка автоматически продлевается без заявления.")
        r = dict(blocks=blocks, relations=[], calls=[])
        def check(*args, **kw):
            return {"conflicts": [dict(left=0, right=i, no_exception=i != 1, same_scope=True,
                                       incompatible=True, reason="Различие") for i in [-1, 1, 2]]}, {}
        pl.find_conflicts(r, client=check)
        self.assertEqual(r["relations"], [])


class TargetedRewriteTests(unittest.TestCase):
    def test_patch_only_risky_subclause(self):
        old = "4. Порядок.\n4.1. Условие спорно.\n\n4.2. Канал связи не меняется."
        r = dict(blocks=[dict(id="b001", text=old, start=0)],
                 risks=[dict(block_id="b001", quote="Условие спорно.")], product_version="v9")
        def rewrite(prompt, schema, **kw):
            return dict(new_text="4.1. Условие уточнено.", changes_summary="Правка"), {}
        draft, _ = pl.suggest_block(r, "b001", client=rewrite)
        self.assertEqual(draft["new_text"], old.replace("спорно", "уточнено"))
        with self.assertRaises(pl.ModelError):
            pl.suggest_block(r, "b001", client=lambda *a, **k: (
                dict(new_text="4.1. Поправка. 4.2. Посторонний текст.", changes_summary="Правка"), {}))

    def test_merged_revisions_split_only_on_known_labels(self):
        old = "8.1. Цена.\n8.2. Мир.\n8.3. Срок."
        r = dict(blocks=[dict(id="b001", text=old, start=0)], product_version="v9",
                 risks=[dict(block_id="b001", quote=q) for q in ["Цена.", "Срок."]])
        def client(*args, **kw):
            return dict(new_text="8.1. Стоимость. 8.3. Дата.", changes_summary="Правка"), {}
        draft, _ = pl.suggest_block(r, "b001", client=client)
        self.assertEqual(draft["new_text"], "8.1. Стоимость.\n8.2. Мир.\n8.3. Дата.")
