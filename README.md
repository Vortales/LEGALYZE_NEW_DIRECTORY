# Legalyze — карта репозитория

## Актуальная рабочая копия

Текущая версия исходников в этой ветке — **TestLegalUniversal v116**, отдельная копия на базе v115. Исторические версии v115 и старше не перезаписывались. v116 — исходники, а не проверенная Windows/Nuitka-сборка.

- [README приложения v116](TestLegalUniversal_v116/TestLegalUniversal_v116/README.md)
- [CHANGELOG v116](TestLegalUniversal_v116/TestLegalUniversal_v116/CHANGELOG_v116.md)
- [Архив исходников v116](TestLegalUniversal_v116_source.zip) — 215 файлов, 38,836,751 байт; SHA-256: `bdf29560012f810d48babcd7635f58154b2d3210940b2e34465b4a7d87435255`. Архив сформирован только из v116, без тестовых материалов дела, кэшей и `Memphis.enc`.
- AG-I-27 контрольный журнал находится локально в папке проекта и не включается в публикацию: он содержит исходные детали дела.
- [Исторический README v115](TestLegalUniversal_v115/TestLegalUniversal_v115/README.md), [CHANGELOG v115](TestLegalUniversal_v115/TestLegalUniversal_v115/CHANGELOG_v115.md), [архив исходников v115](TestLegalUniversal_v115_source.zip), [README v114](TestLegalUniversal_v114/TestLegalUniversal_v114/README.md) и [архив v114](TestLegalUniversal_v114_source.zip) сохранены без изменений.

## Существенные изменения v115

Итоговое дело разделяет нейтральные процессуальные решения и условное обвинительное заключение. Раздел V содержит решения по каждой ветви; VI появляется только для завершённой и явно подтверждённой уголовной ветви, подготовленной к направлению по применимой процедуре. Доказательства занимают VI без заключения и VII при его наличии. Административная ветвь не получает отдельный протокол или аналог обвинительного заключения. В смешанном деле заключение относится только к уголовной ветви, а доказательства обеих ветвей сохраняют происхождение. Общий финальный HTML-путь поддерживает Government и IB с сохранением оформления режима.

Старые данные v114 совместимы: прежнее поле/заголовок V остаётся нейтральными решениями и не становится автоматически обвинительным заключением. В шаблоне обвинительного заключения предусмотрено «УТВЕРЖДАЮ» в начале, подпись составителя итогового HTML остаётся в конце.

## Runtime-инструкции v116

`instruction_standard.txt` — редакционный стандарт автора, **не runtime-файл** и не прикладывается приложением к запросам. Актуальные runtime-инструкции перечислены по семействам:

- Government: [общая](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/gov_common.txt), [обращение](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/gov_review.txt), [ситуация/постановление](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/gov_decree.txt).
- IB: [общая](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/ib_common.txt), [обращение](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/ib_review.txt), [ситуация/постановление](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/ib_decree.txt).
- IAD/ID: [общая для семейства](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/iad_common.txt), [IAD LSPD](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/iad_lspd.txt), [IAD Sheriff](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/iad_sheriff.txt), [ID FIB](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/id_fib.txt).
- [Обращение гражданина в ОГП](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/ogp_appeal.txt).
- [Общие статусы доказательств и требования к источникам](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/evidence_statuses.txt) — общие правила для Government и IB.
- [Редакционный стандарт инструкций](TestLegalUniversal_v116/TestLegalUniversal_v116/data/instructions/instruction_standard.txt) — справочно, не runtime.

v116 также содержит fail-closed проверку полномочий для AS, отложенную нумерацию AS, предварительные наблюдения прокурора, фильтрацию диагностических данных, раздельные журналы Government/IB и dossier HTML/PDF. Подробности реализации — в [CHANGELOG v116](TestLegalUniversal_v116/TestLegalUniversal_v116/CHANGELOG_v116.md).

При изменении инструкции сверять весь каталог `data/instructions/` с маршрутизацией в `instructions.py`; синхронизировать инструкцию, код/контракт и тесты, когда это необходимо. Не прикладывать редакционный стандарт к runtime-запросам.

## Сохраняющиеся правила нумерации

В пользовательских материалах и runtime-инструкциях используется русское написание «Сан-Андреас». Формат базы дела `115-24-5/31` и принцип раздельных очередей Government/IB и ведомств IAD/ID сохраняются как совместимый формат старых данных: следующая slash-база увеличивает часть после `/`, а обращение и ситуация ведутся независимо. Для IAD/ID сохраняется ведомственный префикс с отдельной очередью каждого ведомства. Старые записи автоматически не перенумеровываются. В v116 продолжение буквенно-цифровой серии также проверяется: база `AG-I-27` предлагает `AG-I-28`; выданные номера документов не переписываются, а невыданный отложенный AS-узел не занимает номер.

## Проверки и ограничения

Для v116 полный набор pytest: **232 passed, 1 skipped, 168 subtests passed**; `python -m compileall -q .` прошёл. Исторический suite v115: **188 passed, 1 skipped, 168 subtests passed**. GUI-клики, Windows/Nuitka-сборка, живой AI-чат, визуальная приёмка HTML/PDF и юридическая экспертиза не выполнялись; исходники не считать собранным или юридически проверенным продуктом.

Метаданные приложения унаследованы (`CURRENT_VERSION=2.51.18`, `RELEASE_DATE=2026-12-27`); эта дата позже даты подготовки записи и не подтверждает дату фактического выпуска. Текущий результат — архив исходников, не собранное приложение.

## История

Предыдущие версии и архивы остаются самостоятельными историческими копиями. Например, [исходники v114](TestLegalUniversal_v114/TestLegalUniversal_v114/README.md) и [архив v114](TestLegalUniversal_v114_source.zip) не заменены v115.

## Обязательная актуализация этого README

При каждом обращении к корневому README сначала сверяйте актуальную версию по содержимому текущей GitHub-ветки: каталог `TestLegalUniversal_vXX`, его README, метаданные и соответствующий архив. Обновляйте номер версии, прямые ссылки и статус исходников/сборки; не переносите дату предыдущей версии и не объявляйте исходники выпущенным приложением. Для списка инструкций сверяйтесь со всем каталогом `data/instructions/` и маршрутизацией в `instructions.py`, включая общие и ведомственные режимы. Если README устарел, исправление включить в коммит и отправить в текущую ветку; если версия уже совпадает, подтвердить проверку без фиктивного коммита.

## Правила работы с репозиторием

- Версионированные каталоги и архивы сохраняют историю. Не перезаписывать и не удалять предыдущие версии без прямого указания.
- Пользователь самостоятельно обновляет слои 2 и 3 `Memphis.enc`. Не изменять этот файл и не включать его в публикацию.
- Проверять только реально выполненные сценарии; непроверенные GUI, сборку, живой чат и production-поведение явно отмечать.
- Оставаться на текущей PR-ветке; не переключать ветку и не сливать/закрывать PR без отдельного поручения.
