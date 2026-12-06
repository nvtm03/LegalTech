# Комплект материалов для сдачи доработки Этапа 3 (Портал ИТМО PE Projects)

> [!IMPORTANT]
> **Куда что загружать на портале:**
> 1. Поля формы `/stages/29/data` НЕ содержат поля загрузки HTML-файла — туда вносятся **метрики, Mermaid-диаграммы, доступ для проверки, улучшения, неудачные эксперименты, новые функции (+ видео `.mp4/.webm/.mov/.m4v`, 30–60 с)** и **до 7 следующих шагов**.
> 2. Полный автономный отчёт **`reports/LegalTech-stage3-revision.html`** загружается отдельно в разделе **`/reports` → «Создать отчёт»**.
> 3. Предварительно обновите задеплоенный статический стенд содержимым папки **`sites/legaltech-demo/`** (собрано из актуальных данных `risk-methodology-v6`, `demo/src/data.json`) и запушьте ветку `stage3-revision` на GitHub.

---

## 1. Доступ для проверки (Access Box на `/stages/29/data`)

**Вариант 1 (основной — публичная витрина без локальной сборки и ключей API):**
- Задеплоенный статический клиентский стенд из директории `sites/legaltech-demo/` с 3 реальными кейсами:
  - `consent`: **«Согласие на ПДн (Timeweb Cloud PDF)»** (исправленный 2-колоночный PDF: 6 блоков, 3 риска, 2 `open_questions`, 1 `exception` по ст. 9(2) 152-ФЗ без ложного `contradiction`);
  - `privacy`: **«Политика ПДн с противоречиями (`bad_timeweb_privacy`)»** (11 блоков, 4 риска, 3 `open_questions`, 8 связей с противоречиями);
  - `terms`: **«Условия договора с оговорками (Case C · контроль)»** (4 блока, 0 ложных рисков, 1 `open_question`, 2 `exception`).
  *Перед отправкой вставьте актуальную ссылку на задеплоенный сайт.*

**Вариант 2 (полный локальный запуск с живым анализом через API):**
```bash
git clone -b stage3-revision <URL_РЕПОЗИТОРИЯ> && cd LegalTech
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
export GOOGLE_API_KEY="<ключ Gemini API>"
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
```
Модель по умолчанию: `gemini-3.1-flash-lite` (провайдер `google` или `router`; экспериментальная R&D-модель `gemini-decision-1` исключена из пользовательского выбора).

---

## 2. Метрики (для блока метрик на `/stages/29/data`)

- **Чистый корпус (`data/corpus/clean/`):** `42/42` документа РФ без HTML-мусора и склейки слов в 2-колоночном PDF (`16` privacy, `13` terms, `13` consent across `22` компании; инвариант lossless 100%).
- **Честный A/B на новых компаниях (`unseen-honest-v2-ab.json`, `google/gemini-3.1-flash-lite`, `18` кейсов по 8 не-dev компаниям, равный бюджет `max_repairs=2`):**
  - `risk-methodology-v6`: **F1 = 94.74%** (`0.9474`), Recall = **100%** (`9/9`), Precision = **90.0%**, Clean Control Specificity = **88.89%** (`8/9`), `abstention_with_open_question = 2/2`, ложные `open_questions` на недвусмысленных контролях = `3/7`, repairs = `3`.
  - Базовый `checklist`: F1 = **78.26%** (`0.7826`), Recall = `100%` (`9/9`), Precision = `64.29%`, Clean Control Specificity = `44.44%` (`4/9`), `abstention_with_open_question = 0/2`, repairs = `5`.
- **Попарный A/B на сложных кейсах (`realistic-pairs-v2-ab.json`, `32` кейса):** `risk-methodology-v5` (`94.12%` F1, Specificity `87.5%`) vs `checklist` (`70.97%` F1, Specificity `75.0%`).
- **Сквозной E2E на полных документах с инъекциями (`bad-full-docs-e2e-v3.json`, `google/gemini-3.1-flash-lite`, 4 документа):** `4/4` завершены без ошибок, **12/12 (100%)** локализованных целевых рисков, **3/4 (75%)** целевых противоречий, `7` противоречий суммарно (0 ложных противоречий на ст. 9(2) 152-ФЗ).
- **Сквозной E2E на чистых реальных документах (`clean-real-full-docs-e2e-v4.json`, `google/gemini-3.1-flash-lite`, 6 документов):** `4/6` ok (`skillbox_consent`, `cloudru_consent`, `yandex_pay_privacy`, `yandex_terms`), `1/6` partial (`timeweb_cloud_privacy` — неполный `relation_review`), `1/6` error (`cloudru_marketplace_terms` — `Цитата не найдена однозначно.`), итого `25` связей, `11` рисков, `11` `open_questions`.
- **Семантическая декомпозиция (`segmentation-eval-v3.json`, 6 документов):** Lossless `6/6` (100%), **71.93%** Macro Semantic Boundary F1 (против `62.82%` rule-headings и `27.06%` rule-sentences), точность классификации `block_type` = **83.51%**.
- **Сравнение с конкурентами (`competitor-comparison-v2.json`, `legaltech_v6`):** Case A (Timeweb 2-col PDF) `recall = 0.5` (+2 `open_questions` и `exception` без ложного `contradiction` по ст. 9(2) 152-ФЗ); Case B `recall = 1.0` (3/3 риска + противоречие + зависимость); Case C (чистый контроль) `0` ложных рисков, `1` `open_question`, `2` структурных `exception`.
- **Инженерные тесты:** `90` Python `unittest` + `3` UI теста (`Vitest`/`node --test`) + Vite build `frontend/` и `demo/` пройдены без ошибок.

---

## 3. Mermaid-диаграммы системы и 3 AI-функций (для `/stages/29/data`)

### 3.1. Общая архитектура системы
```mermaid
flowchart LR
  UI["UI / Статическая витрина (Vue 3 + Vite)"] --> API["FastAPI (app.py) + Cookie-сессии + SQLite"]
  API --> P1["1. Lossless-сегментация"]
  P1 --> P2["2. Риски + open_questions (v6)"]
  P2 --> P3["3. Tools -> LLM Judge -> Fixer"]
  P3 --> P4["4. Гибридный граф связей"]
  P1 & P2 & P3 & P4 <--> MC["model_client (Google / Router, gemini-3.1-flash-lite)"]
```

### 3.2. AI-функция 1: Lossless-декомпозиция и склейка батчей
```mermaid
flowchart LR
  Raw["Исходный текст (.txt / .docx / 2-col PDF)"] --> Pre["Деколонизация PDF (_coalesce_stream_lines) + абзацы"]
  Pre --> Batch["LLM-разметка смысловых границ и block_type"]
  Batch --> Merge["_merge_adjacent_same_type_groups на стыках батчей"]
  Merge --> Check{"100% покрытие без потери символов?"}
  Check -->|Да| Blocks["blocks[] с точными start/end"]
  Check -->|Нет| Repair["Повторный батч (max_repairs=2)"] --> Check
```

### 3.3. AI-функция 2: Анализ рисков (`risk-methodology-v6`) и Harness §07
```mermaid
flowchart LR
  B["blocks[] (9 критериев РФ)"] --> DT["decision_checks (5 булевых проверок до severity)"]
  DT --> Split{"Контекста хватает?"}
  Split -->|Да| Risks["risks[] + quote + suggestion"]
  Split -->|Нет| OQ["open_questions[] (abstention)"]
  Risks & OQ --> Tools["Детерминированные Tools (офсеты, блок ID, полнота цитаты)"]
  Tools --> Judge{"LLM Judge (issues -> verdict) + Вето Tools"}
  Judge -->|CORRECT| Out["Принятый анализ рисков"]
  Judge -->|FIXABLE| Fix["Fixer (до 2 циклов)"] --> Tools
  Judge -->|NONSENSE| Early["Ранний выход с диагностикой"]
```

### 3.4. AI-функция 3: Гибридный граф связей и противоречий
```mermaid
flowchart LR
  Blocks["blocks[] + risks[]"] --> Det["10 канонических пар (CANONICAL_CONFLICT_PAIRS)"]
  Blocks --> LLMCand["LLM-отбор кандидатов"]
  Det & LLMCand --> Limit["Дедупликация (max_pairs = 8)"]
  Limit --> Rel["RELATION_SYSTEM: contradiction / exception / dependency"]
  Rel --> Guard{"GROUNDING RULE + ст. 6 / ч. 2 ст. 9 152-ФЗ?"}
  Guard -->|Законная оговорка| Exc["exception"]
  Guard -->|Нарушение гарантии| Cont["contradiction"]
  Guard -->|Отсылка/зависимость| Dep["dependency"]
```

---

## 4. Что улучшено (Improvements для `/stages/29/data`)

1. **Пересобран и очищен корпус (`42/42` документа, 22 компании):** удалён HTML/CSS-мусор и устранена склейка слов в 2-колоночном PDF Timeweb Cloud.
2. **Очищены промпты и граф противоречий (`risk-methodology-v6`):** убраны все спойлеры тестовых мутаций из `RELATION_SYSTEM`, добавлено правило отнесения законных оговорок (`ч. 1 ст. 6`, `ч. 2 ст. 9 152-ФЗ`) к `exception`, добавлено правило строгой опоры `explanation` на цитаты (`GROUNDING RULE`), матрица `CANONICAL_CONFLICT_PAIRS` сокращена с 21 до 10 пар, лимит `max_pairs` снижен с 12 до 8 — шум противоречий на 4 документах упал с 23 до 7 при сохранении 12/12 рисков и 3/4 целевых противоречий.
3. **Исправлен `LLM Judge` и равные условия A/B:** в `JUDGE_SCHEMA["propertyOrdering"]` порядок полей изменён на `["issues", "verdict"]` (сначала обоснование проблем, потом вердикт), базовому `checklist` выдан равный бюджет `max_repairs=2`, прогон `unseen-honest-v2-ab` выполнен на одном провайдере/модели (`google/gemini-3.1-flash-lite`) на 8 компаниях вне dev-набора.
4. **Доработан UX/UI:** добавлена цветовая дифференциация по уровням риска (`.mark-critical`, `.mark-high`, `.mark-medium`, `.mark-low`, `.mark-oq`), убраны завышенные формулировки об автономности и делегировании итогового юридического решения, модель по умолчанию — `gemini-3.1-flash-lite`, обновлены `demo/` и `sites/legaltech-demo/`.

---

## 5. Неудачные эксперименты (Failed Experiments для `/stages/29/data`)

1. **Пилот дообученной модели классификации (`decision-model-pilot-v1`, `gemini-decision-1`):** на 8 кейсах бинарная детекция «есть ли хоть один риск» дала `F1 = 1.0`, однако при честном подсчёте точности *конкретной* категории риска (`exact_category_only_precision`) модель попала лишь в **1/4 (25%)**, выдала **4 ложные вторичные категории** и **2/7** ложных `needs_context` на ясных контролях. Модель исключена из `app.MODELS` и оставлена исключительно как R&D-бейзлайн.
2. **Rule-based декомпозиция по заголовкам vs LLM-сегментация:** детерминированная эвристика `rule_headings` показала Boundary F1 **62.82%** (а разбиение по предложениям — **27.06%**) и не справляется со сплошными блоками без явных заголовков, уступив LLM-пайплайну (**71.93%** Boundary F1 и **83.51%** точности `block_type`).
3. **Избыточный префильтр графа (`21` каноническая пара, `max_pairs=12`) без правила `152-ФЗ`:** генерировал до `23` рёбер `contradiction`, включая ложные противоречия между правом на отзыв согласия и стандартной ссылкой на `ч. 2 ст. 9 152-ФЗ`. Устранено сокращением до `10` пар / `8` кандидатов и правилом `exception`.
4. **Локализация цитат на сверхдлинных многосоставных офертах (`clean-real-full-docs-e2e-v4`):** на `cloudru_marketplace_terms` строгий инструментальный валидатор не смог однозначно сопоставить повторяющуюся цитату (`Цитата не найдена однозначно.`), а на `timeweb_cloud_privacy` шаг `relation_review` завершился частично. В обоих случаях пайплайн честно остановился / пометил частичный статус вместо выдачи непроверенных цитат.

---

## 6. Новые функции (New Features для `/stages/29/data` + идея для видео 30–60 с)

- **Честное разделение рисков и пробелов контекста (`open_questions`):** модель воздерживается от ложного вердикта, если в договоре не хватает внешних фактов (`2/2` abstention на контролях `unseen-honest-v2`).
- **Гибридный граф связей (`contradiction` / `exception` / `dependency`):** проверка межпунктовых связей с обязательной проверкой непересечения цитат и исключением законных оговорок.
- **Уровневая подсветка и склейка длинных документов:** цветовая дифференциация критичности в тексте, lossless-реконструкция блоков и поддержка `.docx` с сохранением табуляций и переносов.
- *Для видео (30–60 с):* показать переключение 3 реальных документов в витрине (`consent`: «Согласие на ПДн (Timeweb Cloud PDF)» → `privacy`: `bad_timeweb_privacy` с противоречиями → `terms`: Case C контроль с оговорками), наведение/клик по разным цветам критичности и переход к связанному блоку в графе противоречий.

---

## 7. Следующие шаги (до 7 пунктов для `/stages/29/data`)

1. Повысить устойчивость локализации повторяющихся цитат и `relation_review` на длинных офертах >20–30 тыс. симв. (`cloudru_marketplace_terms`, `timeweb_cloud_privacy`) за счёт контекстных якорей при чанковании.
2. Снизить долю лишних `open_questions` на недвусмысленных контролях (сейчас `3/7` на `unseen-honest-v2`) без потери `2/2` точности воздержания.
3. Добавить детерминированные rule-валидаторы реквизитов и числовых аномалий (опечатки индексов вроде `1420500`, ОГРН/ИНН) перед этапом LLM-анализа.
4. Реализовать кросс-документную проверку согласованности комплекта («Пользовательское соглашение + Политика ПДн + Согласие»).
5. Добавить экспорт аннотированного `.docx` с комментариями на основе точных символьных смещений `quote_start/quote_end`.
6. Собрать верифицированный золотой набор с внешним профильным рецензированием для разделения `open_questions` и жёстких рисков.
7. Распараллелить независимые батчи анализа связей для снижения латентности на документах свыше 15 блоков.
