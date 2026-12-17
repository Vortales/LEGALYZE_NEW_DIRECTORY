"""tests/test_v85_feedback.py — пины выпуска v85 («Обратная связь.docx»).

ТЗ — выгрузка `Запрос/Постановление_85.7z`, файл «Обратная связь.docx»
(пункты 1–7), решения пользователя приняты в двух раундах уточнений:

* дополнение к правилу выдачи результата — в `Ответ/` уходит не только архив с
  программой, но и ОБЩИЙ архив с промтом и иным запрошенным материалом
  (`docs_plus_promt`): `Документы_выпуска_v86.tar.gz`;
* пункт 1 — объекты из «Документ» тоже скрываются хоткеем «Окно»: все окна
  раздела и их дети (`all`), а по второму нажатию возвращаются ровно те, что
  были открыты (`remember_all`);
* пункт 2 — «Дело»: заявка ушла, ответ получен, но программа его не увидела.
  Ждём дольше (`SERVICE_SETTLE_POLLS` = 12), а после срока показываем причину
  строкой «Ответ не распознан: …» рядом с «Повторить отправку»; заявка
  повторно сама не уходит (`retry_plus_reason`). Там же — единый счёт частей
  дела и узел «3» у заявки дела (`fix_count_and_node`);
* пункт 3 — окно «Уточнение»: стоп-кран «Достаточно — действовать по имеющейся
  информации» в ОДНОМ ряду с «Отправить ответы», и «Отправить ответы» нажимает
  его сама (`silent_after_send`); при переходе на другой узел, выполненном
  подэтапе или закончившихся вопросах окно закрывается само
  (`node_or_substage`);
* пункты 4 и 7 — раунд «Направление дела» (`new_clarify_round`): адресат и
  следующие шаги (суд / допрос / истребование информации) спрашиваются ДО
  заявки (`before_request`), один раз на дело, не больше четырёх вопросов, без
  повтора уже отвеченного (`four_once`); тот же раунд — в «Рассмотреть
  Обращение» (режим `review`);
* пункт 5 — надпись «ds:insideofdead» → «ds@insideofdead» во всех местах
  продукта (`everywhere`);
* промт — выпущен `promt 1.50.txt` (копия 1.49 + блок v85), прежние промты не
  тронуты.

PyQt6 в окружении нет, поэтому GUI-проверки ведутся по исходнику
(`ast.parse` + поиск по тексту), а поведенческие — по чистым функциям
`gov_case`, `dossier`, `gov_modes` и `pending_send`.

**Пометка v86.** Пункт 2 «Обратная связь.docx» из выгрузки
«Постановление_86.7z» отменил раунд «Направление дела»: «Удали „Направление
дела“ вставь это в вопросы „Уточнение“ … то есть уточнять до, а не после»
(решение пользователя `remove_all_harvest_from_clarify`). Модуль
`gov_direction.py` удалён, поэтому пины раунда из этого файла сняты — они
переписаны в `tests/test_v86_feedback.py` под новое поведение (вопросы ИИ в
«Уточнении» ДО подэтапа, ответы прокурора в памяти дела, повод адаптации
«прокурор отклонил подэтап»). Отметки самого выпуска v85 (2.41.0,
`universal-embedded-v85`, `ИСПРАВЛЕНИЯ_v85.md`, архивы v85) проверяются по
ЗАМОРОЖЕННОЙ папке `TestLegalUniversal_v85/` — правило §3 п.2–3.
"""
import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"
ANSWER = REPO / "Ответ"

import config  # noqa: E402
import doc_layout as dl  # noqa: E402
import dossier  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as gmodes  # noqa: E402

MAIN = "main.py"
UI = "postanovlenie_prokuror_ui.py"
DIALOG = "PostanovlenieProkuroraDialog"
WINDOW = "MainWindow"

MATERIAL_ARCHIVE = "Документы_выпуска_v86.tar.gz"


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


def _func(filename: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена в {filename}")


def _prompt(name: str) -> str:
    path = PROMPTS / name
    if not path.exists():
        raise AssertionError(f"нет файла {path}")
    return path.read_text(encoding="utf-8")


CHAINS = [{"letter": "A",
           "title": "Вариант 1",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"},
                     {"n": 3, "title": "О вызове на допрос"}]}]


def _decree_case(number: str = "1", doc_base: str = "0001"):
    """Дело надзорного режима — как `cases_decree/1/case.json` из выгрузки."""
    case = gcase.GovCase(number=number, appeal_raw="Ситуация, установленная "
                                                   "прокурором самостоятельно")
    case.mode = gmodes.MODE_DECREE
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.apply_chains(CHAINS)
    return case


def _review_case(number: str = "1", doc_base: str = "0001"):
    """Дело «Рассмотреть Обращение»: принято, цепочка получена."""
    case = gcase.GovCase(number=number, appeal_raw="Прошу провести проверку")
    case.mode = gmodes.MODE_REVIEW
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.apply_chains(CHAINS)
    return case


# --------------------------------------------------------------------------- #
#  Отметки выпуска
# --------------------------------------------------------------------------- #

class FrozenReleaseMarksTests(unittest.TestCase):
    """Отметки v85 заморожены в своей папке; в выпуске v86 — отметки v86.

    Пин переписан в v86 (правило §3 п.2–3): «отметки текущей папки»
    поднимаются на новую версию, а строки про ЗАМОРОЖЕННЫЙ выпуск v85
    проверяются по папке `TestLegalUniversal_v85/`, а не по текущей.
    """

    FROZEN = REPO / "TestLegalUniversal_v85"

    def test_frozen_folder_keeps_the_v85_marks(self):
        if not (self.FROZEN / "config.py").is_file():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        text = (self.FROZEN / "config.py").read_text(encoding="utf-8")
        self.assertIn('CURRENT_VERSION = "2.41.0"', text)
        self.assertIn('RELEASE_DATE = "2026-12-08"', text)
        for name in ("diagnostics.py", "native_browser.py"):
            frozen = (self.FROZEN / name).read_text(encoding="utf-8")
            self.assertIn("universal-embedded-v85", frozen)
        script = (self.FROZEN / "build_nuitka_standalone.ps1") \
            .read_text(encoding="utf-8")
        self.assertIn('"--file-version=2.41.0.0"', script)
        build = (self.FROZEN / "СБОРКА_NUITKA.txt").read_text(encoding="utf-8")
        self.assertIn("2.41.0.0", build)
        self.assertIn("TestLegalUniversal_v85", build)

    def test_frozen_folder_keeps_its_own_release_documents(self):
        if not (self.FROZEN / "ИСПРАВЛЕНИЯ_v85.md").is_file():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        text = (self.FROZEN / "ИСПРАВЛЕНИЯ_v85.md").read_text(encoding="utf-8")
        for mark in ("Пункт 1", "Пункт 4", "Пункт 7", "docs_plus_promt",
                     "new_clarify_round", "before_request", "four_once",
                     "everywhere", "Постановление_85.7z", "promt 1.50.txt",
                     "ds@insideofdead", "gov_direction"):
            self.assertIn(mark, text)
        readme = (self.FROZEN / "README.md").read_text(encoding="utf-8")
        self.assertIn("**v85**", readme)
        self.assertIn("2.41.0", readme)

    def test_current_folder_carries_the_v87_marks(self):
        # v86: отметки текущей папки подняты на новую версию.
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertNotIn("universal-embedded-v85", _src("diagnostics.py"))

    def test_the_direction_round_is_gone_from_the_product(self):
        # v86 (п.2): раунд «Направление дела» отменён — модуля и его API нет.
        self.assertFalse((ROOT / "gov_direction.py").exists())
        for name in (MAIN, UI, "gov_case.py", "dossier.py", "ogp_stages.py"):
            text = _src(name)
            for mark in ("gov_direction", "direction_answered",
                         "set_direction", "open_direction",
                         "with_direction_block"):
                self.assertNotIn(mark, text, f"{name}: остался {mark}")


# --------------------------------------------------------------------------- #
#  Правило выдачи результата: два архива в «Ответ»
# --------------------------------------------------------------------------- #

class AnswerFolderTests(unittest.TestCase):
    """`docs_plus_promt`: архив программы + общий архив материала."""

    def test_readme_of_the_answer_folder_states_the_rule(self):
        path = ANSWER / "README.md"
        self.assertTrue(path.is_file(), "нет Ответ/README.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Документы_выпуска_vNN.tar.gz", text)
        self.assertIn("TestLegalUniversal_vNN_полная_версия.tar.gz", text)
        self.assertIn("promt 1.NN.txt", text)
        self.assertIn("docs_plus_promt", text)
        self.assertIn("ровно ДВА архива", text)
        # правило v82 не отменено, а дополнено
        self.assertIn("request_answer_folders", text)

    def test_previous_release_archives_are_removed(self):
        # v86: архивы v85 (и прежних) убраны — в «Ответ» лежат архивы v86,
        # их состав пинит `tests/test_v86_feedback.py`.
        for old in (ANSWER / "TestLegalUniversal_v85_полная_версия.tar.gz",
                    ANSWER / "Документы_выпуска_v85.tar.gz",
                    ANSWER / "TestLegalUniversal_v84_полная_версия.tar.gz",
                    ANSWER / "TestLegalUniversal_v83_полная_версия.tar.gz",
                    ANSWER / "Документы_выпуска_v84.tar.gz"):
            self.assertFalse(old.exists(), f"папка «Ответ» не очищена: {old.name}")

    def test_request_folder_is_cleaned_after_the_release(self):
        folder = REPO / "Запрос"
        if not folder.is_dir():
            self.skipTest("папки «Запрос» нет")
        names = sorted(path.name for path in folder.iterdir())
        self.assertEqual(names, ["README.md"])


# --------------------------------------------------------------------------- #
#  Пункт 1: хоткей «Окно» прячет объекты «Документ»
# --------------------------------------------------------------------------- #

class HotkeyHidesDocumentWindowsTests(unittest.TestCase):
    """`all` + `remember_all`: окна раздела прячутся и возвращаются."""

    def test_every_document_window_is_listed(self):
        body = _method(MAIN, WINDOW, "_document_windows")
        for name in ("_documents_menu", "_iad_dialog", "_gov_dialog",
                     "_appeal_dialog", "_gov_cases_dialog", "_fetch_dialog"):
            self.assertIn(f'"{name}"', body)
        # внутренние окна формы прокурора
        for name in ("clarify_window", "docs_window", "facts_window"):
            self.assertIn(f'"{name}"', body)
        self.assertIn('rows.append(("_gov_dialog." + name, window))', body)

    def test_hide_remembers_and_hides_the_windows(self):
        body = _method(MAIN, WINDOW, "_toggle_visibility")
        self.assertIn("self._document_windows()", body)
        self.assertIn("window.hide()", body)
        self.assertIn("self._hidden_document_windows = remembered", body)
        self.assertIn("hotkey.toggle.documents_hidden", body)
        self.assertIn("self._restore_hidden_document_windows()", body)
        # главное окно и оверлей прячутся, как прежде
        self.assertIn("self.hide()", body)
        self.assertIn("self.overlay.hide()", body)

    def test_restore_shows_exactly_the_remembered_windows(self):
        body = _method(MAIN, WINDOW, "_restore_hidden_document_windows")
        self.assertIn('getattr(self, "_hidden_document_windows", None)', body)
        self.assertIn("self._hidden_document_windows = []", body)
        self.assertIn("window.show()", body)
        self.assertIn("window.raise_()", body)
        self.assertIn("hotkey.toggle.documents_restored", body)
        # фокус и «поверх всех» — только у главного окна
        self.assertNotIn("force_topmost", body)

    def test_documents_menu_window_is_kept_as_an_attribute(self):
        body = _method(MAIN, WINDOW, "_open_documents")
        self.assertIn("self._documents_menu = menu", body)
        self.assertIn("menu.exec()", body)
        self.assertIn("finally:", body)
        self.assertIn("self._documents_menu = None", body)

    def test_state_is_initialised(self):
        init = _method(MAIN, WINDOW, "__init__")
        self.assertIn("self._documents_menu = None", init)
        self.assertIn("self._hidden_document_windows = []", init)


# --------------------------------------------------------------------------- #
#  Пункт 2: «Дело» — ответ не увиден
# --------------------------------------------------------------------------- #

class AnswerNotRecognizedTests(unittest.TestCase):
    """`retry_plus_reason`: ждём дольше, показываем причину, повтор — руками."""

    def test_settle_threshold_is_twelve_polls(self):
        self.assertIn("SERVICE_SETTLE_POLLS = 12", _src(MAIN))

    def test_every_refusal_records_its_reason(self):
        body = _method(MAIN, WINDOW, "_gov_service_answer")
        for reason in ("на странице пусто",
                       "только эхо нашей заявки",
                       "текст ответа ещё меняется",
                       "тела ответа нет"):
            self.assertIn(reason, body)
        self.assertIn("self._gov_answer_reason = ANSWER_REASON_NONE", body)
        # причина снимается только на успехе — после всех отказов
        self.assertLess(body.rindex("на странице пусто"),
                        body.index("ANSWER_REASON_NONE"))

    def test_reason_is_reported_when_the_watch_time_is_out(self):
        body = _method(MAIN, WINDOW, "_poll_document_answer")
        self.assertIn("self._report_answer_not_recognized(mode)", body)
        report = body.index("self._report_answer_not_recognized(mode)")
        resend = body.index("self._refresh_gov_resend_button()")
        self.assertLess(report, resend)
        # прежние честные строки по режимам сохранены (пины v71)
        self.assertIn("Ответ ИИ на уточнение не пришёл", body)
        self.assertIn("Ответ с постановлением не пришёл", body)

    def test_report_does_not_resend_the_request_itself(self):
        body = _method(MAIN, WINDOW, "_report_answer_not_recognized")
        self.assertIn("gov.answer.not_recognized", body)
        self.assertIn("set_answer_reason", body)
        self.assertIn("show_answer_reason", body)
        self.assertIn("Ответ не распознан: ", body)
        for forbidden in ("_on_pending_send_restart", "psend.enqueue",
                          "_gov_dossier_request"):
            self.assertNotIn(forbidden, body)

    def test_form_prints_the_reason_next_to_the_resend_button(self):
        setter = _method(UI, DIALOG, "set_answer_reason")
        self.assertIn("answer_reason_label", setter)
        self.assertIn("label.setVisible(bool(text))", setter)
        self.assertIn("resend_btn", setter)
        self.assertIn("ui.gov.answer_reason", setter)
        builder = _method(UI, DIALOG, "_build")
        self.assertIn("self.answer_reason_label = self._label(", builder)
        self.assertIn("root.addWidget(self.answer_reason_label)", builder)
        # подпись стоит под рядом кнопок — рядом с «Повторить отправку»
        self.assertLess(builder.index("self.resend_btn = QPushButton"),
                        builder.index("self.answer_reason_label"))

    def test_show_answer_reason_brings_the_form_back(self):
        body = _method(UI, DIALOG, "show_answer_reason")
        self.assertIn("self.show()", body)
        self.assertIn("self.activateWindow()", body)


class DossierPartsAndNodeTests(unittest.TestCase):
    """`fix_count_and_node`: один счёт частей и узел «3» у заявки дела."""

    def test_part_title_tells_the_real_number_of_parts(self):
        self.assertEqual(
            dossier.part_title(1, 3),
            "часть 1 из 3: общие сведения, преамбула и ход расследования")
        self.assertEqual(
            dossier.part_title(2, 3),
            "часть 2 из 3: правовая оценка, обвинительное заключение и статьи")
        self.assertEqual(dossier.part_title(3, 3),
                         "часть 3 из 3: материалы дела и подпись")
        self.assertEqual(
            dossier.part_title(1, 2),
            "часть 1 из 2: общие сведения, преамбула и ход расследования")
        self.assertEqual(
            dossier.part_title(2, 2),
            "часть 2 из 2: правовая оценка, обвинительное заключение и статьи")
        self.assertEqual(dossier.part_title(1, 1), "")

    def test_parts_note_is_one_count_for_the_prosecutor(self):
        self.assertEqual(dossier.parts_note(2, 2), "Части дела: 2 из 2")
        self.assertEqual(dossier.parts_note(1, 3), "Части дела: 1 из 3")
        self.assertIn("одной заявкой", dossier.parts_note(1, 1))

    def test_request_text_and_file_name_agree_on_the_parts(self):
        case = _decree_case()
        text = dossier.dossier_request(case, "Jonathan Raine",
                                       number="DJA-08122026JR-01",
                                       part=1, parts=2, mode=case.mode)
        self.assertIn("часть 1 из 2", text)
        self.assertNotIn("из 3", text)
        body = _method(MAIN, WINDOW, "_gov_dossier_request")
        self.assertIn('f"Заявка (дело, часть {part} из {parts}).txt"', body)
        self.assertIn("dossier.dossier_request(", body)
        # подпись части и имя файла считают parts из одной переменной
        self.assertLess(body.index("request_text = dossier.dossier_request("),
                        body.index("request_name = ("))

    def test_dossier_request_always_belongs_to_node_three(self):
        body = _method(MAIN, WINDOW, "_gov_dossier_request")
        self.assertIn('node_kind = "3"', body)
        self.assertLess(body.index("parts = max(1, min(int(parts or 1), 3))"),
                        body.index('node_kind = "3"'))
        self.assertLess(body.index('node_kind = "3"'),
                        body.index("record = psend.build_record("))
        self.assertIn("node_kind=node_kind", body)

    def test_dossier_answer_is_parsed_by_node_three(self):
        body = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertIn('node_kind = "3"', body)
        self.assertNotIn('_doc_node_kind', body)
        self.assertIn("dossier.parts_note(", body)

    def test_case_dossier_row_keeps_one_count(self):
        case = _decree_case()
        row = case.set_dossier(part=2, parts=2, number="DJA-08122026JR-01")
        self.assertEqual(row["part"], 2)
        self.assertEqual(row["parts"], 2)
        self.assertEqual(dossier.parts_note(row["part"], row["parts"]),
                         "Части дела: 2 из 2")


# --------------------------------------------------------------------------- #
#  Пункт 3: окно «Уточнение»
# --------------------------------------------------------------------------- #

class ClarifyButtonsRowTests(unittest.TestCase):
    """`silent_after_send`: стоп-кран в одном ряду и нажимается вместе."""

    def test_stop_valve_stands_in_the_answers_row(self):
        build = _method(UI, DIALOG, "_build_clarify_window")
        self.assertIn("buttons.addWidget(self.clarify_send_btn)", build)
        self.assertIn("buttons.addWidget(self.clarify_enough_btn, 1)", build)
        self.assertIn("buttons.addWidget(self.clarify_retry_btn)", build)
        self.assertNotIn("stop = QHBoxLayout()", build)
        send = build.index("buttons.addWidget(self.clarify_send_btn)")
        enough = build.index("buttons.addWidget(self.clarify_enough_btn, 1)")
        retry = build.index("buttons.addWidget(self.clarify_retry_btn)")
        self.assertLess(send, enough)
        self.assertLess(enough, retry)
        self.assertEqual(build.count("layout.addLayout(buttons)"), 1)
        self.assertNotIn("layout.addLayout(stop)", build)

    def test_send_answers_presses_the_stop_valve_too(self):
        body = _method(UI, DIALOG, "_clarify_send_answers")
        self.assertIn("self._send_clarify_request(kind)", body)
        self.assertIn("self._clarify_close_after_send(kind)", body)
        self.assertLess(body.index("self._send_clarify_request(kind)"),
                        body.index("self._clarify_close_after_send(kind)"))
        # заявка уходит одна: второй отправки нет
        self.assertEqual(body.count("_send_clarify_request"), 1)

    def test_close_after_send_closes_the_node_rounds(self):
        body = _method(UI, DIALOG, "_clarify_close_after_send")
        self.assertIn("self.case.close_clarify(", body)
        self.assertIn("self.cases.save(self.case)", body)
        self.assertIn("ui.gov.clarify.closed_after_send", body)
        self.assertIn("self._refresh_clarify_state()", body)
        # новой заявки метод не отправляет
        self.assertNotIn("self._send_clarify_request", body)

    def test_close_clarify_keeps_the_answers(self):
        case = _decree_case()
        # Уточнения живут только у адаптивных дел (`ogp_stages.clarify_data`):
        # без `adaptive` стоп-кран не пишет ничего — это правило v68.
        case.adaptive = True
        case.set_node_input("2.1", "Сведения подэтапа")
        row = case.set_clarify_answers(
            "2.1", [{"n": 1, "question": "Что установлено?",
                     "chosen": ["Видеозапись"], "own": "", "text": ""}],
            known="Стало известно о записи")
        # `set_clarify_answers` возвращает РАУД, а не словарь узла
        self.assertEqual(row["known"], "Стало известно о записи")
        case.close_clarify("2.1", note="ответы отправлены")
        node = case.clarify_node("2.1")
        self.assertTrue(node.get("closed"))
        self.assertEqual(len(node.get("rounds") or []), 1)
        self.assertEqual(node["rounds"][0]["known"], "Стало известно о записи")
        self.assertEqual(node["rounds"][0]["answers"][0]["chosen"],
                         ["Видеозапись"])


class ClarifyAutoCloseTests(unittest.TestCase):
    """`node_or_substage`: окно закрывается при переходе."""

    def test_refresh_calls_the_auto_close(self):
        body = _method(UI, DIALOG, "_refresh_clarify_window")
        self.assertIn("self._maybe_close_clarify_window(", body)
        self.assertLess(
            body.index("self._refresh_clarify_buttons("),
            body.index("self._maybe_close_clarify_window("))

    def test_auto_close_waits_while_the_request_is_in_flight(self):
        body = _method(UI, DIALOG, "_maybe_close_clarify_window")
        self.assertIn("if window is None or waiting:", body)
        self.assertIn("window.hide()", body)
        self.assertIn("ui.gov.clarify.autoclose", body)
        self.assertIn('self._clarify_opened_kind = ""', body)

    def test_auto_close_requires_the_exact_ai_marker(self):
        body = _method(UI, DIALOG, "_maybe_close_clarify_window")
        self.assertIn('bool(clarify.get("enough_ai"))', body)
        self.assertIn("ogp_chain.clarify_enough", body)
        self.assertIn("if not exact_completion or not window.isVisible():", body)
        self.assertNotIn("node.get(\"done\")", body)
        self.assertNotIn("not questions and not rounds", body)

    def test_opened_node_is_remembered_when_the_window_is_shown(self):
        body = _method(UI, DIALOG, "show_clarify")
        self.assertIn("self._clarify_opened_kind = str(self._clarify_kind()", body)
        init = _method(UI, DIALOG, "__init__")
        self.assertIn('self._clarify_opened_kind = ""', init)

    def test_node_transition_alone_cannot_autoclose(self):
        body = _method(UI, DIALOG, "_maybe_close_clarify_window")
        self.assertIn("ogp_chain.clarify_enough", body)
        self.assertNotIn("node.get(\"done\")", body)
        self.assertNotIn('if not kind:', body)


# --------------------------------------------------------------------------- #
#  Пункты 4 и 7: раунд «Направление дела»
# --------------------------------------------------------------------------- #

# v86 (п.2 обратной связи, решение `remove_all_harvest_from_clarify`): пины
# раунда «Направление дела» (`DirectionModuleTests`, `DirectionCaseTests`,
# `DirectionWindowTests` — 24 теста) СНЯТЫ: модуль `gov_direction.py` удалён,
# окно и кнопка «Направление дела…» заменены окном «Уточнение дела» (прямые
# ссылки на материалы, п.3), а вопросы о следующем шаге задаёт ИИ в
# «Уточнении» ДО подэтапа (промт 1.51). Новое поведение пинит
# `tests/test_v86_feedback.py`; правило §3 п.4 — код под тесты не откатывать.


# --------------------------------------------------------------------------- #
#  Пункт 5: надпись обратной связи
# --------------------------------------------------------------------------- #

class FeedbackLabelTests(unittest.TestCase):
    """`everywhere`: «ds@insideofdead» во всех местах продукта."""

    def test_main_screen_label(self):
        self.assertIn('FEEDBACK_LABEL_TEXT = "обратная связь ds@insideofdead"',
                      _src(MAIN))

    def test_trial_gate_mentions_the_same_address(self):
        text = _src("trial_gate.py")
        self.assertEqual(text.count("Обратная связь ds@insideofdead"), 3)
        self.assertNotIn("ds:insideofdead", text)

    def test_no_old_spelling_left_in_the_product_code(self):
        for name in ("main.py", "trial_gate.py", "config.py",
                     "postanovlenie_prokuror_ui.py", "ogp_appeal_ui.py",
                     "postanovlenie_ui.py"):
            text = _src(name)
            for line in text.splitlines():
                if "ds:insideofdead" in line and "→" not in line:
                    self.fail(f"{name}: осталась прежняя надпись — {line.strip()}")


# --------------------------------------------------------------------------- #
#  Промт выпуска
# --------------------------------------------------------------------------- #

class PromptReleaseTests(unittest.TestCase):
    """Выпущен `promt 1.50.txt`; прежние промты не тронуты."""

    BOUNDARY = "Далее правила проекта и нормативная база:"

    def test_new_prompt_exists_and_is_a_copy_of_the_previous(self):
        old, new = _prompt("promt 1.49.txt"), _prompt("promt 1.50.txt")
        # первая строка та же, поднят только номер версии промта
        self.assertIn("Версия промта: 1.49.", old.splitlines()[0])
        self.assertIn("Версия промта: 1.50.", new.splitlines()[0])
        self.assertEqual(old.splitlines()[0].replace("1.49", "1.50"),
                         new.splitlines()[0])
        # тело 1.49 дословно сохранено: свой блок вставлен перед границей слоёв
        body_old = old.split("\n", 1)[1]
        body_new = new.split("\n", 1)[1]
        cut = body_old.rindex(self.BOUNDARY)
        self.assertIn(body_old[:cut], body_new)
        self.assertTrue(body_new.endswith(body_old[cut:]))
        self.assertGreater(len(new), len(old))
        for mark in ("v85", "Направление дела", "ds@insideofdead",
                     "Ответ не распознан", "Части дела"):
            self.assertIn(mark, new)

    def test_previous_prompts_are_untouched(self):
        for name in ("promt 1.48.txt", "promt 1.49.txt"):
            text = _prompt(name)
            self.assertNotIn("v85", text)
            self.assertNotIn("gov_direction", text)


# --------------------------------------------------------------------------- #
#  Документы выпуска
# --------------------------------------------------------------------------- #

class ReleaseDocumentsTests(unittest.TestCase):
    """`НАВИГАЦИЯ.md` и `АУДИТ_отвергнутые_решения.md` обновлены."""

    def test_navigation_carries_the_v85_release(self):
        path = REPO / "НАВИГАЦИЯ.md"
        if not path.is_file():
            self.skipTest("нет НАВИГАЦИЯ.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("v85", "2.42.0", "docs_plus_promt", "retry_plus_reason",
                     "fix_count_and_node", "silent_after_send",
                     "node_or_substage", "new_clarify_round", "before_request",
                     "four_once", "everywhere", "remember_all",
                     "gov_direction.py", MATERIAL_ARCHIVE,
                     "Постановление_85.7z"):
            self.assertIn(mark, text)
        # новое правило выдачи результата — в постоянных правилах
        self.assertIn("Общий архив материала", text)

    def test_audit_records_the_rejected_alternatives(self):
        path = REPO / "АУДИТ_отвергнутые_решения.md"
        if not path.is_file():
            self.skipTest("нет АУДИТ_отвергнутые_решения.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("v85", "docs_plus_promt", "retry_plus_reason",
                     "fix_count_and_node", "silent_after_send",
                     "node_or_substage", "new_clarify_round", "before_request",
                     "four_once", "everywhere", "remember_all"):
            self.assertIn(mark, text)
        self.assertIn("## 22.", text)
        # раздел нового выпуска — после раздела v84 (файл растёт вниз)
        self.assertLess(text.index("## 21."), text.index("## 22."))
        self.assertIn("### 22.7", text)

    def test_supervisory_logic_document_mentions_the_release(self):
        path = ROOT / "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md"
        if not path.is_file():
            self.skipTest("нет ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Пометка v85", text)
        self.assertIn("Направление дела", text)


if __name__ == "__main__":
    unittest.main()
