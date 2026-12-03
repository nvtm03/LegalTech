# План и чеклист доработки Этапа 3 (LegalTech)

## Фаза 0. Память проекта
- [x] Создать `CONTEXT.md`
- [x] Создать `ARCHITECTURE.md`
- [x] Создать `TODO.md`
- [x] Обновить `CONTEXT.md`, `ARCHITECTURE.md` и `TODO.md` по итогам всех фаз

## Фаза 1. Глубокий живой аудит конкурентов (встроенный браузер)
- [x] Изучить `https://antei-hk-web.web.app/itmo.html` (требования Проект 03: скоуп, метрики, шаги)
- [x] Изучить мировых лидеров (`spellbook.legal`, `harvey.ai`, `luminance.com`) и российских (`doczilla.pro`, `law2you.ru`; `focus.kontur.ru` дал timeout `ERR_TIMED_OUT`)
- [x] Провести честный тест-драйв **AI Lawyer** (`app.ailawyer.pro`) на 3 одинаковых кейсах (`Case A/B/C`) с единым промптом
- [x] Провести честный тест-драйв **Яндекс Нейроюриста** (`neurolegal.ya.ru/expert`) на тех же 3 кейсах и том же едином промпте
- [x] Сопоставить с **LegalTech v4** и зафиксировать в [competitor_audit.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/competitor_audit.md) и [competitor-comparison-v2.json](file:///Users/timofey/Desktop/ITMO/LegalTech/results/competitor-comparison-v2.json)

## Фаза 2. Методическая база и методика декомпозиции
- [x] Изучить первоисточники (`CUAD Labeling Handbook`, `LegalBench`, `152-ФЗ` ст. 5/6/9/12/18.1/21, `Рекомендации РКН`, `ГК РФ` ст. 310/401, `ЗоЗПП` ст. 16) → `docs/methodology_sources/`
- [x] Описать каноническую схему 25 `block_type` для `consent`, `privacy`, `terms` и критерии `v4` в [annotation_protocol.md](file:///Users/timofey/Desktop/ITMO/LegalTech/docs/annotation_protocol.md)

## Фаза 3. Качественный корпус (42 док.) и 3 не-игрушечных датасета
- [x] Реализовать `prepare_clean_corpus.py` (`pypdf layout` + очистка HTML-баннеров) → `data/corpus/clean/`
- [x] Расширить чистый корпус до **42 документов** (`13 consent`, `16 privacy`, `13 terms` across **22 компаний** — сверх цели `>= 34`)
- [x] Разметить [gold_segmentation_v1.json](file:///Users/timofey/Desktop/ITMO/LegalTech/data/evaluation/gold_segmentation_v1.json) (6 реальных чистых документов, по 2 на класс)
- [x] Собрать [realistic_pairs_v2_specs.json](file:///Users/timofey/Desktop/ITMO/LegalTech/data/evaluation/realistic_pairs_v2_specs.json) → `data/corpus/derived/realistic-pairs-v2.json` (32 кейса / 16 пар: завуалированные риски, удалённые противоречия, `open_questions`)
- [x] Собрать [bad_full_docs_v1.json](file:///Users/timofey/Desktop/ITMO/LegalTech/data/evaluation/bad_full_docs_v1.json) (4 полных проблемных документа 4,4–14 КБ) и проверить `0` пересечений семейств с dev

## Фаза 4. Доработка AI-пайплайна и эксперименты
- [x] Обновить `risk_methodology.py` до `risk-methodology-v4` (`consumer_unfair_terms` ЗоЗПП, 30 дней по ч. 5 ст. 21, 25 `block_type`)
- [x] Починить `review_relations` (`_propose_candidate_pairs` + `Judge → Fixer` + карантин рёбер) и добавить `Judge → Fixer` и `block_type` в `semantic_blocks`
- [x] Добавить юнит-тесты [test_methodology_v4.py](file:///Users/timofey/Desktop/ITMO/LegalTech/tests/test_methodology_v4.py) — **74/74 Python-теста пройдены**
- [x] Прогнать `results/segmentation-eval-v1.json` (F1 `60.2%` vs `22.0%` эвристика, `block_type` acc `65.7%`, покрытие `100%`)
- [x] Прогнать `results/realistic-pairs-v2-ab.json` (`v4` `F1=91.4%`, `Recall=100%` vs `checklist` `F1=80.0%`, `Recall=75.0%`)
- [x] Прогнать `results/bad-full-docs-e2e-v1.json` (`10/12` локализованных рисков + 5 связей; честно зафиксирован сбой 2-колоночного PDF на `bad_timeweb_privacy`)
- [x] Прогнать `results/clean-real-full-docs-e2e-v2.json` (`5/6 ok`, `0 partial`, `13` связей; `yandex_terms` спасён карантином 1 ребра)
- [x] Прогнать `results/model-comparison-v3.json` (`3.5-flash-lite` vs `flash-lite-latest`, честная фиксация сбоя Router 3.6 и бюджетного гейта Gemma)

## Фаза 5. Финальный отчёт, комплект сдачи и коммит
- [x] Обновить `generate_stage3_revision_report.py` и пересобрать [LegalTech-stage3-revision.html](file:///Users/timofey/Desktop/ITMO/LegalTech/reports/LegalTech-stage3-revision.html) (`64 299` байт, автономный HTML, JS проверен Node)
- [x] Обновить `docs/lawyer_review_pack.md`, `docs/portal_submission_kit.md`, `README.md`, `CONTEXT.md`, `ARCHITECTURE.md`
- [x] Финальный прогон `unittest` + `frontend` + проверка отсутствия `job_id` + чистый коммит на `stage3-revision`

## Остаётся на следующий этап (после сдачи Этапа 3)
- [ ] Провести экспертное согласование с юристом по `docs/lawyer_review_pack.md`
- [ ] Улучшить предобработку 2-колоночных PDF и проверку опечаток реквизитов
- [ ] Сдать обновлённые ссылки и ответы в форму `/stages/29/data` вручную
