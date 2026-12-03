# Комплект материалов для повторной сдачи Этапа 3 (портал `/stages/29/data`)

> **Важно:** публикация в форму портала выполняется студентом вручную; агент на портал ничего не отправляет.

---

## 1. Текст комментария / отчёта о доработке для формы `/stages/29`

Все 7 замечаний этапа 3 от 13.11.2026 проработаны и проверены на воспроизводимых экспериментах (ветка `stage3-revision`):

1. **Корпус и сплиты без утечек (замечание 1):**
   - Расширен локальный русскоязычный корпус до **42 очищенных реальных документов** в `data/corpus/clean/` (`consent`: **13**, `privacy`: **16**, `terms`: **13** across **22 компаний** — 2ГИС, Cloud.ru, HeadHunter, Selectel, Skillbox, Stepik, Timeweb Cloud, VK, VK Play, VK ШИФТ, Битрикс24, ВСК, Лаборатория Касперского, МТС, МТС ИИ, НИУ ВШЭ, Рамблер, Ростелеком, СКБ Контур, СберТех, Хабр Карьера, Яндекс).
   - Исправлена склейка однословных PDF-переносов (`pypdf extraction_mode="layout"` + HTML cleanup в `prepare_clean_corpus.py`, не затрагивая `data/corpus/raw/`).
   - Сформированы 3 нетривиальных оценочных набора с автоматической проверкой нулевого пересечения `family_id` с dev-сплитом (`kaspersky`, `sbertech`, `selectel`, `twogis`, `vk`):
     - `data/evaluation/gold_segmentation_v1.json`: 6 целых реальных документов с эталонными оффсетами границ и каноническими `block_type`;
     - `data/corpus/derived/realistic-pairs-v2.json`: **32 кейса (16 пар)** across 8 новых семейств — завуалированные бюрократические формулировки без ключевых слов-триггеров, удалённые межблочные противоречия и кейсы неполного контекста (`open_questions`);
     - `data/evaluation/bad_full_docs_v1.json`: 4 полных проблемных документа (4,4–14 КБ) со скрытыми рисками и перекрёстными противоречиями.

2. **Первоисточники, методика декомпозиции и `risk-methodology-v4` (замечание 2):**
   - Первоисточники собраны в `docs/methodology_sources/` (`cuad_handbook_notes.md`, `legalbench_notes.md`, `ru_law_basis.md`): 152-ФЗ (ст. 5, 6, 9, 12, 18.1, ч. 1/5 ст. 21), Рекомендации РКН 31.07.2017, ГК РФ (ст. 310, 400, 401 п. 4), ЗоЗПП (ст. 16, 17, 32), CUAD и LegalBench.
   - Обновлена методика `risk-methodology-v4` (`risk_methodology.py`, `docs/annotation_protocol.md`): **25 канонических `block_type`**, **9 критериев** (добавлен `consumer_unfair_terms` и правило 30 дней по ч. 5 ст. 21 152-ФЗ), `propertyOrdering`, 5 булевых `decision_checks`, маршрут `open_questions` и явный **Harness Guide §07 `Judge → Fixer`** на сегментации, риск-анализе и связях.

3. **Оценка декомпозиции, качества анализа и полных документов (замечания 3, 5, 6):**
   - **Точность декомпозиции на блоки (`results/segmentation-eval-v1.json`, 6 целых документов):** семантическая декомпозиция дала **`60.2%` Boundary F1** (±50 симв.) против **`22.0%`** у rule-based эвристики (рост 2.7×), **`100%`** посимвольное покрытие на всех 6 документах и **`65.7%`** точности `block_type` (до `85.4%` на `yandex_terms`).
   - **Основной A/B без триггерных слов (`results/realistic-pairs-v2-ab.json`, 32 кейса, 0 техсбоев):**
     - `checklist`: `F1 = 80.0%` (`Recall = 75.0%` / `12/16`, `Precision = 85.7%`, `Clean Specificity = 87.5%`, `abstention = 0/3`).
     - **`risk-methodology-v4`**: **`F1 = 91.4%`** (`Recall = 100.0%` / `16/16`, `Precision = 84.2%`, `Clean Specificity = 81.3%`, `subtle_bureaucratic = 100%/100%`, `abstention = 1/3` в `open_questions`).
   - **Целые документы и починка связей (`results/clean-real-full-docs-e2e-v2.json`, `results/bad-full-docs-e2e-v1.json`):**
     - `clean-real-full-docs-e2e-v2`: **5/6** завершены с **0 `partial`**, **13 найденных связей** (`yandex_terms` спасён карантином 1 невалидного перекрывающегося ребра через `Judge → Fixer` вместо прежнего падения); на 2-колоночном `timeweb_cloud_privacy` честно зафиксирована ошибка неоднозначной цитаты.
     - `bad-full-docs-e2e-v1`: **10/12 (83.3%)** локализованных скрытых рисков (`100%` на 3 чисто извлечённых документах `bad_skillbox_consent` 4/4, `bad_yandex_pay_privacy` 2/2, `bad_cloudru_terms` 4/4 + найденные межблочные связи, включая прямое противоречие в `bad_cloudru_terms`; `bad_timeweb_privacy` — ошибка 2-колоночного PDF).
   - **Сравнение моделей v3 (`results/model-comparison-v3.json`):** `google/gemini-3.5-flash-lite` (`F1 = 100%`, `Sp = 100%`, `abst = 1/1`, `4/4` на `bad_skillbox_consent`) против `google/gemini-flash-lite-latest` (`F1 = 85.7%`, `Sp = 66.7%`, `abst = 0/1`, `4/4` на `bad_skillbox_consent`); честно зафиксированы ошибки очереди `router/gemini-3.6-flash` и срабатывание локального бюджетного гейта 3500 симв. на `google/gemma-4-31b-it`.

4. **Живое сравнение с конкурентами (замечание 4):**
   - Изучены глобальные (`Spellbook`, `Harvey`, `Luminance`) и российские (`Doczilla Pro`, `Law2You`, `Контур.Фокус` — timeout) решения (`docs/competitor_audit.md`).
   - Проведён живой head-to-head прогон на 3 стандартизированных кейсах (единый нейтральный промпт) в **AI Lawyer**, **Яндекс Нейроюрист** и **LegalTech v4** (`results/competitor-comparison-v2.json`):
     - **Case A (`timeweb_cloud_consent` PDF):** AI Lawyer `4/4` (поймал КЭП и опечатку индекса `1420500`), Нейроюрист `3/4` (+ письма РКН/ЦБ и ссылки Гарант), LegalTech v4 `2/4` (6 блоков + КЭП + биометрия, но пропустил опечатку `1420500` и общую трансграничку).
     - **Case B (скрытые риски + противоречие п. 2.2 ↔ 5.1):** все три системы дали `3/3`, при этом **LegalTech v4** единственным выдал структурированную карту из 5 канонических `block_type` и формальное граф-ребро `contradiction (п. 2.2 ↔ 5.1)`.
     - **Case C (чистый контроль):** AI Lawyer выдал `8` замечаний (вкл. 4 пересрабатывания на законной оговорке расторжения и п. 4 ст. 401 ГК РФ), Нейроюрист — `0` грубых пересрабатываний + тонкий B2C-нюанс ЗоЗПП, LegalTech v4 — **`0` ложных срабатываний** и 4 типизированных блока.

5. **Честные открытые риски и следующий шаг (замечание 7):**
   - Автотесты: **74 Python + 3 Vue UI** пройдены. Автономный отчёт: `reports/LegalTech-stage3-revision.html`.
   - Главные незакрытые ограничения: разметка пока авторская (подготовлен `docs/lawyer_review_pack.md` для юриста-лидера), дубли строк на 2-колоночных PDF (`timeweb_cloud_privacy`), более мелкое дробление подтем при сегментации (`F1 = 60.2%`) и низкая доля `open_questions` (`1/3`).

---

## 2. Mermaid-диаграмма AI-пайплайна v4 (для вставки в поле архитектуры)

```mermaid
flowchart LR
  IN[Текст / PDF layout cleanup] --> S1[Шаг 1: split_blocks + semantic_blocks<br/>25 канонических block_type]
  S1 --> J1{Judge §07}
  J1 -->|NONSENSE: дыра/схема| F1[Fixer: ремонт границ] --> S2
  J1 -->|CORRECT| S2[Шаг 2: Методика v4<br/>9 критериев + 5 decision_checks]
  S2 --> V2[Python: exact substring + числа + отрицания]
  V2 --> J2{Judge §07}
  J2 -->|FIXABLE| F2[Fixer: цитата / open_questions ≤ 2] --> S3
  J2 -->|CORRECT| S3[Шаг 3: Гибридные связи<br/>LLM пары + regex «п. X.Y»]
  S3 --> J3{Judge связей}
  J3 -->|overlap / ungrounded| F3[Fixer + карантин битого ребра] --> OUT[JSON: blocks + risks + open_questions + relations]
  J3 -->|CORRECT| OUT
```

---

## 3. Таблица проверенных гипотез (для раздела экспериментов)

| Гипотеза | Эксперимент и объём | Результат | Статус |
| :--- | :--- | :--- | :--- |
| Семантическая группировка + канонические `block_type` точнее абзацной эвристики | `segmentation-eval-v1` (6 целых реальных документов) | Boundary F1: **60.2%** vs **22.0%** (эвристика), покрытие 100%, `block_type` acc **65.7%** | Подтверждена частично (высокий recall, но дробит крупнее эталона) |
| `risk-methodology-v4` + ЗоЗПП + 30-дн. правило улучшают разбор без ключевых слов | `realistic-pairs-v2-ab` (32 кейса, 8 новых семейств, `semantic + relations`) | `F1`: **80.0% → 91.4%**, `Recall`: **75.0% → 100.0%** (`subtle = 100%/100%`) | Подтверждена |
| Гибридные пары + `Judge → Fixer` + карантин рёбер убирают сбои `review_relations` | `clean-real-full-docs-e2e-v2` (6 целых документов до 28.2 КБ) | **5/6 ok (0 partial)**, **13 связей**, `yandex_terms` спасён карантином 1 ребра | Подтверждена на 5/6 (остаётся баг дублей в 2-колоночном `timeweb_cloud_privacy`) |
| `open_questions` удерживают модель от выдумки рисков при внешнем регламенте | `realistic-pairs-v2-ab` + `model-comparison-v3` (`abstention_control`) | `checklist`: **0/3**, `v4 (3.5-flash-lite)`: **1/3** на полном наборе и **1/1** в сравнении моделей vs **0/1** у `flash-lite-latest` | Подтверждена частично (нужна калибровка порога воздержания) |
