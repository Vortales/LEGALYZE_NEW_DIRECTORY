"""tests/test_v74_feedback.py — выпуск 2.30.0 (`universal-embedded-v74`).

Основание выпуска — решение пользователя по актуальности правовых ссылок
(вопросы из `ВОПРОСЫ_актуальность_законодательной_базы.md`) и его ответы:

* `a_staged` — вариант A внедрять поэтапно: сначала печать документа
  (вводная, обжалование, сроки), затем заявки в чат, затем самопроверка;
* `both_parts` — в вводной печатать «частями 1 и 2 статьи 36 Конституции»
  (часть 1 — место ОГП в структуре Департамента юстиции, часть 2 — надзор);
* «нумерация на самом деле есть, но она автоматическая, и парсер её не видел;
  возможно ли по порядку и по логике понять, какой это пункт статьи» — да, но
  с оговоркой ниже: клиент больше не разбирает базу, поэтому пункты глав он не
  нумерует, а реквизиты называет ИИ, прочитав файл;
* `delete_both` — архивы «Обратная свзять по 68 версии.7z» и «По новым
  документам.7z» из корня удалены.

ГЛАВНОЕ изменение выпуска (решение пользователя от 02.12.2026): снимок базы
`data/law_base/` (52 JSON из «Законодательная база.7z») из продукта УБРАН.
Единственный источник актуальных норм — файл промта: пользователь кладёт
`Memphis.enc` в папку «Промт», клиент расшифровывает его и отправляет ИИ
вложением `Memphis.pdf`, в котором лежит вся законодательная база штата,
включая Регламент подачи обращений. Прямая речь пользователя: «этот файл
отправляется ИИ, ничего из него разбирать не нужно, главное сослаться, что
нормы написаны в Memphis.enc», «разве нельзя просто сослаться на нормы
регламента внутри файла, чтобы ИИ сам понимал, на основании чего принимает или
отказывает в обращении?». Поэтому:

* клиент НЕ читает и НЕ разбирает ни `.enc`, ни PDF (предложения парсить текст
  из PDF, держать кэш разбора и утилиту обновления снимка пользователь отклонил);
* заявки в чат ссылаются на сам файл и говорят, ЧТО в нём найти (смысловые
  якоря `REQUEST_ANCHORS`), а реквизиты нормы — акт, статья, часть, пункт, а
  для актов без статей пункт главы — ИИ называет дословно из файла;
* источник — ВЫБРАННЫЙ промт (`config.json` → `selected_prompt`), а не
  зашитое имя `Memphis.enc`: имя вложения повторяет правила
  `main.pdf_file_name()`;
* печать документа использует реквизиты-умолчания, сверенные с базой от
  30.11.2026, и реквизиты из ответа ИИ (строка «Основание:»).

Что проверяем:

1. источник норм — файл промта: имена, ссылка на вложение, статус;
2. клиент базу не разбирает: нет ни чтения `.enc`/PDF, ни папки снимка;
3. реквизиты-умолчания сверены с базой от 30.11.2026, устаревших номеров нет;
4. смысловые якоря заявок: покрыты все виды, номеров в них нет;
5. документ: вводная, пункт обжалования, сроки, основание отказа, отказ в
   удовлетворении, передача в суд;
6. самопроверка `check_gov_document` требует норму и подсказывает источник;
7. заявки в чат: памятки этапов, заявка проверки обращения, заявки узлов,
   исходы цепочки, форма обращения — и что заявка не читается как ответ ИИ;
8. папка выпуска: снимка базы нет ни в ней, ни в git, ни в архиве;
9. отметки выпуска в ЭТОЙ папке (с v78 — 2.35.0 / `universal-embedded-v79`)
    и документация v74;
10. инструкция 1.45: три слоя файла промта, приоритет слоя 3 по существу и по
    формату, номера прежних редакций оставлены как примеры и помечены.

Файл промта собран из трёх слоёв (сведение пользователя от 02.12.2026):
1 — инструкция (`promt 1.XX.txt`), 2 — правила проекта («ОБЩИЕ ПРАВИЛА»),
3 — законодательная база («ЗАКОНОДАТЕЛЬНАЯ БАЗА»). Слои 2 и 3 динамические,
слой 1 может не обновляться месяцами, поэтому инструкция должна быть
универсальной: реквизит нормы ИИ берёт из слоя 3 и в его же формате.
"""

from __future__ import annotations

import ast
import json
import re
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gov_case                     # noqa: E402  (заявки в чат)
import law_refs                     # noqa: E402  (реквизиты и ссылка на файл)
import ogp_appeal                   # noqa: E402  (форма обращения)
import ogp_chain                    # noqa: E402  (исходы этапа 1)
import ogp_stages                   # noqa: E402  (подсказки состояний)
import postanovlenie_data as pdata  # noqa: E402  (своя заявка / ответ ИИ)
import postanovlenie_prokuror_data as gdata   # noqa: E402

#: Сколько тестов прогонялось по папке выпуска v74. Число историческое: оно
#: пинится в `ИСПРАВЛЕНИЯ_v74.md` строкой «Ran 1796» и больше не меняется —
#: текущий состав прогона держит `tests/test_v75_feedback.py`.
TOTAL_TESTS = 1796


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _document(doc_type: str, **fields) -> gdata.PostanovlenieProkurora:
    doc = gdata.PostanovlenieProkurora()
    doc.doc_type = doc_type
    doc.author_name = "Jonathan Raine"
    doc.author_rank = "Прокурор"
    doc.author_id = "198632"
    doc.applicant_name = "Arkasha Zelenov"
    doc.appeal_date = "29.11.2026"
    doc.doc_date = "01.12.2026"
    for key, value in fields.items():
        setattr(doc, key, value)
    return doc


#: Номера норм прежней редакции Регламента подачи обращений. Их НЕ ДОЛЖНО быть
#: ни в печати, ни в заявках, ни в умолчаниях: в базе от 30.11.2026 Регламент
#: переиздан, и этих статей в нём нет.
STALE_MARKS = ("статьи 27–28", "статьями 27–28",
               "статья 16 Регламента", "статьи 16 Регламента",
               "ст. 16 Регламента", "ст. 12 Регламента",
               "ст. 14 Регламента", "ст. 19 Регламента",
               "ст. 23 Регламента", "ст. 25 Регламента",
               "статьями 11, 12, 13 и 14", "части 4 статьи 6",
               "ст. 5 Регламента", "статьи 18–19")

#: Сокращённые реквизиты («ч. 15 ст. 8») не должны попадать в заявки и
#: памятки: там клиент говорит только о СМЫСЛЕ нормы и о файле-источнике.
SHORT_REQUISITE = re.compile(r"(?:ст|ч|п|гл)\.\s*\d")

#: API, которое ушло вместе со снимком базы.
GONE_API = ("LawBase", "load_base", "data_roots", "find_law_folder",
            "points_map", "REQUEST_FALLBACK", "_REQUEST_COMPOSERS",
            "NO_NUMBERING_POINTS", "REG_GEN_SHORT", "LAW_BASE_DIRS")


class _PromptConfigMixin:
    """Подмена выбранного промта: имена источника читаются из `config.json`."""

    def _select_prompt(self, selected: str) -> None:
        import config
        folder = Path(tempfile.mkdtemp(prefix="v74cfg-"))
        self.addCleanup(lambda: folder.exists() and
                        [item.unlink() for item in folder.iterdir()])
        (folder / "config.json").write_text(
            json.dumps({"selected_prompt": selected}, ensure_ascii=False),
            encoding="utf-8")
        self.addCleanup(setattr, config, "CONFIG_FILE", config.CONFIG_FILE)
        config.CONFIG_FILE = folder / "config.json"
        law_refs.reset_source_cache()
        self.addCleanup(law_refs.reset_source_cache)


# --------------------------------------------------------------------------- #
#  1. Источник норм — файл промта, который уходит ИИ вложением
# --------------------------------------------------------------------------- #

class SourceFileTests(_PromptConfigMixin, unittest.TestCase):
    """Имена источника, ссылка на вложение и статус — по выбранному промту."""

    def test_default_names_are_the_user_prompt(self):
        self.assertEqual(law_refs.SOURCE_ENC, "Memphis.enc")
        self.assertEqual(law_refs.SOURCE_PDF, "Memphis.pdf")
        self.assertEqual(law_refs.SOURCE_NAME,
                         "приложенный файл законодательной базы")

    def test_names_follow_the_selected_prompt(self):
        """Решение пользователя: источник — выбранный промт, не имя Memphis."""
        self._select_prompt("Папка/Memphis.enc")
        self.assertEqual(law_refs.source_file(), "Memphis.enc")
        self.assertEqual(law_refs.source_pdf(), "Memphis.pdf")
        self._select_prompt("promt 1.44.txt")
        self.assertEqual(law_refs.source_file(), "promt 1.44.txt")
        self.assertEqual(law_refs.source_pdf(), "promt 1.44.pdf")

    def test_names_fall_back_when_no_prompt_is_selected(self):
        self._select_prompt("")
        self.assertEqual(law_refs.source_file(), law_refs.SOURCE_ENC)
        self.assertEqual(law_refs.source_pdf(), law_refs.SOURCE_PDF)

    def test_pdf_name_matches_the_main_window_rules(self):
        """Имя вложения — как в `main.pdf_file_name`, но без импорта PyQt6."""
        namespace = self._main_naming()
        for name in ("Memphis.enc", "promt 1.44.txt", "База v2.bin",
                     'имя<>:"/\\|?*.enc', "a.txt.enc", "  Memphis.PDF  "):
            self._select_prompt(name)
            self.assertEqual(law_refs.source_pdf(),
                             namespace["pdf_file_name"](name), name)

    def _main_naming(self) -> dict:
        tree = ast.parse(_src("main.py"))
        wanted = {"prompt_display_name", "pdf_file_name"}
        body = [node for node in tree.body
                if (isinstance(node, ast.FunctionDef) and node.name in wanted)
                or (isinstance(node, ast.Assign)
                    and any(getattr(target, "id", "") == "_ILLEGAL_FS"
                            for target in node.targets))]
        self.assertEqual(len(body), 3, "правила именования в main.py изменились")
        module = ast.fix_missing_locations(ast.Module(body=body,
                                                      type_ignores=[]))
        namespace = {"re": re}
        exec(compile(module, "<main-naming>", "exec"), namespace)
        return namespace

    def test_note_points_at_the_attachment_and_forbids_invented_numbers(self):
        note = law_refs.law_source_note()
        self.assertTrue(note.startswith("НОРМЫ — В ПРИЛОЖЁННОМ ФАЙЛЕ (этап 1)"),
                        note[:60])
        for mark in (law_refs.source_pdf(), law_refs.source_file(), "папку "
                     "«Промт»", "Регламент подачи обращений", "дословно",
                     "не выдумывай", "акт, статья, часть, пункт", "пункт главы"):
            self.assertIn(mark, note, mark)

    def test_short_note_names_the_attachment(self):
        note = law_refs.law_source_note(short=True)
        self.assertIn(law_refs.source_pdf(), note)
        self.assertIn("дословно из файла", note)
        self.assertIn("номеров вне файла не выдумывай", note)
        self.assertLess(len(note), len(law_refs.law_source_note()))

    def test_note_follows_the_selected_prompt(self):
        self._select_prompt("База форума.enc")
        self.assertIn("База форума.pdf", law_refs.law_source_note())
        self.assertIn("База форума.pdf", law_refs.law_source_note(short=True))
        self.assertIn("База форума.pdf", law_refs.request_basis("form"))
        self.assertIn("База форума.pdf", law_refs.node_basis("video", 2))

    def test_status_describes_the_prompt_file_policy(self):
        status = law_refs.base_status()
        self.assertEqual(status["policy"], "prompt_file")
        self.assertEqual(status["source"], law_refs.source_pdf())
        self.assertEqual(status["encrypted"], law_refs.source_file())
        self.assertEqual(status["acts"], 0)
        self.assertEqual(status["folder"], "")
        self.assertFalse(status["found"])
        self.assertEqual(status["parsed_at"], "")
        self.assertEqual(status["searched"], [])
        self.assertEqual(status["refs"], len(law_refs.LAW_REFS))
        self.assertEqual(status["anchors"], len(law_refs.REQUEST_ANCHORS))
        self.assertIn("selected_prompt", status)

    def test_registry_is_complete(self):
        self.assertEqual(len(law_refs.LAW_REFS), 65)
        self.assertEqual(len(law_refs.REQUEST_ANCHORS), 18)
        self.assertEqual(law_refs.missing_refs(), [])
        self.assertEqual(law_refs.empty_anchors(), [])

    def test_every_ref_is_described(self):
        for key, ref in law_refs.LAW_REFS.items():
            self.assertEqual(ref.key, key, key)
            self.assertGreater(len(ref.meaning), 20, key)
            self.assertTrue(ref.value.strip(), key)
            info = law_refs.explain(key)
            self.assertTrue(info["ok"], key)
            self.assertEqual(info["reason"], "default", key)
            self.assertEqual(info["source"], law_refs.source_pdf(), key)


# --------------------------------------------------------------------------- #
#  2. Клиент базу не разбирает: ни `.enc`, ни PDF, ни папки снимка
# --------------------------------------------------------------------------- #

class NoParsingTests(unittest.TestCase):
    """Решение пользователя: «ничего из него разбирать не нужно»."""

    def test_snapshot_api_is_gone(self):
        for name in GONE_API:
            self.assertFalse(hasattr(law_refs, name), name)

    def test_module_does_not_decrypt_or_parse_anything(self):
        tree = ast.parse(_src("law_refs.py"))
        names = {node.id for node in ast.walk(tree)
                 if isinstance(node, ast.Name)}
        names |= {node.attr for node in ast.walk(tree)
                  if isinstance(node, ast.Attribute)}
        for banned in ("decrypt", "decrypt_data_auto", "decrypt_file",
                       "read_enc", "load_enc", "extract_text", "PdfReader",
                       "QPdfDocument", "load_base", "points_map"):
            self.assertNotIn(banned, names, banned)
        imports = {alias.name.split(".")[0]
                   for node in ast.walk(tree)
                   if isinstance(node, (ast.Import, ast.ImportFrom))
                   for alias in node.names}
        for banned in ("crypto_utils", "secure_store", "decrypt_tool",
                       "pypdf", "PyPDF2", "pdfminer", "fitz", "PyQt6",
                       "py7zr", "main"):
            self.assertNotIn(banned, imports, banned)

    def test_enc_name_is_only_the_default_constant(self):
        """`.enc` в модуле — имя файла по умолчанию, а не путь для чтения."""
        tree = ast.parse(_src("law_refs.py"))
        literals = [node.value for node in ast.walk(tree)
                    if isinstance(node, ast.Constant)
                    and isinstance(node.value, str)]
        enc_literals = {item for item in literals if item.endswith(".enc")}
        self.assertEqual(enc_literals - set(law_refs._SERVICE_EXT),
                         {law_refs.SOURCE_ENC})
        self.assertNotIn("read_bytes", literals)

    def test_release_has_no_snapshot_folder(self):
        self.assertFalse((ROOT / "data" / "law_base").exists())
        self.assertFalse((ROOT / "data" / "law_base").is_symlink())

    def test_only_one_diagnostic_event_is_written(self):
        """Журнал: единственное событие модуля — `law.request.basis`."""
        source = _src("law_refs.py")
        self.assertEqual(source.count("diag.event("), 1)
        self.assertIn('"law.request.basis"', source)

    def test_request_basis_reports_an_unknown_kind(self):
        if law_refs.diag is None:
            self.skipTest("диагностика недоступна")
        with mock.patch.object(law_refs.diag, "event") as event:
            self.assertEqual(law_refs.request_basis("нет такого вида"), "")
        self.assertEqual(event.call_count, 1)
        self.assertEqual(event.call_args.kwargs["reason"], "unknown_kind")
        with mock.patch.object(law_refs.diag, "event") as event:
            self.assertTrue(law_refs.request_basis("form"))
        self.assertEqual(event.call_args.kwargs["reason"], "prompt_file")
        self.assertEqual(event.call_args.kwargs["source"],
                         law_refs.source_pdf())


# --------------------------------------------------------------------------- #
#  3. Реквизиты-умолчания: сверены с базой от 30.11.2026
# --------------------------------------------------------------------------- #

class RefValuesTests(unittest.TestCase):
    """Умолчания печати — те же реквизиты, что в базе форума от 30.11.2026."""

    EXPECTED = {
        "preamble_constitution": "частями 1 и 2 статьи 36 Конституции штата "
                                 "Сан-Андреас",
        "preamble_gov_law": "частями 1, 2 и 6 статьи 8 Закона",
        "preamble_reglament": "главой II Регламента подачи обращений",
        "preamble_charter": "статьёй 10.6 Устава Офиса Генерального Прокурора",
        "deadline_primary": "пункт 1 статьи 10.2 Устава Офиса Генерального "
                            "Прокурора",
        "deadline_primary_by": "пунктом 1 статьи 10.2 Устава",
        "deadline_full": "пункт 2 статьи 10.2 Устава Офиса Генерального "
                         "Прокурора",
        "deadline_full_by": "пунктом 2 статьи 10.2 Устава",
        "deadline_rule_reglament": "пункт 4 главы I Регламента подачи обращений",
        "gov_charter_appeals": "статья 10.6 Устава Офиса Генерального Прокурора",
        "refusal_requirements": "пункт 2 статьи 10.4 Устава",
        "reglament_form": "пункт 2 главы II Регламента подачи обращений",
        "reglament_accept": "пункт 4 главы II Регламента подачи обращений",
        "reglament_amend": "пункт 5 главы II Регламента подачи обращений",
        "reglament_refusal_grounds": "пункт 1 главы III Регламента подачи "
                                     "обращений",
        "reglament_refusal_content": "пункт 3 главы III Регламента подачи "
                                     "обращений",
        "reglament_stop": "пункт 4 главы III Регламента подачи обращений",
        "reglament_final_decision": "пункт 5 главы III Регламента подачи "
                                    "обращений",
        "reglament_appeal": "пункт 6 главы III Регламента подачи обращений",
        "appeal_right": "часть 15 статьи 8 Закона",
        "appeal_deadline_rule": "часть 16 статьи 8 Закона",
        "appeal_deadline_same": "часть 16 той же статьи",
        "appeal_procedure_code": "статья 9 Процессуального кодекса штата "
                                 "Сан-Андреас",
        "final_decision": "пункт 2 статьи 10.2 Устава",
        "refusal_grounds": "пунктом 1 главы III Регламента подачи обращений в "
                           "Офис Генерального прокурора и пунктом 2 статьи "
                           "10.4 Устава",
        "refusal_in_satisfaction": "пункт 5 главы III Регламента подачи "
                                   "обращений",
        "court_transfer": "статья 23 Закона «О деятельности офиса Генерального "
                          "прокурора штата San-Andreas»",
        "gov_law_decisions": "ч. 6 ст. 8 Закона об ОГП",
        "gov_law_appeal_short": "ч. 15 ст. 8 Закона об ОГП",
        "gov_law_measures": "ч. 17 ст. 8 Закона об ОГП",
        "gov_law_reactions": "ст. 9 Закона об ОГП (9.1–9.3)",
        "gov_law_court_case": "ст. 23 Закона об ОГП",
        "gov_law_case": "ст. 33 Закона об ОГП",
        "ethics_penalty": "ст. 28 Этического кодекса",
        "charter_deadline_primary_short": "п. 1 ст. 10.2 Устава ОГП",
        "charter_deadline_full_short": "п. 2 ст. 10.2 Устава ОГП",
        "charter_refusal_short": "п. 2 ст. 10.4 Устава ОГП",
        "reglament_appeal_short": "п. 6 гл. III Регламента подачи обращений",
    }

    def test_known_norms_kept_their_places(self):
        for key, expected in self.EXPECTED.items():
            self.assertTrue(law_refs.law_ref(key).startswith(expected),
                            f"{key}: {law_refs.law_ref(key)!r}")

    def test_deadline_hours_come_from_the_charter(self):
        self.assertEqual(law_refs.law_fact("deadline_primary", "hours"), "24")
        self.assertEqual(law_refs.law_fact("deadline_full", "hours"), "72")
        self.assertEqual(law_refs.law_fact("нет такого", "hours", "0"), "0")

    def test_no_stale_numbers_in_values(self):
        """В печати устаревших номеров нет вовсе."""
        for key, ref in law_refs.LAW_REFS.items():
            for mark in STALE_MARKS:
                self.assertNotIn(mark, ref.value, f"{key}: {mark}")

    def test_meanings_mention_old_numbers_only_as_a_note(self):
        """Смысл нормы может назвать прежний реквизит — только как справку."""
        for key, ref in law_refs.LAW_REFS.items():
            marks = [mark for mark in STALE_MARKS if mark in ref.meaning]
            if marks:
                self.assertRegex(ref.meaning, r"прежн|было|устар", f"{key}: {marks}")

    def test_reglament_is_cited_by_chapter_points_not_articles(self):
        """Регламент переиздан без статей — только пункты глав I–III."""
        for key, ref in law_refs.LAW_REFS.items():
            if "Регламента подачи обращений" not in ref.value:
                continue
            self.assertRegex(ref.value, r"глав\w*\s*(I|II|III)\b|гл\.\s*"
                             r"(I|II|III)\b", key)
            # статья у Регламента появиться не должна; статья Устава ОГП или
            # Закона об ОГП рядом с пунктом главы — законная пара
            # (`refusal_grounds`).
            self.assertNotRegex(ref.value,
                                r"стать\w*\s+[\d.]+\s+Регламента", key)

    def test_short_and_full_forms_agree(self):
        pairs = (("deadline_full", "charter_deadline_full_short", "10.2"),
                 ("deadline_primary", "charter_deadline_primary_short", "10.2"),
                 ("refusal_requirements", "charter_refusal_short", "10.4"),
                 ("appeal_right", "gov_law_appeal_short", "15"),
                 ("appeal_procedure_code", "procedure_appeal_short", "9"),
                 ("reglament_appeal", "reglament_appeal_short", "III"))
        for full, short, number in pairs:
            self.assertIn(number, law_refs.law_ref(full), full)
            self.assertIn(number, law_refs.law_ref(short), short)
            self.assertLess(len(law_refs.law_ref(short)),
                            len(law_refs.law_ref(full)), short)

    def test_preamble_basis_is_three_lines(self):
        lines = law_refs.preamble_basis()
        self.assertEqual(len(lines), 3)
        self.assertIn("частями 1 и 2 статьи 36 Конституции", lines[0])
        self.assertIn("частями 1, 2 и 6 статьи 8 Закона", lines[1])
        self.assertIn("главой II Регламента подачи обращений", lines[2])
        self.assertIn("статьёй 10.6 Устава Офиса Генерального Прокурора",
                      lines[2])

    def test_unknown_key_is_reported_not_invented(self):
        self.assertEqual(law_refs.law_ref("нет такого ключа"), "")
        info = law_refs.explain("нет такого ключа")
        self.assertFalse(info["ok"])
        self.assertEqual(info["reason"], "unknown_key")
        self.assertEqual(info["source"], law_refs.source_pdf())


# --------------------------------------------------------------------------- #
#  4. Смысловые якоря заявок: ЧТО найти в файле, без номеров норм
# --------------------------------------------------------------------------- #

class AnchorTests(unittest.TestCase):
    """Якорь живёт и после двоеточия, и как самостоятельное предложение."""

    def _kinds_used_in_code(self) -> set:
        kinds = set()
        for name in ("gov_case.py", "ogp_chain.py", "ogp_appeal.py",
                     "postanovlenie_prokuror_data.py"):
            source = _src(name)
            kinds |= set(re.findall(r'request_(?:basis|anchor)\(\s*"([a-z_]+)"',
                                    source))
            kinds |= set(re.findall(r'"basis_kind":\s*"([a-z_]+)"', source))
        kinds |= {value for value in law_refs.NODE_ANCHORS.values() if value}
        kinds.add("notice")            # этап 3: уведомление заявителя
        return kinds

    def test_every_kind_used_by_code_has_an_anchor(self):
        missing = self._kinds_used_in_code() - set(law_refs.REQUEST_ANCHORS)
        self.assertEqual(missing, set(), sorted(missing))

    def test_every_anchor_is_used_by_the_product(self):
        unused = set(law_refs.REQUEST_ANCHORS) - self._kinds_used_in_code()
        self.assertEqual(unused, set(), sorted(unused))

    def test_anchors_carry_no_numbers(self):
        for kind, anchor in law_refs.REQUEST_ANCHORS.items():
            self.assertFalse(re.search(r"\d", anchor), f"{kind}: {anchor}")
            self.assertIsNone(SHORT_REQUISITE.search(anchor), kind)
            for mark in STALE_MARKS:
                self.assertNotIn(mark, anchor, f"{kind}: {mark}")

    def test_anchor_reads_alike_after_a_colon_and_as_a_sentence(self):
        anchor = law_refs.request_anchor("form")
        self.assertTrue(anchor)
        self.assertEqual(anchor[0], anchor[0].lower(),
                         "якорь должен быть нейтральной фразой")
        self.assertFalse(anchor.endswith("."), anchor)
        self.assertEqual(law_refs.capitalize(anchor),
                         anchor[:1].upper() + anchor[1:])
        self.assertEqual(law_refs.capitalize(""), "")

    def test_request_basis_names_the_source_and_the_rule(self):
        text = law_refs.request_basis("refuse")
        self.assertTrue(text.startswith(law_refs.capitalize(
            law_refs.request_anchor("refuse"))), text[:80])
        self.assertIn("Источник — " + law_refs.SOURCE_NAME, text)
        self.assertIn(law_refs.source_pdf(), text)
        self.assertIn(law_refs.source_file(), text)
        self.assertIn("назови дословно из файла", text)
        self.assertTrue(text.endswith("."), text[-40:])
        self.assertIsNone(SHORT_REQUISITE.search(text), text)

    def test_unknown_kind_gives_an_empty_string(self):
        self.assertEqual(law_refs.request_anchor("нет такого вида"), "")
        self.assertEqual(law_refs.request_basis("нет такого вида"), "")

    def test_node_anchor_covers_every_step_kind(self):
        for kind in ogp_chain.STEP_KINDS:
            self.assertIn(kind, law_refs.NODE_ANCHORS, kind)
        self.assertEqual(law_refs.node_basis("video", 2).split(".")[0],
                         "Найди в базе: " + law_refs.request_anchor("video"))
        self.assertIn(law_refs.request_anchor("case_open"),
                      law_refs.node_basis("case", 2))
        self.assertIn(law_refs.request_anchor("summon"),
                      law_refs.node_basis("interrogation", 2))
        self.assertIn(law_refs.request_anchor("sanctions"),
                      law_refs.node_basis("penalty", 2))

    def test_node_basis_for_stages_one_and_three(self):
        primary = law_refs.node_basis("", 1)
        final = law_refs.node_basis("", 3)
        self.assertIn(law_refs.request_anchor("intake"), primary)
        self.assertIn(law_refs.request_anchor("merits"), final)
        self.assertIn(law_refs.request_anchor("notice"), final)
        for text in (primary, final, law_refs.node_basis("amend", 2)):
            self.assertTrue(text[0].isupper(), text[:40])
            self.assertTrue(text.endswith("."), text[-40:])
            self.assertIn(law_refs.source_pdf(), text)
            self.assertIsNone(SHORT_REQUISITE.search(text), text)


# --------------------------------------------------------------------------- #
#  5. Печать документа (этап 1 внедрения)
# --------------------------------------------------------------------------- #

class PreamblePrintTests(unittest.TestCase):
    """Вводная часть: решение пользователя `both_parts` и действующие акты."""

    def setUp(self):
        self.doc = _document("О принятии обращения к собственному производству")

    def test_constitution_is_cited_by_both_parts(self):
        self.assertIn("частями 1 и 2 статьи 36 Конституции штата Сан-Андреас",
                      self.doc.preamble())

    def test_gov_law_is_cited_by_parts_one_two_and_six(self):
        self.assertIn("частями 1, 2 и 6 статьи 8 Закона", self.doc.preamble())

    def test_reglament_is_cited_by_chapter_and_charter_by_article(self):
        text = self.doc.preamble()
        self.assertIn("главой II Регламента подачи обращений", text)
        self.assertIn("статьёй 10.6 Устава Офиса Генерального Прокурора", text)

    def test_no_stale_numbers_in_the_preamble(self):
        for mark in STALE_MARKS:
            self.assertNotIn(mark, self.doc.preamble())

    def test_preamble_is_built_from_the_registry(self):
        lines = law_refs.preamble_basis()
        text = self.doc.preamble()
        for line in lines:
            self.assertIn(line, text, line[:60])

    def test_custom_basis_still_wins(self):
        """Реквизиты, которые назвал ИИ, важнее умолчания клиента."""
        self.doc.preamble_basis = "частью 2 статьи 36 Конституции"
        text = self.doc.preamble()
        self.assertIn("частью 2 статьи 36 Конституции", text)
        self.assertNotIn("частями 1 и 2 статьи 36", text)


class AppealPointPrintTests(unittest.TestCase):
    """Пункт об обжаловании: кому, сроки и порядок — действующие реквизиты."""

    def setUp(self):
        self.point = _document(
            "О принятии обращения к собственному производству").appeal_point()

    def test_names_whom_to_appeal_to(self):
        self.assertIn("часть 15 статьи 8 Закона", self.point)
        self.assertIn("вышестоящему прокурору либо в суд", self.point)

    def test_names_the_deadline_rule(self):
        self.assertIn("часть 16 той же статьи", self.point)
        self.assertIn("статья 9 Процессуального кодекса штата Сан-Андреас",
                      self.point)

    def test_names_the_reglament_point(self):
        self.assertIn("пункт 6 главы III Регламента подачи обращений",
                      self.point)

    def test_invented_deadline_in_hours_is_gone(self):
        self.assertNotIn("72 часа", self.point)
        self.assertNotIn("не превышающий", self.point)
        for mark in STALE_MARKS:
            self.assertNotIn(mark, self.point)

    def test_refusal_point_does_not_repeat_the_subject(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению")
        points = doc.decision_points()
        appeal = [point for point in points if "обжаловано" in point]
        self.assertEqual(len(appeal), 1, points)
        self.assertEqual(appeal[0].count("Настоящее постановление"), 1,
                         appeal[0])
        self.assertIn("вступает в законную силу с момента подписания и "
                      "публикации и может быть обжаловано", appeal[0])


class DecisionPointsPrintTests(unittest.TestCase):
    """Резолюция: сроки, основания, отказ в удовлетворении, передача в суд."""

    def test_deadline_point_cites_the_charter_and_the_reglament(self):
        doc = _document("О принятии обращения к собственному производству")
        point = [item for item in doc.decision_points()
                 if "рассмотрение обращения в срок" in item][0]
        self.assertIn("не превышающий 72 часов", point)
        self.assertIn("пунктом 2 статьи 10.2 Устава Офиса Генерального "
                      "Прокурора", point)
        self.assertIn("пунктом 4 главы I Регламента подачи обращений", point)

    def test_refusal_grounds_are_the_current_ones(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению")
        point = [item for item in doc.decision_points()
                 if item.startswith("Основание отказа")][0]
        self.assertIn("пунктом 1 главы III Регламента подачи обращений", point)
        self.assertIn("пунктом 2 статьи 10.4 Устава Офиса Генерального "
                      "Прокурора", point)

    def test_refusal_in_satisfaction_cites_the_final_decision_point(self):
        doc = _document("Об отказе в удовлетворении обращения")
        point = doc.decision_points()[0]
        self.assertIn("недостаточности представленных доказательств", point)
        self.assertIn("пункт 5 главы III Регламента подачи обращений", point)
        self.assertNotIn("пункт «б» части 1 статьи 23", point)

    def test_court_transfer_cites_the_gov_law(self):
        doc = _document("О передаче материалов обращения в суд")
        point = doc.decision_points()[0]
        self.assertIn("статья 23 Закона «О деятельности офиса Генерального "
                      "прокурора штата San-Andreas»", point)
        self.assertNotIn("пункт «в» части 1 статьи 23", point)

    def test_no_stale_numbers_in_any_resolution(self):
        for doc_type in gdata.GOV_DOC_TYPES:
            text = " ".join(_document(doc_type).decision_points())
            for mark in STALE_MARKS:
                self.assertNotIn(mark, text, f"{doc_type}: {mark}")


# --------------------------------------------------------------------------- #
#  6. Самопроверка документа (этап 3 внедрения)
# --------------------------------------------------------------------------- #

class CheckDocumentTests(unittest.TestCase):
    """Замечание требует норму и подсказывает, где её взять — во вложении."""

    def test_deadline_over_the_limit_is_flagged_with_the_charter(self):
        doc = _document("О принятии обращения к собственному производству",
                        points=["Рассмотреть обращение в срок, не превышающий "
                                "120 часов."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("120", issues)
        self.assertIn("пункт 1 статьи 10.2", issues)
        self.assertIn("пункт 2 статьи 10.2", issues)
        self.assertIn(law_refs.source_pdf(), issues)
        self.assertNotIn("ст. 12", issues)

    def test_refusal_without_grounds_is_flagged_with_the_reglament_point(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения.",
                                "Настоящее постановление может быть "
                                "обжаловано."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("пунктом 1 главы III Регламента", issues)
        self.assertIn("статьи 10.4 Устава", issues)
        self.assertIn("из законодательной базы", issues)
        self.assertIn("точные реквизиты — во вложении", issues)
        self.assertNotIn("статьи 16", issues)
        self.assertNotIn("действующей баз", issues)

    def test_reglament_reference_counts_as_a_ground(self):
        """Пункт главы Регламента — достаточная ссылка на норму (v74)."""
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения.",
                                "Может быть обжаловано вышестоящему прокурору "
                                "(пункт 6 главы III Регламента подачи "
                                "обращений)."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertNotIn("должно содержать конкретное основание", issues)

    def test_missing_appeal_is_flagged_with_the_current_norms(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("часть 15 статьи 8", issues)
        self.assertIn("статья 9 Процессуального кодекса", issues)
        self.assertIn("пункт 6 главы III Регламента", issues)
        self.assertIn(law_refs.source_pdf(), issues)

    def test_appeal_without_a_norm_is_flagged(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения.",
                                "Настоящее постановление может быть обжаловано "
                                "в течение трёх дней."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("без правовой нормы", issues)
        self.assertIn("часть 15 статьи 8", issues)
        self.assertIn("из приложенной базы", issues)
        self.assertNotIn("27–28", issues)

    def test_norm_marks_accept_the_recovered_numbering(self):
        """Нормой считается и пункт главы, и статья — как её назвал ИИ."""
        for requisit in ("пункт 6 главы III Регламента подачи обращений",
                         "часть 15 статьи 8 Закона об ОГП",
                         "ст. 9 Процессуального кодекса",
                         "п. 2 ст. 10.4 Устава ОГП"):
            doc = _document("Об отказе в принятии обращения к рассмотрению",
                            points=["Отказать в принятии обращения.",
                                    "Настоящее постановление может быть "
                                    f"обжаловано вышестоящему прокурору "
                                    f"({requisit})."])
            issues = " ".join(gdata.check_gov_document(doc))
            self.assertNotIn("без правовой нормы", issues, requisit)

    def test_clean_documents_pass(self):
        for doc_type in gdata.GOV_DOC_TYPES:
            doc = _document(doc_type)
            doc.doc_stage = gdata.gov_stage(doc_type)
            if doc.is_final():
                doc.violation_clause = "статья 28 Этического кодекса"
            self.assertEqual(list(gdata.check_gov_document(doc)), [], doc_type)

    def test_final_stage_needs_a_decision_on_the_merits(self):
        doc = _document("О привлечении к административной ответственности",
                        points=["Принять к рассмотрению обращение Arkasha "
                                "Zelenov."],
                        violation_clause="статья 28 Этического кодекса")
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("итоговое", issues.lower())
        self.assertIn("пункт 5 главы III Регламента", issues)
        self.assertIn("пункт 2 статьи 10.2", issues)


# --------------------------------------------------------------------------- #
#  7. Заявки в чат (этап 2 внедрения)
# --------------------------------------------------------------------------- #

class StageGuideTests(_PromptConfigMixin, unittest.TestCase):
    """Памятки этапов: смысл нормы + ссылка на вложение, номеров нет."""

    def test_primary_guide_sends_the_ai_to_the_file(self):
        text = gdata.gov_stage_guide(gdata.GOV_STAGE_PRIMARY)
        self.assertTrue(text.startswith("ЭТАП 1 — ПЕРВИЧНОЕ РЕШЕНИЕ"), text[:60])
        for anchor in ("intake", "decisions", "appeal"):
            self.assertIn(law_refs.request_anchor(anchor), text, anchor)
        self.assertIn(law_refs.source_pdf(), text)
        self.assertIn("дословно из файла", text)

    def test_final_guide_sends_the_ai_to_the_file(self):
        text = gdata.gov_stage_guide(gdata.GOV_STAGE_FINAL)
        self.assertTrue(text.startswith("ЭТАП 2 — ИТОГОВОЕ РЕШЕНИЕ"), text[:60])
        for anchor in ("merits", "sanctions", "court_case", "demand"):
            self.assertIn(law_refs.request_anchor(anchor), text, anchor)
        self.assertIn(law_refs.source_pdf(), text)
        self.assertIn("номеров вне файла не выдумывай", text)

    def test_guides_forbid_invented_numbers(self):
        for stage in (gdata.GOV_STAGE_PRIMARY, gdata.GOV_STAGE_FINAL):
            text = gdata.gov_stage_guide(stage)
            self.assertIn("выдумывай", text, stage)
            self.assertIsNone(SHORT_REQUISITE.search(text), stage)
            for mark in STALE_MARKS:
                self.assertNotIn(mark, text, f"{stage}: {mark}")

    def test_guides_keep_the_stage_rules(self):
        primary = gdata.gov_stage_guide(gdata.GOV_STAGE_PRIMARY)
        final = gdata.gov_stage_guide(gdata.GOV_STAGE_FINAL)
        self.assertIn("ровно четыре решения", primary)
        self.assertIn("санкцию не назначай", primary)
        self.assertIn("Определит ИИ по обстоятельствам", primary)
        self.assertIn("выбери одну санкцию", final)
        self.assertIn("Доказательства, которых нет в материалах, не выдумывай",
                      final)

    def test_guide_is_rebuilt_when_the_prompt_changes(self):
        """Смена промта в сеансе: заявка ссылается на новое вложение."""
        self.assertEqual(gdata.GOV_STAGE_GUIDE,
                         {stage: gdata.gov_stage_guide(stage)
                          for stage in gdata.GOV_STAGE_GUIDE})
        self._select_prompt("База форума.enc")
        for stage in (gdata.GOV_STAGE_PRIMARY, gdata.GOV_STAGE_FINAL):
            self.assertIn("База форума.pdf", gdata.gov_stage_guide(stage))

    def test_stage_titles_keep_deadlines_without_requisites(self):
        primary = gdata.GOV_STAGE_TITLES[gdata.GOV_STAGE_PRIMARY]
        final = gdata.GOV_STAGE_TITLES[gdata.GOV_STAGE_FINAL]
        self.assertEqual(primary, "1. Первичное решение по обращению (до 24 "
                                  "часов)")
        self.assertEqual(final, "2. Итоговое решение по существу — санкция (до "
                                "72 часов)")
        for text in (primary, final):
            self.assertNotIn("Регламента", text)
            self.assertNotIn("Устава", text)
            self.assertIsNone(SHORT_REQUISITE.search(text), text)

    def test_short_labels_still_fit_the_form(self):
        for stage, label in gdata.GOV_STAGE_SHORT.items():
            self.assertLessEqual(len(label), 46, f"{stage}: {label}")


class IntakeRequestTests(_PromptConfigMixin, unittest.TestCase):
    """Заявка проверки обращения: ссылка на файл и защита от самопрочтения."""

    def setUp(self):
        case = gov_case.GovCase(number="1", appeal_raw="Обращение гражданина.")
        self.text = gov_case.intake_request(case, "Jonathan Raine")

    def test_request_points_at_the_attachment(self):
        self.assertIn(law_refs.law_source_note(), self.text)
        self.assertIn("Найти в нём: " + law_refs.request_anchor("intake_short"),
                      self.text)
        self.assertIn(law_refs.source_pdf(), self.text)
        self.assertIn(law_refs.source_file(), self.text)

    def test_request_lists_what_to_find_not_the_numbers(self):
        self.assertIn("форма обращения и обязательные сведения", self.text)
        self.assertIn("четыре решения по обращению", self.text)
        self.assertIn("основания отказа", self.text)
        self.assertIn("порядок и сроки обжалования", self.text)
        self.assertIsNone(SHORT_REQUISITE.search(
            [line for line in self.text.splitlines()
             if line.startswith("НОРМЫ")][0]))

    def test_request_still_demands_a_number_from_the_ai(self):
        """Номер нормы требует ИИ — из файла, а не печатает клиент."""
        self.assertIn("НОМЕР конкретной нормы", self.text)
        self.assertIn("называй её реквизиты дословно", self.text)

    def test_request_has_no_stale_numbers(self):
        for mark in STALE_MARKS:
            self.assertNotIn(mark, self.text, mark)

    def test_request_is_still_recognised_as_our_own(self):
        self.assertTrue(pdata.is_own_request(self.text))

    def test_request_is_not_parsed_as_an_answer(self):
        self.assertFalse(gdata.parse_intake_answer(self.text)["ok"])
        self.assertFalse(gdata.has_intake_block(self.text))

    def test_request_fits_the_length_limit(self):
        limit = pdata._INTAKE_REQUEST_LIMIT
        self.assertEqual(limit, 6000)
        # Пин переписан в v88 (`flat_chain`, пункт 2 блока промта 1.53):
        # шапка заявки стала «(ШАГ 1)» вместо «(ЭТАП 1)» (−1 знак), а образец
        # строки варианта цепочки несёт вид деятельности и «ЗАЧЕМ:» — строки
        # длиннее, 4828 → 4919.
        self.assertEqual(len(self.text), 4919,
                         "длина заявки пинится в ИСПРАВЛЕНИЯ_v74.md")
        self.assertLessEqual(len(self.text), limit)

    def test_answer_with_a_state_line_is_not_our_request(self):
        """Защита v74: длинный текст со строкой состояния — это ответ ИИ."""
        answer = self.text + "\n===ПРОВЕРКА ОБРАЩЕНИЯ===\nСостояние: Отказано\n"
        self.assertFalse(pdata.is_own_request(answer))

    def test_norm_block_is_one_line_with_a_menu_marker(self):
        lines = [line for line in self.text.splitlines()
                 if line.startswith("НОРМЫ — В ПРИЛОЖЁННОМ ФАЙЛЕ")]
        self.assertEqual(len(lines), 1)
        self.assertTrue(gdata._is_state_menu(lines[0]),
                        "строку должен отсекать фильтр описаний формата")

    def test_request_names_the_selected_prompt(self):
        self._select_prompt("База форума.enc")
        case = gov_case.GovCase(number="1", appeal_raw="Обращение гражданина.")
        text = gov_case.intake_request(case, "Jonathan Raine")
        self.assertIn("База форума.pdf", text)
        self.assertTrue(pdata.is_own_request(text))


class NodeRequestTests(_PromptConfigMixin, unittest.TestCase):
    """Заявки узлов этапа 2 тоже ссылаются на файл базы."""

    def _case(self) -> gov_case.GovCase:
        case = gov_case.GovCase(number="1", appeal_raw="Обращение гражданина.")
        case.work_plan = [{"n": 1, "title": "Об истребовании видеофиксации",
                           "kind": "video", "why": "нужна запись"}]
        return case

    def test_stage_one_node_carries_the_intake_anchor(self):
        text = gov_case.node_document_request(self._case(), "1",
                                              "Jonathan Raine")
        self.assertIn(law_refs.node_basis("", 1), text)
        self.assertIn(law_refs.request_anchor("intake"), text)
        self.assertIn(law_refs.source_pdf(), text)

    def test_step_node_carries_the_step_anchor(self):
        text = gov_case.node_document_request(self._case(), "2.1",
                                              "Jonathan Raine")
        self.assertIn(law_refs.request_anchor("video"), text)
        self.assertIn(law_refs.source_pdf(), text)

    def test_close_node_carries_merits_and_notice(self):
        text = gov_case.node_document_request(self._case(), "3",
                                              "Jonathan Raine")
        self.assertIn(law_refs.request_anchor("merits"), text)
        self.assertIn(law_refs.request_anchor("notice"), text)

    def test_node_requests_are_still_our_own(self):
        for kind in ("1", "2.1", "3"):
            text = gov_case.node_document_request(self._case(), kind,
                                                  "Jonathan Raine")
            self.assertTrue(pdata.is_own_request(text), kind)
            self.assertFalse(pdata._has_document_body(text), kind)
            for mark in STALE_MARKS:
                self.assertNotIn(mark, text, f"{kind}: {mark}")


class ChainAndFormRequestTests(unittest.TestCase):
    """Исходы цепочки и форма обращения — тоже со ссылкой на файл."""

    def test_every_outcome_has_an_anchor_kind(self):
        for outcome, data in ogp_chain.OUTCOMES.items():
            self.assertIn("basis_kind", data, outcome)
            self.assertIn(data["basis_kind"], law_refs.REQUEST_ANCHORS, outcome)
            self.assertTrue(ogp_chain.outcome_basis(outcome).strip(), outcome)

    def test_outcome_bases_send_the_ai_to_the_file(self):
        expected = {
            ogp_chain.OUTCOME_ACCEPT: "accept",
            ogp_chain.OUTCOME_REFUSE: "refuse",
            ogp_chain.OUTCOME_REDIRECT: "redirect",
            ogp_chain.OUTCOME_STOP: "stop",
            ogp_chain.OUTCOME_DEFECTS: "defects",
        }
        for outcome, kind in expected.items():
            text = ogp_chain.outcome_basis(outcome)
            self.assertIn(law_refs.capitalize(law_refs.request_anchor(kind)),
                          text, outcome)
            self.assertIn(law_refs.source_pdf(), text, outcome)
            self.assertIn("назови дословно из файла", text, outcome)

    def test_outcome_bases_have_no_stale_numbers(self):
        for outcome in ogp_chain.OUTCOME_ORDER:
            text = ogp_chain.outcome_basis(outcome)
            self.assertIsNone(SHORT_REQUISITE.search(text), outcome)
            for mark in STALE_MARKS:
                self.assertNotIn(mark, text, f"{outcome}: {mark}")

    def test_unknown_outcome_gives_an_empty_basis(self):
        self.assertEqual(ogp_chain.outcome_basis("нет такого исхода"), "")

    def test_appeal_form_header_points_at_the_file(self):
        header = ogp_appeal._header()
        self.assertIn("ОБРАЩЕНИЕ В ОФИС ГЕНЕРАЛЬНОГО ПРОКУРОРА", header)
        self.assertIn(law_refs.capitalize(law_refs.request_anchor("form")),
                      header)
        self.assertIn(law_refs.source_pdf(), header)
        self.assertIn("дословно из файла", header)
        self.assertNotIn("..", header)
        self.assertIsNone(SHORT_REQUISITE.search(header), header)
        for mark in STALE_MARKS:
            self.assertNotIn(mark, header, mark)

    def test_appeal_request_carries_the_header_and_the_markers(self):
        text = ogp_appeal.build_request({"applicant_name": "Arkasha Zelenov"},
                                        subject="Жалоба")
        self.assertTrue(text.startswith(ogp_appeal._header().splitlines()[0]))
        self.assertIn(law_refs.source_pdf(), text)
        self.assertIn(ogp_appeal.APPEAL_START, text)
        self.assertIn(ogp_appeal.APPEAL_END, text)

    def test_stage_one_hint_has_no_stale_article(self):
        hint = ogp_stages.STAGE1_HINTS[ogp_stages.STATE_REFUSE]
        self.assertIn("Закону об ОГП", hint)
        self.assertIn("с номером нормы", hint)
        self.assertIsNone(SHORT_REQUISITE.search(hint), hint)
        for mark in STALE_MARKS:
            self.assertNotIn(mark, hint, mark)


# --------------------------------------------------------------------------- #
#  8. Папка выпуска: снимка базы нет ни в ней, ни в git, ни в архиве
# --------------------------------------------------------------------------- #

class ReleaseFolderTests(unittest.TestCase):
    """Единственный носитель базы — `Memphis.enc` в папке «Промт»."""

    def test_snapshot_folder_is_ignored_by_git(self):
        ignore = (REPO / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("**/data/law_base/", ignore)
        local = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("data/law_base/", local)

    def test_build_script_does_not_carry_the_snapshot(self):
        for name in ("build_nuitka_standalone.ps1", "СБОРКА_NUITKA.txt"):
            self.assertNotIn("law_base", _src(name), name)
        self.assertIn('"--include-data-dir=data=data"',
                      _src("build_nuitka_standalone.ps1"))

    def test_archive_does_not_carry_the_snapshot(self):
        archive = ROOT / "TestLegalUniversal_v75_полная_версия.tar.gz"
        if not archive.is_file():
            self.skipTest("архив версии ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        self.assertTrue(names)
        self.assertFalse(any("law_base" in name for name in names),
                         "снимок базы не должен попадать в архив")
        self.assertTrue(any(name.endswith("law_refs.py") for name in names))

    def test_data_folder_keeps_fonts_without_the_charter_snapshot(self):
        """v78: снимка устава в `data/` больше нет — шрифты и гербы на месте.

        В v74 этот тест требовал, чтобы `data/reestr/` оставалась нетронутой.
        Решение пользователя по выгрузке «Постановление_78.7z» отменило то
        положение: «Удали data/reestr, устав есть в .pdf файле как для LSPD так
        и для LSCSD». Уставы ведомств лежат в слое 3 файла базы
        (`Memphis.enc` → `Memphis.pdf`), который прикладывается к заявке, —
        ровно там же, где и вся остальная база (решение v74). Поэтому снимок
        устава удалён, `default_regulation_path` возвращает `None`, а клиент
        базу по-прежнему не разбирает.
        """
        self.assertFalse((ROOT / "data" / "reestr").exists())
        self.assertIsNone(pdata.default_regulation_path(ROOT / "data"))
        self.assertTrue((ROOT / "data" / "fonts").is_dir())
        for asset in ("gerb_lscsd.png", "stamp_lscsd.png",
                      "gerb_lspd.png", "stamp_lspd.png"):
            self.assertTrue((ROOT / "data" / asset).is_file(), asset)

    def test_docs_describe_the_file_not_the_snapshot(self):
        readme = _src("README.md")
        self.assertIn("Memphis.enc", readme)
        self.assertIn("Memphis.pdf", readme)
        self.assertIn("selected_prompt", readme)
        self.assertNotIn("Куда класть снимок базы", readme)
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v74.md").read_text(encoding="utf-8")
        for mark in ("Memphis.enc", "Memphis.pdf", "selected_prompt",
                     "request_anchor", "node_basis", "data/law_base"):
            self.assertIn(mark, notes, mark)
        questions = (REPO / "ВОПРОСЫ_актуальность_законодательной_базы.md"
                     ).read_text(encoding="utf-8")
        self.assertIn("Memphis.enc", questions)
        self.assertIn("выбранный промт", questions)


# --------------------------------------------------------------------------- #
#  9. Отметки выпуска в ЭТОЙ папке: 2.35.0 / `universal-embedded-v79`
# --------------------------------------------------------------------------- #

class ReleaseV74Tests(unittest.TestCase):
    """Папка несёт выпуск 2.35.0; отметки и docs v74 сохранены."""

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src("config.py"))
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_readme_documents_v74_first(self):
        readme = _src("README.md")
        self.assertIn("**v74**", readme)
        self.assertLess(readme.index("**v74**"), readme.index("**v73**"))
        self.assertIn("law_refs", readme)
        self.assertIn("TestLegalUniversal_v74_полная_версия.tar.gz", readme)

    def test_changelog_describes_the_release(self):
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v74.md").read_text(encoding="utf-8")
        for mark in ("2.30.0", "law_refs", "Memphis.enc", "Memphis.pdf",
                     "пункт 6 главы III", "статьи 10.2 Устава",
                     "частями 1 и 2 статьи 36", f"Ran {TOTAL_TESTS}",
                     "Законодательная база.7z"):
            self.assertIn(mark, notes, mark)

    def test_previous_release_notes_are_untouched(self):
        old = (ROOT / "ИСПРАВЛЕНИЯ_v73.md").read_text(encoding="utf-8")
        self.assertIn("2.29.0", old)
        self.assertIn("TestLegalUniversal_v73/", old)

    def test_prompt_is_untouched(self):
        prompts = REPO / "Для новой версии" / "Текущий промт"
        self.assertIn("promt 1.44.txt", _src("README.md"))
        text = (prompts / "promt 1.44.txt").read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.44.", text)

    def test_previous_releases_have_no_v74_changes(self):
        for name in ("TestLegalUniversal_v73", "TestLegalUniversal_v72"):
            folder = REPO / name
            self.assertTrue(folder.is_dir(), name)
            self.assertFalse((folder / "law_refs.py").exists(), name)


# --------------------------------------------------------------------------- #
#  10. Промт 1.45: три слоя файла промта и статус примеров в инструкции
# --------------------------------------------------------------------------- #

PROMPTS = REPO / "Для новой версии" / "Текущий промт"

#: Пометка, которая обязана стоять в каждой строке инструкции, называющей
#: номер прежней редакции Регламента. Сами номера оставлены как примеры
#: формата (решение пользователя), но без пометки ИИ печатал номер, которого
#: в действующем файле нет, — так v73 печатал «статьями 11–14» и «статьи 27–28».
STALE_EXAMPLE_MARK = re.compile(
    r"пример\w* прежней редакции|базе файла|базы файла|действующим Регламентом")


class Prompt145Tests(unittest.TestCase):
    """Инструкция 1.45: источник норм — файл, а примеры в ней задают формат.

    Файл промта собирает скрипт пользователя из трёх слоёв: 1 — инструкция
    (`promt 1.XX.txt`), 2 — правила проекта (раздел «ОБЩИЕ ПРАВИЛА»),
    3 — законодательная база (раздел «ЗАКОНОДАТЕЛЬНАЯ БАЗА»). Слои 2 и 3
    динамические: их обновляют игроки, а слой 1 может не меняться месяцами,
    поэтому инструкция обязана быть универсальной — любой названный в ней
    реквизит есть пример формата, а источник нормы и её формат — слой 3 (по
    вопросам правил проекта — слой 2). Прямая речь пользователя: «приоритет
    формата всегда за 3 и 2 слоем, если формат примера инструкции отличается
    от формата 3 и 2 слоя, действовать в рамках формата 3 и 2 слоя».
    """

    @classmethod
    def setUpClass(cls):
        cls.new = (PROMPTS / "promt 1.45.txt").read_text(encoding="utf-8")
        cls.old = (PROMPTS / "promt 1.44.txt").read_text(encoding="utf-8")

    def test_new_prompt_is_a_separate_file(self):
        """1.44 не правится: новая редакция инструкции — отдельный файл."""
        self.assertTrue((PROMPTS / "promt 1.45.txt").is_file())
        self.assertIn("Версия промта: 1.45.", self.new)
        self.assertIn("Версия промта: 1.44.", self.old)
        self.assertNotIn("Версия промта: 1.45.", self.old)
        self.assertNotIn("СТРУКТУРА ФАЙЛА: ТРИ СЛОЯ", self.old)
        self.assertNotIn("пример прежней редакции", self.old)

    def test_new_prompt_describes_the_three_layers(self):
        for mark in ("СТРУКТУРА ФАЙЛА: ТРИ СЛОЯ", "СЛОЙ 1", "СЛОЙ 2",
                     "СЛОЙ 3", "«ОБЩИЕ ПРАВИЛА»", "«ЗАКОНОДАТЕЛЬНАЯ БАЗА»",
                     "ДИНАМИЧЕСКИЕ ДАННЫЕ", "СТАТИЧЕСКАЯ ИНСТРУКЦИЯ"):
            self.assertIn(mark, self.new, mark)

    def test_new_prompt_sets_both_priorities(self):
        for mark in ("ПРИОРИТЕТ ПО СУЩЕСТВУ", "ПРИОРИТЕТ ПО ФОРМАТУ",
                     "ПРИМЕР ФОРМАТА, а не источник нормы",
                     "действуй В ФОРМАТЕ СЛОЯ 3/2"):
            self.assertIn(mark, self.new, mark)

    def test_stale_numbers_are_kept_but_marked(self):
        for mark in ("статья 12 Регламента", "статья 23 Регламента",
                     "статья 16 Регламента", "статьи 27–28 Регламента",
                     "статей 5, 7, 14, 16, 18, 25", "статья 19"):
            self.assertIn(mark, self.new, mark)
        for line in self.new.split("\n"):
            if "Регламент" in line and re.search(r"стать\w*\s+[\d–-]", line):
                self.assertRegex(line, STALE_EXAMPLE_MARK, line[:90])

    def test_service_lines_of_the_answer_are_untouched(self):
        """Формат ответа — контракт с парсерами клиента, его не меняли."""
        for mark in ("===ПРОВЕРКА ОБРАЩЕНИЯ===", "Состояние:", "Основание:",
                     "Вид решения:", "Что проверить:", "===КОНЕЦ ПРОВЕРКИ===",
                     "===КОНЕЦ ОТВЕТА==="):
            self.assertEqual(self.old.count(mark), self.new.count(mark), mark)

    def test_basis_line_follows_the_format_of_the_file(self):
        self.assertIn("Основание: реквизит нормы из базы файла", self.new)
        self.assertIn("глава и пункт", self.new)
        self.assertNotIn("Основание: статья, часть и пункт Регламента",
                         self.new)

    def test_structure_grew_only_by_the_new_point(self):
        old_lines, new_lines = self.old.split("\n"), self.new.split("\n")
        self.assertEqual(len(new_lines) - len(old_lines), 8)
        head = re.compile(r"^\[(\d+)\.", re.M)
        self.assertEqual(head.findall(self.old), head.findall(self.new))

    def test_appeal_deadline_is_taken_from_the_file(self):
        """Срок обжалования задаёт процессуальный кодекс, а не пример 72 часа."""
        line = [one for one in self.new.split("\n")
                if one.startswith("5) ОБЖАЛОВАНИЕ")][0]
        self.assertIn("срок из базы файла", line)
        self.assertIn("процессуальный кодекс", line)

    def test_client_note_explains_the_instruction_lag(self):
        note = law_refs.law_source_note()
        for mark in ("Файл собран из трёх слоёв", "примеры формата",
                     "в её формате"):
            self.assertIn(mark, note, mark)
        self.assertNotIn("примеры формата", law_refs.law_source_note(True))

    def test_client_docstring_documents_the_layers(self):
        src = _src("law_refs.py")
        for mark in ("Три слоя файла промта", "«ОБЩИЕ ПРАВИЛА»",
                     "«ЗАКОНОДАТЕЛЬНАЯ БАЗА»", "84 461", "19 актов",
                     "52 акта", "Memphis.enc"):
            self.assertIn(mark, src, mark)


if __name__ == "__main__":
    unittest.main()
