# TestLegalUniversal v103

v103 — новая отдельная рабочая копия на основе v102. Каталог и исходный архив v102 не изменялись.

## Восстановление PNG-постановлений IAD/ID

- Ресурсы герба и печати берутся из профиля ведомства: LSCSD — `gerb_lscsd.png` / `stamp_lscsd.png`, LSPD — `gerb_lspd.png` / `stamp_lspd.png`, FIB-ID — `gerb_id.png` / `stamp_id.png`.
- Проверка бланка Генерального прокурора теперь опирается на `number_line()`, а не на `facts_text()`. Последний метод есть у IAD/ID для раздела «УСТАНОВИЛ», поэтому раньше при рендере ведомственные изображения заменялись активами прокуратуры.
- Разбор ответа удаляет из полей служебные строки чата «Чат в режиме ИИ» и «Ответ режима ИИ на следующие входные данные», а из «УСТАНОВИЛ» — отдельную оговорку о непредставленных сведениях заявки.
- Нумерованные пункты, которые повторяют ФИО и/или должность подписанта (в одном пункте либо отдельными строками), не дублируют подпись внизу PNG. Содержательные пункты решения сохраняются.
- Для IAD/ID восстановлен старый порядок из эталонного `Примеры_v57/готовые_варианты/IAD (вариант 2 «all» — выбран).png`: вводная часть → «ПОСТАНОВИЛ» и пункты → абзац «Обстоятельства: …» → подпись. Блока «УСТАНОВИЛ» в обычном IAD/ID больше нет; прокурорский порядок «УСТАНОВИЛ» → «ПОСТАНОВИЛ» сохранён.
- В «Обстоятельства» выводится только очищенный текст `established` из ответа ИИ, а не рукописное поле формы. Ведомственные гербы/печати и layout основаны на уже включённых ресурсах и образце v57.

## Автоотправка «Документ» — сохранённое поведение v102

- Все методы раздела «Документ» отправляют только свой файловый комплект — текст запроса в composer не вводится.
- До отправки проверяются ожидаемое количество вложений выбранного метода и активность кнопки Send текущего composer. Перед кликом состояние проверяется повторно.
- После проверки приложение нажимает кнопку Send текущего composer доверенной CDP-последовательностью (`mouseMoved` → `mousePressed` → `mouseReleased`); синтетический DOM-вызов `.click()` не используется.
- Отправка считается состоявшейся только после доверенного события Send или начала генерации ответа. При неоднозначном результате повторной отправки нет; работает штатный watcher ответа.
- Ручное нажатие, Enter и альтернативные кнопки Send не используются. Состав файлов и маршруты методов сохранены.

## Проверки

Из каталога `TestLegalUniversal_v103/`:

```bash
python -m pytest -q tests/test_v103_iad_restore.py
python -m pytest -q tests/test_postanovlenie.py -k 'not V42PromptTests'
python -m pytest -q tests/test_v87_feedback.py -k 'not ReleaseMarksTests and not PromptReleaseTests and not RoundGateTests and not NavigationTests'
python -m pytest -q tests/test_document_send_v102.py
python -m pytest -q tests/test_backend.py -k mic
python -m compileall -q .
```

Результаты: `test_v103_iad_restore.py` — **5 passed**; `test_postanovlenie.py -k 'not V42PromptTests'` — **323 passed, 4 deselected**; `test_v87_feedback.py -k 'not ReleaseMarksTests and not PromptReleaseTests and not RoundGateTests and not NavigationTests'` — **48 passed, 5 skipped, 18 deselected, 2 subtests passed**. `tests/test_document_send_v102.py` — **10 passed**; `tests/test_backend.py -k mic` — **14 passed, 5 skipped**; `compileall -q .` — успешно.

Исторические тесты могут требовать внешние промты и релизные документы, которых нет в текущем checkout; они не изменялись для обхода. Успешный pytest-набор не заменяет live-проверку Windows/Chrome.
