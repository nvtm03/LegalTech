# Контекст проекта (LegalTech · ANTEI × ИТМО)

**Проект:** «Модульный конструктор договоров» (блочное редактирование контрактов с ИИ и стресс-тестированием рисков).  
**Ветка разработки:** `stage3-revision` (ответвлена от `main` на коммите `a7e1aed`).  
**Начальный скоуп (по `/project`):** строго 3 русскоязычных типа документов — `consent` (согласия на обработку ПДн), `privacy` (политики конфиденциальности), `terms` (пользовательские соглашения / оферты). Генерация, блочный редактор и экспорт DOCX/PDF относятся к Этапу 4.

---

## Текущий статус (Обновлено после Фаз 1–5)

- **Текущая фаза:** **Этап 3 доработка (Фазы 0–5) полностью выполнена и верифицирована.**
- **Код и тесты:**
  - `risk_methodology.py`: **`risk-methodology-v4`** — 9 критериев (добавлен `consumer_unfair_terms` по ст. 16/17/32 ЗоЗПП и правило 30 дней по ч. 5 ст. 21 152-ФЗ), 25 канонических `block_type` для `consent`, `privacy`, `terms`.
  - `pipeline.py`: `METHODOLOGY_GROUP_SCHEMA` (с `block_type` + Fixer), явный Harness Guide §07 `judge_stage_output` (`CORRECT | FIXABLE | NONSENSE`) + цикл `Fixer`, гибридный поиск связей (`_propose_candidate_pairs` для ссылок `п. X.Y` и риск↔исключение) + карантин битых рёбер вместо падения `partial`.
  - Автотесты: **74 Python (`unittest`)** + **3 UI (`npm test`)** пройдены, синтаксис JS в `reports/LegalTech-stage3-revision.html` проверен Node.
- **Корпус (`data/corpus/clean/clean_manifest.json`):**
  - Скачано и очищено **42 реальных документа** (`consent`: **13**, `privacy`: **16**, `terms`: **13** across **22 компаний**; `pypdf layout` + HTML cleanup).
  - Неизученные семейства в v2/v4 бенчмарках (`0` пересечений с dev-сплитом `kaspersky`, `sbertech`, `selectel`, `twogis`, `vk`): `cloudru`, `habr`, `kontur`, `mts`, `rostelecom`, `skillbox`, `stepik`, `timeweb_cloud`, `yandex`.
- **Ключевые результаты Фазы 4:**
  - `results/segmentation-eval-v1.json`: `macro_semantic_boundary_f1 = 0.6018` vs `rule = 0.2204`, `all_lossless = True`, `macro_block_type_char_accuracy = 0.6573` (`google/gemini-3.5-flash-lite`).
  - `results/realistic-pairs-v2-ab.json` (32 нетривиальных кейса, 0 техсбоев): `checklist` (`F1=0.8000`, `R=0.7500`, `Sp=0.8750`, `abst=0/3`) → **`risk-methodology-v4`** (`F1=0.9143`, `R=1.0000`, `Sp=0.8125`, `subtle=1.00/1.00`, `abst=1/3`).
  - `results/clean-real-full-docs-e2e-v2.json`: **5/6 ok (`0 partial`, `13` связей)** — `yandex_terms` и `yandex_pay_privacy` успешно пройдены с карантином 1 невалидного ребра на `yandex_terms`; `timeweb_cloud_privacy` дал ошибку дублирующейся цитаты на 2-колоночном PDF.
  - `results/bad-full-docs-e2e-v1.json`: **10/12 (83.3%)** локализованных скрытых рисков (`4/4` `bad_skillbox_consent`, `2/2` `bad_yandex_pay_privacy`, `4/4` `bad_cloudru_terms` + 5 связей; ошибка 2-колоночного PDF на `bad_timeweb_privacy`).
  - `results/model-comparison-v3.json`: `google/gemini-3.5-flash-lite` (`F1=1.0`, `abst=1/1`) > `google/gemini-flash-lite-latest` (`F1=0.8571`, `abst=0/1`); `router/gemini-3.6-flash` (0/6 — сбой очереди Router 03.12.2026); `google/gemma-4-31b-it` (0/6 — отклонён гейтом бюджета 3500 симв.).
- **Конкуренты (`docs/competitor_audit.md`, `results/competitor-comparison-v2.json`):**
  - Живой сравнительный тест на 3 единых кейсах (`Case A/B/C`) проведён в `AI Lawyer`, `Яндекс Нейроюрист` (после авторизации; осталось 2 бесплатных запроса на `/expert`) и `LegalTech v4`.
- **Открытые ограничения:**
  - Разметка остаётся авторской до экспертного ревью (`docs/lawyer_review_pack.md`).
  - Двухколоночные PDF (`timeweb_cloud_privacy`) требуют дополнительной деколонизации для исключения повторов коротких фраз.
  - Декомпозиция дробит разделы детальнее ручного эталона (11–21 блок vs 6–9), и `open_questions` срабатывает в `1/3` случаев нехватки контекста.
