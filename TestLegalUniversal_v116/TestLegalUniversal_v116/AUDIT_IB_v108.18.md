# Аудит IB v108.18 — диагностика уточнения первого шага

## Контекст и точное название шага

Скриншоты пользователя сделаны на `v108.18` / `2.51.7`. В нижнем статусе главного окна указан IB-маршрут «Обращение №1 · этап 1: О принятии обращения к собственному производству» (на изображении название обрезано). В дочернем окне «Уточнение» отображаются раунд `1–3`, вопросы про официальный маршрут ОГП и срок, который надо указать в ходатайстве; выбран ответ «Нет, передачи ещё нет; сотрудник IB хочет ходатайствовать о передаче», во втором кадре введено `18.12.26`. В правом окне чата показан ответ `Сведений достаточно: уточнение не требуется.`

По IB-инструкции «передачи нет» не подтверждает поступление материала в IB и не разрешает выдать постановление о принятии к собственному производству. Закрытие этого уточнения должно продолжить соответствующий IB-маршрут/активное ходатайство, не подменяя это подтверждением передачи ОГП. Government-инструкции для этого не применяются.

## Причина повторного ожидания на скриншоте

В v108.18 `ogp_chain.is_enough_line()` сравнивал строку буквально с `Сведений достаточно: уточнение не требуется`. Обычная точка в конце ответа ИИ давала несовпадение. Проверено на коде v108.18: фраза без точки возвращала `True`, та же фраза с точкой — `False`; `pgov.extract_ai_answer()` сохранял точку. Поэтому обработчик не распознавал немедленный маркер и уходил в резервный путь ожидания стабилизации текста. Этим объясняется видимая плашка «заявка в полёте» и отсутствие немедленного закрытия окна.

Это отдельный дефект от предыдущего `UnboundLocalError`: предыдущая правка уже перенесла извлечение `answer_text` перед его использованием, но тест v108.18 подменял `clarify_enough` заглушкой `True`, поэтому пунктуационный вариант не проверялся.

## Исправление — было → стало

- **Было:** только точная строка без конечной точки считалась маркером; ответ со стандартной финальной `.` не проходил проверку.
- **Стало:** принимаются только две формы: точный обязательный маркер без точки и тот же маркер с одной конечной точкой. Восклицательный знак, добавленные объяснения, синонимы и иной текст по-прежнему не закрывают уточнение.

Правка находится в `TestLegalUniversal_v108.18/ogp_chain.py`, в той же версии и каталоге по прямому указанию пользователя. Обновлённый регрессионный набор проверяет реальную функцию маркера, немедленное прохождение `_gov_service_answer` для обеих форм и закрытие модели IB-дела на ответе с точкой. Не трогались `.txt` инструкций, send-путь, вложения, формат ходатайства и IAD/ID.

## Проверки и границы

- Целевой набор IB, version metadata, send/IAD и соседних регрессий: **178 passed** (`test_v10818_service_answer_order.py`, `test_v10816_ib_task_regressions.py`, `test_v10817_ib_route_petition.py`, `test_v10817_route_names_and_ib_identity.py`, `test_v10816_ib_route_flexibility.py`, `test_v10814_ib_preflight_clarification.py`, `test_v1083_government_audit.py`, `test_v106_unified_chain_evidence.py`, `test_ib_adaptive_workflow_v1087.py`, `test_v82_feedback.py`, `test_pending_send.py`, `test_v103_iad_restore.py`, `test_document_send_v102.py`).
- `python -m compileall -q .`: успешно. Проверка изменённых строк не выявила whitespace-проблем. Полный исторический набор не запускался.
- Архив диагностики прошлой задачи подтверждал прежний `UnboundLocalError`; по новым скриншотам подтверждён пунктуационный mismatch. Свежий архив логов именно с показанных 19:29/19:32 сессий не приложен, поэтому нельзя проверить фактические события poll/timeout в этих кадрах.
- PyQt6 отсутствует в Linux-окружении; Windows/Chrome GUI smoke test не запускался. Нельзя заявлять, что пользовательский GUI-сценарий подтверждён до проверки в работающей сборке.

## Follow-up: архив `Постановление_108.19.7z` — повторный отказ ходатайства

### Данные архива и подтверждённая причина

- В `Ответ ИИ на 2 шаге.txt` сохранён законченный самостоятельный текст ходатайства с обоими точными маркерами `===IB-ЗАПРОС ОГП===` / `===КОНЕЦ IB-ЗАПРОСА ОГП===`. Прямой вызов `ib_render.extract_petition_text()` на этом тексте выделяет ходатайство; маркеры и формат не являются причиной отказа.
- Диагностика текущей сессии фиксирует `pending_send.answered` → `gov.ib.petition.rejected` дважды (20:12:04 и 20:12:48 UTC) для node `2.1`, оба раза `has_petition_text=false`, `has_decree_fields=false`. Следовательно, отказ до сохранения `Ходатайство IB.txt`/PNG подтверждён; ошибка рендера не происходила.
- Подтверждён дефект выбора региона ответа. `main._apply_ib_petition_answer()` сначала передавал полный текст страницы в `pgov.extract_ai_answer(..., want="document")`. В `postanovlenie_prokuror_data._region_score()` распознавались только Government-ответы с общим якорем `ПОСТАНОВЛЕНИЕ`; самостоятельные IB-маркеры не считались document-регионом. Репродукция на захвате с предыдущим decree-регионом и новым правильным ходатайством возвращает старый decree, после чего IB extractor закономерно не находит в нём маркерный текст. Архив не содержит самого live DOM-текста каждого ответа, поэтому нельзя утверждать, что точно этот stale-регион присутствовал в обоих полных захватах; однако селектор имел подтверждённую дыру для этого формата, и она воспроизводит именно отказ с `has_petition_text=false`.
- Установлен дополнительный fail-closed false positive на том же сохранённом ответе: `pgov.parse_gov_answer(body)` возвращает объект `PostanovlenieProkurora` для обычного письма (в т.ч. из-за строк «Дата», «Подпись» и текста просьбы). Поэтому после исправления выбора региона корректное ходатайство всё равно было бы отклонено уже как `has_decree_fields=true`. Архивные две записи имеют `has_decree_fields=false`, так что этот второй барьер не объясняет именно записанные отказы, но доказанно блокировал бы приложенный ответ, если бы он дошёл до проверки. Вместо общего parser guard теперь используются явные структурные заголовки постановления: `ПОСТАНОВЛЕНИЕ`, `УСТАНОВИЛ`, `ПОСТАНОВИЛ`.

### Исправление и сравнение ручного/автоматического пути — было → стало

- **Извлечение:** точные маркеры ходатайства не участвовали в рейтинге ответа `want="document"` → полный блок с обоими маркерами теперь получает тот же высокий балл, что и документный ответ; выбор последнего региона при равенстве сохранён. Это не разбирает/не превращает ходатайство в Government-постановление.
- **Общий путь ответа:** ручной «Шаг 2» и автоматическая отправка в итоге входят в `_apply_gov_answer()` → `_apply_ib_petition_answer()`. Значит, сама ошибка отбора ответа относится к обоим; при ручной отправке не используется отдельный более правильный парсер.
- **Различие владения состоянием:** UI-обработчик ручного нажатия меняет и сохраняет `dialog.case`; обработчик ответа auto-send заново загружает `case` из store, обновляет узел, сохраняет его и раньше только вызывал `_refresh_case_view()` на старом `dialog.case`. Ветка автоответа теперь после сохранения вызывает `dialog.adopt_case(case)`, чтобы принять ту же сохранённую копию и обновить цепочку/строку статуса. Это предотвращает stale GUI state и последующее затирание новым сохранением формы.
- Главный status bar сохраняет ранее согласованное правило: IB-сводка показывается вместе с техническим `Готов к работе`; текущие action/error сообщения имеют приоритет и не маскируются, а отдельный индикатор вложений остаётся отдельным. После возврата к READY берётся уже обновлённый `dialog.case`. Ручной клик Step 2 не «подтверждает» отправку/передачу ОГП.

### Связанные материалы и границы

- Сверены `data/instructions/ib_common.txt`, `ib_review.txt`, `ib_decree.txt`: они требуют только текст ходатайства внутри точных маркеров; сохранённый ответ этому соответствует. Уточнение инструкций, `/data/instructions/gov_*.txt`, prompt, маршрутизации, вложений и `Memphis.enc` не требуется.
- Не менялись renderer, формат документа, send pipeline, route state, сценарий IB «по ситуации» и защищённые IAD/ID.
- Регрессия добавлена в `tests/test_v10819_ib_petition_answer_selection.py`: подбор правильного маркерного ответа после старого decree и порядок `store.save(case)` → `dialog.adopt_case(case)`. Целевые selection/petition/status suites: **18 passed**.

### Проверки и границы

- Архив `Постановление_108.19.7z` извлечён во временный `.work/10819-review/`, исходные архивные файлы не правились.
- Чистый прямой текст из архива проходит выделение маркеров; симуляция чата с предыдущим decree до правки выбирала старый ответ, что подтверждает воспроизводимый риск/дефект selection.
- PyQt6 и Pillow отсутствуют в Linux-окружении; GUI/Windows/Chrome smoke test и изображенческий smoke test не запускались. Нужно проверить реальный auto-send и ручной Step 2 на Windows после обновления сборки.

## Версия и неизменённые границы

Остаётся `TestLegalUniversal_v108.18`, версия приложения `2.51.7`, `RELEASE_DATE=2026-12-11`, `TRIAL_DAYS=14`. Правки инструкций и маршрутизации не понадобились. Не менялись `gov_*.txt`, IB-инструкции, порядок/состав вложений, алгоритм Send, проверки кнопки Send, IAD/ID send-путь, формат/рендер ходатайства и исходные тестовые материалы.

## Follow-up: IB route clarification re-entry and missing petition PNG

### Evidence from diagnostic archive `20261217-195223-6740-e31677`

- `ib_preflight_competence` was sent and answered once. A separate `clarify` request was queued after the competence result; it is not a second competence check.
- The preflight callback called `_send_clarify_request()` before that method set `_clarify_waiting`. An intervening UI refresh therefore displayed the stale “first issue a decree” state while the first route-clarification request was already queued.
- At 16:53:34 the first clarification response displayed the route question. At 16:53:51 another `clarify` was queued before an answer was recorded; its 545-character response contained the same question. At 16:54:11 the UI log records the explicit “Нет, передачи ещё нет…” choice and a subsequent clarification request. The journal does not record the clicked control for the 16:53:51 request, so attribution to a specific button is not claimed.
- No `gov.ib.petition.rendered` event or resulting petition PNG is present in this diagnostic record. The user reports that the PNG was not created and the chat reset; therefore the exact cause of the missing image cannot be confirmed from this archive.

### Change — was → now

- **Was:** the IB step-1 clarification window could refresh before its waiting state was registered, briefly showing a stale “issue a decree” hint; while a route question remained unanswered, the main step action could queue another empty clarification request.
- **Now:** only for IB appeal step 1, the waiting state is registered before send/refresh signals, and the main action brings the existing question window forward rather than sending another clarification while its latest question is unanswered. The explicit “Повторить уточнение” action remains the intentional retry path.
- Added `gov_case.ib_clarify_has_unanswered_questions()` and focused UI/model regression coverage. Regulation/competence prompts, IB instructions, route rules, all other modes, document/send handling, and IAD/ID scenarios were not changed.
- Formatting remains unmodified: `ib_render.extract_petition_text()` preserves line breaks and the PNG renderer processes `splitlines()`/blank lines. Since no PNG was created and the diagnostic has no raw petition response or saved petition text, it is not possible to distinguish an AI-generated one-line answer from a display/copy issue. No prompt or `/data/instructions` change is justified by current evidence.

### Verification limits

- New regression and current IB preflight/petition/route/service suites: 40 passed. Six focused tests of the existing waiting/re-entry behavior also passed. `compileall` and `git diff --check` succeeded.
- A broader run of six legacy feedback files was not a clean acceptance baseline: 329 passed, 71 failed, 4 errors, 26 skipped, 161 subtests passed. Failures include stale references to absent `promt 1.44.txt`, missing old release artifacts/paths and a `2.48.0` version expectation; one legacy assertion expects a `note_clarify_answer` call no longer used by the current answer application flow. No such legacy test was altered.
- The source archive is rebuilt and integrity-checked; exact file count, exclusions and SHA-256 are recorded in `ПАПКА ПРОЕКТА/СТРУКТУРА_v108.18.txt`.
- Windows/Chrome GUI smoke test was not available in this Linux environment. The new behavior still requires confirmation in a working build.

## Follow-up: архив Постановление_108_18.7z — отказ PNG на ходатайстве IB

### Установленное

- `TestLegalUniversal_v108.18_source.zip` сверён с рабочей копией до новой правки: `main.py`, `ib_render.py`, `ib_decree.txt`, `ib_review.txt` побайтно совпадали.
- В `Постановление_108_18.7z` нет PNG ходатайства, сохранённого текста ходатайства или сырого финального AI-ответа. Диагностика фиксирует `pending_send.answered` и затем `gov.ib.petition.rejected` для шага `2.1` с `has_petition_text=false`, `has_decree_fields=false`. Обработчик остановился до записи текстовых файлов и вызова renderer; в этом прогоне PNG не мог появиться из-за fail-closed проверки текста, а не из-за доказанного дефекта самого renderer. Какой именно формат/маркер вернул ИИ, по архиву не установить.
- Первоначальная заявка противоречила сама себе: требует только ходатайство в маркерах без продолжения, а ниже просит добавить план при адаптации. `ib_common.txt` уже запрещает план после маркера ходатайства, но `node_document_request()` общим кодом добавлял адаптационный план к этой заявке.

### Было → стало после ответа пользователя

- Пользователь выбрал строгий формат: только тело ходатайства внутри точных `===IB-ЗАПРОС ОГП===` / `===КОНЕЦ IB-ЗАПРОСА ОГП===`, без плана в том же ответе.
- `TestLegalUniversal_v108.18/gov_case.py`: адаптационное задание больше не добавляется к запросу petition node. Причина адаптации сохраняется; запрос плана остаётся допустимым на следующем отдельном узле/запросе.
- `tests/test_v10817_ib_route_petition.py`: добавлен тест на маркеры-only, отсутствие плана в ответе ходатайства, сохранение флага адаптации и наличие адаптационного задания в следующем запросе.
- Не менялись `ib_render.py`, маркерный parser, renderer и комплект PNG assets: архив не содержит сырого ответа, поэтому не доказано, что изменять extractor или верстку надо.

### Другие режимы, GUI и инструкции

- IB «по ситуации» остаётся без изменения: это самостоятельная ситуация без обращения/маршрута ОГП. Сверка `gov_modes.py`, профилей, namespaces, режима инструкций и парных тестов не обнаружила подтверждённой причины переносить petition-логику в этот режим.
- Нижний GUI-статус сейчас означает готовность чата/страницы; это не готовность дела IB. Зелёный цвет относится к техническому «Готов к работе», а оранжевая точка — отдельный индикатор синхронизации вложений. Пользователь просит показывать статус дела IB, но точные строки, порядок приоритета по отношению к системным сообщениям и цвета ещё нужно согласовать; код статуса не менялся.
- По согласию пользователя создан `ПАПКА ПРОЕКТА/ПРОМТ ИНСТРУКЦИЯ/promt 1.59.txt`: список актуальных IB-файлов и маркеры ходатайства приведены к реальным путям. `promt 1.58.txt` оставлен нетронутым. Активные `data/instructions/ib_*.txt` и Memphis не менялись.
- В `ПАПКА ПРОЕКТА/ИНСТРУКЦИЯ ПРОЕКТА.txt` добавлен обязательный пункт 22 о проверке нужности изменения prompt/`/data/instructions`/маршрутизации при каждом релевантном изменении.
- Архивные метки дат приходятся на 17.12.2026, позже системной даты 11.12.2026. Пользователь сообщил, что, возможно, это только системное время/даты; уточнение не разрешено. Не использовать календарные метки архива как подтверждённую внешнюю хронологию.

### Проверки

- Целевые тесты: **52 passed, 11 subtests passed**.
- Полный набор pytest до последней правки был не зелёным (3093 passed, 132 skipped, 452 subtests passed, 385 failed, 14 errors); повторный полный прогон после последней правки требуется.
- Windows/Chrome GUI smoke test недоступен в Linux-окружении.
