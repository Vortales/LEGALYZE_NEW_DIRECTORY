# Диагностика браузера v109.5

## Назначение

Добавленная хронология помогает определить, начались ли запросы страницы/ресурсов, какие из них завершились или упали, сколько заняли времени, и совпало ли это с изменением структуры DOM. Это помогает отличать сетевую задержку/ошибку от ситуации, когда поверхность уже изменилась, но метод приложения не распознал её. Сбор идёт только в файлы диагностики; GUI не добавлялся.

## Файлы

События пишутся в `browser-trace.jsonl` и зеркально в `browser-trace.txt` в папке сессии диагностики. Сетевые события имеют типы `mark.network.request`, `.response`, `.finished`, `.failed`; изменения страницы — `mark.dom.structure`. Остальные файлы `browser_trace.py` сохраняют прежний формат для оконной диагностики.

## Поля сетевой записи

- `sequence` — локальный номер запроса, не исходный CDP request id;
- `resource_type`, `method`; `host_class` только из enum `google`, `external`, `local`, `inline`, `unknown`;
- `status`, ограниченный `mime`, `elapsed_ms`, `bytes`, `from_cache`, `from_service_worker`;
- `error_code` — только формат `net::ERR_*` из разрешённых символов либо общий `network_error`;
- `operation`, `observed_during`, `thread` — контекст получения события, не гарантированная серверная трассировка.

`bytes` — размер кодированных данных, предоставленный Chromium, а не сохранённое тело. Значение может отсутствовать. Статус/метод/тип ресурса не доказывают смысл запроса и не содержат его payload.

## Поля DOM-события

- `ready`, `elements`, количество `mutations`, `added`, `removed`, `attribute_changes`, `overflow`;
- ограниченные агрегаты `tags` и `attributes` — только имена тегов/атрибутов и счётчики.

Не наблюдаются изменения `characterData`; текстовые узлы и содержимое полей не сохраняются. Значения `id`, `class`, `href`, `src`, `aria-label`, атрибутов форм и любых иных атрибутов отсутствуют. Обработчик учитывает не более 2 000 mutation records за один проход; очереди/категории также ограничены.

## Границы приватности

В аудит не передаются URL (включая hostname, путь, query и fragment), заголовки, запросные/ответные тела, cookie, auth, JS error text, текст страницы, значения DOM-атрибутов и имена файлов. Идентификатор CDP запроса хранится только кратковременно в памяти для связывания start/response/finish/failure. Сетевые redirectы могут повторно использовать последовательность; сетевые события, которые Chromium не доставил до закрытия соединения, не считаются завершёнными.

Прикрепление файлов в автоматизации продолжает проверяться отдельной прикладной логикой; этот аудит не является доказательством успешной загрузки или отправки.

## v109.4: stage outcomes and audio correlation

`export.audit` records from `UploadThread` have a process-local numeric `operation_id`. `browser-trace-summary.json` contains `export_operations`, with sanitized stage/verdict pairs and one chosen outcome per ID. `complete`, `final`, or `sent` wins over earlier intermediate observations in that same operation; if there is no completion record, the latest observed stage remains the outcome. Distinct operation IDs are never combined. Older rows without IDs are summarized together under a legacy bucket and remain visibly distinct from new identified operations.

Audio upload diagnostic records also include the numeric `operation_id`. The corresponding CDP/network context label is `audio.upload:<id>` only while the audio file injection or confirmation probe is active. This is a correlation hint based on the CDP call that observed an event; it is not proof that Chromium associated that request with a particular file upload.

The audio `input[type=file]` probe returns only bounded integer counts: total inputs, inputs with files, total selected files, and exact-name match count for the expected MP3. The filename is used in an in-page comparison and is not returned or logged. Probe sampling is rate-limited to 1.5 seconds; unchanged aggregate state is suppressed. No request URL, request/response body, headers, page text, filename, or chip name is added.

For audio attachment, the DOM filename allowlist includes `mp3`. `target_count` reports exact `ЗЗ.mp3` matches in the current composer (or its ready-only name list); `target_uploading` and `target_error` are scoped to a chip with that exact name. A spinner/error belonging to another file is not attributed to MP3. If the exact chip never becomes visible, `target_file_count` only indicates whether MP3 remains in a file input; it does not prove attachment. These are diagnostic stages, not proof of a server-side cause. A Windows run with real Chrome is still required to validate the application-level behavior.

## v109.5: повторяемый CDP page probe

`Runtime.evaluate` переиспользует execution context вкладки. Расширение filename matcher передаётся `JS_CHECK_FILES` аргументом локального wrapper, а не объявляется глобальным `const` перед каждым запросом. Это предотвращает коллизию повторного top-level lexical declaration при polling. Текст страницы и текст JS-исключения по-прежнему не записываются.
