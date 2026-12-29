"""Provider adapters with transient retry/backoff, thinkingLevel config, JSON repair, and decision API."""
from __future__ import annotations

import hashlib
from email.utils import parsedate_to_datetime
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
from urllib.parse import quote
from uuid import uuid4

from llm_layer import authenticated_urlopen, load_env

TRANSIENT_HTTP_CODES = (429, 500, 502, 503, 504)
_MAX_RETRY_AFTER_SECONDS = 7 * 24 * 60 * 60
_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)


class ModelError(RuntimeError):
    """Safe error with an explicit, quota-aware recovery action."""

    def __init__(self, message, *, retry_action="retry", http_status=None, transient=False, early_exit_nonsense=False,
                 error_code=None, retry_after_seconds=None):
        super().__init__(message)
        self.retry_action = retry_action
        self.http_status = http_status
        self.transient = transient
        self.early_exit_nonsense = early_exit_nonsense
        self.error_code = error_code
        self.retry_after_seconds = retry_after_seconds
        self.reported_terminal_consumption = []


def _retry_after_seconds(value):
    """Accept only a bounded delta or HTTP-date, never remote header text."""
    if not isinstance(value, str) or len(value) > 80:
        return None
    raw = value.strip()
    try:
        if re.fullmatch(r"[0-9]{1,6}", raw):
            delay = int(raw)
        else:
            date = parsedate_to_datetime(raw)
            if date.tzinfo is None:
                return None
            delay = max(0, math.ceil(date.timestamp() - time.time()))
    except (ValueError, TypeError, OverflowError, OSError):
        return None
    return delay if 0 <= delay <= _MAX_RETRY_AFTER_SECONDS else None


# Stable public diagnostic categories. No raw exception text, provider body,
# credentials, document excerpts, checkpoint keys or job IDs are returned here.
_SAFE_FAILURE_CODES = frozenset({
    "provider_timeout", "provider_connection", "provider_invalid_response",
    "router_job_pending", "router_job_failed", "router_job_id_missing",
    "router_submission_unknown", "router_job_not_found", "router_status_unknown",
    "model_output_incomplete", "invalid_model_json", "request_too_large",
    "invalid_review_response", "incomplete_review", "insufficient_evidence",
    "provider_not_configured", "quota_paused",
})


def model_error_details(exc):
    if exc is None:
        return {"kind": "incomplete_review", "transient": False}
    http_status = getattr(exc, "http_status", None)
    has_http = type(http_status) is int and 100 <= http_status <= 599
    code = getattr(exc, "error_code", None)
    if has_http and code not in ("router_submission_unknown", "router_job_not_found", "router_status_unknown"):
        kind = "provider_http_error"
    elif isinstance(code, str) and code in _SAFE_FAILURE_CODES:
        kind = code
    elif isinstance(exc, TimeoutError):
        kind = "provider_timeout"
    elif isinstance(exc, OSError):
        kind = "provider_connection"
    else:
        kind = "provider_temporary" if getattr(exc, "transient", False) else "provider_error"
    result = {"kind": kind, "transient": bool(
        getattr(exc, "transient", False) or isinstance(exc, (TimeoutError, OSError)))}
    if has_http:
        result["http_status"] = http_status
    delay = getattr(exc, "retry_after_seconds", None)
    if http_status == 429 and type(delay) is int and 0 <= delay <= _MAX_RETRY_AFTER_SECONDS:
        result["retry_after_seconds"] = delay
    if getattr(exc, "router_job_known", False):
        result["known_router_job"] = True
    status = getattr(exc, "job_status", None)
    if status in ("queued", "running", "unknown", "submission_unknown"):
        result["job_status"] = status
    return result


def _failed_model_attempt(provider, model, exc):
    attempt = model_error_details(exc)
    if provider in ("router", "google"):
        attempt["provider"] = provider
    if isinstance(model, str) and re.fullmatch(r"(?:gemini|gemma)-[A-Za-z0-9._-]{1,60}", model):
        attempt["model"] = model
    return attempt


# Only numeric, provider-defined usage fields belong in a failed-terminal
# consumption record. Never copy provider response text or arbitrary metadata.
_USAGE_FIELDS = {
    "router": ("input", "output", "thoughts", "total", "cached"),
    "google": ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount",
               "totalTokenCount", "cachedContentTokenCount", "toolUsePromptTokenCount"),
}
_TERMINAL_OUTCOMES = {"invalid_model_json", "model_output_incomplete", "provider_invalid_response", "router_job_failed"}


def _safe_reported_usage(provider, usage):
    if not isinstance(usage, dict):
        return {}
    result = {}
    for key in _USAGE_FIELDS.get(provider, ()):
        value = usage.get(key)
        if (type(value) in (int, float) and 0 <= value <= 2**53-1 and math.isfinite(value)
                and int(value) == value):
            result[key] = int(value)
    return result


def _safe_reported_model(value):
    return value if isinstance(value, str) and re.fullmatch(r"(?:(?:google|router)/)?(?:gemini|gemma)-[A-Za-z0-9._-]{1,60}", value) else "unknown"


def merge_reported_consumption(*groups):
    """Deduplicate sanitized provider reports by attempt, not verdict or billed cost."""
    result = {}
    allowed_outcomes = _TERMINAL_OUTCOMES | {"parsed_response", "possible_duplicate_submission"}
    for records in groups:
        if not isinstance(records, (list, tuple)):
            continue
        for record in records:
            if not isinstance(record, dict):
                continue
            provider, identity, outcome = record.get("provider"), record.get("attempt_id"), record.get("outcome")
            if (not isinstance(provider, str) or provider not in _USAGE_FIELDS or not isinstance(identity, str)
                    or not re.fullmatch(r"(?:router|google):[A-Za-z0-9._-]{1,140}", identity)
                    or not identity.startswith(provider + ":") or not isinstance(outcome, str)
                    or outcome not in allowed_outcomes):
                continue
            usage = _safe_reported_usage(provider, record.get("usage"))
            parsed = outcome == "parsed_response"
            possible_dup = outcome == "possible_duplicate_submission"
            # A parsed provider response was observed even if usage was not
            # reported. Do not invent token counts for that response.
            if not parsed and not usage and not possible_dup:
                continue
            safe = dict(attempt_id=identity, provider=provider, model=_safe_reported_model(record.get("model")),
                        served_by=_safe_reported_model(record.get("served_by")), usage=usage, outcome=outcome,
                        counts_as_success=parsed)
            if parsed:
                safe["usage_reported"] = bool(usage)
            if possible_dup:
                safe["possible_duplicate"] = True
            job_id = record.get("job_id")
            if provider == "router" and isinstance(job_id, str) and re.fullmatch(r"job_[A-Za-z0-9._-]{1,128}", job_id):
                safe["job_id"] = job_id
            result.setdefault(identity, safe)
    return list(result.values())


def _possible_duplicate_attempt(provider, model, cache_key):
    return merge_reported_consumption([{
        "attempt_id": f"{provider}:unconfirmed_{cache_key[:32]}",
        "provider": provider,
        "model": model,
        "served_by": "unknown",
        "usage": {},
        "outcome": "possible_duplicate_submission",
        "counts_as_success": False,
        "possible_duplicate": True,
    }])


def merge_reported_terminal_consumption(*groups):
    return [record for record in merge_reported_consumption(*groups) if not record["counts_as_success"]]


def _reported_attempt(*, provider, model, served_by, usage, remote_id, outcome):
    if isinstance(remote_id, str) and remote_id:
        safe_id = (remote_id if provider == "router" and re.fullmatch(r"job_[A-Za-z0-9._-]{1,128}", remote_id)
                   else hashlib.sha256(remote_id.encode(errors="surrogatepass")).hexdigest())
    else:
        # A synchronous response without an ID is a distinct local attempt.
        # The generated identity is stored with its parsed checkpoint once.
        safe_id = uuid4().hex
    item = dict(attempt_id=provider+":"+safe_id, provider=provider, model=model, served_by=served_by,
                usage=usage, outcome=outcome, job_id=remote_id)
    return merge_reported_consumption([item])


def _terminal_consumption(exc, *, provider, model, served_by, usage, remote_id=None):
    """Attach known usage to an unusable terminal response, without promoting it."""
    if exc.error_code not in _TERMINAL_OUTCOMES or not _safe_reported_usage(provider, usage):
        return exc
    items = _reported_attempt(provider=provider, model=model, served_by=served_by,
                              usage=usage, remote_id=remote_id, outcome=exc.error_code)
    exc.reported_terminal_consumption = merge_reported_terminal_consumption(exc.reported_terminal_consumption, items)
    return exc


def _scrub_observed_call_meta(meta, provider):
    """Hosted reporting publishes only known, safe usage/model/remote-ID fields."""
    meta = dict(meta)
    meta["usage"] = _safe_reported_usage(provider, meta.get("usage"))
    meta["model"] = _safe_reported_model(meta.get("model"))
    meta["served_by"] = _safe_reported_model(meta.get("served_by"))
    job_id = meta.get("job_id")
    if not isinstance(job_id, str) or not re.fullmatch(r"job_[A-Za-z0-9._-]{1,128}", job_id):
        meta.pop("job_id", None)
    return meta


def _parse_json_response(raw):
    """Parse JSON from model text, tolerating markdown code fences or prose wrapping."""
    if not isinstance(raw, str):
        raise ModelError("Модель вернула ответ вне формата JSON.", error_code="invalid_model_json")
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        pass
    cleaned = raw.strip()
    m = _FENCE_RE.match(cleaned)
    if m:
        cleaned = m.group(1).strip()
        try:
            return json.loads(cleaned)
        except (ValueError, TypeError):
            pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(cleaned[start : end + 1])
        except (ValueError, TypeError):
            pass
    raise ModelError("Модель вернула ответ вне формата JSON.", error_code="invalid_model_json") from None


def _default_thinking_level(model: str, provider: str) -> str | None:
    """Choose a compatible thinkingLevel for Gemini/Gemma models per provider."""
    m = (model or "").lower()
    if m in ("gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.1-flash-lite", "gemini-3.5-flash-lite"):
        return "LOW" if provider == "google" else "low"
    if m in ("gemini-3.6-flash", "gemini-3.5-flash"):
        return "MINIMAL" if provider == "google" else "minimal"
    if m.startswith("gemma-") and provider == "router":
        return "minimal"
    return None


def _request(url, key, body=None, timeout=30, google=False):
    headers = {"Content-Type": "application/json"}
    headers["x-goog-api-key" if google else "Authorization"] = key if google else f"Bearer {key}"
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=headers)
    try:
        with authenticated_urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # Do not expose remote bodies: they may contain prompts or credentials.
        codes = {401: "ключ не принят", 403: "модель недоступна", 413: "запрос слишком большой", 429: "достигнут лимит запросов"}
        delay = _retry_after_seconds(exc.headers.get("Retry-After")) if exc.code == 429 and exc.headers else None
        suffix = f" Сервер указал ожидание {delay} с." if delay is not None else ""
        raise ModelError(
            f"API: {codes.get(exc.code, 'ошибка сервиса')} (HTTP {exc.code})" + suffix,
            http_status=exc.code,
            transient=exc.code in TRANSIENT_HTTP_CODES,
            retry_after_seconds=delay,
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        cause = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        code = ("provider_timeout" if isinstance(cause, TimeoutError) else
                "provider_invalid_response" if isinstance(cause, ValueError) else "provider_connection")
        raise ModelError(
            "API не ответил корректно. Проверьте соединение и повторите позже.",
            retry_action="resume",
            transient=True,
            error_code=code,
        ) from None


def _call_single_model(
    prompt,
    schema,
    *,
    provider,
    model,
    timeout,
    system,
    checkpoint,
    router_fallback,
    retries,
    thinking_level=None,
    temperature=None,
    stop_on_rate_limit=False,
    report_successful_consumption=False,
    allow_submission_retry=False,
    auto_retry_inline=False,
):
    started = time.monotonic()
    resolved_thinking = thinking_level if thinking_level is not None else _default_thinking_level(model, provider)
    config = {
        "responseMimeType": "application/json",
        "responseSchema": schema,
        "maxOutputTokens": 4096 if model.startswith("gemma") else 8192,
    }
    if temperature is not None:
        config["temperature"] = temperature
    if resolved_thinking:
        if provider == "google":
            config["thinkingConfig"] = {"thinkingLevel": resolved_thinking.upper()}
        elif provider == "router":
            config["thinkingLevel"] = resolved_thinking.lower()

    contents = [{"role": "user", "parts": [{"text": prompt}]}]
    instruction = {"parts": [{"text": system}]} if system else None
    # UTF-8 byte count is a conservative tokenizer-independent input upper bound.
    request_bytes = len(json.dumps([contents, instruction, config], ensure_ascii=False).encode())
    input_limit = 38000 if model.startswith("gemma") else 48000
    if request_bytes > input_limit:
        raise ModelError("Запрос превышает консервативный бюджет выбранной модели. Сократите документ или размер блоков.",
                         error_code="request_too_large")

    if provider == "router":
        key = os.getenv("ROUTER_API_KEY")
        if not key:
            raise ModelError("Настройте ROUTER_API_KEY в локальном .env.", error_code="provider_not_configured")
        # Fixed destination: a browser client cannot redirect credentials elsewhere.
        base = "https://router-ai-pe.ai360.group/api/v1/jobs"
        payload = {"model": model, "contents": contents, "config": config, "fallback": router_fallback}
        if instruction:
            payload["systemInstruction"] = instruction
        cache_key = hashlib.sha256(json.dumps({"provider": provider, **payload}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        job = checkpoint(cache_key) if checkpoint else None
        rejected = isinstance(job, dict) and job.get("status") == "submission_rejected"
        is_unknown = isinstance(job, dict) and job.get("status") == "submission_unknown"
        cache_hit = bool(job) and not rejected and not is_unknown
        duplicate_records = []

        def submission_unknown(http_status=None, *, auto_retry_used=False):
            # Persist an ambiguity marker before a possible repeat. A lost
            # response is not evidence that the remote job was never accepted.
            marker = {"status": "submission_unknown"}
            if type(http_status) is int:
                marker["http_status"] = http_status
            if allow_submission_retry:
                marker["possible_duplicate"] = True
            if auto_retry_used:
                marker["auto_retry_used"] = True
            if checkpoint:
                checkpoint(cache_key, marker)
            exc = ModelError("Не удалось подтвердить отправку Router. Повторный запрос может создать дубликат.",
                             retry_action="resume", transient=True, http_status=http_status,
                             error_code="router_submission_unknown")
            exc.job_status = "submission_unknown"
            if duplicate_records:
                exc.reported_terminal_consumption = merge_reported_terminal_consumption(
                    exc.reported_terminal_consumption, duplicate_records
                )
            raise exc

        can_retry_unknown = is_unknown and allow_submission_retry and not job.get("auto_retry_used")
        if is_unknown and not can_retry_unknown:
            if allow_submission_retry and job.get("possible_duplicate"):
                duplicate_records.extend(_possible_duplicate_attempt(provider, model, cache_key))
            submission_unknown(job.get("http_status"), auto_retry_used=bool(job.get("auto_retry_used")))
        if not job or rejected or can_retry_unknown:
            used_auto_retry = bool(can_retry_unknown)
            if can_retry_unknown:
                duplicate_records.extend(_possible_duplicate_attempt(provider, model, cache_key))
            max_post_attempts = 2 if (allow_submission_retry and auto_retry_inline and not used_auto_retry) else 1
            for post_attempt in range(max_post_attempts):
                # Write ahead of POST so a broken connection or interrupted worker
                # cannot silently submit the same unconfirmed request twice.
                if checkpoint:
                    pre_marker = {"status": "submission_unknown"}
                    if used_auto_retry:
                        pre_marker["auto_retry_used"] = True
                        pre_marker["possible_duplicate"] = True
                    checkpoint(cache_key, pre_marker)
                try:
                    job = _request(base, key, payload, timeout=min(30, timeout))
                except (ModelError, TimeoutError, OSError) as exc:
                    status = getattr(exc, "http_status", None)
                    if status in (400, 401, 403, 404, 405, 413, 415, 422, 429):
                        # An explicit rejection has no accepted job ID.
                        if checkpoint:
                            checkpoint(cache_key, {"status": "submission_rejected"})
                        if status == 429:
                            exc.retry_action = "resume"
                        if duplicate_records:
                            exc.reported_terminal_consumption = merge_reported_terminal_consumption(
                                exc.reported_terminal_consumption, duplicate_records
                            )
                        raise
                    if allow_submission_retry:
                        duplicate_records.extend(_possible_duplicate_attempt(provider, model, cache_key))
                    if post_attempt + 1 < max_post_attempts:
                        used_auto_retry = True
                        continue
                    submission_unknown(status, auto_retry_used=used_auto_retry)
                if not isinstance(job, dict) or not isinstance(job.get("id"), str) or not job["id"].startswith("job_"):
                    if allow_submission_retry:
                        duplicate_records.extend(_possible_duplicate_attempt(provider, model, cache_key))
                    if post_attempt + 1 < max_post_attempts:
                        used_auto_retry = True
                        continue
                    submission_unknown(auto_retry_used=used_auto_retry)
                break
            if checkpoint:
                checkpoint(cache_key, job)
        if not isinstance(job, dict) or not isinstance(job.get("id"), str) or not job["id"].startswith("job_"):
            submission_unknown()
        job_id = job["id"]
        completed = {"done", "failed", "cancelled", "canceled", "error"}

        def pending_error(exc, previous):
            if not isinstance(exc, ModelError):
                details = model_error_details(exc)
                exc = ModelError("Не удалось проверить сохранённую задачу Router.",
                                 transient=True, error_code=details["kind"])
            exc.retry_action = "resume"
            if exc.http_status == 404:
                # Not found does not establish that the job never consumed
                # quota. Require a deliberate new submission instead.
                exc.error_code = "router_job_not_found"
            exc.router_job_known = True
            exc.job_status = previous if previous in ("queued", "running") else "unknown"
            return exc

        poll_failures = 0
        while not isinstance(job.get("status"), str) or job["status"] not in completed:
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 10:
                exc = ModelError(
                    "Истекло время ожидания Router. Возобновите тот же анализ."
                    if checkpoint
                    else "Истекло время ожидания Router. Повторный запуск создаст новый запрос.",
                    retry_action="resume",
                    transient=True,
                    error_code="router_job_pending",
                )
                raise pending_error(exc, job.get("status"))
            time.sleep(10)
            try:
                observed = _request(f"{base}/{quote(job_id, safe='')}", key,
                                    timeout=min(30, max(5, remaining - 10)))
                if (not isinstance(observed, dict) or observed.get("id", job_id) != job_id
                        or not isinstance(observed.get("status"), str)
                        or observed["status"] not in completed | {"queued", "running"}):
                    raise ModelError("Router не подтвердил статус сохранённой задачи.", retry_action="resume",
                                     transient=True, error_code="router_status_unknown")
                # The GET is already scoped to this ID; some statuses may omit
                # the ID, but the checkpoint must continue to identify it.
                job = dict(observed, id=job_id)
                poll_failures = 0
            except (ModelError, TimeoutError, OSError) as exc:
                poll_failures += 1
                if (getattr(exc, "http_status", None) == 429
                        or not getattr(exc, "transient", True) or poll_failures > retries):
                    raise pending_error(exc, job.get("status"))
                continue
            if checkpoint:
                checkpoint(cache_key, job)
        result = job.get("result")
        usage = result.get("usage") if isinstance(result, dict) else None
        routing = job.get("fallback")
        served_by = routing.get("served_by", model) if isinstance(routing, dict) else model if routing is None else "unknown"
        if not isinstance(served_by, str) or not served_by.strip():
            served_by = "unknown"
        terminal_context = dict(provider=provider, model=model, served_by=served_by, usage=usage, remote_id=job_id)
        if job.get("status") != "done":
            raise _terminal_consumption(ModelError("Router не выполнил задачу. Проверьте её статус в Monitoring.",
                                                  error_code="router_job_failed"), **terminal_context)
        if not isinstance(result, dict):
            raise _terminal_consumption(ModelError("Router завершил задачу, но не вернул корректный объект результата.",
                                                  error_code="provider_invalid_response"), **terminal_context)
        if result.get("finishReason") not in (None, "STOP"):
            raise _terminal_consumption(ModelError("Модель вернула незавершённый ответ. Уменьшите размер документа.",
                                                  error_code="model_output_incomplete"), **terminal_context)
        raw = result.get("text")
        if not isinstance(raw, str):
            raise _terminal_consumption(ModelError("Router завершил задачу, но не вернул текст ответа.",
                                                  error_code="provider_invalid_response"), **terminal_context)
        metadata = {
            "job_id": job_id,
            "usage": usage if isinstance(usage, dict) else {},
            "served_by": served_by,
            "resumed": cache_hit,
        }
        if duplicate_records:
            metadata["_reported_terminal_consumption"] = duplicate_records
    elif provider == "google":
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise ModelError("Настройте GEMINI_API_KEY в локальном .env.", error_code="provider_not_configured")
        payload = {"contents": contents, "generationConfig": config}
        if instruction:
            payload["systemInstruction"] = instruction
        cache_key = hashlib.sha256(json.dumps([provider, model, payload], sort_keys=True,
                                              ensure_ascii=False).encode()).hexdigest()
        hit = checkpoint(cache_key) if checkpoint else None
        if hit:
            meta = dict(hit["meta"], resumed=True)
            if report_successful_consumption:
                meta = _scrub_observed_call_meta(meta, provider)
                # Older caches have no stable direct-attempt identity. Do
                # not invent a fresh observed attempt from their old metadata.
                observed = merge_reported_consumption(meta.pop("_reported_successful_consumption", []))
                observed = [item for item in observed if item["counts_as_success"]]
                if observed:
                    meta["_reported_successful_consumption"] = observed
            else:
                meta.pop("_reported_successful_consumption", None)
            return hit["parsed"], meta
        result = None
        for attempt in range(retries + 1):
            try:
                result = _request(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent",
                    key,
                    payload,
                    timeout=max(5, timeout - (time.monotonic() - started)),
                    google=True,
                )
                break
            except ModelError as exc:
                if stop_on_rate_limit and exc.http_status == 429:
                    exc.retry_action = "resume"
                    raise
                remaining = timeout - (time.monotonic() - started)
                if not exc.transient or attempt >= retries or remaining <= 6:
                    raise
                time.sleep(min(8, 2 * (attempt + 1), max(1.0, remaining - 6)))
        usage = result.get("usageMetadata") if isinstance(result, dict) else None
        response_id = result.get("responseId") if isinstance(result, dict) else None
        terminal_context = dict(provider=provider, model=model, served_by=model, usage=usage, remote_id=response_id)
        candidates = result.get("candidates") if isinstance(result, dict) else None
        if not candidates:
            raise _terminal_consumption(ModelError("Google не вернул полный ответ.",
                                                  error_code="model_output_incomplete"), **terminal_context)
        if not isinstance(candidates, list) or not isinstance(candidates[0], dict):
            raise _terminal_consumption(ModelError("Google вернул некорректный объект ответа.",
                                                  error_code="provider_invalid_response"), **terminal_context)
        if candidates[0].get("finishReason") not in (None, "STOP"):
            raise _terminal_consumption(ModelError("Google не вернул полный ответ.",
                                                  error_code="model_output_incomplete"), **terminal_context)
        content = candidates[0].get("content")
        parts = content.get("parts", []) if isinstance(content, dict) else []
        if not isinstance(parts, list) or any(not isinstance(p, dict) or not isinstance(p.get("text", ""), str) for p in parts):
            raise _terminal_consumption(ModelError("Google вернул некорректный текст ответа.",
                                                  error_code="provider_invalid_response"), **terminal_context)
        raw = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        metadata = {"usage": result.get("usageMetadata", {}), "served_by": model}
    else:
        raise ModelError("Неизвестный провайдер модели.")

    try:
        parsed = _parse_json_response(raw)
    except ModelError as exc:
        _terminal_consumption(exc, **terminal_context)
        raise
    meta = {"provider": provider, "model": model, "latency_s": round(time.monotonic() - started, 3), **metadata}
    if report_successful_consumption:
        meta = _scrub_observed_call_meta(meta, provider)
        meta["_reported_successful_consumption"] = _reported_attempt(**terminal_context, outcome="parsed_response")
    if provider == "google" and checkpoint:
        checkpoint(cache_key, dict(parsed=parsed, meta=meta))
    return parsed, meta


def generate_json(
    prompt,
    schema,
    *,
    provider=None,
    model=None,
    timeout=None,
    system="",
    checkpoint=None,
    router_fallback=False,
    retries=0,
    fallback_models=None,
    thinking_level=None,
    temperature=None,
    cross_provider_fallback=False,
    stop_on_rate_limit=False,
    report_terminal_consumption=False,
    report_successful_consumption=False,
):
    load_env()
    provider = provider or os.getenv("LLM_PROVIDER", "router")
    model = model or os.getenv("LLM_MODEL", "gemini-3.1-flash-lite")
    timeout = timeout or float(os.getenv("LLM_TIMEOUT_SECONDS", "300"))
    if timeout <= 0:
        raise ModelError("Время ожидания должно быть положительным.")

    candidates = [model]
    for candidate in fallback_models or ():
        if candidate and candidate not in candidates:
            candidates.append(candidate)

    trace = []
    failed_attempts = []
    terminal_consumption = []
    last_error = None
    has_fallback = bool(
        len(candidates) > 1 or (cross_provider_fallback and provider == "router" and os.getenv("GEMINI_API_KEY"))
    )
    allow_submission_retry = bool(has_fallback or retries > 0)
    auto_retry_inline = bool(retries > 0 and not has_fallback)
    for idx, candidate in enumerate(candidates):
        use_router_fallback = router_fallback and candidate in ("gemini-3.6-flash", "gemini-3.8-flash", "gemini-4-hydrogen")
        try:
            parsed, meta = _call_single_model(
                prompt,
                schema,
                provider=provider,
                model=candidate,
                timeout=timeout,
                system=system,
                checkpoint=checkpoint,
                router_fallback=use_router_fallback,
                retries=retries,
                thinking_level=thinking_level,
                temperature=temperature,
                stop_on_rate_limit=stop_on_rate_limit,
                report_successful_consumption=report_successful_consumption,
                allow_submission_retry=allow_submission_retry,
                auto_retry_inline=auto_retry_inline,
            )
            if "_reported_terminal_consumption" in meta:
                meta = dict(meta)
                terminal_consumption = merge_reported_terminal_consumption(
                    terminal_consumption, meta.pop("_reported_terminal_consumption")
                )
            if trace:
                meta["fallback_trace"] = trace
            if report_terminal_consumption and terminal_consumption:
                meta["_reported_terminal_consumption"] = terminal_consumption
            return parsed, meta
        except ModelError as exc:
            last_error = exc
            terminal_consumption = merge_reported_terminal_consumption(terminal_consumption, exc.reported_terminal_consumption)
            exc.reported_terminal_consumption = terminal_consumption
            trace.append({"provider": provider, "model": candidate, "error": str(exc)})
            failed_attempts.append(_failed_model_attempt(provider, candidate, exc))
            exc.model_attempts = failed_attempts.copy()
            if getattr(exc, "router_job_known", False):
                exc.retry_action = "resume"
                raise
            if exc.http_status == 429:
                if provider == "router" and has_fallback:
                    if idx + 1 >= len(candidates):
                        break
                    continue
                if stop_on_rate_limit:
                    exc.retry_action = "resume"
                    raise
            if exc.error_code == "router_submission_unknown" and has_fallback:
                if idx + 1 >= len(candidates):
                    break
                continue
            if exc.retry_action == "resume" and (checkpoint is not None or provider == "router"):
                raise
            if idx + 1 >= len(candidates):
                break
    if (cross_provider_fallback and provider == "router" and last_error is not None
            and not getattr(last_error, "router_job_known", False)
            and (last_error.transient or last_error.error_code == "router_job_failed") and os.getenv("GEMINI_API_KEY")):
        fallback_google_model = "gemini-3.1-flash-lite"
        try:
            parsed, meta = _call_single_model(
                prompt,
                schema,
                provider="google",
                model=fallback_google_model,
                timeout=timeout,
                system=system,
                checkpoint=checkpoint,
                router_fallback=False,
                retries=retries,
                thinking_level=thinking_level,
                temperature=temperature,
                stop_on_rate_limit=stop_on_rate_limit,
                report_successful_consumption=report_successful_consumption,
            )
        except ModelError as exc:
            exc.reported_terminal_consumption = merge_reported_terminal_consumption(
                terminal_consumption, exc.reported_terminal_consumption)
            failed_attempts.append(_failed_model_attempt("google", fallback_google_model, exc))
            exc.model_attempts = failed_attempts.copy()
            raise
        meta["served_by"] = f"google/{fallback_google_model}"
        meta["fallback_trace"] = trace
        if report_terminal_consumption and terminal_consumption:
            meta["_reported_terminal_consumption"] = terminal_consumption
        return parsed, meta
    raise last_error


def call_decision_model(
    input_text,
    questions,
    *,
    provider="router",
    model="gemini-decision-1",
    timeout=120,
    checkpoint=None,
    retries=2,
):
    """Call Router's calibrated `gemini-decision-1` endpoint (`noul` / `choice` / `score`)."""
    load_env()
    if provider != "router":
        raise ModelError("Модель gemini-decision-1 доступна только через Router.")
    key = os.getenv("ROUTER_API_KEY")
    if not key:
        raise ModelError("Настройте ROUTER_API_KEY в локальном .env.")
    if not isinstance(questions, dict) or not (1 <= len(questions) <= 1000):
        raise ValueError("questions должен быть словарём из 1–1000 вопросов.")

    started = time.monotonic()
    base = "https://router-ai-pe.ai360.group/api/v1/jobs"
    payload = {"model": model, "input": input_text, "questions": questions}
    cache_key = hashlib.sha256(json.dumps({"provider": provider, **payload}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    job = checkpoint(cache_key) if checkpoint else None
    cache_hit = bool(job)
    if not job:
        for attempt in range(retries + 1):
            try:
                job = _request(base, key, payload, timeout=min(30, timeout))
                break
            except ModelError as exc:
                remaining = timeout - (time.monotonic() - started)
                if not exc.transient or attempt >= retries or remaining <= 12:
                    raise
                time.sleep(min(10, 3 * (attempt + 1), max(1.0, remaining - 12)))
        if checkpoint:
            checkpoint(cache_key, job)

    job_id = job.get("id")
    if not isinstance(job_id, str) or not job_id.startswith("job_"):
        raise ModelError("Router не вернул идентификатор decision-задачи.")
    poll_failures = 0
    while job.get("status") in ("queued", "running"):
        remaining = timeout - (time.monotonic() - started)
        if remaining <= 10:
            raise ModelError("Истекло время ожидания Router для gemini-decision-1.", retry_action="resume", transient=True)
        time.sleep(5)
        try:
            job = _request(f"{base}/{quote(job_id, safe='')}", key, timeout=min(30, max(5, remaining - 5)))
            poll_failures = 0
        except ModelError as exc:
            poll_failures += 1
            if not exc.transient or poll_failures > retries:
                raise
            continue
        if checkpoint:
            checkpoint(cache_key, job)

    if job.get("status") != "done":
        raise ModelError(f"Router не выполнил decision-задачу (status={job.get('status')}).")
    result = job.get("result") or {}
    answers = result.get("answers") or {}
    return answers, {
        "provider": provider,
        "model": model,
        "served_by": model,
        "latency_s": round(time.monotonic() - started, 3),
        "usage": result.get("usage", {}),
        "resumed": cache_hit,
    }
