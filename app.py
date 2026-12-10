"""Contract analysis workbench with local and password-protected hosted modes."""
from contextlib import asynccontextmanager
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

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from llm_layer import load_env
from model_client import ModelError, generate_json
from pipeline import analyze_document
from prepare_clean_corpus import clean_pdf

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


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=20, max_length=120000)
    doc_type: Literal["consent", "terms", "privacy", "unknown"] = "unknown"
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


class ExtractFileRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1)


def _extract_docx_bytes(raw_bytes: bytes) -> str:
    """Extract paragraph text cleanly from a DOCX container using stdlib zipfile + XML."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
            xml_bytes = archive.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise HTTPException(400, "Не удалось прочитать DOCX-файл: проверьте целостность документа.") from exc
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise HTTPException(400, "Некорректная XML-структура DOCX-файла.") from exc
    paragraphs = []
    for p_node in root.iter():
        if p_node.tag.endswith("}p") or p_node.tag == "p":
            parts = []
            for node in p_node.iter():
                tag = node.tag
                if tag.endswith("}t") or tag == "t":
                    if node.text:
                        parts.append(node.text)
                elif tag.endswith("}tab") or tag == "tab":
                    parts.append(" ")
                elif tag.endswith("}br") or tag == "br" or tag.endswith("}cr") or tag == "cr":
                    parts.append("\n")
            raw_line = "".join(parts)
            cleaned_lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw_line.splitlines()]
            line = "\n".join(ln for ln in cleaned_lines if ln)
            if line:
                paragraphs.append(line)
    return "\n\n".join(paragraphs)


def _extract_file_text(filename: str, raw_bytes: bytes) -> tuple[str, str]:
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
        text = _extract_docx_bytes(raw_bytes)
        origin = "docx_extracted"
    else:
        raise HTTPException(400, "Поддерживаются только файлы .txt, .pdf и .docx.")
    text = text.strip()
    if len(text) < 20:
        raise HTTPException(400, "Из файла не удалось извлечь достаточный текст (минимум 20 символов).")
    if len(text) > 120_000:
        raise HTTPException(413, "Извлечённый текст длиннее 120 000 символов.")
    return text, origin


class BodyLimitMiddleware:
    def __init__(self, app, limit=1000000):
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

    def update(job_id, **values):
        with lock:
            columns = ", ".join(f"{k}=?" for k in values)
            app.state.db.execute(f"UPDATE jobs SET {columns} WHERE id=?", [*values.values(), job_id])
            app.state.db.commit()

    def work(job_id, payload):
        update(job_id, status="running")
        last_call_key = None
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
            result = analyze_document(
                payload.text,
                payload.doc_type,
                model=payload.model,
                provider=payload.provider,
                variant=variant,
                input_origin=payload.input_origin or "text",
                check_relations=True,
                enable_llm_judge=(variant == "methodology"),
                client=partial(
                    generate_json,
                    checkpoint=checkpoint,
                    retries=2 if use_fallback else 0,
                    router_fallback=use_fallback,
                    fallback_models=fallback_chain,
                ),
                stage_progress=lambda stage, done, total: update(
                    job_id, progress=json.dumps({"stage": stage, "done": done, "total": total})
                ),
            )
            is_partial = result.get('partial', False)
            review = result.get('relation_review', {})
            update(job_id, status='partial' if is_partial else 'done', result=json.dumps(result, ensure_ascii=False),
                   retry_action=review.get('retry_action', 'retry') if is_partial else None,
                   failed_call_key=last_call_key if is_partial else None)
        except (ModelError, ValueError) as exc:
            update(job_id, status="failed", error=str(exc), retry_action=getattr(exc,"retry_action","retry"), failed_call_key=last_call_key)
        except Exception:
            log.exception("Analysis failed: %s", job_id)
            update(job_id, status="failed", error="Не удалось обработать документ. Повторите анализ или проверьте журнал приложения.")

    @app.get("/api/health")
    def health():
        return {
            "ok": True,
            "hosted": hosted,
            "router_configured": bool(os.getenv("ROUTER_API_KEY")),
            "google_configured": bool(os.getenv("GEMINI_API_KEY")),
            "models": MODELS,
            "models_by_provider": {"router": ROUTER_MODELS, "google": GOOGLE_MODELS},
        }

    @app.post("/api/extract-file")
    def extract_file(payload: ExtractFileRequest):
        try:
            raw_bytes = base64.b64decode(payload.content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(400, "Некорректные данные загружаемого файла.") from exc
        extracted_text, origin = _extract_file_text(payload.filename, raw_bytes)
        safe_name = Path(payload.filename).name
        return {
            "text": extracted_text,
            "filename": safe_name,
            "origin": origin,
            "chars": len(extracted_text),
        }

    @app.post("/api/analyses", status_code=202)
    def create_analysis(payload: AnalysisRequest, request: Request):
        key = "ROUTER_API_KEY" if payload.provider == "router" else "GEMINI_API_KEY"
        if not os.getenv(key):
            raise HTTPException(503, "Сначала настройте ключ выбранного провайдера в .env.")
        job_id = uuid4().hex
        with lock:
            active = app.state.db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
            if active >= 2:
                raise HTTPException(429, "Дождитесь завершения текущих анализов.")
            app.state.db.execute("INSERT INTO jobs (id,status,created_at,progress,owner,input) VALUES (?, 'queued', ?, ?, ?, ?)",
                                 (job_id, datetime.now(timezone.utc).isoformat(), '{"done":0,"total":0}',request.state.owner,payload.model_dump_json(exclude_none=True)))
            app.state.db.commit()
        app.state.pool.submit(work, job_id, payload)
        return {"id": job_id, "status": "queued"}

    @app.get('/api/analyses')
    def list_analyses(request: Request):
        with lock:
            rows = app.state.db.execute('SELECT id,status,created_at FROM jobs WHERE owner=? ORDER BY created_at DESC LIMIT 100', (request.state.owner,)).fetchall()
        return {'analyses':[dict(row) for row in rows], 'retention_days':7}

    @app.get("/api/analyses/{job_id}")
    def get_analysis(job_id: str, request: Request):
        with lock:
            row = app.state.db.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (job_id,request.state.owner)).fetchone()
        if not row:
            raise HTTPException(404, "Анализ не найден. Запустите новый.")
        return {"id": row["id"], "status": row["status"], "created_at": row["created_at"],
                "progress": json.loads(row["progress"]), "input":json.loads(row['input']) if row['input'] else None,
                "result": json.loads(row["result"]) if row["result"] else None, "error": row["error"], "retry_action":row["retry_action"] or "resume"}

    @app.delete('/api/analyses/{job_id}',status_code=204)
    def delete_analysis(job_id: str, request: Request):
        with lock:
            row=app.state.db.execute('SELECT status FROM jobs WHERE id=? AND owner=?',(job_id,request.state.owner)).fetchone()
            if not row:raise HTTPException(404,'Анализ не найден.')
            if row['status'] in ('queued','running'):raise HTTPException(409,'Сначала дождитесь завершения анализа.')
            app.state.db.execute('DELETE FROM jobs WHERE id=? AND owner=?',(job_id,request.state.owner))
            app.state.db.execute('DELETE FROM model_calls WHERE analysis_id=?',(job_id,))
            app.state.db.commit()

    def restart_analysis(job_id, request, action):
        with lock:
            row=app.state.db.execute('SELECT * FROM jobs WHERE id=? AND owner=?',(job_id,request.state.owner)).fetchone()
            if not row:raise HTTPException(404,'Анализ не найден.')
            if row['status'] in ('queued','running','done'):
                return {'id':job_id,'status':row['status']}
            if action=='resume' and row['retry_action']=='retry':
                raise HTTPException(409,'Этот шаг завершился отказом. Нужен явный повтор с новым запросом к модели.')
            if action=='retry' and row['retry_action']!='retry':
                raise HTTPException(409,'Сначала возобновите существующую задачу без нового запроса.')
            active=app.state.db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
            if active>=2:raise HTTPException(429,'Дождитесь завершения текущих анализов.')
            payload=AnalysisRequest.model_validate_json(row['input'])
            if action=='retry' and row['failed_call_key']:
                app.state.db.execute('DELETE FROM model_calls WHERE analysis_id=? AND call_key=?',(job_id,row['failed_call_key']))
            app.state.db.execute("UPDATE jobs SET status='queued',error=NULL,retry_action=NULL,failed_call_key=NULL WHERE id=?",(job_id,))
            app.state.db.commit()
        app.state.pool.submit(work,job_id,payload)
        return {'id':job_id,'status':'queued'}

    @app.post('/api/analyses/{job_id}/resume', status_code=202)
    def resume_analysis(job_id: str, request: Request):
        return restart_analysis(job_id, request, 'resume')

    @app.post('/api/analyses/{job_id}/retry', status_code=202)
    def retry_analysis(job_id: str, request: Request):
        return restart_analysis(job_id, request, 'retry')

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
        rev_path = ROOT / "reports/LegalTech-stage3-revision.html"
        if rev_path.exists():
            return FileResponse(rev_path)
        path = ROOT / "reports/stage2-draft.html"
        if not path.exists():
            raise HTTPException(404, "Черновик отчёта ещё не сформирован.")
        return FileResponse(path)

    return app


app = create_app()
