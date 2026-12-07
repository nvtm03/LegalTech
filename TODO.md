# TODO (Stage 3 Completion)

- [x] Пересобрать чистый корпус (`data/corpus/clean/`: 42 файла, 22 компании, исправлен 2-колоночный PDF).
- [x] Убрать тестовые спойлеры из `RELATION_SYSTEM`, зафиксировать `JUDGE_SCHEMA["propertyOrdering"] = ["issues", "verdict"]`, сократить `CANONICAL_CONFLICT_PAIRS` (10) и `max_pairs` (8), добавить правило `ч. 1 ст. 6` / `ч. 2 ст. 9 152-ФЗ` (`exception`).
- [x] Исключить экспериментальную модель `gemini-decision-1` из UI/API (`app.MODELS`) и выставить `gemini-3.1-flash-lite` по умолчанию.
- [x] Обновить `frontend/` (уровневая подсветка `.mark-*`, формулировки UI без завышенных заявлений об автономности) и `demo/` + `sites/legaltech-demo/` на свежих данных `v6`.
- [x] Провести прогоны `unseen-honest-v2-ab`, `bad-full-docs-e2e-v3`, `clean-real-full-docs-e2e-v4`, `competitor-comparison-v2`, честно пересчитать `decision-model-pilot-v1` и очистить артефакты от технических логов и отладочных идентификаторов.
- [x] Удалить неиспользуемый `docs/lawyer_review_pack.md` и убрать упоминания «юриста-эксперта» из `docs/annotation_protocol.md`.
- [x] Прогнать `data/evaluation/blind_holdout_v1.json` (`12` кейсов / `6` доп. пар, код `v6` заморожен) -> `results/blind-holdout-v1-ab.json` с честной фиксацией перекрытия источников.
- [x] Исправить все замечания перепроверки `4ce024a`: диаграмму Harness §07 (`pipeline.py:589-613`), число вызовов Judge (`2` в `blind_v1`, `3` в `unseen_v2`), математику сегментации (`−9.11` / `−44.87` п.п.), пути в `results/competitor-comparison-v2.json` и чистый запуск всех `91` теста на `git archive`.
- [ ] Вручную пользователем перед сдачей:
  1. Слить `stage3-revision` в `main` и запушить на GitHub (чтобы `git clone` давал проверенную ревизию).
  2. Обновить статический хостинг содержимым `sites/legaltech-demo/` и вставить реальный URL вместо `<URL_ВИТРИНЫ>` в форме `/stages/29/data`.
  3. Записать 3 видео (30–60 с) по сценариям из раздела 7 `docs/portal_submission_kit.md` и приложить к форме.
  4. Отправить форму `/stages/29/data` и загрузить `reports/LegalTech-stage3-revision.html` в `/reports`.
  5. *(Опционально, для доказательства переноса на brand-new компании):* собрать документы компаний, отсутствующих в текущем корпусе 42 документов (кроме неиспользованного `VK Play`, но в отдельном свежем наборе 5+ компаний), и прогнать отдельный A/B.
