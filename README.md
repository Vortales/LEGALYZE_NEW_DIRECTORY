# Legalyze — карта репозитория

## Актуальная рабочая копия

В этой ветке актуальная рабочая копия исходников — **TestLegalUniversal v113**. Это исходники, не выпущенное приложение и не Windows/Nuitka-сборка.

- [README приложения v113](TestLegalUniversal_v113/TestLegalUniversal_v113/README.md) — текущее состояние последнего DJA-шага «Дело», маршрутов, ограничений и проверок.
- [README рабочей копии](TestLegalUniversal_v113/README_рабочая_копия.md) — история ветки и сводка текущих задач.
- [Индекс маршрутов Markdown](TestLegalUniversal_v113/TestLegalUniversal_v113/route_index.md) и [JSON](TestLegalUniversal_v113/TestLegalUniversal_v113/route_index.json).
- [Обновлённый архив исходников v113](TestLegalUniversal_v113_source.zip) — 197 файлов, SHA-256: `8237dc6f1be36531aeadb1c3b9d4769fc7e0594a79478835a28cf7083c9a0cac`.
- [Аудит постановления v113](deliverables/Полный_аудит_Постановление_v113.md), [аудит IB](TestLegalUniversal_v113/TestLegalUniversal_v113/AUDIT_IB_v108.20.md), [анализ логики v111](deliverables/Анализ_логики_v111.md) и [проект расширения v111](deliverables/Проект_расширения_функционала_v111.md).

### Последний DJA-шаг «Дело»: Government и IB

Финальный шаг существующего делопроизводства создаёт одно итоговое «Дело»; классификация DJA определяется только проверенными связанными производствами: `-АД` для административного, `-УК` для уголовного и `-К` для смешанного случая. Смешанный случай остаётся одним документом, а проверенные ветви сохраняются внутри заявки и HTML раздельными блоками: собственные номера, статусы, факты/источники, основания, документы и решения. Итоговый формат использует нейтральные сведения о лицах и процессуальных итогах, а не только уголовные обвинение/санкции. Отдельного экрана/карточки universal-case нет; ветви продолжают создаваться существующей формой отдельного производства.

IB-сценарий в каталоге называется **«Делопроизводство по обращению»**; ходатайство ОГП является возможным шагом этого маршрута, а не названием всего сценария.

PyQt-интерфейс в этой среде не запускался; живой чат и Windows/Nuitka-сборка не проверялись. Автоматическая правовая валидация не заявляется.

Проверки текущего дерева: полный набор pytest — **177 passed, 1 skipped, 168 subtests passed**; `compileall` и `git diff --check` прошли. Исходные метаданные `RELEASE_DATE=2026-12-27` остаются и не подтверждают фактическую дату выпуска.

## Инструкции и их применение

В runtime загружаются только инструкции выбранного маршрута. `instruction_standard.txt` — редакционный стандарт автора, он не прикладывается к запросам.

- [Редакционный стандарт](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/instruction_standard.txt).
- **Government:** [общие правила](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/gov_common.txt) + [делопроизводство по обращению](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/gov_review.txt) **или** [по ситуации](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/gov_decree.txt) + общие статусы фактов [evidence_statuses.txt](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/evidence_statuses.txt).
- **IB:** [общие правила](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/ib_common.txt) + [поступившее обращение](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/ib_review.txt) **или** [ситуация IB](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/ib_decree.txt) + тот же файл [evidence_statuses.txt](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/evidence_statuses.txt).
- **IAD/ID:** [общие правила семьи](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/iad_common.txt) + один подходящий файл: [IAD LSPD](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/iad_lspd.txt), [IAD Sheriff](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/iad_sheriff.txt) или [ID FIB](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/id_fib.txt).
- **Обращение гражданина в ОГП:** отдельная [инструкция OGP](TestLegalUniversal_v113/TestLegalUniversal_v113/data/instructions/ogp_appeal.txt), не Government и не IB.

Маршрутизацию см. в [`gov_instructions.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/gov_instructions.py), [`ib_instructions.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/ib_instructions.py), совместимом [`instructions.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/instructions.py) и поисковом [`instruction_resources.py`](TestLegalUniversal_v113/TestLegalUniversal_v113/instruction_resources.py).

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
