# Контекст проекта (LegalTech · ANTEI × ИТМО)

**Проект:** «Модульный конструктор договоров» (блочная декомпозиция, анализ рисков, `open_questions` и граф противоречий).  
**Ветка разработки:** `stage3-revision` (ответвлена от `main`).  
**Скоуп Этапа 3 (подтверждён на `/project`):** строго 3 русскоязычных типа документов — `consent` (согласия ПДн), `privacy` (политики конфиденциальности), `terms` (пользовательские соглашения / оферты). Договоры услуг и купли-продажи отнесены к последующим этапам.

---

## Текущий статус (Обновлено после доработки v5)

- **Текущая фаза:** **Этап 3 (`risk-methodology-v5`) полностью доработан, пересчитан на чистых данных без утечек и верифицирован.**
- **Код и тесты:**
  - `risk_methodology.py`: **`risk-methodology-v5`** (устранены подсказки тестовых мутаций, усилены `cross_border_unbounded` и `consumer_unfair_terms`, добавлен компактный промпт `risk_instructions_compact` под Gemma, откалибрована группировка разделов).
  - `pipeline.py`: реальный цикл **Harness Guide §07 `Tools → LLM Judge (CORRECT | FIXABLE | NONSENSE) → Fixer`** (с ранним выходом по `NONSENSE` и 0 вызовов Fixer), исправлен сквозной учёт `repair_attempts`/`llm_judge_calls` по всем 3 этапам, добавлены `CANONICAL_CONFLICT_PAIRS` и лимит до 10 гибридных пар в `review_relations`.
  - `app.py`, `frontend/`, `demo/`: добавлен `POST /api/extract-file` (`.txt`, `.pdf` через `clean_pdf`, `.docx` через `zipfile + XML`), fallback для Google, бейджи `block_type`, интерактивный SVG-граф связей в основном UI и статическом демо (`demo/src/data.json` обновлён на v5).
  - Автотесты: **79 Python (`unittest`)** + **3 UI (`npm test`)** + `frontend build` + `demo build` + `node --check` на `LegalTech-stage3-revision.html` пройдены; `0` `job_id` в `results/*.json` и `demo/src/data.json`; `0` пересечений `family_id` с `dev`.
- **Корпус и сплиты:**
  - `data/corpus/clean/clean_manifest.json`: **42/42 чистых документа** (`13 consent`, `16 privacy`, `13 terms`, 22 компании; DOM-очистка BeautifulSoup + stream-деколонизация `timeweb_cloud_privacy`, `data/corpus/raw/` не тронут).
  - `dev`: `kaspersky`, `sbertech`, `selectel`, `twogis`, `vk` (`0` пересечений с eval: `unseen_honest_v1`, `realistic-pairs-v2`, `gold_segmentation_v1`, `bad_full_docs_v1`).
- **Финальные измеренные результаты v5:**
  - `results/segmentation-eval-v2.json`: Semantic F1 `0.6489` vs rule-headings `0.6282` vs rule-sentences `0.2204`, `block_type` char acc `0.6677`, `all_lossless = True`.
  - `results/unseen-honest-v1-ab.json`: `v5` `Recall = 1.0 (8/8)`, `matches_expected = 16/16`, `abstention = 1/1` (vs `0/1` `checklist`), strict any-risk `F1 = 0.9412` (1 ортогональный риск УКЭП в ВСК).
  - `results/realistic-pairs-v2-ab.json` (32/32 без ошибок; последние 20 `v5` догнаны на `router/gemini-3.5-flash-lite` после исчерпания квоты AI Studio 429): `checklist` (`F1 = 0.7097`, `R = 0.6875`, `Sp = 0.7500`) → **`v5` (`F1 = 0.9412`, `R = 1.0000`, `Sp = 0.8750`, `subtle = 1.00/1.00`)**.
  - `results/bad-full-docs-e2e-v2.json`: **`4/4 ok`**, `12/12 (100%)` рисков, **`1/4 (25%)`** строго верифицированных целевых противоречий (`bad_timeweb_privacy`; всего `6` рёбер `contradiction`), 2 починки `LLM Judge → Fixer`.
  - `results/clean-real-full-docs-e2e-v3.json`: **`6/6 ok (0 partial)`**, `25` связей, `9` `open_questions`, `5` рисков (`timeweb_cloud_privacy` полностью пройден).
  - `results/model-comparison-v4.json`: `google/gemini-3.5-flash-lite`, `router/gemini-3.1-flash-lite`, `router/gemini-3.6-flash` (`6/6`, `F1 = 100%`, `abst = 1/1`); `router/gemma-4-31b-it` (`2/6`, `Sp = 100%`, `abst = 1/1`, `4/6` JSON-ошибки).
