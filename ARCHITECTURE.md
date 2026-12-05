# Архитектура системы (LegalTech · Модульный конструктор договоров)

## 1. Реализованные компоненты (Stage 3 v5)

1. **Веб-интерфейс (`frontend/` — Vue 3 + Vite и `demo/`):**
   - Ввод текста или загрузка `.txt` / `.pdf` / `.docx` (до 5 МБ / 120 000 симв.), выбор класса (`consent`, `privacy`, `terms`, `unknown`), подключения (`Router ANTEI` / `Google`), модели, методики (`Методика v5` / `Чеклист v1`) и резервирования API.
   - Интерактивный **SVG-граф логики блоков и связей** (`contradiction` красный, `exception` бирюзовый, `dependency` янтарный; клик по узлу фильтрует риски блока), бейджи `block_type`, подсветка точных цитат, открытые вопросы (`open_questions[]`), телеметрия `LLM Judge / Fixer` и экспорт JSON.
   - Локальная история сессии (7 дней, `HttpOnly` cookie) и маршрут отчёта `/report-draft`.
2. **Backend API (`app.py` — FastAPI + SQLite + ThreadPoolExecutor):**
   - `TrustedHostMiddleware` (localhost), дифференцированный `BodyLimitMiddleware` (1 МБ на `/api/analyses`, 7 МБ на `/api/extract-file`), `POST /api/extract-file` (`.txt` UTF-8, `.pdf` через `clean_pdf`, `.docx` через `zipfile + XML`), изоляция сессий (`owner` SHA-256), чекпоинты `jobs` и `model_calls`.
   - Поллинг и восстановление: `POST /api/analyses`, `GET /api/analyses/{id}`, `POST /api/analyses/{id}/resume`, `POST /api/analyses/{id}/retry`.
3. **Оркестратор AI-пайплайна (`pipeline.py` + `risk_methodology.py`):**
   - **Шаг 1 (Сегментация):** `split_blocks` (со склейкой рваных переносов `_coalesce_fragmented_spans`) → `semantic_blocks` с `METHODOLOGY_GROUP_SCHEMA`, 25 каноническими `block_type` и проверкой `Tools → LLM Judge → Fixer` (`GROUP_FIX_SYSTEM`).
   - **Шаг 2 (Методика `risk-methodology-v5` без утечек):** батчи до 11 КБ (3 КБ + `risk_instructions_compact` для Gemma) с 9 критериями (`152-ФЗ`, `ГК РФ`, `ЗоЗПП`), `propertyOrdering`, 5 `decision_checks`, `legal_source` и `open_questions[]`.
   - **Шаг 3 (Harness Guide §07 `Tools → LLM Judge → Fixer`):** `inspect_answer_issues` (подстроки, числа, отрицания, фрагментарность) → `judge_stage_output` + `run_llm_judge` (`CORRECT | FIXABLE | NONSENSE`, ранний выход при `NONSENSE` с 0 вызовов Fixer) → `FIX_SYSTEM` (≤ 2 итераций).
   - **Шаг 4 (Гибридный граф связей и карантин):** `review_relations` объединяет LLM-выбор с `_propose_candidate_pairs` (явные ссылки `п. X.Y` и матрица `CANONICAL_CONFLICT_PAIRS`, до 10 пар), проверяет цитаты через `Tools → LLM Judge → Fixer` и отправляет невосстановимые рёбра в карантин `dropped_invalid_edges`.
4. **Клиент моделей (`model_client.py`):**
   - `provider="router"` и `"google"`, ретраи (`429, 500, 502, 503, 504`), `fallback_models` для обоих провайдеров (отключаются в изолированных бенчмарках) и лимит входа для Gemma (24 000 байт UTF-8).
5. **Инженерия данных (`prepare_clean_corpus.py`, `evaluate_phase4.py`):**
   - Неизменяемый `data/corpus/raw/`, чистый слой `data/corpus/clean/` (`BeautifulSoup` + stream-деколонизация 2-колоночных PDF), 4 непересекающихся с `dev` оценочных набора (`gold_segmentation_v1`, `unseen_honest_v1`, `realistic-pairs-v2`, `bad_full_docs_v1`).

---

## 2. Дорожная карта на Этап 4

1. **Экспертное ревью юристом ANTEI (`docs/lawyer_review_pack.md`):** валидация методики и пограничных клауз с проставлением `expert_reviewed: true`.
2. **Модульный редактор замен (`block_type` library) + экспорт DOCX/PDF:** замена блоков со стресс-тестом противоречий в реальном времени.
3. **Детерминированный валидатор реквизитов и расширение доменов:** проверка индексов/ИНН/ОГРН и подключение договоров услуг и купли-продажи.
