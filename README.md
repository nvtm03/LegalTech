# LegalTech — Модульный конструктор договоров (ANTEI × ИТМО, Проект 03)

> Прототип анализа, смысловой декомпозиции, контроля рисков и поиска противоречий в договорах и политиках РФ (**Этап 3 — финальная редакция `risk-methodology-v6`**, ветка `stage3-revision`).

## Скоуп проекта

- **Целевые классы документов (по `/project`):** русскоязычные **согласия на обработку ПДн (`consent`)**, **политики конфиденциальности (`privacy`)** и **пользовательские соглашения / оферты (`terms`)**. Договоры оказания услуг и купли-продажи вынесены на Этап 4.
- **Методика:** `risk-methodology-v6` ([risk_methodology.py](file:///Users/timofey/Desktop/ITMO/LegalTech/risk_methodology.py), [annotation_protocol.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/annotation_protocol.md)) — 9 критериев (152-ФЗ, ГК РФ, ЗоЗПП ст. 16/17/32) без промптовых спойлеров тестовых мутаций, 25 канонических `block_type` с анти-TOC и сшивкой батчей, **Harness Guide §07 `Tools (tools_veto) → LLM Judge (CORRECT | FIXABLE | NONSENSE) → Fixer`** с ранним остановом при `NONSENSE`, маршрут `open_questions` для делегирующих ссылок и гибридный граф связей (`review_relations` + `CANONICAL_CONFLICT_PAIRS`, до 12 пар, фильтр ложных дублей противоречий).

---

## Структура репозитория

- [app.py](file:///Users/timofey/Desktop/ITMO/LegalTech/app.py), [frontend/](file:///Users/timofey/Desktop/ITMO/LegalTech/frontend/src/App.vue) — веб-интерфейс (Vue 3 + Vite) и FastAPI backend с загрузкой `.txt/.pdf/.docx` (`POST /api/extract-file`), валидацией пары `provider/model`, SQLite-чекпоинтами, бейджами `block_type`, inline-подсветкой цитат (`<mark>`), фильтрацией рисков/вопросов/связей по клику на узел интерактивного SVG-графа и маршрутом `/report-draft`.
- [pipeline.py](file:///Users/timofey/Desktop/ITMO/LegalTech/pipeline.py) — 4-шаговый оркестратор (`split_blocks` → `semantic_blocks` со сшивкой батчей → `risk-methodology-v6` + `open_questions` → `review_relations` + §07 `Tools (tools_veto) → LLM Judge → Fixer`).
- [risk_methodology.py](file:///Users/timofey/Desktop/ITMO/LegalTech/risk_methodology.py) — методика `risk-methodology-v6` (полный и компактный режим для Gemma), 9 критериев, 25 `block_type` и калибровочные правила.
- [model_client.py](file:///Users/timofey/Desktop/ITMO/LegalTech/model_client.py) — клиент Router ANTEI и Google AI Studio: `thinkingLevel`, `_parse_json_response` (очистка code fences), `call_decision_model` для `gemini-decision-1`, ретраи, `fallback_models` и защита бюджета.
- [collect_corpus.py](file:///Users/timofey/Desktop/ITMO/LegalTech/collect_corpus.py), [prepare_clean_corpus.py](file:///Users/timofey/Desktop/ITMO/LegalTech/prepare_clean_corpus.py) — неизменяемый корпус в `data/corpus/raw/` (42 документа) и DOM-очистка BeautifulSoup + stream-деколонизация 2-колоночного PDF в `data/corpus/clean/`.
- [evaluate_phase4.py](file:///Users/timofey/Desktop/ITMO/LegalTech/evaluate_phase4.py), [generate_stage3_revision_report.py](file:///Users/timofey/Desktop/ITMO/LegalTech/generate_stage3_revision_report.py) — прогон бенчмарков и сборка автономного отчёта [LegalTech-stage3-revision.html](file:///Users/timofey/Desktop/ITMO/LegalTech/reports/LegalTech-stage3-revision.html).
- `docs/` — [portal_submission_kit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/portal_submission_kit.md), [lawyer_review_pack.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/lawyer_review_pack.md), [competitor_audit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/competitor_audit.md), [annotation_protocol.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/annotation_protocol.md) и `docs/methodology_sources/`.
- [demo/](file:///Users/timofey/Desktop/ITMO/LegalTech/demo/src/App.vue) — статический демонстрационный бандл с 3 прогонами `risk-methodology-v6` (`consent`, `privacy`, `terms`), `100%` точными оффсетами и SVG-графом связей.

---

## Ключевые результаты Этапа 3 (`v6` + зафиксированный `v5`-срез)

| Артефакт / эксперимент | Масштаб и модель | Измеренный результат |
| :--- | :--- | :--- |
| **Чистый корпус (`clean_manifest.json`)** | **42/42 документа** (`13 consent`, `16 privacy`, `13 terms`, **22 компании**) | BeautifulSoup DOM-очистка + деколонизация 2-col PDF `timeweb_cloud_privacy` (все док. ≥ 1 617 симв., 0 nav/cookie шума) |
| **Декомпозиция блоков (`segmentation-eval-v3.json`)** | 6 реальных целых документов (3.9–28.2 КБ), `google/gemini-3.1-flash-lite` | Boundary F1 (±50 симв.): **71.93%** vs **62.82%** rule-headings и **27.06%** rule-sentences; `block_type` acc **83.51%**; покрытие **100%** |
| **Честный A/B без спойлеров (`unseen-honest-v2-ab.json`)** | **18 кейсов** (9 пар across 8 не-dev компаний, `31/36 google` + `5 router` `3.1-flash-lite`) | `checklist` (**72.73% F1**, `Sp 33.33%`, `abst 0/2`, `1` err) → **`v6` (`18/18 ok`, F1 94.74%, Recall 100%, Clean Specificity 88.89%, `abst 2/2`, `repairs 7`)** |
| **Парный A/B `v5` (`realistic-pairs-v2-ab.json`)** | **32 кейса (16 пар)**, `3.5-flash-lite` | `checklist`: **F1 70.97%** (`Recall 68.75%`, `Sp 75.0%`) → **`v5`: F1 94.12%** (**+23.15 п.п.**, `Recall 100.0%`, `Sp 87.5%`, `subtle 100%/100%`) |
| **Полные проблемные документы (`bad-full-docs-e2e-v3.json`)** | 4 полных проблемных документа (4.4–14 КБ), `google/gemini-3.1-flash-lite` | **4/4 ok**, **12/12 (100%)** скрытых рисков, **3/4 (75%)** целевых противоречий (`23` ребра `contradiction` всего) + **`9`** починок `LLM Judge → Fixer` |
| **Целые чистые документы `v5` (`clean-real-full-docs-e2e-v3.json`)** | 6 целых документов (до 28.2 КБ), `google/gemini-3.5-flash-lite` | **6/6 ok (0 partial, 0 ошибок)**, **25 связей**, `9 open_questions`, `5` рисков (`timeweb_cloud_privacy` пройден) |
| **Сравнение 7 моделей (`model-comparison-v5.json`)** | 8 кейсов `unseen_honest_v2` + полный `bad_skillbox_consent` | **7/7 моделей** (`3.1/3.5/3.6/3.7/3.8-flash`, `4-hydrogen`, `gemma-4-31b-it`): **`F1 = 100% (8/8)`**, **`abst = 1/1`**, **`bad_skillbox 4/4` (`ok`)** |
| **Пилот decision-модели (`decision-model-pilot-v1.json`)** | 8 кейсов `unseen_honest_v2`, `router/gemini-decision-1` | **F1 = 100.0%** (`TP=4, FP=0, FN=0, TN=4`, `Sp=100%`, `abst=1/1`, avg `5.47с`) |
| **Живой тест конкурентов (`competitor-comparison-v2.json`)** | 3 одинаковых кейса (A, B, C), единый промпт | `LegalTech v6`: Case A `4` риска + `2` связи (`5` блоков); Case B **`3/3` + `1 open_q` + противоречие `b002↔b005`**; Case C **`0` FP** (против 8 замечаний AI Lawyer) |

---

## Быстрый старт и проверка

```bash
# Юнит-тесты Python (86 тестов)
.venv/bin/python -m unittest discover -s tests -v

# UI-тесты и сборка основного фронтенда + демо
cd frontend && npm test && npm run build && cd ..
cd demo && npm run build && cd ..

# Пересборка автономного HTML-отчёта
.venv/bin/python generate_stage3_revision_report.py

# Локальный запуск приложения (UI + /report-draft)
.venv/bin/uvicorn app:app --reload
```
