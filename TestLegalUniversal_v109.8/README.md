# TestLegalUniversal v109.8 — Legalyze

## Назначение выпуска

v109.8 — новая версия на базе v109.7. Обновлена версия приложения и дата начала 14-дневного тестового периода: `2.51.16`, `RELEASE_DATE=2026-12-26`, `TRIAL_DAYS=14`. Дата взята из предоставленной пользователем даты появления версии на GitHub.

- **Было:** `CURRENT_VERSION=2.51.15`, `RELEASE_DATE=2026-12-11`, `TRIAL_DAYS=14`.
- **Стало:** `CURRENT_VERSION=2.51.16`, `RELEASE_DATE=2026-12-26`, `TRIAL_DAYS=14`.
- Последний день по формуле `RELEASE_DATE + TRIAL_DAYS` — `2027-01-09`.
- Метаданные Nuitka синхронизированы с версией приложения `2.51.16`.
- Генератор route index из v109.7 сохранён; индексы пересобраны и помечены v109.8.

Изменения не затрагивают маршруты, runtime-инструкции, комплект файлов, поведение IAD/ID/IB, обработку отправки или защищённый эталон IAD/ID. v109.7 и более ранние версии не изменялись.

## Проверки

- `python -m py_compile *.py` и компиляция двух целевых тестов — успешно.
- `python -m unittest discover -s tests -p 'test_release_trial_configuration.py' -v` — 1 тест пройден.
- `python -m unittest discover -s tests -p 'test_route_index_release_label.py' -v` — 1 тест пройден.
- `python -m pytest -q` — не запустился: в среде отсутствует модуль pytest; полный набор тестов не подтверждён.
- Windows GUI, Nuitka-сборка и production-проверка не выполнялись.

## Поставка

Исходный ZIP: `TestLegalUniversal_v109.8_source.zip`. В архиве не должно быть `Memphis.enc`, `.git`, виртуальных сред, кэшей и `.pyc`. Подробный отчёт: `../ПАПКА ПРОЕКТА/АУДИТ_v109.8.md`.
