"""Provider adapters with transient retry/backoff and optional model fallback."""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import quote

from llm_layer import authenticated_urlopen, load_env

TRANSIENT_HTTP_CODES = (429, 500, 502, 503, 504)


class ModelError(RuntimeError):
    """Safe error with an explicit, quota-aware recovery action."""

    def __init__(self, message, *, retry_action="retry", http_status=None, transient=False):
        super().__init__(message)
        self.retry_action = retry_action
        self.http_status = http_status
        self.transient = transient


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
        raise ModelError(
            f"API: {codes.get(exc.code, 'ошибка сервиса')} (HTTP {exc.code})",
            http_status=exc.code,
            transient=exc.code in TRANSIENT_HTTP_CODES,
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise ModelError(
            "API не ответил корректно. Проверьте соединение и повторите позже.",
            retry_action="resume",
            transient=True,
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
):
    started = time.monotonic()
    config = {"responseMimeType": "application/json", "responseSchema": schema, "maxOutputTokens": 2048 if model.startswith("gemma") else 8192}
    contents = [{"role": "user", "parts": [{"text": prompt}]}]
    instruction = {"parts": [{"text": system}]} if system else None
    # UTF-8 byte count is a conservative tokenizer-independent input upper bound.
    request_bytes = len(json.dumps([contents, instruction, config], ensure_ascii=False).encode())
    input_limit = 12000 if model.startswith("gemma") else 48000
    if request_bytes > input_limit:
        raise ModelError("Запрос превышает консервативный бюджет выбранной модели. Сократите документ или размер блоков.")

    if provider == "router":
        key = os.getenv("ROUTER_API_KEY")
        if not key:
            raise ModelError("Настройте ROUTER_API_KEY в локальном .env.")
        # Fixed destination: a browser client cannot redirect credentials elsewhere.
        base = "https://router-ai-pe.ai360.group/api/v1/jobs"
        payload = {"model": model, "contents": contents, "config": config, "fallback": router_fallback}
        if instruction:
            payload["systemInstruction"] = instruction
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
            raise ModelError("Router не вернул идентификатор задачи.")
        poll_failures = 0
        while job.get("status") in ("queued", "running"):
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 10:
                raise ModelError(
                    "Истекло время ожидания Router. Возобновите тот же анализ."
                    if checkpoint
                    else "Истекло время ожидания Router. Повторный запуск создаст новый запрос.",
                    retry_action="resume",
                    transient=True,
                )
            time.sleep(10)
            try:
                job = _request(f"{base}/{quote(job_id, safe='')}", key, timeout=min(30, max(5, remaining - 10)))
                poll_failures = 0
            except ModelError as exc:
                poll_failures += 1
                if not exc.transient or poll_failures > retries:
                    raise
                continue
            if checkpoint:
                checkpoint(cache_key, job)
        if job.get("status") != "done":
            raise ModelError("Router не выполнил задачу. Проверьте её статус в Monitoring.")
        result = job.get("result") or {}
        if result.get("finishReason") not in (None, "STOP"):
            raise ModelError("Модель вернула незавершённый ответ. Уменьшите размер документа.")
        raw = result.get("text", "")
        metadata = {
            "job_id": job_id,
            "usage": result.get("usage", {}),
            "served_by": (job.get("fallback") or {}).get("served_by", model),
            "resumed": cache_hit,
        }
    elif provider == "google":
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise ModelError("Настройте GEMINI_API_KEY в локальном .env.")
        payload = {"contents": contents, "generationConfig": config}
        if instruction:
            payload["systemInstruction"] = instruction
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
                remaining = timeout - (time.monotonic() - started)
                if not exc.transient or attempt >= retries or remaining <= 6:
                    raise
                time.sleep(min(8, 2 * (attempt + 1), max(1.0, remaining - 6)))
        candidates = result.get("candidates") or []
        if not candidates or candidates[0].get("finishReason") not in (None, "STOP"):
            raise ModelError("Google не вернул полный ответ.")
        raw = "".join(p.get("text", "") for p in candidates[0].get("content", {}).get("parts", []) if not p.get("thought"))
        metadata = {"usage": result.get("usageMetadata", {}), "served_by": model}
    else:
        raise ModelError("Неизвестный провайдер модели.")

    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        raise ModelError("Модель вернула ответ вне формата JSON.") from None
    return parsed, {"provider": provider, "model": model, "latency_s": round(time.monotonic() - started, 3), **metadata}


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
    last_error = None
    for idx, candidate in enumerate(candidates):
        use_router_fallback = router_fallback and candidate in ("gemini-3.6-flash", "gemini-3.8-flash")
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
            )
            if trace:
                meta["fallback_trace"] = trace
            return parsed, meta
        except ModelError as exc:
            last_error = exc
            trace.append({"model": candidate, "error": str(exc)})
            if idx + 1 >= len(candidates) or (exc.retry_action == "resume" and checkpoint is not None):
                raise
    raise last_error
