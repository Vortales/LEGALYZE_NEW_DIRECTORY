# Legalyze — карта репозитория

## Актуальная сохранённая версия

После архивирования и удаления v112 последним сохранённым каталогом приложения в этой ветке остаётся **TestLegalUniversal v111**. Это архив исходников, не подтверждение готовой Windows-сборки.

- [README v111](TestLegalUniversal_v111/TestLegalUniversal_v111/README.md)
- [Архив исходников v111](TestLegalUniversal_v111_source.zip)
- [Карта маршрутов v111](TestLegalUniversal_v111/TestLegalUniversal_v111/route_index.md)
- [Команда сборки Windows/Nuitka](TestLegalUniversal_v111/TestLegalUniversal_v111/СБОРКА_NUITKA.txt)

## Архив удалённой v112

Каталог v112 удалён после фиксации отличий и проверки воспроизводимости delta поверх v111. Сохранены архив отличий, аудит полноты и SHA-256-манифест:

- [Комплект сохранения отличий v112](deliverables/v112_preservation_bundle.zip)
- [Аудит полноты и проверки](deliverables/v112_preservation_audit.md)

Архив содержит patch кода/тестов/инструкций сборки/индекса и README v112, начальные и итоговые HTML/PNG-примеры, а также сопутствующие документы. Он не является отдельной полной копией неизменённого дерева v111.

## Runtime-инструкции v111

`instruction_standard.txt` — редакционный стандарт автора, **не runtime-файл**. Приложение подключает инструкции по маршрутам через `instructions.py`; актуальный набор и особенности подключения сверяйте с [индексом маршрутов](TestLegalUniversal_v111/TestLegalUniversal_v111/route_index.md) и содержимым `data/instructions/`.

- [Редакционный стандарт](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/instruction_standard.txt)
- Government: [общая](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/gov_common.txt), [обращение](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/gov_review.txt), [ситуация](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/gov_decree.txt)
- IB: [общая](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/ib_common.txt), [обращение](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/ib_review.txt), [ситуация](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/ib_decree.txt)
- IAD/ID: [общая семейная](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/iad_common.txt), [IAD LSPD](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/iad_lspd.txt), [IAD Sheriff](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/iad_sheriff.txt), [ID FIB](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/id_fib.txt)
- [Обращение гражданина в ОГП](TestLegalUniversal_v111/TestLegalUniversal_v111/data/instructions/ogp_appeal.txt)

## Правила проекта и разбор

- [Инструкция проекта](ПАПКА%20ПРОЕКТА/ИНСТРУКЦИЯ%20ПРОЕКТА.txt) — порядок работы и сохранения пользовательских данных.
- [Единый файл приёмов](ПАПКА%20ПРОЕКТА/ПРИЁМЫ_РАБОТЫ/ЕДИНЫЙ_ФАЙЛ_ПРИЁМОВ.md) — применять только в рамках его явного включения текущим запросом.
- [Анализ логики v111](deliverables/Анализ_логики_v111.md)
- [Правила последовательного разбора и согласования](deliverables/Правила_разбора_логики_и_согласования.md)

## Рабочие границы

- README служат навигацией; детали логики держать в профильных материалах и ссылаться на них, не дублировать правила в нескольких местах.
- Не выдавать черновики за официальные документы, сообщённое — за доказанное, а структурную проверку — за подтверждение законности.
- Не изменять `Memphis.enc`; пользователь самостоятельно обновляет его слои 2 и 3. Не включать этот файл в публикацию.
- Не утверждать GUI-, Windows/Nuitka-, живой чат или производственный тест, если он не запускался.
- Оставаться на текущей PR-ветке; публикацию делать только после проверки точного staged diff.
