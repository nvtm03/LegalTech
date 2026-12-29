"""Contract analysis workbench with local and password-protected hosted modes."""
from contextlib import asynccontextmanager, contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import base64
import binascii
import hmac
import io
import json
import logging
import os
from pathlib import Path
import sqlite3
import hashlib
import secrets
import re
from threading import Lock
from time import time
from typing import Literal
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from functools import partial
import xml.etree.ElementTree as ET
import zipfile

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from docx_exporter import export_annotated_docx, export_clean_docx
from llm_layer import load_env
from model_client import ModelError, generate_json, model_error_details, merge_reported_consumption
from pipeline import MAX_DOCUMENT_CHARS, analyze_document, edit_block_and_recheck, resume_edited_context, resume_edited_semantic, rewrite_block_safely, suggest_block
from prepare_clean_corpus import clean_pdf
from risk_methodology import unsupported_title

ROOT = Path(__file__).resolve().parent
AUTH_COOKIE = "__Host-legaltech-auth"
SESSION_AGE = 7 * 24 * 60 * 60
LOGIN_PAGE = """<!doctype html>
<html lang="ru">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Вход в LegalTech</title>
<style>
body{margin:0;padding:24px;min-height:100vh;box-sizing:border-box;display:grid;place-items:center;background:#f5f5ee;color:#1c2926;font:16px/1.5 system-ui,sans-serif}
main{width:min(100%,400px);background:#fff;border:1px solid #d9dfd4;border-radius:12px;padding:28px;box-sizing:border-box}
h1{margin:0 0 18px;font-size:26px}label{display:block;margin:12px 0 4px}input,button{box-sizing:border-box;width:100%;font:inherit;padding:10px;border:1px solid #d7ddcf;border-radius:6px}
button{margin-top:20px;background:#d5e971;border-color:#ccdf67;font-weight:700;cursor:pointer}[role=alert]{color:#9b432d}
</style>
<main>
  <h1>Вход в LegalTech</h1>
  __LOGIN_ERROR__
  <form method="post" action="/login">
    <label for="username">Логин</label>
    <input id="username" name="username" value="demo" autocomplete="username" required>
    <label for="password">Пароль</label>
    <input id="password" name="password" type="password" autocomplete="current-password" required>
    <button type="submit">Войти</button>
  </form>
</main>
</html>"""
ROUTER_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemma-4-31b-it",
    "gemma-4-26b-a4b-it",
]
GOOGLE_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemma-4-26b-a4b-it",
]
MODELS = list(dict.fromkeys([*ROUTER_MODELS, *GOOGLE_MODELS]))
FALLBACK_CHAIN = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"]
GOOGLE_FALLBACK_CHAIN = ["gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
log = logging.getLogger("legaltech")


DEMO_SAMPLES = [
    {
        "id": "sample_service_contract",
        "doc_type": "service_contract",
        "title": "Договор услуг (ст. 782, автоприёмка, индекс)",
        "description": "Договор возмездного оказания ИТ-услуг с опечаткой индекса, автоприёмкой за 1 день, запретом отказа и дисбалансом неустойки.",
        "text": (
            "ДОГОВОР ВОЗМЕЗДНОГО ОКАЗАНИЯ ИТ-УСЛУГ № 14/2026\n\n"
            "1. Стороны и предмет договора.\n"
            "ООО «Вектор-Сервис» (Оператор, ИНН 7707083893, адрес: 420500, Республика Татарстан, г. Иннополис, ул. Университетская, д. 7), "
            "именуемое «Исполнитель», обязуется оказывать ООО «Заказчик» услуги по технической поддержке и настройке облачной платформы, "
            "а Заказчик обязуется принимать и оплачивать оказанные услуги.\n\n"
            "2. Порядок сдачи и приёмки услуг.\n"
            "2.1. Исполнитель направляет Акт оказанных услуг по электронной почте. Если Заказчик не направил мотивированный отказ в течение "
            "1 (одного) рабочего дня с момента отправки письма, услуги считаются принятыми в полном объёме без замечаний. "
            "После автоматической приёмки Заказчик не вправе заявлять претензии по качеству, включая скрытые недостатки.\n\n"
            "3. Стоимость, оплата и ответственность.\n"
            "3.1. Заказчик не вправе приостанавливать исполнение обязательств при задержке встречных обязанностей Исполнителя. "
            "При просрочке оплаты Заказчик уплачивает неустойку 1% от суммы долга за каждый день просрочки; "
            "ответственность Исполнителя ограничена суммой 0,01% за день и исключается за любые убытки, включая умышленное нарушение договора.\n\n"
            "4. Прекращение договора и контакты.\n"
            "4.1. Поддержка оплачивается сразу за квартал. Заявление клиента о прекращении обслуживания "
            "Исполнитель рассматривает только с первого дня следующего квартала. Если клиент отключится раньше, "
            "вся квартальная плата остаётся у Исполнителя, даже когда поддержка ещё не началась.\n"
            "4.2. Почтовый адрес Исполнителя для претензий: 1420500, Республика Татарстан, г. Иннополис, ул. Университетская, д. 7."
        ),
    },
    {
        "id": "sample_consent",
        "doc_type": "consent",
        "title": "Согласие ПДн (45 дней, ст. 12, РКН)",
        "description": "Согласие на обработку ПДн с нарушением срока отзыва (45 дней по ч. 5 ст. 21), трансграничной передачей после уведомления и бессрочным хранением.",
        "text": (
            "СОГЛАСИЕ НА ОБРАБОТКУ ПЕРСОНАЛЬНЫХ ДАННЫХ\n\n"
            "1. Оператор и субъект.\n"
            "Я свободно, своей волей и в своём интересе даю согласие ООО «Альфа-Технологии» (ИНН 7707083893, адрес: 119002, г. Москва, ул. Арбат, д. 10) "
            "на обработку моих персональных данных: ФИО, телефон, адрес электронной почты, cookie-файлы.\n\n"
            "2. Цели и передача данных.\n"
            "2.1. Персональные данные обрабатываются исключительно для оказания консультационной поддержки по заявке.\n"
            "2.2. Оператор вправе передавать персональные данные любым партнёрам по закрытому внутреннему реестру в целях продвижения товаров и услуг "
            "своих и третьих лиц без отдельного согласия на рекламу.\n"
            "2.3. Трансграничная передача данных осуществляется до либо после направления уведомления в Роскомнадзор.\n\n"
            "3. Срок хранения и отзыв согласия.\n"
            "3.1. Данные хранятся неопределённый срок по собственному усмотрению Оператора независимо от достижения цели обработки.\n"
            "3.2. Отзыв согласия оформляется заявлением, подписанным усиленной квалифицированной электронной подписью. "
            "Оператор прекращает обработку и уничтожает данные в течение 45 календарных дней с даты получения отзыва."
        ),
    },
    {
        "id": "sample_privacy",
        "doc_type": "privacy",
        "title": "Политика ПДн (ст. 21 ч. 5.1, противоречие)",
        "description": "Политика конфиденциальности с внутренним противоречием по срокам удаления и нарушением срока прекращения обработки (20 рабочих дней).",
        "text": (
            "ПОЛИТИКА КОНФИДЕНЦИАЛЬНОСТИ И ОБРАБОТКИ ПЕРСОНАЛЬНЫХ ДАННЫХ\n\n"
            "1. Общие положения.\n"
            "1.1. Настоящая Политика определяет порядок обработки персональных данных пользователей сервиса ООО «Север-Аналитика» (152-ФЗ).\n"
            "1.2. Оператор обеспечивает локализацию баз данных граждан РФ на территории Российской Федерации.\n\n"
            "2. Цели и сроки хранения.\n"
            "2.1. Персональные данные обрабатываются строго для целей предоставления сервиса и удаляются сразу после прекращения договора.\n"
            "2.2. Несмотря на п. 2.1, архивные копии всех персональных данных хранятся бессрочно и могут использоваться для внутренних коммерческих исследований.\n\n"
            "3. Права субъектов и обновление Политики.\n"
            "3.1. Требование субъекта о прекращении обработки персональных данных рассматривается Оператором в течение 20 рабочих дней с момента получения "
            "(без права на уведомление о продлении).\n"
            "3.2. Оператор вправе изменять настоящую Политику в одностороннем порядке; изменения вступают в силу немедленно в момент публикации без уведомления пользователей."
        ),
    },
    {
        "id": "sample_terms",
        "doc_type": "terms",
        "title": "Оферта / ПС (ЗоЗПП, ст. 401 ч. 4 ГК РФ)",
        "description": "Пользовательское соглашение с изменением тарифов без уведомления, исключением ответственности за умысел и невозвратом аванса.",
        "text": (
            "ПОЛЬЗОВАТЕЛЬСКОЕ СОГЛАШЕНИЕ (ПУБЛИЧНАЯ ОФЕРТА)\n\n"
            "1. Предмет соглашения и акцепт.\n"
            "1.1. Настоящее Пользовательское соглашение регулирует использование онлайн-сервиса для физических лиц (потребителей) и организаций.\n"
            "1.2. Компания гарантирует пользователям возможность отказаться от платной подписки с возвратом неиспользованной части оплаты.\n\n"
            "2. Изменение условий и тарифы.\n"
            "2.1. Компания вправе в любой момент в одностороннем порядке изменять тарифы и существенные условия Соглашения без предварительного уведомления пользователей; "
            "новые условия вступают в силу немедленно после публикации.\n"
            "2.2. При несогласии с изменениями и отказе от подписки уплаченная предоплата за будущие периоды не возвращается.\n\n"
            "3. Ответственность и споры.\n"
            "3.1. Компания не несёт никакой ответственности за любые прямые или косвенные убытки пользователя, включая убытки вследствие умышленного нарушения обязательств.\n"
            "3.2. Все споры с участием потребителей подлежат рассмотрению исключительно в суде по месту нахождения Компании."
        ),
    },
]


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=20, max_length=MAX_DOCUMENT_CHARS)
    doc_type: Literal["consent", "terms", "privacy", "service_contract", "unknown"] = "unknown"
    input_origin: Literal["text", "pdf_extracted", "docx_extracted"] | None = None
    model: str = "gemini-3.1-flash-lite"
    provider: Literal["router", "google"] = "router"
    variant: Literal["methodology", "checklist", "baseline"] | None = None
    fallback: bool | None = None

    @field_validator("model")
    @classmethod
    def valid_model(cls, value):
        if value not in MODELS:
            raise ValueError("Выберите доступную модель.")
        return value

    @model_validator(mode="after")
    def valid_provider_model(self):
        allowed = ROUTER_MODELS if self.provider == "router" else GOOGLE_MODELS
        if self.model not in allowed:
            raise ValueError(f"Модель {self.model} не поддерживается выбранным подключением ({self.provider}).")
        return self

    @field_validator("text")
    @classmethod
    def meaningful_text(cls, value):
        if len(value.strip()) < 20:
            raise ValueError("Добавьте хотя бы 20 символов текста.")
        return value


def _quota_paused_error():
    return ModelError("Новый вызов не отправлен после ограничения API (HTTP 429).",
                      retry_action="resume", transient=True, error_code="quota_paused")


def _failure_state(raw, action=None):
    """Read durable recovery metadata, including databases from older releases."""
    empty = {"retry": [], "pending": {}}
    if not raw:
        return empty
    try:
        data = json.loads(raw)
    except ValueError:
        data = raw
    if isinstance(data, dict):
        retry = data.get("retry")
        pending = data.get("pending")
        if isinstance(retry, list):
            empty["retry"] = [key for key in retry if isinstance(key, str)]
        if isinstance(pending, dict):
            empty["pending"] = {key: value for key, value in pending.items()
                                if isinstance(key, str) and isinstance(value, dict)
                                and type(value.get("count")) is int and value["count"] > 0}
    elif action == "retry":
        # Old resume records often identify the last *successful* call. They
        # are not safe to evict, so only migrate legacy retry records.
        if isinstance(data, str):
            empty["retry"] = [data]
        elif isinstance(data, list):
            empty["retry"] = [key for key in data if isinstance(key, str)]
    return empty


def _next_failure_state(prior, retry_keys, pending_keys):
    pending = {}
    for key, failure in pending_keys.items():
        pending[key] = {**failure, "count": prior["pending"].get(key, {}).get("count", 0) + 1}
    return {"retry": list(dict.fromkeys(retry_keys or [])), "pending": pending}


def _encode_failure_state(state):
    return json.dumps(state, ensure_ascii=False) if state["retry"] or state["pending"] else None


def _eligible_pending(state):
    return [key for key, failure in state["pending"].items()
            if failure["count"] >= 2 or failure.get("kind") in ("router_submission_unknown", "router_job_not_found")]


def _recovery_info(state):
    return {"pending_attempts": max((failure["count"] for failure in state["pending"].values()), default=0),
            "restart_available": bool(_eligible_pending(state))}


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_new_request: bool = Field(default=False, strict=True)


class EditBlockRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    block_id: str = Field(min_length=1, max_length=64)
    expected_version: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    new_text: str = Field(min_length=1, max_length=MAX_DOCUMENT_CHARS)


class RewriteBlockRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    block_id: str = Field(min_length=1, max_length=64)
    expected_version: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    instruction: str | None = Field(default=None, max_length=2000)


class ExtractFileRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1)


def _extract_docx_bytes(raw_bytes: bytes, warnings=None) -> str:
    from docx_importer import extract
    try:
        return extract(raw_bytes, warnings if warnings is not None else [])
    except (zipfile.BadZipFile, KeyError, ET.ParseError, TypeError, ValueError, RecursionError, RuntimeError) as exc:
        raise HTTPException(400, "Не удалось прочитать DOCX. Проверьте структуру, размер и защиту файла.") from exc


def _extract_file_text(filename: str, raw_bytes: bytes, warnings=None) -> tuple[str, str]:
    if len(raw_bytes) > 5_000_000:
        raise HTTPException(413, "Файл слишком большой (максимум 5 МБ).")
    ext = Path(filename).suffix.lower()
    if ext == ".txt":
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "Файл не в UTF-8. Сохраните его в UTF-8 и загрузите снова.") from exc
        origin = "text"
    elif ext == ".pdf":
        try:
            text, _ = clean_pdf(io.BytesIO(raw_bytes))
        except Exception as exc:
            raise HTTPException(400, "Не удалось извлечь текст из PDF-файла.") from exc
        origin = "pdf_extracted"
    elif ext == ".docx":
        text = _extract_docx_bytes(raw_bytes, warnings)
        origin = "docx_extracted"
    else:
        raise HTTPException(400, "Поддерживаются только файлы .txt, .pdf и .docx.")
    text = text.strip()
    if len(text) < 20:
        raise HTTPException(400, "Из файла не удалось извлечь достаточный текст (минимум 20 символов). Если это скан, сначала распознайте текст.")
    if len(text) > MAX_DOCUMENT_CHARS:
        raise HTTPException(413, f"Извлечённый текст длиннее {MAX_DOCUMENT_CHARS:,} символов.".replace(",", " "))
    return text, origin


class BodyLimitMiddleware:
    def __init__(self, app, limit=1_000_000):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('POST','PUT','PATCH'):
            return await self.app(scope,receive,send)
        path_limit = 7_000_000 if scope.get('path') == '/api/extract-file' else self.limit
        chunks, size = [], 0
        while True:
            event=await receive()
            if event['type']=='http.disconnect':return
            size+=len(event.get('body',b''))
            if size>path_limit:
                return await JSONResponse({'detail':'Документ слишком большой.'},status_code=413)(scope,receive,send)
            chunks.append(event.get('body',b''))
            if not event.get('more_body',False):break
        body=b''.join(chunks)
        sent=False
        async def replay():
            nonlocal sent
            if not sent:
                sent=True
                return {'type':'http.request','body':body,'more_body':False}
            return await receive()
        return await self.app(scope,replay,send)


def create_app(db_path=None, *, public_origins=(), demo_password=None):
    lock = Lock()
    editing_jobs: set[str] = set()  # Access only under lock, together with the SQLite status.
    hosted = bool(public_origins)
    if hosted != bool(demo_password):
        raise ValueError("Для размещения укажите HTTPS-адреса и пароль доступа.")
    allowed_hosts = ["127.0.0.1", "localhost", "[::1]"]
    password_bytes = b""
    if hosted:
        allowed_hosts = []
        for origin in public_origins:
            parts = urlsplit(origin)
            if (
                parts.scheme != "https"
                or not parts.hostname
                or origin != f"https://{parts.hostname}"
                or "*" in parts.hostname
            ):
                raise ValueError("Укажите HTTPS-адрес без порта, пути или подстановочных символов.")
            allowed_hosts.append(parts.hostname)
        if len(demo_password) < 16:
            raise ValueError("Пароль для размещения должен содержать не менее 16 символов.")
        password_bytes = demo_password.encode("utf-8")

    @asynccontextmanager
    async def lifespan(app):
        load_env(str(ROOT / ".env"))
        path = Path(db_path or ROOT / "data/runtime/jobs.sqlite3")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.parent.chmod(0o700)
        app.state.db = sqlite3.connect(path, check_same_thread=False)
        path.chmod(0o600)
        app.state.db.row_factory = sqlite3.Row
        app.state.db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, status TEXT, created_at TEXT, progress TEXT, result TEXT, error TEXT)")
        columns={row[1] for row in app.state.db.execute('PRAGMA table_info(jobs)')}
        for column in ('owner','input','retry_action','failed_call_key'):
            if column not in columns:
                app.state.db.execute(f'ALTER TABLE jobs ADD COLUMN {column} TEXT')
        app.state.db.execute('CREATE TABLE IF NOT EXISTS model_calls (analysis_id TEXT, call_key TEXT, job_json TEXT, PRIMARY KEY(analysis_id,call_key))')
        app.state.db.execute('CREATE TABLE IF NOT EXISTS reported_model_consumption (analysis_id TEXT, attempt_id TEXT, record_json TEXT, PRIMARY KEY(analysis_id,attempt_id))')
        if hosted:
            app.state.db.execute("CREATE TABLE IF NOT EXISTS auth_sessions (token_hash TEXT PRIMARY KEY, owner TEXT NOT NULL, expires_at INTEGER NOT NULL)")
        app.state.db.execute("UPDATE jobs SET status='failed', error='Приложение было перезапущено. Запустите анализ снова.' WHERE status IN ('queued','running')")
        app.state.db.commit()
        app.state.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="analysis")
        yield
        app.state.pool.shutdown(wait=True, cancel_futures=True)
        app.state.db.close()

    def purge_expired():
        # Seven days matches the session lifetime. Avoid write commits unless expired rows exist.
        with lock:
            has_expired = app.state.db.execute(
                "SELECT 1 FROM jobs WHERE status NOT IN ('queued','running') AND julianday(created_at) < julianday('now','-7 days') LIMIT 1"
            ).fetchone()
            if has_expired:
                app.state.db.execute("DELETE FROM jobs WHERE status NOT IN ('queued','running') AND julianday(created_at) < julianday('now','-7 days')")
                app.state.db.execute('DELETE FROM model_calls WHERE analysis_id NOT IN (SELECT id FROM jobs)')
                app.state.db.execute('DELETE FROM reported_model_consumption WHERE analysis_id NOT IN (SELECT id FROM jobs)')
                app.state.db.commit()

    app = FastAPI(title="LegalTech Workbench", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    app.add_middleware(BodyLimitMiddleware)

    @app.get("/healthz", include_in_schema=False)
    def service_health():
        return {"ok": True}

    def auth_token_hash(token):
        return hmac.digest(password_bytes, token.encode("ascii"), "sha256").hex()

    def signed_in(request):
        token = request.cookies.get(AUTH_COOKIE, "")
        if not re.fullmatch("[0-9a-f]{64}", token):
            return False
        with lock:
            return app.state.db.execute(
                "SELECT 1 FROM auth_sessions WHERE token_hash=? AND owner=? AND expires_at>?",
                (auth_token_hash(token), request.state.owner, int(time())),
            ).fetchone() is not None

    if hosted:
        def login_page(invalid=False):
            message = '<p role="alert">Проверьте логин и пароль.</p>' if invalid else ''
            return HTMLResponse(
                LOGIN_PAGE.replace('__LOGIN_ERROR__', message),
                status_code=401 if invalid else 200,
                headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"},
            )

        @app.get("/login", include_in_schema=False)
        def login(request: Request):
            return RedirectResponse("/", status_code=303) if signed_in(request) else login_page()

        @app.post("/login", include_in_schema=False)
        async def sign_in(request: Request):
            if request.headers.get("content-type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
                return login_page(invalid=True)
            try:
                form = parse_qs((await request.body()).decode("utf-8"), max_num_fields=4)
            except ValueError:
                return login_page(invalid=True)
            if form.get("username") != ["demo"] or not secrets.compare_digest(form.get("password", [""])[0].encode("utf-8"), password_bytes):
                return login_page(invalid=True)
            token = secrets.token_hex(32)
            now = int(time())
            with lock:
                app.state.db.execute("DELETE FROM auth_sessions WHERE expires_at<=? OR owner=?", (now, request.state.owner))
                app.state.db.execute("INSERT INTO auth_sessions VALUES (?, ?, ?)", (auth_token_hash(token), request.state.owner, now + SESSION_AGE))
                app.state.db.commit()
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(AUTH_COOKIE, token, httponly=True, secure=True, samesite="strict", max_age=SESSION_AGE)
            return response

        @app.post("/logout", include_in_schema=False)
        def sign_out(request: Request):
            token = request.cookies.get(AUTH_COOKIE, "")
            if re.fullmatch("[0-9a-f]{64}", token):
                with lock:
                    app.state.db.execute("DELETE FROM auth_sessions WHERE token_hash=? AND owner=?", (auth_token_hash(token), request.state.owner))
                    app.state.db.commit()
            response = RedirectResponse("/login", status_code=303)
            response.delete_cookie(AUTH_COOKIE, httponly=True, secure=True, samesite="strict")
            return response

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        if request.method == "GET" and request.url.path == "/healthz":
            return await call_next(request)
        origin = request.headers.get("origin")
        if hosted and request.method not in ("GET", "HEAD", "OPTIONS") and origin not in public_origins:
            return JSONResponse({"detail": "Откройте анализатор на его HTTPS-адресе."}, status_code=403)
        session=request.cookies.get('legaltech-session','')
        if not re.fullmatch('[0-9a-f]{64}',session):
            session=secrets.token_hex(32)
        request.state.owner=hashlib.sha256(session.encode()).hexdigest()
        access_form = (request.method, request.url.path) in {("GET", "/login"), ("POST", "/login"), ("POST", "/logout")}
        if hosted and not access_form and not signed_in(request):
            headers = {"Cache-Control": "no-store"}
            if request.url.path == "/" and request.method in ("GET", "HEAD"):
                return RedirectResponse("/login", status_code=303, headers=headers)
            return JSONResponse({"detail": "Войдите в LegalTech."}, status_code=401, headers=headers)
        if request.url.path.startswith("/api/analyses"):
            purge_expired()
        if not hosted and origin and request.method not in ("GET", "HEAD", "OPTIONS"):
            allowed = {f"http://{request.headers.get('host')}", "http://localhost:5173", "http://127.0.0.1:5173"}
            if origin not in allowed:
                return JSONResponse({"detail": "Откройте приложение в локальной вкладке."}, status_code=403)
        try:
            content_length = int(request.headers.get("content-length", "0") or 0)
        except ValueError:
            return JSONResponse({"detail": "Некорректный размер запроса."}, status_code=400)
        route_limit = 7_000_000 if request.url.path == "/api/extract-file" else 1_000_000
        if content_length > route_limit:
            return JSONResponse({"detail": "Документ слишком большой."}, status_code=413)
        response = await call_next(request)
        if request.cookies.get('legaltech-session') != session:
            response.set_cookie('legaltech-session',session,httponly=True,samesite='strict',max_age=SESSION_AGE,secure=hosted)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def record_model_consumption(job_id, *records):
        safe = merge_reported_consumption(*records)
        if safe:
            with lock, app.state.db as db:
                db.executemany("INSERT OR IGNORE INTO reported_model_consumption VALUES (?,?,?)",
                               [(job_id, item["attempt_id"], json.dumps(item, ensure_ascii=False)) for item in safe])

    def model_consumption_summary(job_id):
        with lock:
            rows = app.state.db.execute("SELECT record_json FROM reported_model_consumption WHERE analysis_id=? ORDER BY rowid",
                                        (job_id,)).fetchall()
        observed = merge_reported_consumption([json.loads(row["record_json"]) for row in rows])
        parsed = [item for item in observed if item["counts_as_success"]]
        unsuccessful = [item for item in observed if not item["counts_as_success"]]
        # This is an independent per-attempt observation ledger. The legal
        # result's calls list overlaps it; do not add those two counts.
        return {"reported_terminal_consumption": unsuccessful,
                "reported_successful_consumption": parsed, "observed_completed_calls": len(parsed)}

    def model_consumption_into(job_id, result):
        # Direct product relation review may supply an unsuccessful record;
        # dedupe it against the durable worker observations.
        record_model_consumption(job_id, result.pop("reported_terminal_consumption", []),
                                 result.pop("reported_successful_consumption", []))
        result.pop("observed_completed_calls", None)
        accounting = model_consumption_summary(job_id)
        if accounting["reported_terminal_consumption"] or accounting["reported_successful_consumption"]:
            result.update(accounting)
        return accounting

    def work(job_id, payload, expected_input, edit_history=None, resume_result=None):
        def update(*, expected_status="running", **values):
            # Compare the exact input snapshot queued for this worker in the same SQL write.
            columns = ", ".join(f"{k}=?" for k in values)
            with lock, app.state.db as db:
                cur = db.execute(
                    f"UPDATE jobs SET {columns} WHERE id=? AND status=? AND input=?",
                    [*values.values(), job_id, expected_status, expected_input],
                )
                return cur.rowcount == 1

        if not update(expected_status="queued", status="running"):
            return
        with lock:
            record = app.state.db.execute("SELECT failed_call_key, retry_action FROM jobs WHERE id=?", (job_id,)).fetchone()
        prior = _failure_state(record["failed_call_key"], record["retry_action"])
        last_call_key = None
        current_stage = "analysis"
        def progress(stage, done, total):
            nonlocal current_stage
            current_stage = stage
            update(progress=json.dumps({"stage": stage, "done": done, "total": total}))
        def checkpoint(key,value=None):
            nonlocal last_call_key
            last_call_key = key
            with lock:
                if value is not None:
                    app.state.db.execute('INSERT INTO model_calls VALUES (?,?,?) ON CONFLICT(analysis_id,call_key) DO UPDATE SET job_json=excluded.job_json',
                                         (job_id,key,json.dumps(value,ensure_ascii=False)))
                    app.state.db.commit()
                row=app.state.db.execute('SELECT job_json FROM model_calls WHERE analysis_id=? AND call_key=?',(job_id,key)).fetchone()
            return json.loads(row['job_json']) if row else None
        try:
            variant = payload.variant or "methodology"
            use_fallback = True if payload.fallback is None else payload.fallback
            if use_fallback and payload.provider == "router":
                fallback_chain = [m for m in FALLBACK_CHAIN if m != payload.model]
            elif use_fallback and payload.provider == "google":
                fallback_chain = [m for m in GOOGLE_FALLBACK_CHAIN if m != payload.model]
            else:
                fallback_chain = None
            quota_paused = False
            def job_client(prompt, schema, **options):
                nonlocal last_call_key, quota_paused
                last_call_key = None
                if quota_paused:
                    # Optional loops may continue marking remaining work
                    # unchecked, but cannot make another provider request.
                    raise _quota_paused_error()
                try:
                    answer, meta = generate_json(prompt, schema, **{**options, "stop_on_rate_limit": True,
                                                                     "report_terminal_consumption": True,
                                                                     "report_successful_consumption": True})
                except (ModelError, TimeoutError, OSError) as exc:
                    record_model_consumption(job_id, getattr(exc, "reported_terminal_consumption", []))
                    if getattr(exc, "http_status", None) == 429:
                        quota_paused = True
                    exc.checkpoint_key = last_call_key
                    raise
                if "_reported_terminal_consumption" in meta or "_reported_successful_consumption" in meta:
                    meta = dict(meta)
                    record_model_consumption(job_id, meta.pop("_reported_terminal_consumption", []),
                                             meta.pop("_reported_successful_consumption", []))
                if last_call_key:
                    meta = dict(meta, _checkpoint_key=last_call_key)
                return answer, meta

            client = partial(
                job_client, checkpoint=checkpoint, retries=2 if use_fallback else 0,
                router_fallback=use_fallback, fallback_models=fallback_chain, cross_provider_fallback=use_fallback,
            )
            failure_stages = {f.get("stage") for f in (resume_result or {}).get("review_failures", [])}
            targeted_stages = set()
            if resume_result and resume_result.get("semantic_review_edit_block") and "semantic_judge" in failure_stages:
                targeted_stages = {"semantic_judge"}
                progress("semantic_judge", 0, 1)
                result = resume_edited_semantic(resume_result, client=client, provider=payload.provider, model=payload.model)
            elif (resume_result and edit_history and failure_stages
                  and failure_stages <= {"context_review", "exception_review"} and "risk_candidates" in resume_result
                  and (resume_result.get("relation_review") or {}).get("status") not in ("failed", "partial")):
                targeted_stages = {"context_review", "exception_review"}
                progress("context_review", 0, 1)
                result = resume_edited_context(resume_result, client=client, provider=payload.provider, model=payload.model)
            else:
                result = analyze_document(
                    payload.text,
                    payload.doc_type,
                    model=payload.model,
                    provider=payload.provider,
                    variant=variant,
                    input_origin=payload.input_origin or "text",
                    check_relations=True,
                    enable_llm_judge=(variant == "methodology"),
                    semantic_review=(variant == "methodology"),
                    product_review=True,
                    client=client,
                    stage_progress=progress,
                )
            if edit_history:
                result["edit_history"] = edit_history
            model_consumption_into(job_id, result)
            is_partial = result.get('partial', False)
            review = result.get('relation_review', {})
            retry_keys = result.pop("_retry_call_keys", None)
            pending_keys = result.pop("_pending_call_keys", {})
            for record in result.get("calls", []):
                record.pop("_checkpoint_key", None)
            action = review.get("retry_action", "retry")
            # Do not evict a last successful stage for a partial optional
            # review; only checkpoint keys named by the failure are eligible.
            if retry_keys is None and not pending_keys and action == "retry" and last_call_key and not result.get("review_failures"):
                retry_keys = [last_call_key]  # legacy definite failed stage
            state = _next_failure_state(prior, retry_keys, pending_keys)
            if targeted_stages and is_partial:
                # A targeted continuation did not attempt other unfinished
                # stages. Preserve their keys and wait counts.
                for key, failure in prior["pending"].items():
                    if failure.get("stage") not in targeted_stages or (not pending_keys and result.get("semantic_review_edit_block")):
                        state["pending"].setdefault(key, failure)
                state["retry"] = list(dict.fromkeys(state["retry"] + prior["retry"]))
            update(status='partial' if is_partial else 'done', result=json.dumps(result, ensure_ascii=False),
                   retry_action=action if is_partial else None,
                   failed_call_key=_encode_failure_state(state) if is_partial else None)
        except (ModelError, ValueError, TimeoutError, OSError) as exc:
            action = getattr(exc, "retry_action", "resume" if isinstance(exc, (TimeoutError, OSError)) else "retry")
            failure = model_error_details(exc)
            key = getattr(exc, "checkpoint_key", None) or last_call_key
            pending = {}
            retry = []
            if key and action == "resume" and (failure.get("known_router_job") or failure["kind"] == "router_submission_unknown"):
                pending[key] = {"kind": failure["kind"], "stage": current_stage}
            elif key and action == "retry":
                retry = [key]
            state = _next_failure_state(prior, retry, pending)
            update(status="failed", error=str(exc), retry_action=action, failed_call_key=_encode_failure_state(state))
        except Exception:
            log.exception("Analysis failed: %s", job_id)
            update(status="failed", error="Не удалось обработать документ. Повторите анализ или проверьте журнал приложения.")

    @app.get("/api/samples")
    def list_samples():
        return {"samples": DEMO_SAMPLES}

    @app.get("/api/health")
    def health():
        return {
            "ok": True,
            "hosted": hosted,
            "router_configured": bool(os.getenv("ROUTER_API_KEY")),
            "google_configured": bool(os.getenv("GEMINI_API_KEY")),
            "max_document_chars": MAX_DOCUMENT_CHARS,
            "models": MODELS,
            "models_by_provider": {"router": ROUTER_MODELS, "google": GOOGLE_MODELS},
        }

    @app.post("/api/extract-file")
    def extract_file(payload: ExtractFileRequest):
        try:
            raw_bytes = base64.b64decode(payload.content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(400, "Некорректные данные загружаемого файла.") from exc
        warnings = []
        extracted_text, origin = _extract_file_text(payload.filename, raw_bytes, warnings)
        safe_name = Path(payload.filename).name
        return {
            "text": extracted_text,
            "filename": safe_name,
            "origin": origin,
            "chars": len(extracted_text),
            "warnings": warnings,
        }

    @app.post("/api/analyses", status_code=202)
    def create_analysis(payload: AnalysisRequest, request: Request):
        key = "ROUTER_API_KEY" if payload.provider == "router" else "GEMINI_API_KEY"
        if not os.getenv(key) and not (payload.doc_type == "unknown" and unsupported_title(payload.text)):
            raise HTTPException(503, "Сначала настройте ключ выбранного провайдера в .env.")
        job_id = uuid4().hex
        saved_input = payload.model_dump_json(exclude_none=True)
        with lock:
            active = app.state.db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
            if active >= 2:
                raise HTTPException(429, "Дождитесь завершения текущих анализов.")
            app.state.db.execute("INSERT INTO jobs (id,status,created_at,progress,owner,input) VALUES (?, 'queued', ?, ?, ?, ?)",
                                 (job_id, datetime.now(timezone.utc).isoformat(), '{"done":0,"total":0}',request.state.owner,saved_input))
            app.state.db.commit()
        app.state.pool.submit(work, job_id, payload, saved_input)
        return {"id": job_id, "status": "queued"}

    @app.get('/api/analyses')
    def list_analyses(request: Request):
        with lock:
            rows = app.state.db.execute('SELECT id,status,created_at FROM jobs WHERE owner=? ORDER BY created_at DESC LIMIT 100', (request.state.owner,)).fetchall()
        return {'analyses':[dict(row) for row in rows], 'retention_days':7}

    def edit_version(input_json, result_json):
        return hashlib.sha256(json.dumps([input_json, result_json], ensure_ascii=False).encode()).hexdigest()

    @app.get("/api/analyses/{job_id}")
    def get_analysis(job_id: str, request: Request):
        with lock:
            row = app.state.db.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (job_id,request.state.owner)).fetchone()
        if not row:
            raise HTTPException(404, "Анализ не найден. Запустите новый.")
        accounting = model_consumption_summary(job_id)
        result = json.loads(row["result"]) if row["result"] else None
        if result is not None and (accounting["reported_terminal_consumption"] or accounting["reported_successful_consumption"]):
            # Include provider observations from suggestions without changing
            # the saved legal document revision token.
            result.update(accounting)
        return {"id": row["id"], "status": row["status"], "created_at": row["created_at"],
                "edit_version": edit_version(row["input"], row["result"]),
                "progress": json.loads(row["progress"]), "input":json.loads(row['input']) if row['input'] else None,
                "result": result, **accounting,
                "error": row["error"], "retry_action":row["retry_action"] or "resume",
                **_recovery_info(_failure_state(row["failed_call_key"], row["retry_action"])
                                 if row["status"] in ("failed", "partial") else _failure_state(None))}

    @app.delete('/api/analyses/{job_id}',status_code=204)
    def delete_analysis(job_id: str, request: Request):
        with lock, app.state.db as db:
            row = db.execute("SELECT status FROM jobs WHERE id=? AND owner=?", (job_id, request.state.owner)).fetchone()
            if not row:
                raise HTTPException(404, "Анализ не найден.")
            _ensure_not_editing(job_id)
            if row["status"] in ("queued", "running"):
                raise HTTPException(409, "Сначала дождитесь завершения анализа.")
            db.execute("DELETE FROM jobs WHERE id=? AND owner=?", (job_id, request.state.owner))
            db.execute("DELETE FROM model_calls WHERE analysis_id=?", (job_id,))
            db.execute("DELETE FROM reported_model_consumption WHERE analysis_id=?", (job_id,))

    def restart_analysis(job_id, request, action, confirm_new_request=False):
        with lock:
            row=app.state.db.execute('SELECT * FROM jobs WHERE id=? AND owner=?',(job_id,request.state.owner)).fetchone()
            if not row:raise HTTPException(404,'Анализ не найден.')
            _ensure_not_editing(job_id)
            if row['status'] in ('queued','running','done'):
                return {'id':job_id,'status':row['status']}
            if action=='resume' and row['retry_action']=='retry':
                raise HTTPException(409,'Этот шаг завершился отказом. Нужен явный повтор с новым запросом к модели.')
            state = _failure_state(row["failed_call_key"], row["retry_action"])
            eligible = _eligible_pending(state)
            if confirm_new_request and not eligible:
                raise HTTPException(409, 'Пока нет сохранённого вызова для подтверждённой замены. Сначала продолжите ожидание.')
            if action=='retry' and row['retry_action']!='retry' and not confirm_new_request:
                raise HTTPException(409,'Сначала возобновите существующую задачу без нового запроса.')
            active=app.state.db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
            if active>=2:raise HTTPException(429,'Дождитесь завершения текущих анализов.')
            payload=AnalysisRequest.model_validate_json(row['input'])
            saved_result = json.loads(row["result"]) if row["result"] else None
            edit_history = saved_result.get("edit_history") if saved_result else None
            if action == "retry":
                # Ordinary retries remove only definitively failed keys. A
                # warned, confirmed new request may also replace eligible
                # unresolved jobs. The old remote job is NOT cancelled.
                keys = set()
                for key in set(state["retry"]) - set(state["pending"]):
                    cached = app.state.db.execute("SELECT job_json FROM model_calls WHERE analysis_id=? AND call_key=?",
                                                  (job_id, key)).fetchone()
                    if cached:
                        saved = json.loads(cached["job_json"])
                        if isinstance(saved, dict) and (saved.get("status") in
                            ("done", "failed", "cancelled", "canceled", "error", "submission_rejected") or
                            ("parsed" in saved and "meta" in saved and "status" not in saved)):
                            keys.add(key)
                    # A queued/running/unknown checkpoint may be legacy data
                    # mistakenly labelled retry. Do not lose its remote ID.
                if confirm_new_request:
                    keys.update(eligible)
                    for key in eligible:
                        del state["pending"][key]
                app.state.db.executemany('DELETE FROM model_calls WHERE analysis_id=? AND call_key=?',
                                         [(job_id, key) for key in keys])
                state["retry"] = []
            app.state.db.execute("UPDATE jobs SET status='queued',error=NULL,retry_action=NULL,failed_call_key=? WHERE id=?",
                                 (_encode_failure_state(state),job_id))
            app.state.db.commit()
        app.state.pool.submit(work, job_id, payload, row["input"], edit_history, saved_result)
        return {'id':job_id,'status':'queued'}

    @app.post('/api/analyses/{job_id}/resume', status_code=202)
    def resume_analysis(job_id: str, request: Request):
        return restart_analysis(job_id, request, 'resume')

    @app.post('/api/analyses/{job_id}/retry', status_code=202)
    def retry_analysis(job_id: str, request: Request, payload: RetryRequest | None = None):
        return restart_analysis(job_id, request, 'retry', bool(payload and payload.confirm_new_request))

    def _ensure_not_editing(job_id):
        if job_id in editing_jobs:
            raise HTTPException(409, "Блок этого анализа уже редактируется. Дождитесь завершения текущего запроса.")

    @contextmanager
    def _editing_job(job_id, owner, expected_version=None):
        # Reserve the job before releasing the DB lock. Model calls can then run
        # without blocking unrelated jobs or holding a SQLite transaction open.
        with lock:
            row = app.state.db.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (job_id, owner)).fetchone()
            if not row:
                raise HTTPException(404, "Анализ не найден.")
            _ensure_not_editing(job_id)
            if row["status"] not in ("done", "partial") or not row["result"]:
                raise HTTPException(409, "Дождитесь завершения анализа перед редактированием блоков.")
            if expected_version is None:
                raise HTTPException(428, "Укажите версию документа из актуального анализа перед правкой.")
            if expected_version != edit_version(row["input"], row["result"]):
                raise HTTPException(409, "Документ изменился. Откройте актуальную версию перед правкой.")
            if json.loads(row["result"]).get("rules_only"):
                raise HTTPException(409, "Для правок нужен полный анализ поддерживаемого документа.")
            editing_jobs.add(job_id)
        try:
            yield row
        finally:
            with lock:
                editing_jobs.remove(job_id)

    def _save_edit(row, saved_input, updated_res, updated_text, edit_entry):
        saved_input["text"] = updated_text
        accounting = model_consumption_into(row["id"], updated_res)
        status = "partial" if updated_res.get("partial") else "done"
        retry_keys = updated_res.pop("_retry_call_keys", None)
        pending_keys = updated_res.pop("_pending_call_keys", {})
        for record in updated_res.get("calls", []):
            record.pop("_checkpoint_key", None)
        prior = _failure_state(row["failed_call_key"], row["retry_action"])
        if status == "partial" and (retry_keys is not None or pending_keys):
            state = _next_failure_state(prior, retry_keys, pending_keys)
        elif status == "partial":
            # A partial incremental edit can retain an earlier document-wide
            # unfinished review, which was not rechecked by this operation.
            state = prior
        else:
            state = _failure_state(None)
        retry_action = ((updated_res.get("relation_review") or {}).get("retry_action") or row["retry_action"] or "resume"
                        if status == "partial" else None)
        input_json = json.dumps(saved_input, ensure_ascii=False)
        result_json = json.dumps(updated_res, ensure_ascii=False)
        with lock, app.state.db as db:
            cur = db.execute(
                "UPDATE jobs SET input=?, result=?, status=?, retry_action=?, failed_call_key=?, error=NULL "
                "WHERE id=? AND owner=? AND status=? AND input=?",
                (input_json, result_json,
                 status, retry_action, _encode_failure_state(state),
                 row["id"], row["owner"], row["status"], row["input"]),
            )
            if not cur.rowcount:
                if not db.execute("SELECT 1 FROM jobs WHERE id=? AND owner=?", (row["id"], row["owner"])).fetchone():
                    raise HTTPException(404, "Анализ был удалён во время редактирования.")
                raise HTTPException(409, "Документ изменился. Откройте актуальную версию.")
        return {"id": row["id"], "status": status, "input": saved_input, "result": updated_res,
                "edit_version": edit_version(input_json, result_json),
                "retry_action": retry_action or "resume", "edit": edit_entry,
                **accounting, **_recovery_info(state)}

    def _editor_model_client(job_id, **config):
        # The same analysis ID and exact provider/prompt/schema fingerprint
        # are used as in the main worker. Retrying an unchanged edit can poll
        # a known job, never silently resubmit an ambiguous POST.
        def checkpoint(key, value=None):
            client.last_key = key
            with lock, app.state.db as db:
                if value is not None:
                    db.execute("INSERT INTO model_calls VALUES (?,?,?) ON CONFLICT(analysis_id,call_key) DO UPDATE SET job_json=excluded.job_json",
                               (job_id, key, json.dumps(value, ensure_ascii=False)))
                record = db.execute("SELECT job_json FROM model_calls WHERE analysis_id=? AND call_key=?",
                                    (job_id, key)).fetchone()
            return json.loads(record["job_json"]) if record else None

        quota_paused = False
        def client(prompt, schema, **options):
            nonlocal quota_paused
            client.last_key = None
            if quota_paused:
                raise _quota_paused_error()
            try:
                answer, meta = generate_json(prompt, schema, **{**config, **options, "checkpoint": checkpoint,
                                                                 "stop_on_rate_limit": True,
                                                                 "report_terminal_consumption": True,
                                                                 "report_successful_consumption": True})
            except (ModelError, TimeoutError, OSError) as exc:
                record_model_consumption(job_id, getattr(exc, "reported_terminal_consumption", []))
                if getattr(exc, "http_status", None) == 429:
                    quota_paused = True
                exc.checkpoint_key = client.last_key
                raise
            if "_reported_terminal_consumption" in meta or "_reported_successful_consumption" in meta:
                meta = dict(meta)
                record_model_consumption(job_id, meta.pop("_reported_terminal_consumption", []),
                                         meta.pop("_reported_successful_consumption", []))
            if client.last_key:
                meta = dict(meta, _checkpoint_key=client.last_key)
            return answer, meta
        client.last_key = None
        return client

    def _discard_editor_terminal(job_id, client):
        # A completed invalid answer can be explicitly retried. Never remove
        # pending or unknown-submission records, even if an exception is
        # incorrectly presented as a definite failure.
        if not client.last_key:
            return
        with lock, app.state.db as db:
            row = db.execute("SELECT job_json FROM model_calls WHERE analysis_id=? AND call_key=?",
                             (job_id, client.last_key)).fetchone()
            if row:
                cached = json.loads(row["job_json"])
                if isinstance(cached, dict) and (cached.get("status") in
                    ("done", "failed", "cancelled", "canceled", "error", "submission_rejected") or
                    ("parsed" in cached and "meta" in cached and "status" not in cached)):
                    db.execute("DELETE FROM model_calls WHERE analysis_id=? AND call_key=?",
                               (job_id, client.last_key))

    def _editor_failure(job_id, client, exc):
        detail = str(exc)
        if exc.retry_action == "retry" and not exc.transient:
            _discard_editor_terminal(job_id, client)
        elif exc.error_code == "router_submission_unknown":
            detail = "Router не подтвердил отправку. Повтор того же действия не отправит новую заявку. " \
                     "Можно отказаться от правки без новых запросов."
        elif exc.error_code == "router_job_not_found":
            detail = "Router не находит сохранённую задачу; её выполнение и расход квоты неизвестны. " \
                     "Повтор того же действия не отправит новую заявку. Можно отказаться от правки."
        elif getattr(exc, "router_job_known", False) and exc.http_status != 429:
            detail = "Router не завершил сохранённую задачу. Повторите это же действие, чтобы продолжить ожидание без нового запроса."
        raise HTTPException(502, detail) from exc

    def _resolve_job_client_args(saved_input, job_id):
        provider = saved_input.get("provider", "router")
        model = saved_input.get("model", "gemini-3.1-flash-lite")
        use_fallback = True if saved_input.get("fallback") is None else bool(saved_input["fallback"])
        if use_fallback:
            if provider == "router" and not os.getenv("ROUTER_API_KEY") and os.getenv("GEMINI_API_KEY"):
                provider = "google"
                model = "gemini-3.1-flash-lite"
            elif provider == "google" and not os.getenv("GEMINI_API_KEY") and os.getenv("ROUTER_API_KEY"):
                provider = "router"
                model = "gemini-3.1-flash-lite"
        key = "ROUTER_API_KEY" if provider == "router" else "GEMINI_API_KEY"
        if not os.getenv(key):
            raise HTTPException(503, "Сначала настройте ключ выбранного провайдера в .env.")
        if use_fallback:
            fallback_chain = [m for m in (FALLBACK_CHAIN if provider == "router" else GOOGLE_FALLBACK_CHAIN) if m != model]
            return provider, model, _editor_model_client(
                job_id,
                retries=2,
                router_fallback=True,
                fallback_models=fallback_chain,
                cross_provider_fallback=True,
            )
        return provider, model, _editor_model_client(
            job_id,
            retries=2,
            router_fallback=False,
            fallback_models=None,
            cross_provider_fallback=False,
        )

    @app.post("/api/analyses/{job_id}/edit-block")
    def edit_block(job_id: str, payload: EditBlockRequest, request: Request):
        with _editing_job(job_id, request.state.owner, payload.expected_version) as row:
            saved_input = json.loads(row["input"]) if row["input"] else {}
            saved_result = json.loads(row["result"])
            provider, model, client = _resolve_job_client_args(saved_input, job_id)
            try:
                updated_res, updated_text, edit_entry = edit_block_and_recheck(
                    saved_result,
                    saved_input.get("text", ""),
                    payload.block_id,
                    payload.new_text,
                    client=client,
                    provider=provider,
                    model=model,
                    max_repairs=1,
                    enable_llm_judge=False,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            except ModelError as exc:
                _editor_failure(job_id, client, exc)
            return _save_edit(row, saved_input, updated_res, updated_text, edit_entry)

    @app.post("/api/analyses/{job_id}/suggest-block")
    def suggest_edit(job_id: str, payload: RewriteBlockRequest, request: Request):
        with _editing_job(job_id, request.state.owner, payload.expected_version) as row:
            provider, model, client = _resolve_job_client_args(json.loads(row["input"]), job_id)
            try:
                draft, _ = suggest_block(
                    json.loads(row["result"]), payload.block_id, payload.instruction,
                    client=client, provider=provider, model=model,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            except ModelError as exc:
                _editor_failure(job_id, client, exc)
            # A successful proposal is complete. A subsequent deliberate
            # click may request another alternative, rather than a cached draft.
            _discard_editor_terminal(job_id, client)
            return {"new_text": draft["new_text"], "changes_summary": draft.get("changes_summary", ""),
                    "edit_version": edit_version(row["input"], row["result"])}

    @app.post("/api/analyses/{job_id}/rewrite-block")
    def rewrite_block(job_id: str, payload: RewriteBlockRequest, request: Request):
        with _editing_job(job_id, request.state.owner, payload.expected_version) as row:
            saved_input = json.loads(row["input"]) if row["input"] else {}
            saved_result = json.loads(row["result"])
            provider, model, client = _resolve_job_client_args(saved_input, job_id)
            try:
                updated_res, updated_text, edit_entry, changes_summary = rewrite_block_safely(
                    saved_result,
                    saved_input.get("text", ""),
                    payload.block_id,
                    payload.instruction,
                    client=client,
                    provider=provider,
                    model=model,
                    max_repairs=1,
                    enable_llm_judge=False,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            except ModelError as exc:
                _editor_failure(job_id, client, exc)
            response = _save_edit(row, saved_input, updated_res, updated_text, edit_entry)
            return {**response, "changes_summary": changes_summary}

    @app.get("/api/analyses/{job_id}/export.docx")
    def export_docx(job_id: str, request: Request, mode: Literal["clean", "annotated"] = Query("clean")):
        with lock:
            row = app.state.db.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (job_id, request.state.owner)).fetchone()
        if not row:
            raise HTTPException(404, "Анализ не найден.")
        if not row["result"]:
            raise HTTPException(409, "Анализ ещё не завершён.")
        saved_result = json.loads(row["result"])
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", job_id)[:12] or "contract"
        if mode == "annotated":
            content = export_annotated_docx(saved_result, title="Отчёт анализа договора — LegalTech")
            filename = f"legaltech-report-{safe_id}.docx"
        else:
            content = export_clean_docx(saved_result, title="Договор — LegalTech")
            filename = f"legaltech-contract-{safe_id}.docx"
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    dist = ROOT / "frontend/dist"
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/")
    def index():
        if not (dist / "index.html").exists():
            raise HTTPException(503, "Сначала соберите интерфейс: npm run build в папке frontend.")
        return FileResponse(dist / "index.html")

    @app.get("/report-draft")
    def draft_report():
        s4_path = ROOT / "reports/LegalTech-stage4.html"
        if s4_path.exists():
            return FileResponse(s4_path)
        rev_path = ROOT / "reports/LegalTech-stage3-revision.html"
        if rev_path.exists():
            return FileResponse(rev_path)
        path = ROOT / "reports/stage2-draft.html"
        if not path.exists():
            raise HTTPException(404, "Черновик отчёта ещё не сформирован.")
        return FileResponse(path)

    return app


app = create_app()
