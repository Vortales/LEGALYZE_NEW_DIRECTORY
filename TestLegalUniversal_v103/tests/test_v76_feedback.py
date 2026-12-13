"""tests/test_v76_feedback.py — выпуск 2.32.0 (`universal-embedded-v76`).

Обратная связь пользователя по выгрузке «Постановление_76.7z» (сессия
`20261202-154951-18116-690535`, pid 18116, 02.12.2026, 12:49:51–13:07:35 UTC;
в журнале время UTC, у прокурора +3 часа).

Жалоба 1 — «в одном из случаев окно „Уточнение“ не закрылось» (узел 2.1, раунд
2.1-4). Ответ ИИ пришёл в 13:01:35 и содержал ОДНОВРЕМЕННО «Сведений
достаточно: уточнение не требуется…» и блок `===ПЛАН ЭТАПА 2===`
(`gov.clarify.applied node="2.1" round=0 questions=0 plan=1 chars=2502`). Дело
записало `enough_ai: true`, `closed: true`, «ИИ сообщил, что сведений
достаточно (уточнения завершены)», — но окно осталось на экране:

* в 13:00:21 прокурор скрыл главную форму горячкой (`bt.window.hide`);
* окно «Уточнение» — дочернее (`QDialog(self)`), поэтому при скрытой форме оно
  считается невидимым, и `close_clarify_window` на проверке «окно видимо?»
  молча выходил, не закрыв окно и не записав `ui.gov.clarify.auto_closed`;
* в 13:01:39 прокурор вернул форму — окно вернулось вместе с ней.

Для узлов 2.2 (13:04:34) и 3 (13:06:05) форма в момент ответа была видима, и
там есть обе отметки — `gov.clarify.enough` и `ui.gov.clarify.auto_closed`.
Побочно: строка состояния сказала только «ИИ пересобрал остаток цепочки этапа
2 по новым сведениям», потому что ветка «план» стояла раньше ветки «сведений
достаточно», — прокурор не увидел, что уточнение закончилось.

Жалоба 2 — «Дело не сформировалось». Заявка «Дела» легла в активный слот в
13:05:06 (`gov.dossier.queued mode="saved" chars=9435 queue=0`), в 13:05:09
пошла отправка (`pending_send.resume kind="dossier"`), в 13:05:10.5
прикрепился файл «Заявка (итоговое дело).txt», а в 13:05:10.660 заявка
уточнения этапа 3 ПЕРЕЗАПИСАЛА активную запись: `_send_clarify_request` писал
её напрямую (`pending_send.save`), минуя очередь `pending_send.enqueue`,
которой пользуются автозапрос постановления и «Дело». Дальше —
`pending_send.sent kind="clarify"` (13:05:17), `pending_send.promoted` за
сессию ноль, а в 13:06:14 обращение закрылось (`gov.case_closed case="1"`) без
дела: в папке «Дело — итог по обращению» остались только заявка (16 222 Б) и
«Обращение.txt», в `case.json -> dossier` — `request`, `number`, `when`, но ни
`answer`, ни `png`, ни `html`. Проверка «что мешает закрыть обращение» смотрела
только шаги этапа 2, поэтому закрытие прошло молча.

Решения пользователя по этим жалобам:

* `stage4_manual` — «Дело» становится ЧЕТВЁРТЫМ этапом: после этапа 3 главная
  кнопка называется «Дело» и отправляет заявку, автозапроса сразу после этапа 3
  больше нет; после напечатанного дела кнопка — «Закрыть обращение»;
* `clarify_first` — уточнение этапа 3 остаётся на главной кнопке и идёт ПЕРЕД
  «Делом»: порядок «уточнение → Дело → закрыть обращение»;
* `badge_only` — четвёртый этап виден в заголовке цепочки; папка «Дело — итог
  по обращению», номер DJA-… и кнопки «Собрать дело» / «Страница дела» в окне
  «Постановления» остаются как были;
* `close_anyway` — окно «Уточнение» закрывается всегда, даже если форма скрыта;
* `both` — когда в ответе ИИ и «Сведений достаточно», и новый план, строка
  состояния говорит оба факта;
* «Пока дело не сформировано не закрывать обращение» (`warn_block`) с
  исключением `always_except_refuse` — итоги этапа 1 «Отказано» и
  «Переадресовано» закрываются без дела; обхода нет (`no_escape`): кнопку
  «Дело» можно нажимать сколько угодно раз;
* `button_after_stage1` — после постановления этапа 1 с отказом или
  переадресацией главная кнопка становится «Закрыть обращение» (раньше она
  оставалась «Этап 1» и была выключена — закрыть такое обращение было нечем);
* `queue_fix` — «все заявки в очередь молча, ни одна не может затереть другую»;
* строка состояния главного окна перенесена ВНИЗ, на одну линию с «промт: …»,
  слева; длинный текст обрезается с «…», целиком виден в подсказке; размеры
  окна, высота полос и геометрия браузера НЕ меняются («тут не меняй размер
  окна ни в коем случае, браузер не двигай, только перенеси данную надпись
  состояния вниз»).

Что проверяем:

1. подписи главной кнопки и заголовок цепочки на четвёртом этапе — поведением
   на реальном деле (`gov_case.GovCase`), а не только текстом исходника;
2. закрытие обращения: запрет, пока дело не напечатано, и исключения
   (отказ/переадресация этапа 1);
3. порядок на главной кнопке: уточнение этапа 3 → «Дело» → «Закрыть обращение»,
   и что автозапроса «Дела» после этапа 3 больше нет;
4. окно «Уточнение» закрывается без проверки видимости и пишет отметку;
5. строка состояния ответа уточнения говорит оба факта;
6. очередь: ни одна заявка формы не затирает заявку в полёте (поведением
   `pending_send.enqueue` на временной папке + пины всех шести отправителей),
   очередь поднимается после служебных ответов, а ручной повтор по-прежнему
   пишет запись напрямую;
7. строка состояния главного окна живёт в нижней полосе слева, геометрия полос
   и браузера не тронута, длинный текст обрезается с «…» и есть подсказка;
8. отметки выпуска 2.32.0 / `universal-embedded-v76`, README, changelog, архив
   и замороженные прежние выпуски.
"""

from __future__ import annotations

import ast
import tarfile
import tempfile
import unittest
from pathlib import Path

import gov_case as gc
import ogp_chain
import ogp_stages
import pending_send
from test_v68_adaptive import _case, _done_step, _method, _src

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent

UI = "postanovlenie_prokuror_ui.py"
UI_IAD = "postanovlenie_ui.py"
MAIN = "main.py"
STAGES = "ogp_stages.py"
PSEND = "pending_send.py"
DIAG = "diagnostics.py"
CONFIG = "config.py"
BROWSER = "native_browser.py"
BUILD_PS1 = "build_nuitka_standalone.ps1"
BUILD_NOTE = "СБОРКА_NUITKA.txt"
README = "README.md"
CHANGELOG = "ИСПРАВЛЕНИЯ_v76.md"
ARCHIVE = "TestLegalUniversal_v76_полная_версия.tar.gz"

#: Сколько тестов прогоняется по всей папке выпуска v76. Пинится в
#: `ИСПРАВЛЕНИЯ_v76.md` строкой «Ran NNNN» — меняем вместе с документацией.
TOTAL_TESTS = 1911


# --------------------------------------------------------------------------- #
#  Дело после этапа 1 и после этапа 3: заготовки
# --------------------------------------------------------------------------- #

def _stage3_case():
    """Дело с вынесенным итогом этапа 3 (все подэтапы пройдены)."""
    case = _case(adaptive=True)
    for step in list(case.current_plan()):
        _done_step(case, int(step.get("n") or 0), title=str(step.get("title", "")))
    case.set_work_node("3", answer="ПОСТАНОВЛЕНИЕ\nНомер: 0001-4",
                       done=True, doc_number="0001-4",
                       when="02.12.2026 16:05")
    return case


def _stage1_closed_case(outcome=ogp_chain.OUTCOME_REFUSE):
    """Обращение, которое закрыл этап 1: отказ или переадресация."""
    case = gc.GovCase(number="2", adaptive=True, appeal_raw=(
        "Заявитель Marcus Nomad, ID 44120: 18.11.2026 обращение зарегистрировано, "
        "проверка проведена, решение вынесено."))
    case.outcome = outcome
    case.numbering = "v66"
    case.doc_base = "0001"
    return case


def _printed(case):
    """Дело напечатано: PNG + страница HTML (признак `dossier_printed`)."""
    case.set_dossier(number="DJA-02122026OGP-01",
                     png="C:/x/Дело — итог по обращению/Дело-1.png",
                     html="C:/x/Дело — итог по обращению/Дело-1.html")
    return case


# --------------------------------------------------------------------------- #
#  1. «Дело» — четвёртый этап (решения `stage4_manual`, `badge_only`)
# --------------------------------------------------------------------------- #

class DossierStage4CaptionTests(unittest.TestCase):
    """Подпись главной кнопки и заголовок цепочки на четвёртом этапе."""

    def test_dossier_caption_is_the_word_delo(self):
        self.assertEqual(ogp_stages.DOSSIER_CAPTION, "Дело")
        # v87 (`plain_close`): «Закрыть» одним словом (оба режима).
        self.assertEqual(ogp_stages.CLOSE_CAPTION, "Закрыть")
        self.assertNotEqual(ogp_stages.DOSSIER_CAPTION,
                            ogp_stages.CLOSE_CAPTION)

    def test_caption_after_stage3_is_dossier(self):
        # Пин переписан в v88 (решения `flat_chain`, `ai_decides_final_step`):
        # «Дело» — последний шаг цепочки, и его подпись несёт номер.
        case = _stage3_case()
        self.assertEqual(case.next_work_step(), 0)
        self.assertTrue(ogp_stages.stage3_done(case))
        self.assertFalse(ogp_stages.dossier_printed(case))
        self.assertTrue(ogp_stages.dossier_step(case))
        self.assertEqual(ogp_stages.DOSSIER_CAPTION, "Дело")
        self.assertEqual(ogp_stages.node_caption(case),
                         ogp_stages.dossier_caption(case))
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 8 — Дело")

    def test_caption_after_dossier_is_close(self):
        case = _printed(_stage3_case())
        self.assertTrue(ogp_stages.dossier_printed(case))
        self.assertFalse(ogp_stages.dossier_step(case))
        self.assertEqual(ogp_stages.node_caption(case),
                         ogp_stages.CLOSE_CAPTION)

    def test_png_alone_is_not_enough(self):
        case = _stage3_case()
        case.set_dossier(png="C:/x/Дело-1.png")
        self.assertFalse(ogp_stages.dossier_printed(case))
        # Пин переписан в v88 (`flat_chain`): подпись — «Шаг 8 — Дело».
        self.assertEqual(ogp_stages.node_caption(case),
                         ogp_stages.dossier_caption(case))

    def test_caption_before_stage3_is_untouched(self):
        # Пин переписан в v88 (`flat_chain`): шаги цепочки — «Шаг 2», «Шаг 3»…
        case = _case(adaptive=True)
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 2")
        _done_step(case, 1, title="Об истребовании видеофиксации")
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 3")
        self.assertNotEqual(ogp_stages.node_caption(case),
                            ogp_stages.dossier_caption(case))

    def test_auto_document_alone_is_enough_for_stage4(self):
        case = _case(adaptive=True)
        for step in list(case.current_plan()):
            _done_step(case, int(step.get("n") or 0),
                       title=str(step.get("title", "")))
        case.set_work_node("3", auto_document="done")
        self.assertTrue(ogp_stages.stage3_done(case))
        # Пин переписан в v88 (`flat_chain`): подпись — «Шаг 8 — Дело».
        self.assertEqual(ogp_stages.node_caption(case),
                         ogp_stages.dossier_caption(case))

    def test_case_without_dossier_method_is_not_printed(self):
        # У дел прежних выпусков и тестовых заглушек `dossier_printed` может не
        # быть — тогда дело считается ненапечатанным, а не «падает».
        class Old:
            outcome = ogp_chain.OUTCOME_ACCEPT
            appeal_raw = "текст"

            def work_node(self, kind):
                return {"done": True} if kind == "3" else {}

            def next_work_step(self):
                return 0

            def current_plan(self):
                return [{"n": 1, "title": "шаг"}]

        self.assertFalse(ogp_stages.dossier_printed(Old()))
        self.assertTrue(ogp_stages.close_blocked(Old()))


class DossierStage4BadgeTests(unittest.TestCase):
    """Заголовок цепочки показывает четвёртый этап (решение `badge_only`)."""

    def test_badge_shows_stage4(self):
        # Пин переписан в v88 (решения `flat_chain`, `ai_decides_final_step`):
        # «Дело» — не «этап 4», а ПОСЛЕДНИЙ шаг цепочки.
        case = _stage3_case()
        self.assertEqual(ogp_stages.overall_badge(case),
                         "последний шаг: итоговое дело")

    def test_badge_shows_finished_stage4(self):
        case = _printed(_stage3_case())
        self.assertEqual(ogp_stages.overall_badge(case),
                         "последний шаг: итоговое дело собрано")

    def test_badge_before_stage3_is_untouched(self):
        case = _case(adaptive=True)
        _done_step(case, 1, title="Об истребовании видеофиксации")
        self.assertTrue(ogp_stages.overall_badge(case).startswith("Шаг 3 из 7"))
        self.assertNotIn("последний шаг", ogp_stages.overall_badge(case))


# --------------------------------------------------------------------------- #
#  2. Закрытие обращения: запрет без дела и исключения
# --------------------------------------------------------------------------- #

class CloseBlockedTests(unittest.TestCase):
    """«Пока дело не сформировано не закрывать обращение» (решение `warn_block`)."""

    def test_blocked_while_dossier_is_not_printed(self):
        # Пин переписан в v88 (`flat_chain`, `ai_decides_final_step`).
        case = _stage3_case()
        self.assertEqual(ogp_stages.close_blocked(case),
                         "итоговое дело не собрано (последний шаг «Дело»)")

    def test_allowed_after_dossier_is_printed(self):
        self.assertEqual(ogp_stages.close_blocked(_printed(_stage3_case())), "")

    def test_blocked_before_stage3(self):
        # Пин переписан в v88 (`flat_chain`): вместо «этап 3 не пройден»
        # причина называет предпоследний шаг цепочки.
        case = _case(adaptive=True)
        _done_step(case, 1, title="Об истребовании видеофиксации")
        self.assertIn("предпоследний шаг (завершение обращения) не пройден",
                      ogp_stages.close_blocked(case))

    def test_refusal_allows_closing(self):
        # Решение `always_except_refuse`: при отказе этапов 2 и 3 не бывает,
        # итоговое дело не собирается вовсе.
        case = _stage1_closed_case(ogp_chain.OUTCOME_REFUSE)
        self.assertTrue(ogp_stages.stage1_closes(
            ogp_stages.stage1_from_outcome(case.outcome)))
        self.assertEqual(ogp_stages.close_blocked(case), "")

    def test_redirect_allows_closing(self):
        case = _stage1_closed_case(ogp_chain.OUTCOME_REDIRECT)
        self.assertEqual(ogp_stages.close_blocked(case), "")

    def test_accepted_appeal_is_blocked(self):
        case = _case(adaptive=True)
        self.assertNotEqual(ogp_stages.close_blocked(case), "")


class Stage1CloseButtonTests(unittest.TestCase):
    """Отказ и переадресация закрываются главной кнопкой (`button_after_stage1`)."""

    def test_caption_is_stage1_until_the_document_is_printed(self):
        # Пин переписан в v88 (`flat_chain`): решение по обращению — «Шаг 1».
        case = _stage1_closed_case()
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 1")

    def test_caption_is_close_after_the_document(self):
        case = _stage1_closed_case()
        case.set_work_node("1", done=True, doc_number="0001-1")
        self.assertEqual(ogp_stages.node_caption(case),
                         ogp_stages.CLOSE_CAPTION)

    def test_auto_document_alone_is_enough(self):
        case = _stage1_closed_case(ogp_chain.OUTCOME_REDIRECT)
        case.set_work_node("1", auto_document="done")
        self.assertTrue(ogp_stages.stage1_done(case))
        self.assertEqual(ogp_stages.node_caption(case),
                         ogp_stages.CLOSE_CAPTION)

    def test_accepted_appeal_does_not_close_on_stage1(self):
        case = _case(adaptive=True)
        case.set_work_node("1", done=True)
        self.assertNotEqual(ogp_stages.node_caption(case),
                            ogp_stages.CLOSE_CAPTION)


class CloseGuardSourceTests(unittest.TestCase):
    """Форма не закрывает обращение, пока дело не собрано."""

    def test_main_action_asks_close_blocked(self):
        body = _method(_src(UI), "_run_main_action")
        self.assertIn("ogp_stages.close_blocked(self.case)", body)
        self.assertIn('diag.event("ui.gov.close_blocked"', body)
        self.assertIn("нельзя закрыть", body)
        # Проверка стоит ДО закрытия и до отправки любой заявки.
        self.assertLess(body.index("ogp_stages.close_blocked"),
                        body.index("self._close_case_requested()"))
        self.assertLess(body.index("ogp_stages.close_blocked"),
                        body.index("_send_clarify_request"))

    def test_closed_case_message_is_kept(self):
        body = _method(_src(UI), "_run_main_action")
        self.assertIn("уже закрыто", body)
        self.assertLess(body.index("уже закрыто"),
                        body.index("ogp_stages.close_blocked"))

    def test_close_reason_warning_is_kept(self):
        # Предупреждение о невынесенных шагах этапа 2 осталось: оно показывается
        # там, где закрытие разрешено (отказ/переадресация этапа 1).
        body = _method(_src(UI), "_close_case_requested")
        self.assertIn("ogp_stages.close_reason(self.case)", body)

    def test_no_second_close_button(self):
        self.assertNotIn('QPushButton("Закрыть обращение")', _src(UI))
        self.assertNotIn("close_case_btn", _src(UI))


# --------------------------------------------------------------------------- #
#  3. Порядок главной кнопки и отсутствие автозапроса «Дела»
# --------------------------------------------------------------------------- #

class MainButtonOrderTests(unittest.TestCase):
    """Уточнение этапа 3 → «Дело» → «Закрыть обращение» (решение `clarify_first`)."""

    def test_dossier_branch_is_guarded_by_clarify(self):
        # Пин переписан в v88 (`flat_chain`): подпись последнего шага несёт
        # номер («Шаг 8 — Дело»), поэтому ветка сверяется с признаком шага.
        body = _method(_src(UI), "_run_main_action")
        dossier_at = body.index("ogp_stages.dossier_step(self.case)")
        self.assertIn("self._dossier_build_requested()", body)
        # Ветка «Дела» срабатывает, только если слоя уточнения сейчас нет.
        guard = body[body.rindex("if (not ogp_stages.clarify_target(self.case)",
                                 0, dossier_at):dossier_at]
        self.assertIn("not ogp_stages.clarify_target(self.case)", guard)

    def test_clarify_of_stage3_is_still_the_main_step(self):
        # Пин переписан в v88 (`clarify_on_step_press`, `flat_chain`): раунд
        # идёт ДО постановления шага, поэтому дело берётся с пройденной
        # цепочкой и НЕ вынесенным предпоследним шагом (узел «3»).
        case = _case(adaptive=True)
        for step in list(case.current_plan()):
            _done_step(case, int(step.get("n") or 0),
                       title=str(step.get("title", "")))
        self.assertEqual(ogp_stages.clarify_target(case), "3")
        self.assertEqual(ogp_stages.clarify_caption(case),
                         "Шаг 7 — уточнение (раунд 7-2)")
        # Подпись кнопки берёт слой уточнения раньше подписи узла.
        body = _method(_src(UI), "_refresh_main_action")
        self.assertIn("ogp_stages.clarify_caption(self.case) if clarify", body)
        self.assertLess(body.index("clarify_caption"),
                        body.index("node_caption"))

    def test_caption_and_enabled_for_stage4(self):
        # Пин переписан в v88 (`flat_chain`, `ai_decides_final_step`): шаг
        # «Дело» определяется признаком, а подсказка зовёт его последним шагом.
        body = _method(_src(UI), "_refresh_main_action")
        self.assertIn("ogp_stages.dossier_step(self.case)", body)
        self.assertIn("bool(clarify) or closing or dossier_step", body)
        self.assertIn("Последний шаг — итоговое «Дело»", body)

    def test_dossier_button_in_the_documents_window_is_kept(self):
        # Решение `badge_only`: обе кнопки остаются, действие одно.
        ui = _src(UI)
        self.assertIn('QPushButton("Собрать дело")', ui)
        self.assertIn('QPushButton("Страница дела")', ui)
        self.assertIn("dossier_requested.emit(self.case)", ui)

    def test_no_auto_dossier_request_after_stage3(self):
        main = _src(MAIN)
        render_body = _method(main, "_apply_gov_answer")
        self.assertNotIn("self._gov_dossier_request(case", render_body)
        self.assertIn("stage4_manual", render_body)
        # Сам запрос «Дела» остался: его зовёт кнопка четвёртого этапа.
        self.assertIn("def _gov_dossier_request", main)
        self.assertIn("def _on_gov_dossier_requested", main)
        self.assertIn("dlg.dossier_requested.connect(self._on_gov_dossier_requested)",
                      main)

    def test_dossier_request_still_uses_the_queue(self):
        body = _method(_src(MAIN), "_gov_dossier_request")
        self.assertIn("psend.enqueue(root, record)", body)
        self.assertIn('gov.dossier.queued', body)


# --------------------------------------------------------------------------- #
#  4. Окно «Уточнение» закрывается всегда (решение `close_anyway`)
# --------------------------------------------------------------------------- #

class ClarifyWindowAlwaysClosesTests(unittest.TestCase):
    """Автозакрытие больше не спотыкается о скрытую форму."""

    def test_no_visibility_gate(self):
        body = _method(_src(UI), "close_clarify_window")
        self.assertNotIn("isVisible", body)
        self.assertIn("window.hide()", body)
        self.assertIn('diag.event("ui.gov.clarify.auto_closed"', body)
        self.assertLess(body.index("window.hide()"),
                        body.index("ui.gov.clarify.auto_closed"))

    def test_reason_is_documented(self):
        body = _method(_src(UI), "close_clarify_window")
        for mark in ("close_anyway", "Постановление_76.7z", "QDialog(self)",
                     "16:00:21", "16:01:35", "16:01:39", "enough_ai"):
            self.assertIn(mark, body, mark)

    def test_window_is_a_child_of_the_form(self):
        # Причина дефекта: окно дочернее, поэтому при скрытой форме оно невидимо.
        body = _method(_src(UI), "_build_clarify_window")
        self.assertIn("QDialog(self)", body)

    def test_main_calls_auto_close_for_enough_ai(self):
        body = _method(_src(MAIN), "_apply_gov_clarify")
        self.assertIn("elif enough_ai and hasattr(dialog, \"close_clarify_window\")",
                      body)
        self.assertIn("dialog.close_clarify_window(node_kind)", body)

    def test_refresh_does_not_show_the_window_again(self):
        body = _method(_src(UI), "_refresh_clarify_window")
        self.assertNotIn(".show()", body)


# --------------------------------------------------------------------------- #
#  5. Строка состояния ответа уточнения: оба факта (решение `both`)
# --------------------------------------------------------------------------- #

class ClarifyStatusTests(unittest.TestCase):
    """«Сведений достаточно» и пересборка цепочки видны вместе."""

    def test_enough_branch_goes_first(self):
        body = _method(_src(MAIN), "_apply_gov_clarify")
        self.assertLess(body.index("elif enough_ai:"),
                        body.index("elif applied:"))
        self.assertLess(body.index("if questions:"),
                        body.index("elif enough_ai:"))

    def test_both_facts_are_said(self):
        body = _method(_src(MAIN), "_apply_gov_clarify")
        enough = body.index("elif enough_ai:")
        plan = body.index("elif applied:")
        branch = body[enough:plan]
        # Оба факта — в одной ветке: и «сведений достаточно», и пересборка.
        # Пин переписан в v88 (`flat_chain` — порядок называется «цепочка
        # шагов», `auto_form` — ветка сама отправляет заявку постановления).
        self.assertIn("Остаток цепочки шагов пересобран по новым сведениям",
                      branch)
        self.assertIn("сведений достаточно — уточнение по «{step_word}»",
                      branch)
        self.assertIn("завершено. {note}", branch)
        self.assertIn("if applied:", branch)
        self.assertIn("_auto_document_request(", branch)
        # Вне ветки «достаточно» прежняя подпись пересборки осталась.
        self.assertIn("ИИ пересобрал остаток цепочки шагов по новым ",
                      body[plan:])

    def test_event_carries_the_plan_count(self):
        body = _method(_src(MAIN), "_apply_gov_clarify")
        start = body.index('diag.event("gov.clarify.enough"')
        self.assertIn("plan=applied", body[start:start + 220])

    def test_unparsed_branch_is_kept(self):
        body = _method(_src(MAIN), "_apply_gov_clarify")
        self.assertIn('diag.event("gov.clarify.unparsed"', body)
        self.assertIn("блок вопросов не разобрался", body)

    def test_enough_ai_is_still_detected(self):
        # Признак ставит `apply_clarify_answer` — он не менялся.
        body = _method(_src("gov_case.py"), "apply_clarify_answer")
        self.assertIn('data["enough_ai"] = True', body)
        self.assertIn("clarify_enough(text)", body)


# --------------------------------------------------------------------------- #
#  6. Очередь: ни одна заявка не затирает другую (решение `queue_fix`)
# --------------------------------------------------------------------------- #

class QueueBehaviourTests(unittest.TestCase):
    """Поведение `pending_send` на временной папке (повтор боя 13:05:06–13:05:10)."""

    @staticmethod
    def _record(kind, node, text, stage=3):
        return pending_send.build_record(
            kind=kind, request_text=text, node_kind=node, case_number="1",
            stage_index=stage, title=f"{kind} {node}")

    def test_free_slot_takes_the_request(self):
        with tempfile.TemporaryDirectory() as root:
            mode, record = pending_send.enqueue(
                root, self._record("dossier", "3", "ЗАЯВКА НА ИТОГОВОЕ ДЕЛО"))
            self.assertEqual(mode, "saved")
            self.assertEqual(pending_send.load(root).get("kind"), "dossier")
            self.assertEqual(pending_send.queue_len(root), 0)
            self.assertTrue(record)

    def test_busy_slot_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as root:
            pending_send.enqueue(root, self._record(
                "dossier", "3", "ЗАЯВКА НА ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ № 1"))
            mode, _ = pending_send.enqueue(
                root, self._record("clarify", "3", "ЗАЯВКА НА УТОЧНЕНИЕ"))
            self.assertEqual(mode, "queued")
            # «Дело» цело: именно его затёрла заявка уточнения в выгрузке 76.
            self.assertEqual(pending_send.load(root).get("kind"), "dossier")
            self.assertEqual(pending_send.queue_len(root), 1)

    def test_same_request_is_a_duplicate(self):
        with tempfile.TemporaryDirectory() as root:
            text = "ЗАЯВКА НА УТОЧНЕНИЕ ПО ОБРАЩЕНИЮ (этап 3, раунд 3-2)"
            pending_send.enqueue(root, self._record("dossier", "3", "ДЕЛО"))
            self.assertEqual(
                pending_send.enqueue(root, self._record("clarify", "3", text))[0],
                "queued")
            self.assertEqual(
                pending_send.enqueue(root, self._record("clarify", "3", text))[0],
                "duplicate")
            self.assertEqual(pending_send.queue_len(root), 1)

    def test_queue_is_promoted_when_the_slot_frees(self):
        with tempfile.TemporaryDirectory() as root:
            pending_send.enqueue(root, self._record("dossier", "3", "ДЕЛО"))
            pending_send.enqueue(root, self._record("clarify", "3", "УТОЧНЕНИЕ"))
            pending_send.clear(root)
            record = pending_send.next_from_queue(root)
            self.assertEqual(record.get("kind"), "clarify")
            self.assertEqual(record.get("state"), pending_send.STATE_WAITING)
            self.assertEqual(pending_send.load(root).get("kind"), "clarify")
            self.assertEqual(pending_send.queue_len(root), 0)

    def test_deferred_note_names_both_requests(self):
        with tempfile.TemporaryDirectory() as root:
            pending_send.enqueue(root, self._record(
                "dossier", "3", "ЗАЯВКА НА ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ № 1"))
            clarify = self._record("clarify", "3", "ЗАЯВКА НА УТОЧНЕНИЕ")
            note = pending_send.deferred_note(root, clarify, "queued")
            self.assertIn("в очереди", note)
            self.assertIn("Обращение №1", note)
            self.assertIn("этап 3", note)

    def test_deferred_note_for_a_duplicate(self):
        with tempfile.TemporaryDirectory() as root:
            note = pending_send.deferred_note(
                root, self._record("clarify", "3", "УТОЧНЕНИЕ"), "duplicate")
            self.assertIn("уже отправлена", note)

    def test_deferred_note_survives_an_empty_slot(self):
        with tempfile.TemporaryDirectory() as root:
            note = pending_send.deferred_note(
                root, self._record("clarify", "3", "УТОЧНЕНИЕ"), "queued")
            self.assertIn("в очереди", note)


FORM_SENDERS = (
    ("_send_node_document", "def _close_case_requested"),
    ("_send_custom_order", "def _build_work_window"),
    ("_send_clarify_request", "def _send_adaptive_request"),
    ("_send_adaptive_request", "def _skip_clarify"),
    ("_intake_check", "def _note_deferred"),
)


class QueueWiringTests(unittest.TestCase):
    """Все шесть отправителей заявок идут через очередь."""

    def test_every_form_sender_uses_enqueue(self):
        ui = _src(UI)
        for name, end in FORM_SENDERS:
            body = ui[ui.index(f"def {name}"):ui.index(end)]
            self.assertIn("pending_send.enqueue(self._documents_root(), record)",
                          body, name)
            self.assertNotIn("pending_send.save(", body, name)
            self.assertIn('if mode != "saved":', body, name)
            self.assertIn("_note_deferred(record, mode,", body, name)

    def test_deferred_request_does_not_restart_the_chat(self):
        ui = _src(UI)
        for name, end in FORM_SENDERS:
            body = ui[ui.index(f"def {name}"):ui.index(end)]
            self.assertLess(body.index('if mode != "saved":'),
                            body.index("self.restart_requested.emit"), name)

    def test_deferred_document_skips_the_formed_signal(self):
        # `formed` сбросил бы состояние чужой заявки в полёте и начал выгрузку
        # в текущую страницу (`main._on_document_formed`).
        ui = _src(UI)
        body = ui[ui.index("def _send_node_document"):
                  ui.index("def _close_case_requested")]
        self.assertLess(body.index('if mode != "saved":'),
                        body.index("self.formed.emit"))
        self.assertLess(body.index("self.history.save(doc, draft=True)"),
                        body.index('if mode != "saved":'))

    def test_deferred_clarify_does_not_raise_the_window(self):
        ui = _src(UI)
        body = ui[ui.index("def _send_clarify_request"):
                  ui.index("def _send_adaptive_request")]
        self.assertLess(body.index('if mode != "saved":'),
                        body.index("self._clarify_waiting = {"))
        self.assertLess(body.index('if mode != "saved":'),
                        body.index("self.show_clarify(kind)"))

    def test_iad_form_uses_the_queue_too(self):
        body = _method(_src(UI_IAD), "_form")
        self.assertIn("pending_send.enqueue(self._documents_root(), record)", body)
        self.assertNotIn("pending_send.save(", body)
        self.assertIn('diag.event("ui.postanovlenie.deferred"', body)
        self.assertLess(body.index('if mode != "saved":'),
                        body.index("self.restart_requested.emit"))

    def test_note_deferred_helper_exists(self):
        body = _method(_src(UI), "_note_deferred")
        self.assertIn("queue_fix", body)
        self.assertIn("pending_send.deferred_note(", body)
        self.assertIn("pending_send.queue_len(", body)
        self.assertIn("self.status.setText(note)", body)

    def test_manual_resend_still_writes_the_slot(self):
        # «Повторить отправку» — решение человека по СВОЕЙ же заявке: она не
        # должна улетать в очередь и теряться.
        body = _method(_src(MAIN), "_on_pending_send_restart")
        self.assertIn("psend.save(root, record)", body)
        resend = _method(_src(MAIN), "_on_resend_pending_request")
        self.assertIn("psend.rearm(record)", resend)
        self.assertIn("self._on_pending_send_restart(record, source)", resend)

    def test_queue_is_drained_after_service_answers(self):
        main = _src(MAIN)
        for name in ("_apply_gov_clarify", "_apply_gov_adaptive",
                     "_apply_gov_dossier"):
            body = _method(main, name)
            self.assertIn("self._drain_pending_queue()", body, name)
            self.assertIn("queue_fix", body, name)

    def test_queue_is_drained_after_document_and_intake(self):
        main = _src(MAIN)
        self.assertIn("self._drain_pending_queue()",
                      _method(main, "_apply_gov_answer"))
        self.assertIn("self._drain_pending_queue()",
                      _method(main, "_apply_gov_intake"))

    def test_auto_document_request_still_queues(self):
        body = _method(_src(MAIN), "_auto_document_request")
        self.assertIn("psend.enqueue(root, record)", body)


# --------------------------------------------------------------------------- #
#  7. Строка состояния главного окна — внизу слева
# --------------------------------------------------------------------------- #

class StatusLineMovedTests(unittest.TestCase):
    """Надпись состояния перенесена вниз, геометрия окна не тронута."""

    def test_status_label_is_not_in_the_top_brand(self):
        main = _src(MAIN)
        self.assertNotIn("brand.addWidget(self.status_label)", main)
        self.assertIn("bottom_layout.addWidget(self.status_label)", main)

    def test_status_is_left_of_the_prompt_label(self):
        main = _src(MAIN)
        # v83 (пункт 3 «Обратная связь.docx», решение `feedback_center_gap`):
        # прежнее ОДИНОЧНОЕ растягивание `addStretch()` между статусом и
        # «промт: …» отменено — теперь их два равных, по бокам надписи
        # «обратная связь ds@insideofdead», чтобы она стояла ровно посередине
        # промежутка. Порядок «статус → середина → промт → кружок» прежний;
        # пин переписан под новое правило, код не откатывается.
        self.assertLess(main.index("bottom_layout.addWidget(self.status_label)"),
                        main.index("bottom_layout.addStretch(1)"))
        self.assertLess(main.index("bottom_layout.addStretch(1)"),
                        main.index("bottom_layout.addWidget(self.prompt_label)"))
        self.assertLess(main.index("bottom_layout.addWidget(self.prompt_label)"),
                        main.index("bottom_layout.addWidget(self.dot_label)"))

    def test_top_bar_keeps_title_and_buttons(self):
        main = _src(MAIN)
        self.assertIn('QLabel("Legalyze")', main)
        self.assertIn("brand.addWidget(title_label)", main)
        self.assertIn("top_layout.addLayout(brand)", main)
        for button in ("Шаблон", "Документ", "Промт"):
            self.assertIn(f'QPushButton("{button}")', main)

    def test_geometry_is_untouched(self):
        # Пользователь: «не меняй размер окна ни в коем случае, браузер не
        # двигай» — отступы полос и расчёт места браузера прежние.
        main = _src(MAIN)
        self.assertIn("self.top_inset = 54", main)
        self.assertIn("self.bottom_inset = 30", main)
        self.assertIn("self.side_inset = 20", main)
        self.assertIn("self.overlay_top.setGeometry(0, 0, W, self.top_inset)", main)
        self.assertIn("self.overlay_bottom.setGeometry(0, H - self.bottom_inset, "
                      "W, self.bottom_inset)", main)
        body = _method(main, "_sync_chrome_geometry")
        self.assertIn("H - self.top_inset - self.bottom_inset", body)

    def test_status_is_elided_with_a_tooltip(self):
        main = _src(MAIN)
        body = _method(main, "_set_status")
        self.assertIn("self._status_text = text", body)
        self.assertIn("self.status_label.setToolTip(text)", body)
        self.assertIn("self._elided_status(text)", body)
        self.assertIn("font-size: 9px", body)

    def test_elide_uses_font_metrics(self):
        main = _src(MAIN)
        body = _method(main, "_elided_status")
        self.assertIn("QFontMetrics(font)", body)
        self.assertIn("Qt.TextElideMode.ElideRight", body)
        self.assertIn("horizontalAdvance", body)
        self.assertIn("setPixelSize(9)", body)
        self.assertIn("from PyQt6.QtGui import", main)
        imports = main[main.index("from PyQt6.QtGui import"):]
        self.assertIn("QFontMetrics", imports[:imports.index(")") + 1])

    def test_room_is_counted_from_the_bottom_bar(self):
        body = _method(_src(MAIN), "_status_room")
        self.assertIn("overlay_bottom", body)
        self.assertIn("prompt_label", body)
        self.assertIn("dot_label", body)
        self.assertIn("sizeHint().width()", body)

    def test_long_status_survives_the_move(self):
        # Длинные тексты, которые и сплющивали кнопки наверху, остались в коде:
        # они просто уходят вниз и обрезаются с «…».
        main = _src(MAIN)
        for text in ("Готов к работе", "Страница ещё загружается — подождите…"):
            self.assertIn(text, main)
        self.assertIn("блок вопросов не разобрался",
                      _method(main, "_apply_gov_clarify"))
        self.assertIn("Заявка уточнения", _src(UI))


# --------------------------------------------------------------------------- #
#  8. Отметки выпуска, README, changelog, архив
# --------------------------------------------------------------------------- #

class ReleaseV76Tests(unittest.TestCase):
    """Папка несёт выпуск 2.35.0; прежние выпуски заморожены."""

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src(CONFIG))
        self.assertIn("universal-embedded-v92", _src(DIAG))
        self.assertIn('release="universal-embedded-v92"', _src(BROWSER))
        script = _src(BUILD_PS1)
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src(BUILD_NOTE)
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_readme_documents_v76_first(self):
        readme = _src(README)
        self.assertIn("**v76**", readme)
        self.assertLess(readme.index("**v76**"), readme.index("**v75**"))
        self.assertIn("2.32.0", readme)
        self.assertIn("universal-embedded-v76", readme)
        self.assertIn("Постановление_76.7z", readme)
        self.assertIn("test_v76_feedback.py", readme)
        self.assertIn(ARCHIVE, readme)
        self.assertIn(f"Ran {TOTAL_TESTS}", readme)

    def test_changelog_describes_the_release(self):
        text = (ROOT / CHANGELOG).read_text(encoding="utf-8")
        for mark in ("Постановление_76.7z", "20261202-154951-18116-690535",
                     "2.32.0", "universal-embedded-v76", "DOSSIER_CAPTION",
                     "close_blocked", "close_anyway", "queue_fix",
                     "stage4_manual", "clarify_first", "badge_only",
                     "button_after_stage1", "always_except_refuse", "no_escape",
                     "both", "pending_send.enqueue", "deferred_note",
                     "_note_deferred", "_drain_pending_queue",
                     "gov.dossier.queued", "ui.gov.clarify.auto_closed",
                     "bt.window.hide", "status_label", "ElideRight",
                     "test_v76_feedback.py", f"Ran {TOTAL_TESTS}", ARCHIVE):
            self.assertIn(mark, text, mark)

    def test_archive_is_the_release_folder(self):
        archive = ROOT / ARCHIVE
        if not archive.is_file():
            self.skipTest("архив версии ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        self.assertTrue(names)
        self.assertTrue(all(name.startswith("TestLegalUniversal_v76")
                            for name in names))
        self.assertFalse(any("law_base" in name for name in names))
        self.assertTrue(any(name.endswith("test_v76_feedback.py")
                            for name in names))

    def test_previous_releases_are_frozen(self):
        for folder, version in (("TestLegalUniversal_v75", "2.31.0"),
                                ("TestLegalUniversal_v74", "2.30.0")):
            config = REPO / folder / "config.py"
            if not config.is_file():
                self.skipTest(f"нет папки {folder}")
            self.assertIn(f'CURRENT_VERSION = "{version}"',
                          config.read_text(encoding="utf-8"))

    def test_law_base_is_not_shipped(self):
        self.assertFalse((ROOT / "data" / "law_base").exists())

    def test_prompt_file_is_untouched(self):
        # «promt 1.44.txt не трогать»: рабочий промт лежит вне папки выпуска.
        folder = REPO / "Для новой версии" / "Текущий промт"
        if not folder.is_dir():
            self.skipTest("нет папки с промтами")
        self.assertTrue((folder / "promt 1.44.txt").is_file())


class NoStrayCharactersTests(unittest.TestCase):
    """В новых русских строках нет CJK и чужой латиницы (грабля прошлых выпусков)."""

    FILES = (STAGES, PSEND, MAIN, UI, UI_IAD, "tests/test_v76_feedback.py")

    def test_no_cjk_characters(self):
        for name in self.FILES:
            text = _src(name)
            bad = sorted({ch for ch in text
                          if "\u4e00" <= ch <= "\u9fff"
                          or "\u3040" <= ch <= "\u30ff"
                          or "\uac00" <= ch <= "\ud7af"})
            self.assertEqual(bad, [], f"{name}: {bad}")

    def test_sources_are_parsable(self):
        for name in self.FILES:
            ast.parse(_src(name))


if __name__ == "__main__":      # pragma: no cover
    unittest.main(verbosity=2)
