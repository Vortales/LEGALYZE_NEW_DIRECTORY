# Legalyze — карта репозитория

## Актуальная версия

Последняя версия исходников приложения в этой ветке — **TestLegalUniversal v111**.

- [README v111](TestLegalUniversal_v111/TestLegalUniversal_v111/README.md)
- [Архив исходников v111](TestLegalUniversal_v111_source.zip)
- [Карта маршрутов v111](TestLegalUniversal_v111/TestLegalUniversal_v111/route_index.md)
- [Команда сборки Windows/Nuitka](TestLegalUniversal_v111/TestLegalUniversal_v111/СБОРКА_NUITKA.txt)

В README v111 записаны метаданные приложения `2.51.18` и дата `2026-12-27`. Дата позже текущей даты подготовки этой правки (`2026-12-11`), поэтому её нельзя считать подтверждённой датой выпуска. v111 — архив исходников, а не собранная Windows-версия; перед выпуском EXE сверить дату и метаданные.

## Инструкции актуальной версии

Эти файлы находятся внутри v111. `instruction_standard.txt` — редакционный стандарт для автора инструкций, **не runtime-файл**: приложение его не прикладывает к запросам.

- [instruction_standard.txt](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/instruction_standard.txt)
- Government: [общая](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/gov_common.txt), [обращение](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/gov_review.txt), [ситуация](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/gov_decree.txt)
- IB: [общая](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/ib_common.txt), [обращение](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/ib_review.txt), [ситуация](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/ib_decree.txt)
- IAD/ID: [общая для семьи](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/iad_common.txt), [IAD LSPD](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/iad_lspd.txt), [IAD Sheriff](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/iad_sheriff.txt), [ID FIB](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/id_fib.txt)
- [Обращение гражданина в ОГП](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/ogp_appeal.txt)

При изменении инструкции сверять её с этим стандартом, фактической сборкой заявки, маршрутом подключения, парсером и тестами. После изменения синхронизировать файл инструкции, код/контракт и соответствующие тесты, когда это необходимо; не прикладывать стандарт к runtime-запросам.

## Обязательная актуализация этого README

При каждом обращении к корневому README — чтении для выполнения задачи, редактировании или ссылке на него как на навигацию — сначала сверяйте актуальную версию по содержимому текущей GitHub-ветки: каталог `TestLegalUniversal_vXX`, его README, метаданные и соответствующий архив. Обновляйте здесь номер версии, прямые ссылки, статус исходников/сборки и существенные сведения, если они устарели. Для списка инструкций сверяйтесь со всем каталогом `data/instructions/` и маршрутизацией в `instructions.py`; перечисляйте все действующие семейства и режимы, включая общие и ведомственные файлы, а не только основные сценарии. Не объявляйте исходники выпущенным приложением и не переносите дату предыдущей версии. Если README пришлось изменить или он был устаревшим, включите исправление в коммит и отправьте его в GitHub **текущей ветки** до завершения задачи; если версия уже совпадает, подтвердите проверку без фиктивного коммита.

## Правила работы с репозиторием

- [Инструкция проекта](ПАПКА%20ПРОЕКТА/ИНСТРУКЦИЯ%20ПРОЕКТА.txt) — основной проектный порядок; [единый файл приёмов](ПАПКА%20ПРОЕКТА/ПРИЁМЫ_РАБОТЫ/ЕДИНЫЙ_ФАЙЛ_ПРИЁМОВ.md) применяйте в пределах его области и текущего запроса.
- Версии `TestLegalUniversal_vXX` и их архивы сохраняют историю. Не перезаписывайте и не удаляйте предыдущие версии без прямого указания.
- Пользователь самостоятельно обновляет слои 2 и 3 `Memphis.enc`. Не изменяйте этот файл и не включайте его в публикацию.
- Проверяйте только те сценарии, которые реально удалось запустить; Windows GUI, сборку EXE, живой чат и производственное поведение явно отмечайте как непроверенные, если они не выполнялись.
- Оставайтесь на текущей PR-ветке. Не переключайте ветку и не сливайте/закрывайте PR без отдельного поручения.
