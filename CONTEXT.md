# Project Context (Stage 3 Revision)

- **Ветка:** `stage3-revision` (локальная доработка этапа 3 после оценки `0.5/5` от 13.11.2026).
- **Методика:** `risk-methodology-v6` (`risk_methodology.py`, `pipeline.py`).
- **Корпус:** `data/corpus/clean/` — 42 очищенных реальных документа РФ (`16` privacy, `13` terms, `13` consent across `22` компании), `clean_manifest.json` + исправленный 2-колоночный PDF `Timeweb` без HTML-мусора и склейки слов.
- **Ключевые верифицированные результаты на `google/gemini-3.1-flash-lite`:**
  - `unseen-honest-v2-ab.json` (18 кейсов по 8 не-dev компаниям, равный бюджет `max_repairs=2`):
    - `risk-methodology-v6`: F1 `0.9474` (`94.74%`), Recall `1.0` (`9/9`), Precision `0.90`, Clean Control Specificity `0.8889` (`8/9`), `abstention_with_open_question = 2/2`, `false_open_questions_on_non_abstention_controls = 3/7`.
    - `checklist`: F1 `0.7826` (`78.26%`), Recall `1.0` (`9/9`), Precision `0.6429`, Clean Control Specificity `0.4444` (`4/9`), `abstention_with_open_question = 0/2`.
  - `bad-full-docs-e2e-v3.json` (4 полных документа с инъекциями): `4/4` ok, `12/12` (`100%`) локализованных рисков, `3/4` (`75%`) целевых противоречий, `7` противоречий суммарно без ложных срабатываний на `ч. 2 ст. 9 152-ФЗ`.
  - `clean-real-full-docs-e2e-v4.json` (6 чистых полных документов): `4/6` ok (`skillbox_consent`, `cloudru_consent`, `yandex_pay_privacy`, `yandex_terms`), `1/6` partial (`timeweb_cloud_privacy` — incomplete `relation_review`), `1/6` error (`cloudru_marketplace_terms` — `Цитата не найдена однозначно.`), `25` связей, `11` рисков, `11` открытых вопросов.
  - `segmentation-eval-v3.json` (6 документов): `all_lossless = True`, Semantic Boundary F1 `71.93%` (`0.7193`) vs `rule_headings` `62.82%` (`0.6282`), `block_type` char accuracy `83.51%` (`0.8351`).
  - `competitor-comparison-v2.json`: `legaltech_v6` на 3 одинаковых кейсах — Case A Timeweb PDF `0.5` recall (+ 2 `open_questions` + `exception` без ложного `contradiction`), Case B `1.0` recall (`3/3` + `contradiction` + `dependency`), Case C чистый контроль `0` ложных рисков (`1` `open_question`, `2` `exception`).
  - `decision-model-pilot-v1.json` (`router/gemini-decision-1`, 8 кейсов): `any_risk_binary_f1 = 1.0`, но `exact_category_only_precision = 0.25` (`1/4`) и `4` ложных вторичных флага — оставлен как R&D-пилот, не включён в прод.
