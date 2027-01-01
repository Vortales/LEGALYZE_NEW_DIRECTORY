# Legalyze — карта репозитория

## Актуальная рабочая копия

Последняя рабочая копия исходников приложения в этой ветке — **TestLegalUniversal v115**, созданная отдельно на базе v114. Исторические версии и архивы не перезаписывались. v115 — исходники, а не готовая Windows/Nuitka-сборка.

- [README приложения v115](TestLegalUniversal_v115/TestLegalUniversal_v115/README.md)
- [Рабочая карта v115](TestLegalUniversal_v115/README_рабочая_копия.md)
- [CHANGELOG v115](TestLegalUniversal_v115/TestLegalUniversal_v115/CHANGELOG_v115.md)
- [Индекс маршрутов v115](TestLegalUniversal_v115/TestLegalUniversal_v115/route_index.md) и [JSON-индекс](TestLegalUniversal_v115/TestLegalUniversal_v115/route_index.json)
- [Команда сборки Windows/Nuitka](TestLegalUniversal_v115/TestLegalUniversal_v115/СБОРКА_NUITKA.txt)
- [Архив исходников v115](TestLegalUniversal_v115_source.zip) — около 38 MB, без `.venv`, кэшей и байткода Python; SHA-256: `64db979b3aed84960d7cf4fcfe9eabee5eed3e5d5132fce7bb92724b05b3d91c`.
- [Исторический README v114](TestLegalUniversal_v114/TestLegalUniversal_v114/README.md) и [архив v114](TestLegalUniversal_v114_source.zip) сохранены без изменений.

## Существенные изменения v115

Итоговое дело разделяет нейтральные процессуальные решения и условное обвинительное заключение. Раздел V содержит решения по каждой ветви; VI появляется только для завершённой и явно подтверждённой уголовной ветви, подготовленной к направлению по применимой процедуре. Доказательства занимают VI без заключения и VII при его наличии. Административная ветвь не получает отдельный протокол или аналог обвинительного заключения. В смешанном деле заключение относится только к уголовной ветви, а доказательства обеих ветвей сохраняют происхождение. Общий финальный HTML-путь поддерживает Government и IB с сохранением оформления режима.

Старые данные v114 совместимы: прежнее поле/заголовок V остаётся нейтральными решениями и не становится автоматически обвинительным заключением. В шаблоне обвинительного заключения предусмотрено «УТВЕРЖДАЮ» в начале, подпись составителя итогового HTML остаётся в конце.

## Runtime-инструкции v115

`instruction_standard.txt` — редакционный стандарт автора, **не runtime-файл** и не прикладывается приложением к запросам. Актуальные runtime-инструкции перечислены по семействам:

- Government: [общая](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/gov_common.txt), [обращение](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/gov_review.txt), [ситуация/постановление](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/gov_decree.txt).
- IB: [общая](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/ib_common.txt), [обращение](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/ib_review.txt), [ситуация/постановление](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/ib_decree.txt).
- IAD/ID: [общая для семейства](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/iad_common.txt), [IAD LSPD](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/iad_lspd.txt), [IAD Sheriff](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/iad_sheriff.txt), [ID FIB](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/id_fib.txt).
- [Обращение гражданина в ОГП](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/ogp_appeal.txt).
- [Общие статусы доказательств и требования к источникам](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/evidence_statuses.txt) — общие правила для Government и IB.
- [Редакционный стандарт инструкций](TestLegalUniversal_v115/TestLegalUniversal_v115/data/instructions/instruction_standard.txt) — справочно, не runtime.

При изменении инструкции сверять весь каталог `data/instructions/` с маршрутизацией в `instructions.py`; синхронизировать инструкцию, код/контракт и тесты, когда это необходимо. Не прикладывать редакционный стандарт к runtime-запросам.

## Сохраняющиеся правила нумерации

В пользовательских материалах и runtime-инструкциях используется русское написание «Сан-Андреас». Формат базы дела `115-24-5/31` и принцип раздельных очередей Government/IB и ведомств IAD/ID сохраняются: у Government/IB номер обращения или ситуации получает номера документов `-1`, `-2` и далее; следующая база увеличивает часть после `/`, а обращение и ситуация ведутся независимо. Для IAD/ID сохраняется ведомственный префикс, например `LSCSD-IAD-115-24-5/31`, с отдельной очередью каждого ведомства. Старые записи автоматически не перенумеровываются.

## Проверки и ограничения

Для v115 полный набор pytest: **188 passed, 1 skipped, 168 subtests passed**. Также выполнены `compileall` и проверка whitespace через `git diff --check`. GUI, Windows/Nuitka-сборка, живой AI-чат, визуальная приёмка HTML и юридическая экспертиза не выполнялись.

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
