# Архитектура системы (LegalTech · Модульный конструктор договоров)

## 1. Реализованные компоненты (Stage 3 v4)

1. **Веб-интерфейс (`frontend/` — Vue 3 + Vite):**
   - Ввод текста / `.txt` UTF-8 (до 120 000 симв.), выбор типа (`consent`, `privacy`, `terms`, `unknown`), модели, методики `risk-methodology-v4` и флага резервирования API.
   - Отображение смысловых блоков (`block_type` и смещения), подтверждённых цитатами рисков (`risks[]`), открытых вопросов (`open_questions[]`) и межблочных связей (`relations[]`), экспорт JSON.
   - Локальная история сессии (7 дней, `HttpOnly` cookie).
2. **Backend API (`app.py` — FastAPI + SQLite + ThreadPoolExecutor):**
   - `TrustedHostMiddleware` (localhost), `BodyLimitMiddleware` (1 МБ до очереди), изоляция сессий (`owner` SHA-256), персистентные таблицы `jobs` и `model_calls`.
   - Поллинг-эндпоинты: `POST /api/analyses`, `GET /api/analyses/{id}`, `POST /api/analyses/{id}/resume`, `POST /api/analyses/{id}/retry`.
3. **Оркестратор AI-пайплайна (`pipeline.py` + `risk_methodology.py`):**
   - **Шаг 1 (Очистка и декомпозиция на блоки):** `split_blocks` выделяет атомарные фрагменты с точными смещениями (`_coalesce_fragmented_spans` склеивает рваные переносы); при `variant="methodology"` `semantic_blocks` использует `METHODOLOGY_GROUP_SCHEMA`, присваивает каждому модулю один из **25 канонических `block_type`**, проходит `judge_stage_output` и чинит дыры покрытия циклом `Fixer` (`GROUP_FIX_SYSTEM`).
   - **Шаг 2 (Методологический анализ `risk-methodology-v4`):** батчи до 11 КБ (3,5 КБ для `gemma`) прогоняются по 9 критериям (включая `consumer_unfair_terms` ст. 16 ЗоЗПП и 30-дн. предел ч. 5 ст. 21 152-ФЗ) со схемой `METHODOLOGY_SCHEMA` (`propertyOrdering`, 5 булевых `decision_checks`, `open_questions[]`).
   - **Шаг 3 (Хардкод-верификация + `Judge → Fixer` §07):** `judge_stage_output` разделяет сбои на `CORRECT | FIXABLE | NONSENSE`; `inspect_answer_issues` проверяет точные подстроки, числа, отрицания (`не`/`ни`/`без`) и фрагментарность (`is_quote_too_fragmentary`); `FIX_SYSTEM` ремонтирует ошибки (≤ 2 итераций).
   - **Шаг 4 (Гибридный граф связей и карантин):** `review_relations` объединяет LLM-отбор с детерминированным генератором `_propose_candidate_pairs` (явные перекрёстные ссылки `п. X.Y` / `раздел N` + пары риск↔исключение/отзыв); невалидные или перекрывающиеся рёбра проходят `RELATION_FIX_SYSTEM` и при невосстановимости помещаются в карантин `dropped_invalid_edges` без обрушения документа в `partial`.
4. **Клиент моделей (`model_client.py`):**
   - Поддерживает `provider="router"` и прямой `provider="google"` (`GEMINI_API_KEY`), экспоненциальные ретраи (`429, 500, 502, 503, 504`), `router_fallback` и `fallback_models` (отключены в изолированных бенчмарках).
5. **Инженерия корпуса и оценка (`collect_corpus.py`, `prepare_clean_corpus.py`, `build_benchmark.py`, `evaluate_phase4.py`):**
   - Неизменяемые снимки в `data/corpus/raw/`; очищенный слой в `data/corpus/clean/` (`pypdf extraction_mode="layout"` + очистка HTML-меню); 3 независимых набора (`gold_segmentation_v1`, `realistic-pairs-v2`, `bad_full_docs_v1`) с проверкой нулевого пересечения `family_id` против dev.

---

## 2. Дорожная карта на Этап 4

1. **Экспертное ревью (`docs/lawyer_review_pack.md`):** перевод авторской разметки в экспертную (`expert_reviewed: true`).
2. **Предобработка сложных макетов PDF:** деколонизация 2-колоночных страниц для устранения дублирующихся коротких строк (`timeweb_cloud_privacy`).
3. **Модульный конструктор / стресс-тест замен:** редактирование/замена одного `block_type` с прогоном `review_relations` против остального договора и экспортом DOCX/PDF.
