# План и чеклист доработки Этапа 3 (LegalTech · v5)

## Фаза 1. Аудит замечаний, живой портал и корпус 42/42
- [x] Сверены требования `/project`, `/stages/29`, `/stages/29/data`, `/data-example` и отзыв от 13.11
- [x] Переписан `prepare_clean_corpus.py` (`BeautifulSoup` DOM-очистка + stream-деколонизация 2-колоночного `timeweb_cloud_privacy.pdf`); `data/corpus/raw/` не тронут
- [x] Проверены 42/42 чистых файла (`>= 1 617` симв., 0 nav/cookie шума), пересчитаны смещения в `realistic-pairs-v2` и `bad_full_docs_v1`

## Фаза 2. Методика `risk-methodology-v5` и Harness §07 `LLM Judge → Fixer`
- [x] Убраны тестовые спойлеры из `risk_methodology.py`, усилены `cross_border_unbounded` и `consumer_unfair_terms`, добавлен компактный промпт для Gemma (≤ 24 000 байт)
- [x] Реализован реальный `run_llm_judge` (`CORRECT | FIXABLE | NONSENSE` с ранним выходом без Fixer) в `pipeline.py`
- [x] Исправлен сквозной учёт `repair_attempts` / `llm_judge_calls` и добавлены `CANONICAL_CONFLICT_PAIRS` (лимит 10 пар)

## Фаза 3. Чистые бенчмарки без утечек и живой аудит конкурентов
- [x] `results/segmentation-eval-v2.json` (`64.89%` semantic F1 vs `62.82%` rule-headings и `22.04%` rule-sentences; `66.77%` `block_type`)
- [x] `results/unseen-honest-v1-ab.json` (16 новых кейсов без утечек: `v5` Recall `100%`, `matches_expected` `16/16`, `abstention` `1/1` vs `0/1` `checklist`)
- [x] `results/realistic-pairs-v2-ab.json` (32/32 без ошибок: `checklist` `F1=70.97%` → **`v5` `F1=94.12%`**, `Recall=100%`)
- [x] `results/bad-full-docs-e2e-v2.json` (`4/4 ok`, `12/12` рисков, `1/4` целевых противоречий + `6` рёбер `contradiction`, `2` починки `LLM Judge → Fixer`)
- [x] `results/clean-real-full-docs-e2e-v3.json` (`6/6 ok`, `0 partial`, `25` связей, `timeweb_cloud_privacy` пройден)
- [x] `results/model-comparison-v4.json` (4 модели: `3/3` Gemini дали `F1=100%`, `Gemma-4-31b` отработала `2/6` с JSON-ошибками на мутациях)
- [x] `results/competitor-comparison-v2.json` (`legaltech_v5`: Case A `3/4` + `exception`, Case B `3/3` + противоречие, Case C `0` FP)

## Фаза 4. Приложение, демо, отчёт, комплект сдачи и верификация
- [x] Обновлены `app.py` (`/api/extract-file`, `/report-draft`, fallback Google), `frontend/` (`.pdf/.docx`, SVG-граф, `block_type`) и `demo/` (`data.json` v5 + SVG-граф)
- [x] Пересобран [LegalTech-stage3-revision.html](file:///Users/timofey/Desktop/ITMO/LegalTech/reports/LegalTech-stage3-revision.html) и обновлены [portal_submission_kit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/portal_submission_kit.md), [lawyer_review_pack.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/lawyer_review_pack.md) и сопутствующие документы
- [x] Финальная проверка тестов (`unittest`, `frontend`, `demo`, JS check, аудит `job_id` и сплитов) и локальный коммит на `stage3-revision`

## Следующие задачи (Этап 4 и публикация)
- [ ] Проверить локально экран UI/демо и отправить обновлённые материалы в форму `/stages/29/data` вручную
- [ ] Провести экспертную валидацию по `docs/lawyer_review_pack.md`
- [ ] Реализовать замену блоков конструктора, валидатор реквизитов и расширение на договоры услуг и купли-продажи
