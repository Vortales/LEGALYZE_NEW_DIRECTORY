# Legalyze — карта репозитория

## Текущая рабочая копия

В этой рабочей копии подготовлен **TestLegalUniversal v112**: исходники v111 восстановлены вместе с сохранённым delta прежней v112, после чего разделена маршрутизация runtime-инструкций Government и IB. v111 и архив прежних отличий v112 сохранены без изменений. Текущая v112 — рабочие исходники, не готовая Windows/Nuitka-сборка; отдельный архив полного комплекта v112 пока не создавался.

В v112 расширена связанная административная/уголовная ветвь: DJA-серии `-АД`/`-УГ` независимы, административные статьи эпизода собираются в одной ветви, а отдельный production-step встраивается в адаптивную цепочку исходного дела. Документы производства получают общие номера `0001-N`; входящие ходатайства Government/IB по активным обращениям получают обязательный отдельный шаг ответа. Для одного и того же действия предусмотрен переход двумя самостоятельными документами; самостоятельные административные факты могут иметь отдельную связанную ветвь. Заявки для итоговых документов производства формируются для ИИ, при этом перенос prompt/ответа в desktop workflow пока требует копирования через буфер обмена. Статусы/источники фактов структурно учитываются; приложение не подтверждает юридическую правильность нормы или вывода. Автотесты модели проходят; PyQt GUI и Windows/Nuitka-сборка не запускались.

- [README рабочей копии v112](TestLegalUniversal_v112/TestLegalUniversal_v112/README.md)
- [Карта маршрутов v112](TestLegalUniversal_v112/TestLegalUniversal_v112/route_index.md)
- [Команда сборки Windows/Nuitka](TestLegalUniversal_v112/TestLegalUniversal_v112/СБОРКА_NUITKA.txt)
- [README исторической v111](TestLegalUniversal_v111/TestLegalUniversal_v111/README.md), [индекс маршрутов v111](TestLegalUniversal_v111/TestLegalUniversal_v111/route_index.md) и [архив исходников v111](TestLegalUniversal_v111_source.zip)
- [Сохранённый delta прежней v112](deliverables/v112_preservation_bundle.zip) и [аудит сохранения](deliverables/v112_preservation_audit.md)
- [Анализ логики v111](deliverables/Анализ_логики_v111.md) и [проект расширения](deliverables/Проект_расширения_функционала_v111.md)
- [Законодательная база](clean_Законодательная%20база.docx) и [Регламент ОГП](clean_Регламент%20ОГП.docx)
- [Инструкция проекта](ПАПКА%20ПРОЕКТА/ИНСТРУКЦИЯ%20ПРОЕКТА.txt), [структура проекта](ПАПКА%20ПРОЕКТА/СТРУКТУРА%20ПРОЕКТА.txt) и [аудит изменений](ПАПКА%20ПРОЕКТА/АУДИТ%20ИЗМЕНЕНИЙ.txt)

В исходниках сохранены строки метаданных `2.51.18` и `2026-12-27`; указанная дата позже даты этой проверки и не считается датой выпуска/обновления. Дата ревизии этой карты — `2026-12-11`. Метаданные сами по себе не подтверждают выпуск приложения или готовность EXE; перед сборкой сверяйте их с актуальным состоянием релиза.

## Runtime-инструкции рабочей копии v112

Runtime-тексты лежат в `data/instructions/`. `instruction_standard.txt` — редакционный стандарт автора инструкций, **не runtime-файл**: приложение его не прикладывает к запросам.

- [instruction_standard.txt](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/instruction_standard.txt)
- [Общие статусы фактов и требования к источникам](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/evidence_statuses.txt) — подключаются к Government и IB.
- Government: [общая](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/gov_common.txt), [обращение](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/gov_review.txt), [ситуация](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/gov_decree.txt)
- IB: [общая](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/ib_common.txt), [обращение](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/ib_review.txt), [ситуация](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/ib_decree.txt)
- IAD/ID: [общая для семьи](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/iad_common.txt), [IAD LSPD](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/iad_lspd.txt), [IAD Sheriff](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/iad_sheriff.txt), [ID FIB](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/id_fib.txt)
- [Обращение гражданина в ОГП](TestLegalUniversal_v112/TestLegalUniversal_v112/data/instructions/ogp_appeal.txt)

Выбор файлов разделён между `gov_instructions.py` и `ib_instructions.py`; `instructions.py` сохраняет общий фасад маршрутов и существующих вызовов, а `instruction_resources.py` ищет ресурсные файлы. `evidence_statuses.txt` подключён только к Government и IB; маршрутные инструкции ОГП и IAD/ID не объединяются с ними. При изменении текста инструкции проверять сборку заявки, подключения, парсер и тесты; стандарт не добавлять в runtime-запрос.

## Обязательная актуализация этого README

При каждом обращении к корневому README — чтении для выполнения задачи, редактировании или ссылке на него как на навигацию — сначала сверяйте актуальную версию по содержимому текущей GitHub-ветки: каталог `TestLegalUniversal_vXX`, его README, метаданные и соответствующий архив. Обновляйте здесь номер версии, прямые ссылки, статус исходников/сборки и существенные сведения, если они устарели. Для списка инструкций сверяйтесь со всем каталогом `data/instructions/` и маршрутизацией в `instructions.py`, `gov_instructions.py` и `ib_instructions.py`; перечисляйте все действующие семейства и режимы, включая общие и ведомственные файлы, а не только основные сценарии. Не объявляйте исходники выпущенным приложением и не переносите дату предыдущей версии. Если README пришлось изменить или он был устаревшим, включите исправление в коммит и отправьте его в GitHub **текущей ветки** до завершения задачи; если версия уже совпадает, подтвердите проверку без фиктивного коммита.

## Правила работы с репозиторием

- [Инструкция проекта](ПАПКА%20ПРОЕКТА/ИНСТРУКЦИЯ%20ПРОЕКТА.txt) — основной проектный порядок; [единый файл приёмов](ПАПКА%20ПРОЕКТА/ПРИЁМЫ_РАБОТЫ/ЕДИНЫЙ_ФАЙЛ_ПРИЁМОВ.md) применяйте в пределах его области и текущего запроса.
- Версии `TestLegalUniversal_vXX` и их архивы сохраняют историю. Не перезаписывайте и не удаляйте предыдущие версии без прямого указания.
- Пользователь самостоятельно обновляет слои 2 и 3 `Memphis.enc`. Не изменяйте этот файл и не включайте его в публикацию.
- Проверяйте только те сценарии, которые реально удалось запустить; Windows GUI, сборку EXE, живой чат и производственное поведение явно отмечайте как непроверенные, если они не выполнялись.
- Оставайтесь на текущей PR-ветке. Не переключайте ветку и не сливайте/закрывайте PR без отдельного поручения.
