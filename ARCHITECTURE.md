# Architecture Overview

Модульный анализатор юридических документов (ПДн-согласия, политики конфиденциальности, пользовательские соглашения РФ) в контексте LegalTech (ANTEI × ИТМО).

## Основные модули

- **`risk_methodology.py`** (`METHODOLOGY_VERSION = "risk-methodology-v6"`):
  - 9 критериев риска по нормам 152-ФЗ, 38-ФЗ, 63-ФЗ, ГК РФ и ЗоЗПП.
  - Дерево решений `<decision_tree>` с 5 обязательными булевыми проверками (`decision_checks`) до выставления `severity`, разграничением смежных критериев (`changes_no_notice != changes_no_exit`, `withdrawal_blocked_or_penalized` vs `retention_indefinite`) и отдельной обработкой нехватки внешнего контекста (`open_questions`).
- **`pipeline.py`**:
  - Инвариант 100% сохранения исходного текста при семантической декомпозиции на типизированные смысловые блоки (`blocks[]` с `start`/`end`/`block_type`) и склейкой однотипных соседних блоков на границах батчей (`_merge_adjacent_same_type_groups`).
  - **Harness §07 (`Tools -> LLM Judge -> Fixer`)**:
    1. Детерминированные инструменты проверяют точность локализации цитат (`quote_start`/`quote_end`), соответствие `block_id`, полноту цитаты (действие + триггер), валидность критериев и корректность связей графа.
    2. `LLM Judge` (`JUDGE_SCHEMA["propertyOrdering"] = ["issues", "verdict"]`) с обязательным вето инструментов: если инструменты нашли ошибки, вердикт `CORRECT` принудительно переводится в `FIXABLE`.
    3. `Fixer` делает до 2 циклов исправления (`max_repairs=2`) и останавливается досрочно при вердикте `NONSENSE`.
  - **Гибридный граф связей (`review_relations`)**:
    - 10 канонических конфликтующих пар `block_type` (`CANONICAL_CONFLICT_PAIRS`), дополненных LLM-кандидатами (`max_pairs = 8` за прогон), без спойлеров тестовых мутаций в `RELATION_SYSTEM`.
    - Явное правило исключения законных оговорок (`ч. 1 ст. 6`, `ч. 2 ст. 9 152-ФЗ`) в `exception`, а не в `contradiction`, и обязательная проверка заземлённости цитат (`GROUNDING RULE`).
  - **Отказ от автономии**: в ограничениях отчёта фиксируется предварительный характер автоматического анализа (`"Автоматический предварительный анализ формулировок; итоговое решение по договору принимает специалист."`).
- **`model_client.py`**:
  - Унифицированный клиент для Google Gemini API (`google`) и прокси-роутера (`router`) с JSON Schema (`responseJsonSchema`), ретраями и трекингом метаданных вызова (`served_by`, `latency_s`).
- **`app.py`**:
  - FastAPI backend с cookie-сессиями и SQLite-хранилищем (`create_app`), потоковым ограничением размера тела запроса, защитой `Origin`/`Host`, загрузкой `.txt`/`.docx` и выбором провайдера/модели.
  - Активные модели (`MODELS`): 9 моделей (`google` и `router`), по умолчанию `gemini-3.1-flash-lite`; R&D-модель `gemini-decision-1` исключена из пользовательского выбора.
- **`frontend/`**:
  - Рабочий Vue 3 + Vite интерфейс загрузки/вставки текста, просмотра семантических блоков с уровневой цветовой подсветкой (`.mark-critical`, `.mark-high`, `.mark-medium`, `.mark-low`, `.mark-oq`), рисков, открытых вопросов (`Что уточнить:`) и графа связей.
- **`demo/` & `sites/legaltech-demo/`**:
  - Автономная витринная сборка (статический клиентский SPA) с реальными результатами прогона (`data.json`: `consent`, `privacy`, `terms`) с 100% выверенными символьными смещениями цитат и связей для публикации на внешнем хостинге.
- **`evaluate_phase4.py` & `generate_stage3_revision_report.py`**:
  - Скрипты честных оффлайн/онлайн бенчмарков (`unseen-honest-v2-ab`, `realistic-pairs-v2-ab`, `bad-full-docs-e2e-v3`, `clean-real-full-docs-e2e-v4`, `segmentation-eval-v3`, `competitor-comparison-v2`, `decision-model-pilot-v1`) и генератор автономного HTML-отчёта `reports/LegalTech-stage3-revision.html`.
