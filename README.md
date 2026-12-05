# LegalTech — Модульный конструктор договоров (ANTEI × ИТМО, Проект 03)

> Прототип анализа, смысловой декомпозиции, контроля рисков и поиска противоречий в договорах и политиках РФ (**Этап 3 — финальная редакция v5**, ветка `stage3-revision`).

## Скоуп проекта

- **Целевые классы документов (по `/project`):** русскоязычные **согласия на обработку ПДн (`consent`)**, **политики конфиденциальности (`privacy`)** и **пользовательские соглашения / оферты (`terms`)**. Договоры оказания услуг и купли-продажи вынесены на следующий этап.
- **Методика:** `risk-methodology-v5` (`risk_methodology.py`, `docs/annotation_protocol.md`) — 9 критериев (152-ФЗ, ГК РФ, ЗоЗПП ст. 16/17/32) без промптовых утечек тестовых формулировок, 25 канонических `block_type`, явный **Harness Guide §07 `Tools → LLM Judge (CORRECT | FIXABLE | NONSENSE) → Fixer`** с ранним остановом при `NONSENSE`, маршрут `open_questions` и гибридный граф связей (`review_relations` + `CANONICAL_CONFLICT_PAIRS`).

---

## Структура репозитория

- [app.py](file:///Users/timofey/Desktop/ITMO/LegalTech/app.py), [frontend/](file:///Users/timofey/Desktop/ITMO/LegalTech/frontend/src/App.vue) — веб-интерфейс (Vue 3 + Vite) и FastAPI backend с загрузкой `.txt/.pdf/.docx` (`POST /api/extract-file`), SQLite-чекпоинтами, бейджами `block_type`, интерактивным SVG-графом межблоковых связей и маршрутом `/report-draft`.
- [pipeline.py](file:///Users/timofey/Desktop/ITMO/LegalTech/pipeline.py) — 4-шаговый оркестратор (`split_blocks` → `semantic_blocks` с `block_type` → `risk-methodology-v5` + `open_questions` → `review_relations` с каноническими парами конфликтов и §07 `Tools → LLM Judge → Fixer`).
- [risk_methodology.py](file:///Users/timofey/Desktop/ITMO/LegalTech/risk_methodology.py) — методика `risk-methodology-v5` (полный и компактный 24 КБ режим для Gemma), критерии, 25 `block_type` и калибровочные правила.
- [model_client.py](file:///Users/timofey/Desktop/ITMO/LegalTech/model_client.py) — клиент Router ANTEI и Google AI Studio с backoff-ретраями, каскадом `fallback_models` и защитой бюджета.
- [collect_corpus.py](file:///Users/timofey/Desktop/ITMO/LegalTech/collect_corpus.py), [prepare_clean_corpus.py](file:///Users/timofey/Desktop/ITMO/LegalTech/prepare_clean_corpus.py) — неизменяемый корпус в `data/corpus/raw/` (42 документа) и DOM-очистка BeautifulSoup + stream-деколонизация 2-колоночного PDF в `data/corpus/clean/`.
- [evaluate_phase4.py](file:///Users/timofey/Desktop/ITMO/LegalTech/evaluate_phase4.py), [generate_stage3_revision_report.py](file:///Users/timofey/Desktop/ITMO/LegalTech/generate_stage3_revision_report.py) — прогон бенчмарков и сборка автономного отчёта [LegalTech-stage3-revision.html](file:///Users/timofey/Desktop/ITMO/LegalTech/reports/LegalTech-stage3-revision.html).
- `docs/` — [portal_submission_kit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/portal_submission_kit.md), [lawyer_review_pack.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/lawyer_review_pack.md), [competitor_audit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/competitor_audit.md), [annotation_protocol.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/annotation_protocol.md) и `docs/methodology_sources/`.
- [demo/](file:///Users/timofey/Desktop/ITMO/LegalTech/demo/src/App.vue) — статический демонстрационный бандл с 3 реальными/контрольными прогонами `risk-methodology-v5` и SVG-графом связей.

---

## Ключевые результаты Этапа 3 (v5)

| Артефакт / эксперимент | Масштаб и модель | Измеренный результат |
| :--- | :--- | :--- |
| **Чистый корпус (`clean_manifest.json`)** | **42/42 документа** (`13 consent`, `16 privacy`, `13 terms`, **22 компании**) | BeautifulSoup DOM-очистка + деколонизация 2-col PDF `timeweb_cloud_privacy` (все док. ≥ 1 617 симв., 0 nav/cookie шума) |
| **Декомпозиция блоков (`segmentation-eval-v2.json`)** | 6 реальных целых документов (3.9–28.2 КБ) | Boundary F1 (±50 симв.): **64.89%** vs **62.82%** rule-headings и **22.04%** rule-sentences; `block_type` acc **66.77%**; покрытие **100%** |
| **Свежий честный A/B без утечек (`unseen-honest-v1-ab.json`)** | **16 кейсов** (8 пар across 7 новых семейств) | `v5`: **Recall 100.0% (8/8)**, **`matches_expected` 16/16 (100%)**, `abstention` **1/1** vs **0/1** у `checklist` (any-risk F1 94.12% из-за реального барьера УКЭП в ВСК) |
| **Основной A/B без триггерных слов (`realistic-pairs-v2-ab.json`)** | **32 кейса (16 пар)**, 0 техсбоев | `checklist`: **F1 70.97%** (`Recall 68.75%`, `Sp 75.0%`) → **`v5`: F1 94.12%** (**+23.15 п.п.**, `Recall 100.0%`, `Sp 87.5%`, `subtle 100%/100%`) |
| **Целые чистые документы (`clean-real-full-docs-e2e-v3.json`)** | 6 целых документов (вкл. `timeweb_cloud_privacy` и `yandex_terms` 28.2 КБ) | **6/6 ok (0 partial, 0 ошибок)**, **25 связей**, `9 open_questions`, `5` рисков |
| **Полные проблемные документы (`bad-full-docs-e2e-v2.json`)** | 4 полных проблемных документа (4.4–14 КБ) | **4/4 ok**, **12/12 (100%)** скрытых рисков, **1/4 (25%)** строго верифицированных целевых противоречий (`bad_timeweb_privacy`; всего `6` рёбер `contradiction`) + `2` починки `LLM Judge → Fixer` |
| **Сравнение 4 моделей (`model-comparison-v4.json`)** | 6 честных кейсов (3 класса) + `bad_skillbox_consent` | **Gemini 3.5 / 3.1 / 3.6:** `F1 = 100% (6/6)`, `abst = 1/1` (`skillbox 4/4` у `3.5` и `3.1`); **Gemma-4-31b:** `2/6` (`Sp 100%`), `4/6` JSON-ошибки |
| **Живой тест конкурентов (`competitor-comparison-v2.json`)** | 3 одинаковых кейса (A, B, C), единый промпт | `LegalTech v5`: Case A **3/4** + `exception`; Case B **3/3 + противоречие `b002↔b005`**; Case C **0 FP** (против 8 замечаний AI Lawyer) |

---

## Быстрый старт и проверка

```bash
# Юнит-тесты Python (79 тестов)
.venv/bin/python -m unittest discover -s tests -v

# UI-тесты и сборка основного фронтенда + демо
cd frontend && npm test && npm run build && cd ..
cd demo && npm run build && cd ..

# Пересборка автономного HTML-отчёта
.venv/bin/python generate_stage3_revision_report.py

# Локальный запуск приложения (UI + /report-draft)
.venv/bin/uvicorn app:app --reload
```
