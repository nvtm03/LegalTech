# TODO (Stage 3 Completion)

- [x] Пересобрать чистый корпус (`data/corpus/clean/`: 42 файла, 22 компании, исправлен 2-колоночный PDF).
- [x] Убрать тестовые спойлеры из `RELATION_SYSTEM`, зафиксировать `JUDGE_SCHEMA["propertyOrdering"] = ["issues", "verdict"]`, сократить `CANONICAL_CONFLICT_PAIRS` (10) и `max_pairs` (8), добавить правило `ч. 1 ст. 6` / `ч. 2 ст. 9 152-ФЗ` (`exception`).
- [x] Исключить экспериментальную модель `gemini-decision-1` из UI/API (`app.MODELS`) и выставить `gemini-3.1-flash-lite` по умолчанию.
- [x] Обновить `frontend/` (уровневая подсветка `.mark-*`, формулировки UI без завышенных формулировок об автономности) и `demo/` + `sites/legaltech-demo/` на свежих данных `v6`.
- [x] Провести честные прогоны `unseen-honest-v2-ab`, `bad-full-docs-e2e-v3`, `clean-real-full-docs-e2e-v4`, `competitor-comparison-v2`, честно пересчитать `decision-model-pilot-v1`, очистить отчёты и артефакты от технических логов и отладочных идентификаторов.
- [x] Зафиксировать `realistic-pairs-v2-ab` на верифицированном `v5`, сгенерировать `reports/LegalTech-stage3-revision.html` (`90` Python + `3` UI теста) и обновить `docs/portal_submission_kit.md`.
- [x] Прогнать полный набор Python (`90`) и UI (`3`) тестов, выполнить аудит артефактов и подготовить локальный коммит на ветке `stage3-revision`.
- [ ] Вручную пользователем: `git push`, деплой `sites/legaltech-demo/`, запись видео 30–60 с и отправка формы на портале (`/stages/29/data` + `/reports`).
