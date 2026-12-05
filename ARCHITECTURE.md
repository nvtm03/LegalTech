# Архитектура системы (LegalTech · Модульный конструктор договоров)

## 1. Реализованные компоненты (Stage 3 v6)

1. **Веб-интерфейс (`frontend/` — Vue 3 + Vite и `demo/`):**
   - Ввод текста или загрузка `.txt` / `.pdf` / `.docx` (до 5 МБ / 120 000 симв.), выбор класса (`consent`, `privacy`, `terms`, `unknown`), подключения (`Router ANTEI` / `Google`), модели, методики (`Методика v6` / `Чеклист v1`) и резервирования API.
   - Интерактивный **SVG-граф логики блоков и связей** (`contradiction` красный, `exception` бирюзовый, `dependency` янтарный; клик по узлу фильтрует риски, `open_questions` и связи блока), бейджи `block_type`, inline-подсветка точных цитат (`<mark>`), открытые вопросы (`open_questions[]`), телеметрия `LLM Judge / Fixer` и экспорт JSON.
   - Локальная история сессии (7 дней, `HttpOnly` cookie), статическое демо (`demo/src/data.json`, 3 прогона `v6` + динамический `source_label`) и маршрут отчёта `/report-draft`.
2. **Backend API (`app.py` — FastAPI + SQLite + ThreadPoolExecutor):**
   - `TrustedHostMiddleware` (localhost), дифференцированный `BodyLimitMiddleware` (1 МБ на `/api/analyses`, 7 МБ на `/api/extract-file`), `POST /api/extract-file` (`.txt` UTF-8, `.pdf` через `clean_pdf`, `.docx` через `zipfile + XML` с сохранением `<w:tab/>` и `<w:br/>`/`<w:cr/>`), валидатор пары `provider/model` (`@model_validator`), изоляция сессий (`owner` SHA-256), чекпоинты `jobs` и `model_calls`.
   - Поллинг и восстановление: `POST /api/analyses`, `GET /api/analyses/{id}`, `POST /api/analyses/{id}/resume`, `POST /api/analyses/{id}/retry`.
3. **Оркестратор AI-пайплайна (`pipeline.py` + `risk_methodology.py`):**
   - **Шаг 1 (Сегментация):** `split_blocks` (`max_chars=2500`, `sentences=False` в методике, со склейкой рваных переносов `_coalesce_fragmented_spans`) → `semantic_blocks` с `METHODOLOGY_GROUP_SCHEMA`, 25 каноническими `block_type`, описаниями каждого `block_type`, защитой оглавления (анти-TOC), сшивкой смежных батчей (`_merge_adjacent_same_type_groups`) и проверкой `Tools → LLM Judge → Fixer` (`GROUP_FIX_SYSTEM`, до 2 попыток).
   - **Шаг 2 (Методика `risk-methodology-v6` без спойлеров):** батчи до 11 КБ (3 КБ + `risk_instructions_compact` для Gemma) с 9 критериями (`152-ФЗ`, `ГК РФ`, `ЗоЗПП`), `propertyOrdering`, 5 `decision_checks`, `legal_source` и усиленным маршрутом делегирующих ссылок в `open_questions[]`.
   - **Шаг 3 (Harness Guide §07 `Tools → LLM Judge → Fixer`):** `inspect_answer_issues` (подстроки, числа, отрицания, фрагментарность) → `judge_stage_output` + `run_llm_judge` (`CORRECT | FIXABLE | NONSENSE`, причём `tools_veto=True` не даёт LLM-судье пропустить `CORRECT` поверх непустых `<validation_issues>`, ранний выход при `NONSENSE` с 0 вызовов Fixer) → `FIX_SYSTEM` (≤ 2 итераций).
   - **Шаг 4 (Гибридный граф связей и карантин):** `review_relations` объединяет LLM-выбор с `_propose_candidate_pairs` (явные ссылки `п. X.Y` и матрица `CANONICAL_CONFLICT_PAIRS`, до 12 гибридных пар), отсеивает ложные противоречия-дубли (`relation_false_contradiction`), проверяет цитаты через `Tools → LLM Judge → Fixer` и отправляет невосстановимые рёбра в карантин `dropped_invalid_edges`.
4. **Клиент моделей (`model_client.py`):**
   - `provider="router"` и `"google"`, адаптер `call_decision_model` для `router/gemini-decision-1` (`/api/v1/jobs`, схема `input` + `questions`), `thinkingLevel` (`LOW`/`MINIMAL`) с `config["thinkingLevel"]` для Router и `thinkingConfig` для Google, очистка JSON от markdown code fences (`_parse_json_response`), ретраи (`429, 500, 502, 503, 504`), `fallback_models` и бюджет Gemma (38 000 байт вход / 4 096 `maxOutputTokens`).
5. **Инженерия данных (`prepare_clean_corpus.py`, `evaluate_phase4.py`):**
   - Неизменяемый `data/corpus/raw/`, чистый слой `data/corpus/clean/` (`BeautifulSoup` + stream-деколонизация 2-колоночных PDF), непересекающиеся с `dev` оценочные наборы (`gold_segmentation_v1`, `unseen_honest_v2` по 8 не-dev компаниям, `realistic-pairs-v2`, `bad_full_docs_v1`).

---

## 2. Дорожная карта на Этап 4

1. **Экспертное ревью юристом ANTEI (`docs/lawyer_review_pack.md`):** валидация методики и пограничных клауз с проставлением `expert_reviewed: true`.
2. **Модульный редактор замен (`block_type` library) + экспорт DOCX/PDF:** замена блоков со стресс-тестом противоречий в реальном времени.
3. **Детерминированный валидатор реквизитов и расширение доменов:** проверка индексов/ИНН/ОГРН и подключение договоров услуг и купли-продажи.
