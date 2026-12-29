"""Red->green tests for audit item 3 (61691f9): low temperature for v9, unchanged v8."""
import json
import os
import unittest
from unittest.mock import patch

import pipeline as pl
from tests.test_recheck_context import fake


class AuditItem3TemperatureTests(unittest.TestCase):
    def _run_and_capture_configs(self, *, product_review):
        captured = []

        def remote(url, key, body=None, **options):
            captured.append(body["config"])
            schema = body["config"]["responseSchema"]
            prompt = body["contents"][0]["parts"][0]["text"]
            if "reviews" in schema.get("properties", {}):
                answer = {"reviews": []}
            else:
                answer, _ = fake([], [])(prompt, schema)
            return {
                "id": f"job_{len(captured)}",
                "status": "done",
                "result": {"text": json.dumps(answer, ensure_ascii=False), "usage": {"total": 5}},
            }

        with patch("model_client.load_env"), \
                patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}), \
                patch("model_client._request", side_effect=remote):
            pl.analyze_document(
                "1. Стороны согласовали условия оказания услуг.",
                "service_contract",
                provider="router",
                model="gemini-3.1-flash-lite",
                variant="methodology",
                segmentation="paragraphs",
                check_relations=False,
                enable_llm_judge=False,
                product_review=product_review,
            )
        return captured

    def test_v9_sets_low_temperature_in_request_config(self):
        configs = self._run_and_capture_configs(product_review=True)
        self.assertTrue(configs)
        for cfg in configs:
            self.assertIn("temperature", cfg)
            self.assertLessEqual(cfg["temperature"], 0.1)

    def test_v8_does_not_set_temperature_in_request_config(self):
        configs = self._run_and_capture_configs(product_review=False)
        self.assertTrue(configs)
        for cfg in configs:
            self.assertNotIn("temperature", cfg)

    def test_suggest_block_sets_temperature_only_for_v9(self):
        text = "1. Исполнитель не возмещает любые убытки."
        result = {
            "blocks": [{"id": "b001", "start": 0, "end": len(text), "text": text}],
            "risks": [{"block_id": "b001", "quote": text, "quote_start": 0, "quote_end": len(text), "suggestion": "Уточнить"}],
            "relations": [],
            "product_version": "v9",
        }
        seen_v9, seen_v8 = [], []

        def make_client(bucket):
            def client(prompt, schema, **options):
                bucket.append(options.get("temperature"))
                return {"new_text": text, "changes_summary": "Без изменений."}, {}
            return client

        pl.suggest_block(result, "b001", client=make_client(seen_v9), product_review=True)
        pl.suggest_block(result, "b001", client=make_client(seen_v8), product_review=False)
        self.assertEqual(seen_v9, [0.0])
        self.assertEqual(seen_v8, [None])


if __name__ == "__main__":
    unittest.main()
