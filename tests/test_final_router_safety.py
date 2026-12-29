"""Safety regressions for Router submissions and checkpointed job polling."""
import os
import unittest
from unittest.mock import patch

from model_client import ModelError, generate_json


class RouterSafetyTests(unittest.TestCase):
    def setUp(self):
        self.cache = {}
        self.posts = []
        self.gets = []

    def checkpoint(self, key, value=None):
        if value is not None:
            self.cache[key] = value
        return self.cache.get(key)

    def invoke(self, *, fallback=True):
        kwargs = (
            dict(retries=2, fallback_models=["gemini-3.5-flash-lite", "gemini-3.6-flash"], cross_provider_fallback=True)
            if fallback
            else dict(retries=0, fallback_models=None, cross_provider_fallback=False)
        )
        with patch("model_client.load_env"), patch("model_client.time.sleep"), \
                patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic", "GEMINI_API_KEY": "synthetic"}):
            return generate_json("synthetic", {"type": "object"}, provider="router",
                                 model="gemini-3.1-flash-lite", checkpoint=self.checkpoint, **kwargs)

    def test_ambiguous_post_is_not_resent_or_switched_on_resume(self):
        for exc in (
            ModelError("connection did not confirm submission", retry_action="resume", transient=True,
                       error_code="provider_timeout"),
            ModelError("gateway did not confirm submission", http_status=503, transient=True),
        ):
            with self.subTest(http=exc.http_status):
                self.cache.clear()
                self.posts.clear()

                def remote(url, key, body=None, **options):
                    self.posts.append(body["model"] if "model" in body else "google")
                    raise exc

                with patch("model_client._request", side_effect=remote):
                    for _ in range(2):
                        with self.assertRaises(ModelError) as error:
                            self.invoke(fallback=False)
                        self.assertEqual(error.exception.error_code, "router_submission_unknown")
                        self.assertEqual(error.exception.retry_action, "resume")
                self.assertEqual(self.posts, ["gemini-3.1-flash-lite"])
                self.assertEqual(len(self.cache), 1)
                self.assertEqual(next(iter(self.cache.values()))["status"], "submission_unknown")

    def test_accepted_job_poll_failure_does_not_spawn_fallback_jobs(self):
        for status in (503, 429, 404):
            with self.subTest(http=status):
                self.cache.clear()
                self.posts.clear()
                self.gets.clear()
                fail = True

                def remote(url, key, body=None, **options):
                    if body is not None:
                        self.posts.append(body.get("model", "google"))
                        return {"id": "job_original", "status": "queued"}
                    self.gets.append(url.rsplit("/", 1)[-1])
                    if fail:
                        raise ModelError("poll failed", http_status=status, transient=status != 404)
                    return {"id": "job_original", "status": "done",
                            "result": {"text": "{}", "usage": {"total": 42}}}

                with patch("model_client._request", side_effect=remote):
                    with self.assertRaises(ModelError) as error:
                        self.invoke()
                    self.assertEqual(error.exception.retry_action, "resume")
                    self.assertTrue(error.exception.router_job_known)
                    self.assertEqual(error.exception.job_status, "queued")
                    if status == 404:
                        self.assertEqual(error.exception.error_code, "router_job_not_found")
                    self.assertEqual(self.posts, ["gemini-3.1-flash-lite"])
                    self.assertEqual(next(iter(self.cache.values()))["id"], "job_original")
                    fail = False
                    answer, meta = self.invoke()
                    self.assertEqual(answer, {})
                    self.assertTrue(meta["resumed"])
                    self.assertEqual(meta["usage"]["total"], 42)
                self.assertEqual(self.posts, ["gemini-3.1-flash-lite"])
                self.assertEqual(set(self.gets), {"job_original"})

    def test_confirmed_terminal_failure_can_use_next_model(self):
        def remote(url, key, body=None, **options):
            self.posts.append(body["model"])
            if len(self.posts) == 1:
                return {"id": "job_terminal", "status": "failed"}
            return {"id": "job_fallback", "status": "done", "result": {"text": "{}"}}

        with patch("model_client._request", side_effect=remote):
            _, meta = self.invoke()
        self.assertEqual(self.posts, ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"])
        self.assertEqual(meta["served_by"], "gemini-3.5-flash-lite")

    def test_rate_limit_on_submission_defers_instead_of_polling_or_switching(self):
        def remote(url, key, body=None, **options):
            self.posts.append(body["model"] if "model" in body else "google")
            raise ModelError("rate limit", http_status=429, transient=True)

        with patch("model_client._request", side_effect=remote):
            with self.assertRaises(ModelError) as error:
                self.invoke(fallback=False)
        self.assertEqual(error.exception.retry_action, "resume")
        self.assertEqual(self.posts, ["gemini-3.1-flash-lite"])
        self.assertEqual(len(self.cache), 1)
        self.assertEqual(next(iter(self.cache.values()))["status"], "submission_rejected")
        self.assertNotIn("id", next(iter(self.cache.values())))

    def test_repeated_pending_deadline_keeps_original_remote_job(self):
        def remote(url, key, body=None, **options):
            self.posts.append(body["model"])
            return {"id": "job_pending", "status": "running"}

        with patch("model_client._request", side_effect=remote), \
                patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}), \
                patch("model_client.load_env"), patch("model_client.time.monotonic", return_value=0):
            for _ in range(2):
                with self.assertRaises(ModelError) as error:
                    generate_json("synthetic", {}, provider="router", model="gemini-3.1-flash-lite",
                                  checkpoint=self.checkpoint, timeout=1, fallback_models=["gemini-3.5-flash-lite"])
                self.assertEqual(error.exception.error_code, "router_job_pending")
                self.assertTrue(error.exception.router_job_known)
        self.assertEqual(self.posts, ["gemini-3.1-flash-lite"])
        self.assertEqual(next(iter(self.cache.values()))["id"], "job_pending")


    def test_terminal_malformed_result_raises_typed_error_not_attribute_error(self):
        for result in (["bad"], 42, None, {"text": ["bad"]}):
            with self.subTest(result=result), patch("model_client.load_env"), patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}):
                self.cache.clear()
                remote = {"id": "job_bad", "status": "done", "result": result}
                with patch("model_client._request", return_value=remote) as request:
                    for _ in range(2):
                        with self.assertRaises(ModelError) as error:
                            generate_json("synthetic", {}, provider="router", model="gemini-3.1-flash-lite",
                                          checkpoint=self.checkpoint)
                        self.assertEqual(error.exception.error_code, "provider_invalid_response")
                        self.assertEqual(error.exception.retry_action, "retry")
                    self.assertEqual(request.call_count, 1)

    def test_malformed_fallback_or_usage_does_not_destroy_valid_answer(self):
        for fallback in (["bad"], {"served_by": ["bad"]}, "bad"):
            with self.subTest(fallback=fallback), patch("model_client.load_env"), patch.dict(os.environ, {"ROUTER_API_KEY": "synthetic"}):
                self.cache.clear()
                job = {"id":"job_good", "status":"done", "result":{"text":'{"ok": true}', "usage":[42]},
                       "fallback":fallback}
                with patch("model_client._request", return_value=job):
                    answer, meta = generate_json("synthetic", {}, provider="router", model="gemini-3.1-flash-lite",
                                                  checkpoint=self.checkpoint)
                self.assertEqual(answer, {"ok": True})
                self.assertEqual(meta["usage"], {})
                self.assertEqual(meta["served_by"], "unknown")
