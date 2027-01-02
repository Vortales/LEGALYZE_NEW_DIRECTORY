# TestLegalUniversal v109.5 — журнал изменений

Дата подготовки: 2026-12-11. Приложение: 2.51.14; фактическую дату публикации перед выпуском сверить с `RELEASE_DATE`.

## Ошибка: повторное объявление regex в CDP context

**Пример сбоя:** в v109.4 `check_state()` перед каждым `Runtime.evaluate` добавлял `const SUPPORTED_ATTACHMENT_EXTENSION_PATTERN = ...`. CDP выполняет выражения в одном execution context вкладки. После первого успешного объявления следующее выполнение пытается объявить тот же top-level lexical name и приводит к SyntaxError. В новой сессии зафиксировано 149 `cdp.js_exception` от `Runtime.evaluate` и повторяющиеся Python-ошибки из `check_state`; точный JS message лог намеренно не сохраняет.

**Эффект на MP3:** архив показывает существующий MP3-файл (77,156 байт) и запуск AudioUploadThread, но аудиопоток остался в `waiting_for_base_upload` (`running=true`, `files_loaded=false`) и был отменён при закрытии. Есть `upload.attempt` для двух базовых материалов, но нет попытки `upload.attempt` для MP3. Иными словами, этот run не доказывает, что MP3 был прикреплён к composer; проверяющий код ломался до фактической audio-injection фазы.

**Замена:** паттерн передаётся в JavaScript как аргумент локальной function wrapper. Нет объявления глобального `const`, поэтому повторные вызовы в одном context не конфликтуют. Вложенный `JS_CHECK_FILES` по-прежнему распознаёт `.mp3` и доступен на каждом polling cycle.

**До → после:** глобальный `const` на каждый вызов → повторная лексическая декларация и потеря пробы; локальный параметр на вызов → повторный запуск без изменения глобального scope.

## Проверки и границы

- Добавлен regression на повторный запуск wrapper в одном Node `vm` context (пропускается, если Node недоступен), а также Python-level assertion структуры scope.
- `python -m py_compile main.py audio_attachment.py build_route_index.py tests/test_v1095_js_scope.py` — успешно.
- Полный `pytest -q` из v109.5 — **37 passed**.
- Тот же `JS_CHECK_FILES`, извлечённый из `main.py`, запущен трижды в одном Node VM context с мокированным пустым composer; redeclaration error не возникает.
- Windows/Chrome реальная загрузка остаётся непроверенной.
- Архивная сессия датирована 2026-12-24, что позже даты среды 2026-12-11; timestamp отмечен как несогласованный и не использовался для установки даты релиза.
- Реальное поведение Chrome/Windows и пользовательский результат не считаются подтверждёнными только на основании Linux unit tests.
