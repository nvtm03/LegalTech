# TODO (Stage 3 Completion)

- [x] Собрать корпус (`data/corpus/clean/`: 42 файла, 22 компании, восстановить текстовый поток для `timeweb_cloud_privacy.pdf`; табличный 2-колоночный `timeweb_cloud_consent.pdf` всё ещё чередует строки колонок — вынесено в Шаг 2 Этапа 4).
- [x] Убрать тестовые спойлеры из `RELATION_SYSTEM`, зафиксировать `JUDGE_SCHEMA["propertyOrdering"] = ["issues", "verdict"]`, сократить `CANONICAL_CONFLICT_PAIRS` (10) и `max_pairs` (8), добавить правило `ч. 1 ст. 6` / `ч. 2 ст. 9 152-ФЗ` (`exception`).
- [x] Исключить экспериментальную модель `gemini-decision-1` из UI/API (`app.MODELS`) и выставить `gemini-3.1-flash-lite` по умолчанию.
- [x] Обновить `frontend/` (уровневая подсветка `.mark-*`, формулировки UI без завышенных заявлений об автономности) и `demo/` + `sites/legaltech-demo/` на свежих данных `v6`.
- [x] Провести прогоны `unseen-honest-v2-ab`, `bad-full-docs-e2e-v3`, `clean-real-full-docs-e2e-v4`, `competitor-comparison-v2`, честно пересчитать `decision-model-pilot-v1` и очистить артефакты от технических логов и отладочных идентификаторов.
- [x] Удалить неиспользуемый `docs/lawyer_review_pack.md` и убрать упоминания «юриста-эксперта» из `docs/annotation_protocol.md`.
- [x] Прогнать `data/evaluation/blind_holdout_v1.json` (`12` кейсов / `6` доп. пар, код `v6` заморожен) -> `results/blind-holdout-v1-ab.json` с честной фиксацией перекрытия источников.
- [x] Исправить все замечания перепроверки `4ce024a` и `cc1ce61`: честный статус `Частично` по PDF-таблице `timeweb_cloud_consent.pdf`, согласование эталонов Case A (`annotation_protocol.md:48`) и Case C (п. 2.3 ст. 12), округление `44.9 п.п.`, сценарий видео под реальный UI (узел + кнопка «Подсветить обе цитаты»), лаконичный TL;DR, и прохождение всех `91` теста на `git archive`.
- [ ] Вручную пользователем перед сдачей:
  1. Запушить `stage3-revision` (и при желании слить с `main`) на GitHub, чтобы `git clone -b stage3-revision` отдавал проверенную ревизию.
  2. Обновить статический хостинг содержимым `sites/legaltech-demo/` и вставить реальный URL вместо `<URL_ВИТРИНЫ>` в форме `/stages/29/data`.
  3. Записать 3 видео (30–60 с) по реальным сценариям из раздела 7 `docs/portal_submission_kit.md` и вставить ссылки вместо `<ВСТАВИТЬ_ССЫЛКУ_НА_ВИДЕО_...>`.
  4. Отправить форму `/stages/29/data` и загрузить `reports/LegalTech-stage3-revision.html` в `/reports`.
  5. *(Для Этапа 4):* перевести парсер 2-колоночных табличных PDF на координатное извлечение (обновив оффсеты), проверить перенос на компаниях вне корпуса 42 документов.
