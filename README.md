# Legalyze — карта репозитория

## Актуальная рабочая копия

В этой ветке актуальная рабочая копия исходников — **TestLegalUniversal v113**. Это исходники, не выпущенное приложение и не Windows/Nuitka-сборка.

- [README приложения v113](TestLegalUniversal_v113/TestLegalUniversal_v113/README.md) — состояние универсального дела, маршрутов, ограничений и проверок.
- [README рабочей копии](TestLegalUniversal_v113/README_рабочая_копия.md) — история ветки и сводка текущих задач.
- [Журнал изменений единого дела](TestLegalUniversal_v113/TestLegalUniversal_v113/CHANGELOG_v113_universal_case.md).
- [Индекс маршрутов Markdown](TestLegalUniversal_v113/TestLegalUniversal_v113/route_index.md) и [JSON](TestLegalUniversal_v113/TestLegalUniversal_v113/route_index.json).
- [Архив исходников v113](TestLegalUniversal_v113_source.zip) — SHA-256: `5e576486c6fe22cb58c43aab69e6eb09d669cc5366fb737ca49b0c9e71584571`.
- [Аудит постановления v113](deliverables/Полный_аудит_Постановление_v113.md), [аудит IB](TestLegalUniversal_v113/TestLegalUniversal_v113/AUDIT_IB_v108.20.md), [анализ логики v111](deliverables/Анализ_логики_v111.md) и [проект расширения v111](deliverables/Проект_расширения_функционала_v111.md).

### Единое дело: Government и IB

Универсальное дело доступно из разделов **Government** и **Federal Investigation Bureau (FIB/IB)**. Оно также открывается по завершённому шагу цепочки Government или IB: при создании сохраняется связь с исходным делом, выданным документом и режимом, а исходный текст дополняется контекстом ответа по шагу. В общей карточке хранятся все участники, а уголовные и административные позиции каждого лица ведутся раздельно. Старые split-production записи автоматически не переносятся.

Итоговая заявка DJA универсального дела строится отдельным кодовым контрактом и передаётся ИИ вручную через буфер обмена; автоматической отправки нет. PyQt-интерфейс в этой среде не запускался, живой чат и Windows/Nuitka-сборка не проверялись. Тесты модели и маршрута не являются юридической приёмкой.

Проверки актуального дерева: **144 passed, 1 skipped, 154 subtests passed**; `py_compile` — 99 файлов приложения и тестов. Индекс маршрутов построен для 103 Python-файлов. В `config.py` сохранены старые метаданные `2.51.18` и `RELEASE_DATE=2026-12-27`; эта дата позже даты подготовки (`2026-12-11`) и не подтверждает выпуск.

## Инструкции и их применение

В runtime загружаются только инструкции выбранного маршрута. `instruction_standard.txt` — редакционный стандарт автора, он не прикладывается к запросам.

- [Редакционный стандарт](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/instruction_standard.txt).
- **Government:** [общие правила](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/gov_common.txt) + [делопроизводство по обращению](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/gov_review.txt) **или** [по ситуации](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/gov_decree.txt) + общие статусы фактов [evidence_statuses.txt](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/evidence_statuses.txt).
- **IB:** [общие правила](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/ib_common.txt) + [поступившее обращение](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/ib_review.txt) **или** [ситуация IB](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/ib_decree.txt) + тот же файл [evidence_statuses.txt](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/evidence_statuses.txt).
- **IAD/ID:** [общие правила семьи](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/iad_common.txt) + один подходящий файл: [IAD LSPD](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/iad_lspd.txt), [IAD Sheriff](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/iad_sheriff.txt) или [ID FIB](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/id_fib.txt).
- **Обращение гражданина в ОГП:** отдельная [инструкция OGP](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/ogp_appeal.txt), не Government и не IB.

Маршрутизацию см. в [`gov_instructions.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/gov_instructions.py), [`ib_instructions.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/ib_instructions.py), совместимом [`instructions.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/instructions.py) и поисковом [`instruction_resources.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/instruction_resources.py).

### Нужны ли отдельные правки инструкций для универсального дела?

Пока нет: заключительная заявка универсального DJA формируется в [`universal_case.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/universal_case.py) и **не проходит через резолверы Government/IB**. Она содержит отдельные правила о всех участниках, раздельных уголовных/административных позициях, текущих версиях фактов, точных маркерах и границах вывода. Поэтому инструкции Government и IB остаются независимыми и не были объединены или изменены ради этой функции. Если универсальной заявке добавят загрузку правовых PDF, юридические поля/маркеры либо самостоятельный нормативный маршрут, потребуется отдельная universal-инструкция и тесты её сборки и подключения.

## Документы проекта

- [Инструкция проекта](ПАПКА%20ПРОЕКТА/ИНСТРУКЦИЯ%20ПРОЕКТА.txt), [структура проекта](ПАПКА%20ПРОЕКТА/СТРУКТУРА%20ПРОЕКТА.txt) и [единый файл приёмов](ПАПКА%20ПРОЕКТА/ПРИЁМЫ_РАБОТЫ/ЕДИНЫЙ_ФАЙЛ_ПРИЁМОВ.md).
- [Диагностический аудит v111](AUDIT_111_DIAGNOSTICS.md).

Правовые нормативные материалы отдельными файлами в текущем дереве не опубликованы; наличие инструкции или теста не заменяет их проверку и юридическую оценку.

## Правила работы с репозиторием

- При чтении корневого README сверяйте актуальную версию, прямые ссылки, метаданные и соответствующий архив с содержимым текущей ветки; исправляйте устаревшие сведения.
- Версии `TestLegalUniversal_vXX` и их архивы сохраняют историю. Не перезаписывайте и не удаляйте предыдущие версии без прямого указания.
- Пользователь самостоятельно обновляет слои 2 и 3 `Memphis.enc`. Не изменяйте этот файл и не включайте его в публикацию.
- Проверяйте только реально запускавшиеся сценарии; явно отмечайте GUI, сборку EXE, живой чат и производственное поведение, если их не тестировали.
- Оставайтесь на текущей PR-ветке. Не переключайте ветку и не сливайте/закрывайте PR без отдельного поручения.
