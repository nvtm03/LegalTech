# TODO (Stage 3 Completion)

- [x] Пересобрать чистый корпус (`data/corpus/clean/`: 42 файла, 22 компании, исправлен 2-колоночный PDF).
- [x] Убрать тестовые спойлеры из `RELATION_SYSTEM`, зафиксировать `JUDGE_SCHEMA["propertyOrdering"] = ["issues", "verdict"]`, сократить `CANONICAL_CONFLICT_PAIRS` (10) и `max_pairs` (8), добавить правило `ч. 1 ст. 6` / `ч. 2 ст. 9 152-ФЗ` (`exception`).
- [x] Исключить экспериментальную модель `gemini-decision-1` из UI/API (`app.MODELS`) и выставить `gemini-3.1-flash-lite` по умолчанию.
- [x] Обновить `frontend/` (уровневая подсветка `.mark-*`, формулировки UI без завышенных заявлений об автономности) и `demo/` + `sites/legaltech-demo/` на свежих данных `v6`.
- [x] Провести прогоны `unseen-honest-v2-ab`, `bad-full-docs-e2e-v3`, `clean-real-full-docs-e2e-v4`, `competitor-comparison-v2`, честно пересчитать `decision-model-pilot-v1` и очистить артефакты от технических логов и отладочных идентификаторов.
- [x] Удалить неиспользуемый `docs/lawyer_review_pack.md` и убрать упоминания «юриста-эксперта» из `docs/annotation_protocol.md`.
- [x] Добавить и прогнать независимый слепой бенчмарк `data/evaluation/blind_holdout_v1.json` (12 кейсов, 5 нетронутых компаний) без правок `risk_methodology.py` и `pipeline.py` -> `results/blind-holdout-v1-ab.json`.
- [x] Перестроить `reports/LegalTech-stage3-revision.html` строго под стандарт `/reports/guide` и синхронизировать `docs/portal_submission_kit.md`, `docs/competitor_audit.md`, `README.md`, `CONTEXT.md` и `tests/test_methodology_v6.py` по всем пунктам независимого аудита.
- [x] Прогнать полный набор Python и UI тестов, выполнить аудит артефактов и подготовить локальный коммит на ветке `stage3-revision`.
- [ ] Вручную пользователем: ознакомиться с `docs/competitor_audit.md` и `docs/portal_submission_kit.md`, слить `stage3-revision` с `main` и сделать `git push`, обновить статическую витрину `sites/legaltech-demo/` на хостинге, записать видео 30–60 с и отправить форму `/stages/29/data` + отчёт `reports/LegalTech-stage3-revision.html` в `/reports`.
