# Контекст проекта (LegalTech · ANTEI × ИТМО)

**Проект:** «Модульный конструктор договоров» (блочная декомпозиция, анализ рисков, `open_questions` и граф противоречий).  
**Ветка разработки:** `stage3-revision` (ответвлена от `main`).  
**Скоуп Этапа 3 (подтверждён на `/project`):** строго 3 русскоязычных типа документов — `consent` (согласия ПДн), `privacy` (политики конфиденциальности), `terms` (пользовательские соглашения / оферты). Договоры услуг и купли-продажи отнесены к Этапу 4.

---

## Текущий статус (Финализация `risk-methodology-v6`)

- **Текущая фаза:** **Этап 3 (`risk-methodology-v6`) полностью доработан, пересчитан на честных данных без спойлеров и верифицирован.**
- **Код и тесты:**
  - `risk_methodology.py`: **`risk-methodology-v6`** (убраны спойлеры из правил/примеров, описания 25 `block_type`, анти-TOC правило, усилено делегирование в `open_questions`, компактный режим для Gemma).
  - `pipeline.py`: сшивка смежных однотипных блоков через границы батчей (`_merge_adjacent_same_type_groups`), **Harness Guide §07 `Tools (tools_veto) → LLM Judge → Fixer`** с ранним выходом по `NONSENSE`, 12 гибридных пар связей с `CANONICAL_CONFLICT_PAIRS` и фильтром ложных противоречий-дублей (`relation_false_contradiction`).
  - `model_client.py`, `app.py`, `frontend/`, `demo/`: `thinkingLevel` (`LOW`/`MINIMAL`), очистка markdown JSON (`_parse_json_response`), адаптер `call_decision_model` для `router/gemini-decision-1`, фикс `<w:tab/>`/`<w:br/>` в DOCX, валидация `provider/model`, inline-подсветка `<mark>`, граф-фильтрация и свежее демо `demo/src/data.json` (`risk-methodology-v6`).
  - Автотесты: **86 Python (`unittest`)** + **3 UI (`npm test`)** + `frontend build` + `demo build` + `node --check` на `LegalTech-stage3-revision.html`; `0` `job_id` в `results/*.json` и `demo/src/data.json`; `0` пересечений `family_id` с `dev`.
- **Корпус и сплиты:**
  - `data/corpus/clean/clean_manifest.json`: **42/42 чистых документа** (`13 consent`, `16 privacy`, `13 terms`, 22 компании; DOM-очистка + stream-деколонизация `timeweb_cloud_privacy`, `data/corpus/raw/` не тронут).
  - `dev`: `kaspersky`, `sbertech`, `selectel`, `twogis`, `vk` (`0` пересечений с eval: `unseen_honest_v2`, `realistic-pairs-v2`, `gold_segmentation_v1`, `bad_full_docs_v1`).
- **Измеренные результаты:**
  - `results/segmentation-eval-v3.json` (`google/gemini-3.1-flash-lite`): Semantic F1 **`0.7193`** vs rule-headings `0.6282` vs rule-sentences `0.2706`, `block_type` char acc **`0.8351`**, `all_lossless = True`.
  - `results/unseen-honest-v2-ab.json` (18 кейсов / 9 пар across 8 не-dev компаний; 31/36 `google/gemini-3.1-flash-lite` + 5 `router/gemini-3.1-flash-lite`): `checklist` (`F1=0.7273`, `Sp=0.3333`, `abst=0/2`, `1` err) → **`v6`** (**`18/18 ok`, `F1=0.9474`, `Recall=1.0`, `Clean Specificity=0.8889`, `abst=2/2`, `repairs=7`**).
  - `results/bad-full-docs-e2e-v3.json` (`google/gemini-3.1-flash-lite`): **`4/4 ok`**, `12/12 (100%)` рисков, **`3/4 (75%)`** целевых противоречий (`23` ребра `contradiction`), `9` починок `LLM Judge → Fixer`.
  - `results/realistic-pairs-v2-ab.json` (`v5`, `3.5-flash-lite`, 32/32 ok): `checklist` `F1=0.7097` → `v5` `F1=0.9412`, `Recall=1.0`, `Sp=0.875`.
  - `results/clean-real-full-docs-e2e-v3.json` (`v5`, `google/gemini-3.5-flash-lite`): **`6/6 ok (0 partial)`**, `25` связей, `9 open_questions`, `5` рисков.
  - `results/model-comparison-v5.json`: **7/7 моделей** (`router/gemini-3.1-flash-lite`, `google/gemini-3.5-flash`, `google/gemini-3.7-flash`, `router/gemini-3.6-flash`, `router/gemini-3.8-flash`, `router/gemini-4-hydrogen`, `router/gemma-4-31b-it`) прошли **8/8 ok (`F1=1.0, Sp=1.0, abst=1/1`)** + **`4/4` (`ok`)** на `bad_skillbox_consent` (Gemma медленнее: `1686.4с`). Зафиксированы `gemini-4-argon` (`HTTP 404`) и `gemini-4-carbon`/`neon` (`HTTP 429`).
  - `results/decision-model-pilot-v1.json` (`router/gemini-decision-1`): **8/8, `F1=1.0, Sp=1.0, abst=1/1`**, avg `5.47с/кейс`.
  - `results/competitor-comparison-v2.json` (`legaltech_v6`): Case A `4` риска + `2` связи (`5` блоков); Case B `3/3` + `1 open_q` + противоречие `b002↔b005`; Case C `0` FP (`4` блока, `2` связи).
