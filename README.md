# LegalTech — Модульный конструктор договоров (ANTEI × ИТМО, Проект 03)

> Прототип блока анализа, смысловой декомпозиции и контроля рисков договоров/политик РФ (**Этап 3 — финальная доработка v4**, ветка `stage3-revision`).

## Скоуп проекта

- **Целевые типы документов (по карточке проекта):** русскоязычные **согласия на обработку ПДн (`consent`)**, **политики конфиденциальности (`privacy`)** и **пользовательские соглашения / оферты (`terms`)**.
- **Текущая версия методики:** `risk-methodology-v4` (`risk_methodology.py`, `docs/annotation_protocol.md`) — 9 критериев (152-ФЗ, ГК РФ, ЗоЗПП ст. 16/17/32), 25 канонических `block_type`, явный **Harness Guide §07 `Judge → Fixer`**, маршрут `open_questions` и гибридный граф межблочных связей (`review_relations`).

---

## Структура репозитория

- `app.py`, `frontend/` — веб-интерфейс (Vue 3 + Vite) и FastAPI backend с SQLite-чекпоинтами и изоляцией сессий; по умолчанию использует `variant="methodology"`, `segmentation="semantic"`, `check_relations=True`.
- `pipeline.py` — 4-шаговый оркестратор (`split_blocks` → `semantic_blocks` с `block_type` → `risk_analysis` + `open_questions` → `review_relations` с гибридным отбором пар и `Judge → Fixer` + карантином невалидных рёбер).
- `risk_methodology.py` — методика `risk-methodology-v4`, критерии (включая `consumer_unfair_terms` и правило 30 дней по ч. 5 ст. 21 152-ФЗ), таксономия 25 `block_type` и калибровочные примеры.
- `model_client.py` — клиент Router AI-PE и Google Gemini (`GEMINI_API_KEY`) с ретраями и защитой бюджета.
- `collect_corpus.py`, `prepare_clean_corpus.py` — сбор неизменяемого корпуса в `data/corpus/raw/` (42 скачанных документа) и очистка в `data/corpus/clean/` (`pypdf layout` + HTML cleanup).
- `evaluate_phase4.py`, `generate_stage3_revision_report.py` — воспроизводимый прогон всех бенчмарков и сборка автономного отчёта [LegalTech-stage3-revision.html](file:///Users/timofey/Desktop/ITMO/LegalTech/reports/LegalTech-stage3-revision.html).
- `docs/` — [annotation_protocol.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/annotation_protocol.md), [competitor_audit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/competitor_audit.md), [lawyer_review_pack.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/lawyer_review_pack.md), [portal_submission_kit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/portal_submission_kit.md) и первоисточники в `docs/methodology_sources/`.

---

## Ключевые результаты Этапа 3 (v4)

| Артефакт / эксперимент | Масштаб и модель | Измеренный результат |
| :--- | :--- | :--- |
| **Чистый корпус (`clean_manifest.json`)** | **42 документа** (`13 consent`, `16 privacy`, `13 terms`) across **22 компаний** | Средняя длина строки PDF выросла с 6.7–7.3 до 39.6–61.6 симв. (`pypdf layout`) |
| **Декомпозиция блоков (`segmentation-eval-v1.json`)** | 6 реальных целых документов (3.9–28.2 КБ), `google/gemini-3.5-flash-lite` | Boundary F1 (±50 симв.): **60.2%** (vs **22.0%** эвристика); `block_type` acc **65.7%**; покрытие **100%** |
| **Сложный A/B без ключевых слов (`realistic-pairs-v2-ab.json`)** | **32 кейса (16 пар)** across 8 новых семейств, `semantic + relations` | `checklist`: **F1 80.0%** (`Recall 75.0%`, `Sp 87.5%`) → **`v4`: F1 91.4%** (`Recall 100.0%`, `Sp 81.3%`, `subtle 100%/100%`) |
| **Целые реальные документы (`clean-real-full-docs-e2e-v2.json`)** | 6 целых документов (вкл. `yandex_terms` 28.2 КБ) | **5/6 ok (0 partial)**, **13 связей** (`yandex_terms` спасён карантином 1 ребра); `timeweb_cloud_privacy` — ошибка дублей в 2-колоночном PDF |
| **Полные проблемные документы (`bad-full-docs-e2e-v1.json`)** | 4 полных проблемных документа (4.4–14 КБ) | **10/12 (83.3%)** локализованных скрытых рисков (`100%` на 3 чисто извлечённых док.) + 5 связей |
| **Живой тест конкурентов (`competitor-comparison-v2.json`)** | 3 одинаковых кейса (A, B, C), единый промпт | Case B: **3/3 + граф противоречия п.2.2↔5.1**; Case C: **0 ложных срабатываний** (против 8 рисков у AI Lawyer) |

---

## Быстрый старт и проверка

```bash
# Юнит-тесты Python (74 теста)
.venv/bin/python -m unittest discover -s tests -v

# UI-тесты и сборка фронтенда
cd frontend && npm test && npm run build

# Пересборка автономного HTML-отчёта
.venv/bin/python generate_stage3_revision_report.py

# Локальный запуск приложения
.venv/bin/uvicorn app:app --reload
```
