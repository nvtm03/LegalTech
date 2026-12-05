# План и чеклист доработки Этапа 3 (LegalTech · `v6`)

## Фаза 1. Аудит замечаний, живой портал и корпус 42/42
- [x] Сверены требования `/project`, `/stages/29`, `/stages/29/data`, `/data-example` и отзыв от 13.11
- [x] Переписан `prepare_clean_corpus.py` (`BeautifulSoup` DOM-очистка + stream-деколонизация 2-колоночного `timeweb_cloud_privacy.pdf`); `data/corpus/raw/` не тронут
- [x] Проверены 42/42 чистых файла (`>= 1 617` симв., 0 nav/cookie шума), собран честный не-dev набор `data/evaluation/unseen_honest_v2.json` (18 кейсов / 9 пар / 8 компаний / 0 клише)

## Фаза 2. Методика `risk-methodology-v6`, Harness §07 (`tools_veto`) и адаптеры моделей
- [x] Убраны спойлеры из `risk_methodology.py`, добавлены описания 25 `block_type`, анти-TOC, сшивка смежных секций и делегирование в `open_questions`
- [x] Реализован `tools_veto` в `_evaluate_with_judge`, пропуск битых `pair_selection`-пар при `max_repairs > 0` и фильтр `relation_false_contradiction` в `pipeline.py`
- [x] Внедрены `thinkingLevel` (`LOW`/`MINIMAL`), `_parse_json_response`, `call_decision_model` (`gemini-decision-1`) и валидатор `provider/model` в `model_client.py` и `app.py`

## Фаза 3. Бенчмарки v6, модели 4-го поколения и Decision-1
- [x] `results/segmentation-eval-v3.json` (**`71.93%`** semantic F1 vs `62.82%` rule-headings и `27.06%` rule-sentences; **`83.51%`** `block_type`)
- [x] `results/unseen-honest-v2-ab.json` (18 кейсов: `checklist` `F1=72.73%`, `Sp=33.33%`, `abst=0/2` → **`v6` `18/18 ok`, `F1=94.74%`, `Recall=100%`, `Sp=88.89%`, `abst=2/2`, `repairs=7`**)
- [x] `results/bad-full-docs-e2e-v3.json` (**`4/4 ok`**, `12/12` рисков, **`3/4 (75%)`** целевых противоречий + `23` ребра `contradiction`, `9` починок `LLM Judge → Fixer`)
- [x] `results/model-comparison-v5.json` (**7/7 моделей** `8/8 ok F1=100%`, `bad_skillbox_consent 4/4 ok`, включая `gemini-4-hydrogen` и `gemma-4-31b-it`; зафиксированы `4-argon` 404, `4-carbon/neon` 429)
- [x] `results/decision-model-pilot-v1.json` (`router/gemini-decision-1`: **`F1=100%`**, `abst=1/1`, `5.47с/кейс`)
- [x] `results/competitor-comparison-v2.json` (`legaltech_v6`: Case A `4` риска + `2` связи, Case B `3/3 + 1 open_q + contradiction b002↔b005`, Case C `0` FP)
- [x] Зафиксированы `v5`-базовые прогоны `realistic-pairs-v2-ab.json` (`32/32 ok`, `F1=94.12%`) и `clean-real-full-docs-e2e-v3.json` (`6/6 ok`, `25` связей)

## Фаза 4. Приложение, демо, отчёт, комплект сдачи и верификация
- [x] Обновлены `app.py`, `frontend/` (`<mark>` подсветка, фильтрация по графу, `Методика v6`), `demo/` (`data.json` v6 + `source_label`)
- [x] Пересобран [LegalTech-stage3-revision.html](file:///Users/timofey/Desktop/ITMO/LegalTech/reports/LegalTech-stage3-revision.html) и обновлены [portal_submission_kit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/portal_submission_kit.md), [lawyer_review_pack.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/lawyer_review_pack.md) и документация
- [x] Финальная проверка (`86` Python + `3` JS + Vite builds + JS check + аудит `job_id`, сплитов, оффсетов и `raw/`) и локальный коммит на `stage3-revision`

## Следующие задачи (ручная сдача и Этап 4)
- [ ] Записать 30–60с видео-скринкаст работы приложения по сценарию в `docs/portal_submission_kit.md` (§6), выполнить `git push` и вручную отправить форму `/stages/29/data`
- [ ] Провести экспертную валидацию с юристом ANTEI по `docs/lawyer_review_pack.md`
- [ ] Реализовать замену блоков конструктора, интеграцию `gemini-decision-1` префильтра, валидатор реквизитов и расширение на договоры услуг/поставки
