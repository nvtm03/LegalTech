# Первоисточник методики: CUAD (Atticus Project Labeling Handbook & GitHub `The-Atticus-Project/cuad`)

- **Источники (проверены во встроенном браузере 03.12.2026):**
  - `https://www.atticusprojectai.org/cuad` и `https://www.atticusprojectai.org/labeling-handbook/`
  - `https://github.com/The-Atticus-Project/cuad` (`README.md`, `CUAD_v1_README.txt`, `category_descriptions.csv`, `train.py`, `evaluate.py`, `utils.py`)
- **Объём и лицензия:** CUAD v1 — 510 коммерческих договоров, 13 000+ экспертных спановых аннотаций по 41 категории оговорок; лицензия CC BY 4.0 (NeurIPS 2021).
- **Прозрачная оговорка:** расширенное пошаговое руководство по каждой категории на `/labeling-handbook/` продаётся отдельным файлом (*«Full clause guidelines are included in the purchasable handbook download»*). Открытая архитектура и все 41 определение категорий полностью изучены через официальный репозиторий `The-Atticus-Project/cuad` (`category_descriptions.csv`, `CUAD_v1.json`) и задачи `cuad_*` на `LegalBench`.

## 1. Структура разметки в `CUAD_v1`

- **`master_clauses.csv` (83 колонки × 511 строк):** на каждую из 41 категории выделены **2 колонки**: (1) точный текстовый спан (`clause`, при разрыве фрагментов используется `<omitted>`) и (2) нормализованный ответ (`Yes`/`No` для 33 категорий или нормализованная сущность/дата/лимит для 8 категорий).
- **`CUAD_v1.json` (формат SQuAD 2.0 — 22 450 train / 4 182 test):** объект `{title, paragraphs[] -> {context, qas[] -> {id, question, answers: [{text, answer_start}]}}}`.
- **Обработка негативных примеров (`version_2_with_negative`):** когда категория в тексте отсутствует, `answers = []` (`is_impossible`), а в `evaluate.py` любое непустое предсказание модели при пустом эталоне считается **false positive** (пустая строка — корректный отказ от срабатывания).

## 2. Группировка 41 категории в `category_descriptions.csv`

1. **Group 1 — Даты и срок действия (5):** `Agreement Date`, `Effective Date`, `Expiration Date`, `Renewal Term`, `Notice Period to Terminate Renewal`.
2. **Group 2 — Ограничительные ковенанты и исключения (4):** `Non-Compete`, `Exclusivity`, `No-Solicit of Customers`, `Competitive Restriction Exception` *(исключение выделено отдельной категорией!)*.
3. **Group 3 — Смена контроля и уступка (2):** `Change of Control`, `Anti-Assignment`.
4. **Group 4 — Лицензии (6):** `License Grant`, `Non-Transferable License`, `Affiliate License-Licensor`, `Affiliate License-Licensee`, `Unlimited/All-You-Can-Eat-License`, `Irrevocable or Perpetual License`.
5. **Group 5 — Аудит и пост-прекращение (2):** `Post-Termination Services`, `Audit Rights`.
6. **Group 6 — Ответственность (2):** `Uncapped Liability`, `Cap on Liability`.
7. **Отдельные правовые условия (`-`, 20):** в т.ч. `Governing Law`, `Termination for Convenience`, `Liquidated Damages`, `Warranty Duration`, `Third Party Beneficiary` и др.

## 3. Что напрямую перенесено в LegalTech

1. **Точный спан (`answer_start` + `text`) без перефразирования:** каждое срабатывание обязано привязываться к проверяемым координатам в исходном блоке.
2. **Жёсткое правило негативных классов (`is_impossible`):** если в фрагменте нет срабатывания, модель обязана вернуть пустой список рисков (любое выдуманное замечание — FP), а при недостатке контекста внешнего документа — зафиксировать `open_question`.
3. **Исключение как самостоятельный объект (`Competitive Restriction Exception` → `review_relations`):** оговорка, ограничивающая риск, извлекается отдельно и привязывается к основному правилу двумя непересекающимися цитатами.
4. **Канонические группы блоков:** при декомпозиции `consent` / `privacy` / `terms` смежные условия (сроки и уведомление о прекращении, передача аффилированным/третьим лицам, лимиты ответственности) группируются в устойчивые семантические модули.
