# LegalTech: Модульный анализатор договоров и согласий (ИТМО × ANTEI)

Сервис и исследовательский пайплайн для семантической декомпозиции, выявления правовых рисков, выделения пробелов контекста (`open_questions`) и построения гибридного графа противоречий в русскоязычных пользовательских соглашениях, политиках ПДн и согласиях (152-ФЗ, 38-ФЗ, 63-ФЗ, ГК РФ, ЗоЗПП).

## Ключевые возможности (`risk-methodology-v6`)

- **Lossless-декомпозиция:** разбиение документа на типизированные смысловые блоки с сохранением 100% исходного текста и склейкой соседних однотипных блоков на границах батчей (`pipeline.py`).
- **Методика `risk-methodology-v6` (`risk_methodology.py`):** 9 правовых критериев, `<decision_tree>` с 5 булевыми проверками до оценки `severity` и вынесением неполного контекста в `open_questions`.
- **Harness §07 (`Tools → LLM Judge → Fixer`):** детерминированная проверка цитат и ID с обязательным вето на вердикт `LLM Judge` (`JUDGE_SCHEMA["propertyOrdering"] = ["issues", "verdict"]`), до 2 циклов ремонта и ранним выходом по `NONSENSE`.
- **Гибридный граф связей:** 10 канонических конфликтующих пар типов блоков + LLM-кандидаты (`max_pairs = 8`), исключающие законные оговорки (ч. 1 ст. 6, ч. 2 ст. 9 152-ФЗ → `exception`).
- **Две ветки интерфейса:**
  - `frontend/` + `app.py` (FastAPI + SQLite): загрузка `.txt`/`.docx` и поштучный анализ с моделью по умолчанию `gemini-3.1-flash-lite`.
  - `demo/` и `sites/legaltech-demo/`: статическая клиентская витрина на реальных прогонах `v6` (для быстрого просмотра без API-ключа).

## Основные измеренные результаты (`google/gemini-3.1-flash-lite`)

| Бенчмарк / Эксперимент | Ключевая метрика | Файл результатов |
| --- | --- | --- |
| `unseen-honest-v2-ab` (18 кейсов, 8 не-dev компаний) | `v6` **94.74% F1** (Recall 100%, Spec 88.89%, `2/2` abstention) vs `checklist` 78.26% F1 (Spec 44.44%, `0/2` abstention) | `results/unseen-honest-v2-ab.json` |
| `bad-full-docs-e2e-v3` (4 полных документа с инъекциями) | **12/12 (100%)** рисков, **3/4 (75%)** целевых противоречий, 7 противоречий всего | `results/bad-full-docs-e2e-v3.json` |
| `clean-real-full-docs-e2e-v4` (6 чистых полных документов) | **5/6** ok без API-сбоев, **1/6** отказ локализации (`Цитата не найдена однозначно.`), 34 связи, 10 рисков, 12 `open_questions` | `results/clean-real-full-docs-e2e-v4.json` |
| `segmentation-eval-v3` (6 полных документов) | Lossless 6/6, **71.93%** Semantic Boundary F1 vs 62.82% заголовки, 83.51% `block_type` | `results/segmentation-eval-v3.json` |
| `competitor-comparison-v2` (3 кейса) | Case A: `0.5` recall (+2 `open_q`, 0 ложных противоречий на ст. 9(2)); Case B: `1.0`; Case C: `0` ложных рисков | `results/competitor-comparison-v2.json` |
| `decision-model-pilot-v1` (R&D пилот, 8 кейсов) | Binary F1 `1.0`, но точная категория `1/4` (`0.25`) — в прод не включён | `results/decision-model-pilot-v1.json` |

## Локальный запуск и проверка

```bash
# Тесты backend
.venv/bin/python -m unittest discover -s tests -v

# Сборка и тесты UI
cd frontend && npm test && npm run build
cd ../demo && npm run build

# Запуск веб-приложения (требуется GEMINI_API_KEY или ROUTER_API_KEY — см. .env.example)
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
```

Автономный HTML-отчёт по доработке этапа 3 (по стандарту `/reports/guide`): `reports/LegalTech-stage3-revision.html` (генерируется через `.venv/bin/python generate_stage3_revision_report.py`).
