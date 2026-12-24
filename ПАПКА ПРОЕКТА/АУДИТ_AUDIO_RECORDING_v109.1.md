# Аудит аудиозаписи и горячих клавиш — TestLegalUniversal v109.1

## Основа

- Источник: `TestLegalUniversal_v109_source.zip` (125 файлов, целостность ZIP проверена).
- Новая папка `TestLegalUniversal_v109.1/` создана как отдельная копия извлечённого source; исходные `TestLegalUniversal_v109/` и `TestLegalUniversal_v109_source.zip` не изменялись.
- Исправленное имя v108.21 было удалено по просьбе пользователя: каталог v108.21, source ZIP и созданный для него аудит отсутствуют.
- Защищённый IAD/ID reference прочитан до разработки. Все 10 перечисленных в нём защищённых AST-узлов исходного v109 совпали с SHA-256 эталона: `upload_file_advanced`, `check_state`, `UploadThread._missing_files`, `UploadThread._all_files`, `UploadThread.run`, `MainWindow._send_button_ready`, `MainWindow._send_document_attachments`, `MainWindow._try_send_pending`, `MainWindow._auto_send_document_request`, `MainWindow._on_files_attached`.

## Ограничение параллельных команд по решению пользователя

Пока открыто окно «Документ» или продолжается относящийся к нему файловый/отправочный workflow, доступны только «Окно»; остальные глобальные hotkeys игнорируются. Состояние блокировки проверяет открытое меню/формы и существующие document/pending-send/watch состояния. Новый аудио-процесс и окно «Настройки» повторно проверяют блокировку. Чтобы не запускать два конкурирующих процесса, открыть «Документ» во время записи/финализации/загрузки нельзя.

## Изменения v109.1

- В верхней панели назначения «Микрофон»/«Окно» перенесены под кнопку «Настройки». Там же назначаются глобальные клавиши «З»/«З+О». Существующие назначения mic/window сохраняются; отсутствующие аудио-клавиши остаются пустыми до пользовательского назначения; дубли запрещены.
- Новый `audio_recorder.py`: параллельный захват default microphone и default-speaker loopback через SoundCard, mono mix, выравнивание потоков по короткой длине, gain mic 1.2, peak normalization, WAV → MP3 192 kbit/s через static-ffmpeg. Файл локально `APP_DIR/ЗЗ.mp3`; успешный новый encode атомарно заменяет предыдущий файл.
- Новая `AudioUploadThread` использует старые `check_state`, `remove_chip`, `upload_file_advanced`, `_chat_has_file` без их редактирования. Проверяет PDF/`Шаблон.txt`, удаляет точные старые `ЗЗ.mp3` чипы по одному с проверкой исчезновения и ждёт новый error-free/non-uploading чип.
- Режим «З» только прикрепляет. Для «З+О» до изменения composer допускается только список PDF + `Шаблон.txt` +, возможно, старый `ЗЗ.mp3`; после загрузки требуется точный новый набор PDF + `Шаблон.txt` + `ЗЗ.mp3`. При других вложениях Send блокируется без изменения старого аудиочипа. Отправка использует прежний `_send_document_attachments` и заявляет успех только при его штатном подтверждении.
- Кнопки «Шаблон», «Документ», «Промт» получают минимум +5% ширины; высота остаётся 20 px.
- Новые модули: `audio_recorder.py`, `audio_attachment.py`, `hotkey_policy.py`; добавлены runtime/Nuitka зависимости NumPy, SoundCard, SoundFile, static-ffmpeg.

## Проверки

- `python -m compileall -q TestLegalUniversal_v109.1` — passed.
- `pytest -q` — **14 passed**.
- Метаданные версии: `CURRENT_VERSION=2.51.10`, `TRIAL_DAYS=14`, `RELEASE_DATE=2026-12-11`; срок должен начинаться с реальной публикации, поэтому при публикации в другую дату `RELEASE_DATE` требуется обновить.
- Изменённые строки относительно v109 прошли `git diff --no-index --check`. Проверка staged full-package diff показывает унаследованные trailing spaces/CRLF в неизменённых файлах исходного v109; их не нормализовали, чтобы не переписывать baseline.
- GUI smoke test не запущен: PyQt6 отсутствует в имеющемся `.venv`. Windows устройства, microphone/system loopback, живой upload/Send и Nuitka Windows build не проверены.
- `Memphis.enc`, prompt/instruction layers и защищённые IAD/ID функции не редактировались. Защищённые исходники скопированы только как содержимое исходного v109; дубликаты `.enc` не модифицировались.
- При закрытии во время активной записи захват останавливается без запуска нового MP3-экспорта; если финализация уже шла, cleanup дожидается её. GitHub Release не создавался; исходники подготовлены для обновления существующей PR-ветки.
