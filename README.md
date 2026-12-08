# LegalTech: Модульный анализатор договоров и согласий (ИТМО × ANTEI)

Сервис и исследовательский пайплайн для семантической декомпозиции, выявления правовых рисков, выделения пробелов контекста (`open_questions`) и построения гибридного графа противоречий в русскоязычных пользовательских соглашениях, политиках ПДн и согласиях (152-ФЗ, 38-ФЗ, 63-ФЗ, ГК РФ, ЗоЗПП).

## Ключевые возможности (`risk-methodology-v6`)

- **Lossless-декомпозиция:** разбиение документа на типизированные смысловые блоки с сохранением `100%` непробельного текста (межблочные пробелы `8–28` симв. восстанавливаются по `start/end`) и склейкой соседних однотипных блоков на границах батчей (`pipeline.py`). Лимит одного прохода — `120 000` символов; восстановление потока чтения работает для `timeweb_cloud_privacy.pdf`, а табличные 2-колоночные PDF уровня `timeweb_cloud_consent.pdf` всё ещё чередуют строки колонок и требуют координатной доработки в Этапе 4.
- **Методика `risk-methodology-v6` (`risk_methodology.py`):** 9 правовых критериев, `<decision_tree>` с 5 булевыми проверками до оценки `severity` и вынесением неполного контекста в `open_questions`.
- **Harness §07 (`pipeline.py:589-613`):** детерминированная проверка `Tools`: при `CORRECT` (0 ошибок) результат принимается сразу без `LLM Judge`; при `NONSENSE` этап завершается с диагностикой до `Judge`; только при `FIXABLE` запускается `LLM Judge` (`JUDGE_SCHEMA["propertyOrdering"] = ["issues", "verdict"]`), где ответ `Judge = CORRECT` при сохранившихся ошибках `Tools` принудительно переводится через `tools_veto` в `FIXABLE → Fixer` (до `2` циклов).
- **Гибридный граф связей:** если UTF-8 размер сериализованного JSON массива `blocks` `<= 11 000` байт (для `gemma <= 3 500`) — единый проход; на длинных — `10` канонических конфликтующих пар типов блоков + LLM-кандидаты (`max_pairs = 8`), исключающие законные оговорки (ч. 1 ст. 6, ч. 2 ст. 9 152-ФЗ → `exception`).
- **Две ветки интерфейса:**
  - `frontend/` + `app.py` (FastAPI + SQLite): загрузка `.txt`/`.docx`/`.pdf` и поштучный анализ с моделью по умолчанию `gemini-3.1-flash-lite`.
  - `demo/` и `sites/legaltech-demo/`: статическая клиентская витрина на зафиксированных прогонах `v6` (для быстрого просмотра без API-ключа).

## Основные измеренные результаты (`google/gemini-3.1-flash-lite`)

| Бенчмарк / Эксперимент | Ключевая метрика | Файл результатов |
| --- | --- | --- |
| `blind-holdout-v1-ab` (12 кейсов / 6 доп. пар, фикс. `v6`; компании/источники встречались ранее) | `v6` кейсовый **100.0% F1** (Spec 100.0%, `1/1` abstention, `2/5` лишних `open_q`, `2` вызова Judge) vs `checklist` 85.71% F1 (`FP=2` на Selectel/VK, Spec 66.67%, `0/1` abstention) | `results/blind-holdout-v1-ab.json` |
| `unseen-honest-v2-ab` (18 кейсов; `Habr`/`ВШЭ` пересекаются с `v1`) | `v6` **94.74% F1** (Recall 100%, Spec 88.89%, `2/2` abstention, `3` вызова Judge) vs `checklist` 78.26% F1 (Spec 44.44%, `0/2` abstention) | `results/unseen-honest-v2-ab.json` |
| `bad-full-docs-e2e-v3` (4 полных документа с инъекциями) | Recall внесённых рисков **12/12 (100%)** из `23` выданных флагов (`11` не размечены); **3/4 (75%)** противоречий по паре блоков (**1/4** строго по цитатам), `7` рёбер `contradiction` из `36` связей | `results/bad-full-docs-e2e-v3.json` |
| `clean-real-full-docs-e2e-v4` (6 чистых полных документов) | **5/6** завершены, **1/6** отказ `locate_evidence` (`Цитата не найдена однозначно.`), `34` связи, `10` рисков, `12` `open_questions` | `results/clean-real-full-docs-e2e-v4.json` |
| `segmentation-eval-v3` (6 полных документов `3.9–28.2 тыс. симв.`) | `100%` непробельного текста (`6/6`), **71.93%** Semantic Boundary F1 vs `62.82%` заголовки (−9.1 п.п.) vs `27.06%` `split_blocks(sentences=False)` (−44.9 п.п.), `83.51%` `block_type` | `results/segmentation-eval-v3.json` |
| `competitor-comparison-v2` (3 кейса, сравнение продуктов) | Case A: `0.5` по 4 / `0.67` по 3 согласованным рискам + биометрия в `open_q`; Case B: `1.0`; Case C: `0` FP на норм. частях, пропущен спорный п. 2.3 ст. 12 | `results/competitor-comparison-v2.json` |
| `decision-model-pilot-v1` (R&D пилот, 8 кейсов) | Binary F1 `1.0`, но точная категория `1/4` (`0.25`), `4` лишние категории и `2/7` лишних `needs_context` — в прод не включён | `results/decision-model-pilot-v1.json` |

## Локальный запуск и проверка (работает на чистом клоне)

```bash
# Создание окружения и установка зависимостей
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# Тесты backend (проходят и в чистой копии без data/corpus/derived/)
.venv/bin/python -m unittest discover -s tests -v

# Сборка и тесты UI
cd frontend && npm ci && npm test && npm run build
cd ../demo && npm ci && npm run build && cd ..

# Запуск веб-приложения (требуется GEMINI_API_KEY или ROUTER_API_KEY — см. .env.example)
# Если задали GEMINI_API_KEY, выберите в интерфейсе «Подключение → Google напрямую» (по умолчанию выбран Router ANTEI).
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
```

Автономный HTML-отчёт по доработке этапа 3 (по стандарту `/reports/guide`): `reports/LegalTech-stage3-revision.html` (генерируется через `.venv/bin/python generate_stage3_revision_report.py`).
