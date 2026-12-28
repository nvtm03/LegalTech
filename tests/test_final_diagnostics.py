"""Failed optional model calls expose safe diagnostics, not raw provider data."""
import json
import os
import unittest
from unittest.mock import patch

import pipeline as pl
from model_client import ModelError, _call_single_model, generate_json
from tests.test_semantic_edges import edge


class ReviewDiagnosticsTests(unittest.TestCase):
    def test_partial_semantic_review_distinguishes_rate_limit_and_timeout(self):
        for exc, category, http in (
            (ModelError("private-provider-body", http_status=429, transient=True), "provider_http_error", 429),
            (ModelError("private-provider-body", http_status=503, transient=True), "provider_http_error", 503),
            (TimeoutError("private-provider-body"), "provider_timeout", None),
        ):
            with self.subTest(category=category, http=http):
                result, calls = {}, []

                def client(*args, **kwargs):
                    raise exc

                kept, reviews = pl.review_contradictions([edge(0), edge(1)], client=client, calls=calls,
                                                         product_result=result)
                self.assertEqual(len(kept), 2)
                self.assertEqual([r["decision"] for r in reviews], ["unchecked", "unchecked"])
                self.assertTrue(result["partial"])
                self.assertEqual(result["relation_review"]["retry_action"], "resume")
                self.assertEqual(calls, [])  # Failed request is not a completed model response.
                failure = result["review_failures"][0]
                self.assertEqual(failure["stage"], "semantic_judge")
                self.assertEqual(failure["kind"], category)
                self.assertEqual(failure.get("http_status"), http)
                self.assertEqual(failure["retry_action"], "resume")
                self.assertNotIn("private-provider-body", json.dumps(result))

    def test_invalid_review_schema_has_retry_diagnostic_but_preserves_call_usage(self):
        result, calls = {}, []
        kept, reviews = pl.review_contradictions([edge()], client=lambda *a, **k: (
            {"bad": 1}, {"usage": {"total": 123}}), calls=calls, product_result=result)
        self.assertEqual(len(kept), 1)
        self.assertEqual(reviews[0]["decision"], "unchecked")
        self.assertEqual(calls[0]["usage"]["total"], 123)
        failure = result["review_failures"][0]
        self.assertEqual((failure["stage"], failure["kind"], failure["retry_action"]),
                         ("semantic_judge", "invalid_review_response", "retry"))

    @patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"})
    @patch("model_client._request", return_value={"id": "job_synthetic", "status": "queued"})
    @patch("model_client.time.monotonic", return_value=0)
    def test_router_pending_job_is_not_mislabeled_as_rate_limit(self, clock, request):
        cache = {}

        def checkpoint(key, value=None):
            if value is not None:
                cache[key] = value
            return cache.get(key)

        with self.assertRaises(ModelError) as error:
            _call_single_model("synthetic", {}, provider="router", model="gemini-3.1-flash-lite",
                               timeout=1, system="", checkpoint=checkpoint, router_fallback=False, retries=0)
        self.assertEqual(error.exception.error_code, "router_job_pending")
        self.assertEqual(error.exception.retry_action, "resume")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(len(cache), 1)

    @patch("model_client.load_env")
    def test_failed_fallback_attempts_keep_only_safe_metadata(self, _):
        first = ModelError("sensitive prior response", http_status=503, transient=True)
        second = ModelError("sensitive later response", retry_action="resume", transient=True,
                            error_code="router_job_pending")
        with patch("model_client._call_single_model", side_effect=[first, second]) as call:
            with self.assertRaises(ModelError) as error:
                generate_json("synthetic", {}, provider="router", model="gemini-3.1-flash-lite",
                              fallback_models=["gemini-3.5-flash-lite", "gemini-3.6-flash"],
                              checkpoint=lambda *a: None)
        self.assertEqual(call.call_count, 2)
        result = {}

        def fail(*a, **k):
            raise error.exception

        pl.review_contradictions([edge()], client=fail, calls=[], product_result=result)
        diagnostic = result["review_failures"][0]
        self.assertEqual([a["model"] for a in diagnostic["attempts"]],
                         ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"])
        self.assertEqual(diagnostic["attempts"][0]["http_status"], 503)
        self.assertEqual(diagnostic["attempts"][1]["kind"], "router_job_pending")
        self.assertNotIn("sensitive", json.dumps(result))

