# -*- coding: utf-8 -*-
"""Пины работы над ошибками выпуска v87 (2.43.0) — разделение двух режимов.

Основание — просьба прокурора: «Читай „НАВИГАЦИЯ.md“, проведи анализ и работу
над ошибками, всё ли корректно с точки зрения заложенной логики и технической
задачи», с пятью критериями:

1. «Рассмотреть Обращение» не печатает в постановлении текст о надзорной
   деятельности, а «Постановление Прокурора» — текст о том, что постановление
   принято в рамках обращения (решения `mode_split_documents`,
   `mode_split_requests`);
2. дополнительные этапы и раунды («Этап 1-Уточнение», «Уточнение» подэтапа,
   адаптация, калибровка, «Дело», «Дело-Уточнение») работают в ОБОИХ режимах
   (`both_modes_same_rounds`);
3. все ссылки прокурора запрашиваются в уточнениях и доходят до итогового
   `.html` дела (`links_are_asked_and_gated`);
4. в «Уточнениях» надзорного режима нет остатков «этапа 2» и «этапа 3»
   (`decree_numbering_only`);
5. один и тот же документ — постановление о возбуждении уголовного дела —
   в двух режимах выглядит по-разному только там, где режимы различаются
   (`the_same_decree_in_both_modes`).

Отметки v87 (2.43.0, `universal-embedded-v87`, `promt 1.52.txt`) не меняются:
правка выпуска осталась внутри папки `TestLegalUniversal_v87/` (папки v86 и
старше заморожены), архивы в «Ответ/» пересобраны.
"""
import ast
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent

import doc_layout as dl  # noqa: E402
import dossier  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as gmodes  # noqa: E402
import law_refs  # noqa: E402
import ogp_stages as stages  # noqa: E402
import postanovlenie_prokuror_data as gdata  # noqa: E402

PROSECUTOR = "Jonathan Raine"
AUTHOR_RANK = "Прокурор офиса Генерального прокурора"
AUTHOR_ID = "198632"
SUBJECT = "Donald Mythic"
SUBJECT_DEPT = "LSPD"
SUBJECT_ID = "1000"
ROUND_LINK = "https://youtu.be/88HVoEYULf8"
PAGE_LINK = "https://forum.ls/t/2188"

#: Одна и та же цепочка в обоих режимах: шаг 1 — постановление о возбуждении
#: уголовного дела (типовой пример прокурора).
CHAINS = [{"letter": "Z", "title": "Полное уголовное преследование",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"},
                     {"n": 3, "title": "О передаче дела в суд"}]}]

#: Служебные маркеры ответа ИИ: их читает разбор клиента, они заданы промтом и
#: в нумерации окна не печатаются — это не утечка языка другого режима.
SERVICE_MARKERS = ("===ЦЕПОЧКИ ЭТАПА 2===", "===КОНЕЦ ЦЕПОЧЕК===",
                   "===ПЛАН ЭТАПА 2===", "===КОНЕЦ ПЛАНА===",
                   "===УТОЧНЕНИЕ ЭТАПА===", "===КОНЕЦ УТОЧНЕНИЯ===")

#: Закономерные отрицания и нормативные названия: заявка объясняет ИИ, чего в
#: надзорном режиме НЕТ, либо называет акт (Регламент подачи обращений).
DECREE_ALLOWED = (
    "этапа решения по обращению и этапа итога по обращению в этом режиме нет",
    "включая Регламент подачи обращений",
    "Регламент подачи обращений в Офис Генерального прокурора",
    "Обращение гражданина НЕ принимается",
    "обращения гражданина нет",
    "реквизиты заявителя и даты обращения",
    "служебной нумерации клиента",
)

DECREE_BAD = (r"этап[а]*\s*2(?!\s*===)", r"этап[а]*\s*3", r"подэтап[а]*\s*2\.",
              r"2\.1-\d", r"обращени\w*", r"заявител\w*", r"гражданин\w*")

#: Только СЛОВА чужого режима, без нумерации: узлы «1» и «3» в окне надзорного
#: режима не показываются (см. `RequestModeWordingTests.BLOCKED_KINDS`), поэтому
#: номер этапа в их заявках уликой не считается — проверяется язык.
DECREE_WORDS = (r"обращени\w*", r"заявител\w*", r"гражданин\w*")


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _code(source: str) -> str:
    """Текст без строк-комментариев: пин смотрит на код, а не на заметки."""
    return "\n".join(line for line in source.splitlines()
                     if not line.strip().startswith("#"))


def _func(filename: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена в {filename}")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


def _case(mode: str) -> gcase.GovCase:
    """Дело режима с цепочкой, раундами уточнения и ответами прокурора."""
    decree = mode == "decree"
    case = gcase.GovCase(
        number="1",
        appeal_raw=("Ситуация, установленная прокурором самостоятельно: "
                    "07.12.2026 в 16:00 выявлен факт нарушения "
                    "законодательства сотрудником LSPD." if decree else
                    "ОБРАЩЕНИЕ от Levi Killas: прошу провести проверку в "
                    "отношении сотрудника LSPD Donald Mythic (ОПЗ № 1000) по "
                    "факту нарушения законодательства 07.12.2026 в 16:00."))
    case.mode = gmodes.MODE_DECREE if decree else gmodes.MODE_REVIEW
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = "0001"
    case.adaptive = True
    case.apply_chains(CHAINS)
    if decree:
        case.intake_fields = {"subject_name": SUBJECT,
                              "subject_department": SUBJECT_DEPT,
                              "subject_id": SUBJECT_ID,
                              "situation_date": "07.12.2026 в 16:00"}
    else:
        case.outcome = stages.STATE_ACCEPT
        case.intake_fields = {"applicant_name": "Levi Killas",
                              "subject_name": SUBJECT,
                              "appeal_date": "06.12.2026"}
    return case


def _answered(mode: str) -> gcase.GovCase:
    """Дело режима с двумя раундами уточнения и ссылкой в ответе прокурора."""
    case = _case(mode)
    case.apply_clarify_answer("1", "Не хватает даты и времени события")
    case.set_clarify_answers("1", [
        {"n": 1, "question": "Дата и время события?", "chosen": [],
         "own": "07.12.2026 в 16:00", "text": ""}])
    case.set_work_node("2.1", answer="Постановление подэтапа вынесено",
                       input="Стало известно по подэтапу 1", done=True)
    case.apply_clarify_answer("2.1", "Сведений недостаточно")
    case.set_clarify_answers("2.1", [
        {"n": 1, "question": "Кто присутствовал при нарушении?",
         "chosen": ["Адвокат"], "own": "", "text": ""},
        {"n": 2, "question": "Есть ли видеозапись?", "chosen": [],
         "own": f"Да, {ROUND_LINK}", "text": ""}])
    case.set_work_node("2.2", answer="Постановление подэтапа вынесено",
                       input="Стало известно по подэтапу 2", done=True)
    case.set_dossier_links(asked="08.12.2026 14:00",
                           answered="08.12.2026 14:05",
                           lines=[f"О возбуждении уголовного дела — 1 страница: "
                                  f"{PAGE_LINK}"],
                           links=[PAGE_LINK])
    return case


def _doc(mode: str, **values) -> gdata.PostanovlenieProkurora:
    """Постановление о возбуждении уголовного дела в режиме `mode`."""
    doc = gdata.PostanovlenieProkurora()
    doc.gov_mode = gmodes.MODE_DECREE if mode == "decree" else gmodes.MODE_REVIEW
    doc.doc_type = "О возбуждении уголовного дела по обращению"
    doc.doc_number = "0001-2" if mode == "review" else "0001-1"
    doc.doc_date = "08.12.2026"
    doc.author_name = PROSECUTOR
    doc.author_rank = AUTHOR_RANK
    doc.author_id = AUTHOR_ID
    doc.subject_name = SUBJECT
    doc.subject_department = SUBJECT_DEPT
    doc.subject_id = SUBJECT_ID
    doc.applicant_name = "Levi Killas"
    doc.appeal_date = "06.12.2026" if mode == "review" else "не указана"
    doc.event_date = "07.12.2026 в 16:00"
    doc.violation_clause = "части 2 статьи 16.1.1"
    doc.penalty = "возбуждение уголовного дела"
    doc.situation = "Рукописное поле обстоятельств — в документ не попадает."
    doc.established = ("07.12.2026 в 16:00 прокурором выявлен факт нарушения "
                       "законодательства со стороны сотрудника Полицейского "
                       "департамента г. Лос-Сантос.")
    for key, value in values.items():
        setattr(doc, key, value)
    return doc


# --------------------------------------------------------------------------- #
#  Критерий 1: язык режима в документе
# --------------------------------------------------------------------------- #

class DocumentModeWordingTests(unittest.TestCase):
    """`mode_split_documents`: документ говорит языком своего режима."""

    def test_the_decree_title_is_cleaned_in_the_model(self):
        # Чистка живёт в МОДЕЛИ, поэтому заголовок надзорного режима не говорит
        # «обращение» на всех путях печати, а не только там, где ответ ИИ
        # разбирает main.py.
        self.assertEqual(_doc("decree").title(),
                         "О возбуждении уголовного дела")
        self.assertEqual(_doc("review").title(),
                         "О возбуждении уголовного дела по обращению")

    def test_the_title_cleaning_is_pinned_in_the_source(self):
        code = _code(_method("postanovlenie_prokuror_data.py",
                             "PostanovlenieProkurora", "title"))
        self.assertIn("modes.decree_clean_title", code)
        self.assertIn('modes.is_decree(self.get("gov_mode"))', code)

    def test_the_decree_preamble_has_no_appeal_regulation(self):
        # Глава II Регламента подачи обращений — норма приёма обращения: в
        # постановлении прокурора она не печатается. Норма не заменяется
        # другой и не выдумывается — строка короче.
        preamble = _doc("decree").preamble()
        self.assertNotIn("Регламента подачи обращений", preamble)
        self.assertIn("Устава Офиса Генерального Прокурора", preamble)
        self.assertIn("осуществляя надзорную деятельность", preamble)
        self.assertIn("рассмотрев материалы надзорной деятельности", preamble)
        self.assertNotIn("обращение", preamble.lower())

    def test_the_review_preamble_keeps_the_regulation(self):
        preamble = _doc("review").preamble()
        self.assertIn("главой II Регламента подачи обращений", preamble)
        self.assertIn("рассмотрев обращение гражданина Levi Killas", preamble)

    def test_the_basis_function_takes_the_mode(self):
        review = law_refs.preamble_basis(mode="review")
        decree = law_refs.preamble_basis(mode="decree")
        self.assertEqual(review[:2], decree[:2])
        self.assertIn("Регламента подачи обращений", review[2])
        self.assertNotIn("Регламента подачи обращений", decree[2])
        self.assertIn("Устава Офиса Генерального Прокурора", decree[2])

    def test_the_fallback_points_speak_the_mode_language(self):
        # Резолюция без пунктов ИИ: в надзорном режиме нет ни «обращения», ни
        # «заявителя», ни срока рассмотрения обращения (72 часа), ни
        # уведомления заявителя.
        decree = " ".join(_doc("decree").decision_points())
        self.assertNotIn("обращени", decree.lower())
        self.assertNotIn("заявител", decree.lower())
        self.assertIn(f"в отношении {SUBJECT}", decree)
        # Тот же вид решения в рассмотрении обращения говорит «обращение» и
        # «заявитель» — язык режима не переносится ни в одну сторону.
        review = " ".join(_doc("review").decision_points())
        self.assertIn(f"в отношении {SUBJECT}", review)
        acceptance = " ".join(_doc(
            "review", doc_type="О принятии обращения к собственному производстве"
        ).decision_points())
        self.assertIn("Принять к рассмотрению обращение Levi Killas", acceptance)
        self.assertIn("Уведомить заявителя", acceptance)

    def test_the_acceptance_fallback_is_rewritten_for_the_mode(self):
        # Вид решения «принятие» в надзорном режиме — не «принять к
        # рассмотрению обращение …, поступившее в Офис», а принятие материалов
        # надзорной деятельности к собственному производству.
        decree = " ".join(_doc("decree", doc_type=(
            "О принятии обращения к собственному производстве")
        ).decision_points())
        self.assertIn("Принять материалы надзорной деятельности в отношении "
                      f"{SUBJECT} ({SUBJECT_DEPT}, ОПЗ № {SUBJECT_ID}) к "
                      "собственному производству", decree)
        self.assertNotIn("обращени", decree.lower())
        self.assertNotIn("поступившее в Офис", decree)
        self.assertNotIn("72", decree)

    def test_the_ai_points_are_not_rewritten(self):
        # Пункты ИИ клиент не переписывает (решение `ai_only_documents`):
        # чистка режима касается ЗАПАСНОЙ резолюции, которую клиент собирает
        # сам, когда ИИ пунктов не прислал.
        points = ["Возбудить уголовное дело в отношении сотрудника "
                  "Полицейского департамента г. Лос-Сантос с идентификационным "
                  "знаком № 1000."]
        for mode in ("review", "decree"):
            doc = _doc(mode)
            doc.points = list(points)
            with self.subTest(mode=mode):
                self.assertEqual(doc.decision_points()[0], points[0])

    def test_the_document_text_has_no_appeal_words_in_decree(self):
        text = _doc("decree").to_document_txt()
        self.assertNotIn("обращени", text.lower())
        self.assertNotIn("заявител", text.lower())
        self.assertIn("ПОСТАНОВЛЕНИЕ № 0001-1", text)
        self.assertIn("О возбуждении уголовного дела", text)


# --------------------------------------------------------------------------- #
#  Критерий 1: язык режима в заявках
# --------------------------------------------------------------------------- #

class RequestModeWordingTests(unittest.TestCase):
    """`mode_split_requests`: заявки и подписи — тоже языком своего режима."""

    def texts(self, mode):
        case = _answered(mode)
        return {
            "intake_request": gcase.intake_request(case, PROSECUTOR, mode),
            "intake_clarify": gcase.intake_clarify_request(case, mode,
                                                           PROSECUTOR),
            "node_request": gcase.node_request(case, "2.1", PROSECUTOR),
            "node_document": gcase.node_document_request(case, "2.1",
                                                         PROSECUTOR),
            "clarify_2.1": gcase.clarify_request(case, "2.1", PROSECUTOR),
            "clarify_2.2": gcase.clarify_request(case, "2.2", PROSECUTOR),
            "adaptive": gcase.adaptive_request(case, PROSECUTOR),
            "reorder": gcase.reorder_request(case, PROSECUTOR),
            "context_block": stages.context_block(case, "2.2"),
            "clarify_hint": stages.clarify_hint(case),
            "clarify_summary": stages.clarify_summary(case, "2.1"),
            "dossier": dossier.dossier_request(
                case, PROSECUTOR, "DJA-08122026JR-01", mode=mode),
            "dossier_clarify": dossier.dossier_clarify_request(
                case, {"number": "DJA-1", "materials": ""},
                ["Ссылки из материалов дела не попали в раздел "
                 f"«VI. МАТЕРИАЛЫ ДЕЛА»: {ROUND_LINK}"], "DJA-1", mode=mode),
            "dossier_links": gcase.dossier_links_text(case, mode=mode),
            "answer_lines": "\n".join(case.prosecutor_answer_lines()),
            "case_row": repr(gcase.case_row(case)),
            "captions": "\n".join([
                stages.node_caption(case), stages.decree_caption(case),
                stages.close_caption(case), stages.clarify_caption(case),
                stages.close_blocked(case), stages.adaptive_reason(case),
                gcase.clarify_request_name("2.1", 1, mode),
                gcase.node_stem(case, "2.1"),
                gcase.intake_clarify_label(case, mode)]),
        }

    def test_the_decree_texts_carry_no_appeal_wording(self):
        for name, text in self.texts("decree").items():
            for line in text.splitlines():
                clean = line
                for marker in SERVICE_MARKERS:
                    clean = clean.replace(marker, "")
                if any(allowed.lower() in clean.lower()
                       for allowed in DECREE_ALLOWED):
                    continue
                for pattern in DECREE_BAD:
                    for match in re.finditer(pattern, clean, re.IGNORECASE):
                        self.fail(f"{name}: «{match.group(0)}» в строке "
                                  f"«{line.strip()[:120]}»")

    def test_the_review_texts_carry_no_supervision_wording(self):
        for name, text in self.texts("review").items():
            for pattern in (r"надзорн\w*", r"ПОСТАНОВЛЕНИ\w+ ПРОКУРОРА",
                            r"материалы надзорной деятельности",
                            r"цепочк\w+ постановлений по существу"):
                for match in re.finditer(pattern, text, re.IGNORECASE):
                    self.fail(f"{name}: «{match.group(0)}»")

    #: Узлы, которых в окне надзорного режима нет: «1» — проверка ситуации
    #: (постановление не печатается, `can_save` снят) и «3» — этапа итога по
    #: обращению в режиме нет, после последнего подэтапа цепочки формируется
    #: «Дело» (`can_run` снят). Заявки этих узлов всё равно строятся тем же
    #: кодом, поэтому язык режима проверяется и в них (дефект 13 правки 2:
    #: `node_document_request` и `clarify_request` печатали «по обращению»).
    BLOCKED_KINDS = ("1", "3")

    def blocked_texts(self, mode):
        """Тексты узлов, которых в окне режима нет, и якоря базы."""
        case = _answered(mode)
        out = {}
        for kind in self.BLOCKED_KINDS:
            out[f"node_request[{kind}]"] = gcase.node_request(case, kind,
                                                              PROSECUTOR)
            out[f"node_document[{kind}]"] = gcase.node_document_request(
                case, kind, PROSECUTOR)
            out[f"clarify_request[{kind}]"] = gcase.clarify_request(case, kind,
                                                                    PROSECUTOR)
        for name, text in law_refs.REQUEST_ANCHORS.items():
            out[f"anchor[{name}]"] = (gmodes.decree_swap_text(text)
                                      if gmodes.is_decree(mode) else text)
        return out

    def test_the_blocked_decree_nodes_still_speak_the_mode_language(self):
        for name, text in self.blocked_texts("decree").items():
            for line in str(text).splitlines():
                clean = line
                for marker in SERVICE_MARKERS:
                    clean = clean.replace(marker, "")
                if any(allowed.lower() in clean.lower()
                       for allowed in DECREE_ALLOWED):
                    continue
                for pattern in DECREE_WORDS:
                    for match in re.finditer(pattern, clean, re.IGNORECASE):
                        self.fail(f"{name}: «{match.group(0)}» в строке "
                                  f"«{line.strip()[:120]}»")

    def test_the_decree_nodes_without_a_document_are_blocked(self):
        case = _answered("decree")
        first = stages.node_state(case, "1")
        self.assertFalse(first["can_save"])
        last = stages.node_state(case, "3")
        self.assertFalse(last["can_run"])
        self.assertIn("Дело", last["hint"])

    def test_the_node_request_passes_the_mode_to_the_intake_request(self):
        code = _code(_func("gov_case.py", "node_request"))
        self.assertIn("intake_request(case, prosecutor, case.case_mode())",
                      code)

    def test_the_anchor_swaps_live_in_gov_modes(self):
        self.assertTrue(gmodes.DECREE_ANCHOR_SWAPS)
        for old, new in gmodes.DECREE_ANCHOR_SWAPS:
            swapped = gmodes.decree_swap_text(old)
            self.assertNotRegex(swapped, r"заявител\w*")
            self.assertIn(new, swapped)

    def test_the_review_request_is_the_appeal_check(self):
        first = gcase.intake_request(_case("review"), PROSECUTOR,
                                     "review").splitlines()[0]
        # Пин переписан в v88 (`flat_chain`): решение по обращению — «Шаг 1».
        self.assertEqual(first, "ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (ШАГ 1)")

    def test_the_decree_request_is_the_situation_check(self):
        first = gcase.intake_request(_case("decree"), PROSECUTOR,
                                     "decree").splitlines()[0]
        self.assertEqual(first, "ЗАЯВКА НА ПРОВЕРКУ ПОЛНОТЫ ОПИСАНИЯ СИТУАЦИИ "
                                "(надзорная деятельность, раунд 1)")

    def test_the_intake_clarify_names_its_own_requisite(self):
        # «дата обращения» в надзорном режиме — чужой реквизит, а «в память
        # Постановление» — падежная ошибка профиля режима.
        decree = gcase.intake_clarify_request(_case("decree"), "decree",
                                              PROSECUTOR)
        self.assertIn("дата и время события", decree)
        self.assertNotIn("дата обращения", decree)
        self.assertIn("Ответы прокурора уйдут в память дела", decree)
        self.assertNotIn("в память Постановление", decree)
        review = gcase.intake_clarify_request(_case("review"), "review",
                                              PROSECUTOR)
        self.assertIn("дата обращения", review)
        self.assertIn("Ответы прокурора уйдут в память дела", review)

    def test_the_dossier_request_names_the_person_not_the_applicant(self):
        decree = dossier.dossier_request(_answered("decree"), PROSECUTOR,
                                         "DJA-1", mode="decree")
        self.assertIn(f"В отношении: {SUBJECT} ({SUBJECT_DEPT}, "
                      f"ОПЗ № {SUBJECT_ID})", decree)
        self.assertNotIn("Заявитель:", decree)
        # Пин переписан в v88 (`flat_chain`): порядок цепочки шагов — один
        # раздел на оба режима, а строки порядка несут сквозные номера шагов.
        self.assertIn("ПОРЯДОК ЦЕПОЧКИ ШАГОВ:", decree)
        # Пин переписан в v89 (`row_numbered`): первое постановление прокурора
        # — «Шаг 2», как в рассмотрении обращения.
        self.assertIn("Шаг 2) О возбуждении уголовного дела", decree)
        self.assertNotIn("ПОРЯДОК ЭТАПА 2:", decree)
        review = dossier.dossier_request(_answered("review"), PROSECUTOR,
                                         "DJA-1", mode="review")
        self.assertIn("Заявитель: Levi Killas", review)
        self.assertIn("ПОРЯДОК ЦЕПОЧКИ ШАГОВ:", review)
        self.assertIn("Шаг 2) О возбуждении уголовного дела", review)

    def test_the_adaptive_reason_names_the_chain_of_steps(self):
        # Пин переписан в v88 (`flat_chain`): порядок один на оба режима —
        # цепочка шагов.
        for mode in ("decree", "review"):
            reason = stages.adaptive_reason(_answered(mode))
            self.assertIn("ещё не учтены в порядке цепочки шагов", reason)
            self.assertNotIn("в порядке этапа 2", reason)
            self.assertNotIn("цепочки постановлений по существу", reason)

    def test_the_close_reason_counts_the_flat_steps(self):
        # Пин переписан в v88 (`flat_chain`, `ai_decides_final_step`): «Дело» —
        # ПОСЛЕДНИЙ шаг цепочки в обоих режимах, а в рассмотрении обращения
        # перед ним идёт предпоследний шаг — завершение обращения.
        self.assertEqual(stages.close_blocked(_answered("decree")),
                         "итоговое дело не собрано (последний шаг «Дело»)")
        self.assertEqual(
            stages.close_blocked(_answered("review")),
            "предпоследний шаг (завершение обращения) не пройден — "
            "итоговое дело не собрано")

    def test_the_chain_request_headers_are_one_for_both_modes(self):
        # Пин переписан в v88 (`flat_chain`, `keep_chain_variants`): одна
        # цепочка шагов — одна шапка адаптации и калибровки на оба режима, а
        # варианты цепочки с буквами остались.
        for mode in ("decree", "review"):
            case = _answered(mode)
            self.assertEqual(
                gcase.adaptive_request(case, PROSECUTOR).splitlines()[0],
                "ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ (адаптивный вариант)")
            self.assertEqual(
                gcase.reorder_request(case, PROSECUTOR).splitlines()[0],
                "ЗАЯВКА НА КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ")

    def test_the_service_markers_stay_verbatim(self):
        # Маркеры ответа читает разбор клиента: они не перенумеровываются.
        text = gcase.adaptive_request(_answered("decree"), PROSECUTOR)
        self.assertIn("===ПЛАН ЭТАПА 2===", text)
        self.assertIn("===ЦЕПОЧКИ ЭТАПА 2===",
                      gcase.intake_request(_case("decree"), PROSECUTOR,
                                           "decree"))

    def test_the_numbering_note_is_not_contradictory(self):
        # Прежнее «первая строка заявки остаётся в служебной нумерации
        # клиента» противоречило первой строке надзорной заявки («этап 1.1»).
        # Пин переписан в v88 (`flat_chain`): ИИ объясняются сквозные номера
        # шагов, а служебная нумерация клиента («2.1») в заявке не печатается.
        block = stages.context_block(_answered("decree"), "2.2")
        # Пин переписан в v89 (решение пользователя `mode_names`): окно режима
        # прокурора без обращения зовётся «Постановление по ситуации».
        self.assertIn("НОМЕРА ШАГОВ В ЭТОЙ ЗАЯВКЕ — сквозные, как в окне "
                      "«Постановление по ситуации»", block)
        self.assertIn("Первая строка заявки, метки раундов уточнения и "
                      "названия постановлений — в этой же нумерации шагов",
                      block)
        self.assertNotIn("остаётся в служебной нумерации клиента", block)


# --------------------------------------------------------------------------- #
#  Критерий 4: метка раунда — одна на все места печати
# --------------------------------------------------------------------------- #

class RoundLabelTests(unittest.TestCase):
    """`one_round_label`: «2.1-2» хранится, «1.1-2» печатается."""

    def test_the_rule_lives_in_gov_modes(self):
        self.assertEqual(gmodes.shown_round_label("2.1-2", "decree"), "1.1-2")
        self.assertEqual(gmodes.shown_round_label("2.2-3", "decree"), "1.2-3")
        self.assertEqual(gmodes.shown_round_label("2.1-2", "review"), "2.1-2")
        self.assertEqual(gmodes.shown_round_label("", "decree"), "")

    def test_both_helpers_delegate_to_the_one_rule(self):
        # Пин переписан в v88 (`flat_chain`, `one_round_before_and_after`):
        # единое правило метки раунда живёт в `gov_steps.shown_round_label`, и
        # метка плоская — служебная «2.1-2» печатается как «1-2» у
        # постановления прокурора и как «2-2» в рассмотрении обращения.
        # Пин переписан в v89 (`row_numbered`): правило одно — служебная
        # «2.1-2» печатается как «2-2» в обоих режимах.
        decree = _answered("decree")
        self.assertEqual(stages.shown_clarify_label(decree, "2.1-2"), "2-2")
        self.assertEqual(gcase.clarify_shown_label("2.1", 0, "decree", 3), "2-2")
        review = _answered("review")
        self.assertEqual(stages.shown_clarify_label(review, "2.1-2"), "2-2")
        for filename, name in (("ogp_stages.py", "shown_clarify_label"),
                               ("gov_case.py", "clarify_shown_label")):
            self.assertIn("steps.shown_round_label",
                          _code(_func(filename, name)))

    def test_the_memory_section_uses_the_flat_label(self):
        # Пин переписан в v88 (пункт 5 блока промта 1.53, `flat_chain`):
        # раздел памяти дела — «УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора)», а
        # строка раунда несёт сквозной номер шага и плоскую метку.
        summary = stages.clarify_summary(_answered("decree"), "2.1")
        self.assertIn("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):", summary)
        # Пин переписан в v89 (`row_numbered`): узел «2.1» — «шаг 2».
        self.assertIn("уточнение шага 2 · раунд 1 · 2-2", summary)
        self.assertNotIn("2.1-2", summary)
        review = stages.clarify_summary(_answered("review"), "2.1")
        self.assertIn("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):", review)
        self.assertIn("уточнение шага 2 · раунд 1 · 2-2", review)
        # Шапка раздела печатается один раз на всю память дела.
        lines = stages.clarify_context_lines(_answered("review"))
        self.assertEqual(sum(1 for line in lines
                             if line.startswith("УТОЧНЕНИЯ ШАГОВ")), 1)

    def test_the_service_answer_lines_use_the_window_label(self):
        # Раунд узла «1» (проверка ситуации / приём) идёт первым, поэтому
        # строку подэтапа ищем по её содержанию.
        # Пин переписан в v88 (пункт 5 блока промта 1.53): строка несёт
        # сквозной номер шага и плоскую метку раунда — «уточнение шага 1,
        # раунд 1-2» у постановления прокурора и «шага 2, раунд 2-2» в
        # рассмотрении обращения.
        lines = _answered("decree").prosecutor_answer_lines()
        node_line = [line for line in lines if "Адвокат" in line]
        # Пин переписан в v89 (`row_numbered`): строка узла «2.1» — «шага 2,
        # раунд 2-2» в обоих режимах.
        self.assertEqual(node_line, ["Ответ прокурора (уточнение шага 2, "
                                    "раунд 2-2, вопрос 1): Адвокат"])
        self.assertTrue(any(f"вопрос 2): Да, {ROUND_LINK}" in line
                            for line in lines), lines)
        review = _answered("review").prosecutor_answer_lines()
        self.assertTrue(any("(уточнение шага 2, раунд 2-2, вопрос 1): Адвокат"
                            in line for line in review), review)

    def test_the_storage_keeps_the_service_node(self):
        # Узел хранится служебным («2.1») — дела прежних выпусков читаются без
        # перенумерации, а метка раунда печатается в нумерации окна.
        rows = _answered("decree").prosecutor_answer_rows()
        node_rows = [row for row in rows if row["node"] == "2.1"]
        self.assertTrue(node_rows)
        # Пин переписан в v88 (`flat_chain`): метка печатается плоской.
        # Пин переписан в v89 (`row_numbered`): узел хранится служебным («2.1»),
        # а метка печатается номером шага окна — «2-2».
        self.assertEqual({row["label"] for row in node_rows}, {"2-2"})

    def test_the_link_context_uses_the_window_label(self):
        rows = dossier.clarify_answer_link_rows(_answered("decree"))
        link, context = rows[0]
        self.assertEqual(link, ROUND_LINK)
        # Пин переписан в v88 (`flat_chain`): метка раунда в строке ссылки —
        # плоская.
        # Пин переписан в v89 (`row_numbered`): метка узла «2.1» — «2-2».
        self.assertIn("Уточнение 2-2: Есть ли видеозапись?", context)

    def test_the_window_captions_use_the_flat_label(self):
        # Пин переписан в v88 (`flat_chain`): подписи окна «Уточнение» и статус
        # main.py говорят номером шага плоской цепочки — ни «подэтапа», ни
        # нумерации режима.
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertNotIn('f"подэтап {kind}"', ui)
        self.assertNotIn("подэтап {ogp_stages.shown_kind", ui)
        self.assertIn("where = (ogp_stages.shown_kind(self.case, kind)", ui)
        self.assertIn("ogp_stages.clarify_caption(self.case)", ui)
        self.assertIn("round_label = (ogp_stages.shown_clarify_label(", ui)
        # Подпись «Сформировать» считает `gov_steps` по делу.
        self.assertIn("ogp_stages.save_caption_for(self.case, node)", ui)
        state = _code(_func("ogp_stages.py", "node_state"))
        self.assertIn("save_caption_for(case, _norm_kind(etap, step))", state)
        self.assertIn("shown_clarify_label(\n                case, "
                      "clarify_label(case,", state)
        self.assertIn("gsteps.shown_round_label(row.get('label'), case.mode",
                      _src("main.py"))


# --------------------------------------------------------------------------- #
#  Критерий 2: дополнительные этапы и раунды работают в обоих режимах
# --------------------------------------------------------------------------- #

class BothModesSameRoundsTests(unittest.TestCase):
    """`both_modes_same_rounds`: те же раунды, свои подписи."""

    def test_the_intake_clarify_round_exists_in_both_modes(self):
        for mode in ("review", "decree"):
            case = _case(mode)
            case.intake_fields = {}
            with self.subTest(mode=mode):
        # Пин переписан в v88 (решения пользователя `flat_chain`,
        # `ai_names_first_step_decree`, `one_round_before_and_after`):
        # раунды те же в обоих режимах, а подписи — сквозные номера
        # шагов одной цепочки.
                self.assertTrue(gcase.missing_requisites(case, mode))
                label = ("Описание ситуации-Уточнение" if mode == "decree"
                         else "Шаг 1-Уточнение")
                self.assertEqual(gcase.intake_clarify_label(case, mode), label)
                self.assertEqual(gcase.intake_clarify_request_name(case, mode),
                                 label + ".txt")
                text = gcase.intake_clarify_request(case, mode, PROSECUTOR)
                self.assertIn("ЧЕГО НЕ ХВАТАЕТ", text)
                self.assertIn("ЗАЯВКА НА УТОЧНЕНИЕ "
                              + ("ОПИСАНИЯ СИТУАЦИИ" if mode == "decree"
                                 else "ШАГА 1")
                              + " — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД ПЕРВЫМ "
                                "ПОСТАНОВЛЕНИЕМ", text)

    def test_the_missing_requisites_are_the_ones_of_the_mode(self):
        review = _case("review")
        review.intake_fields = {}
        decree = _case("decree")
        decree.intake_fields = {}
        review_words = " ".join(gcase.missing_requisites(review, "review"))
        decree_words = " ".join(gcase.missing_requisites(decree, "decree"))
        self.assertIn("дата обращения", review_words)
        self.assertIn("заявитель", review_words)
        self.assertIn("дата и время события", decree_words)
        self.assertIn("в отношении кого", decree_words)
        self.assertNotIn("дата обращения", decree_words)

    def test_the_clarify_round_of_a_node_exists_in_both_modes(self):
        # Пин переписан в v88 (`clarify_on_step_press`, `in_next_step_round`):
        # раунд шага открыт ДО его постановления, поэтому у пройденных шагов
        # фикстуры («2.1», «2.2») раунд закрыт, а открыт раунд следующего шага
        # «2.3» — в обоих режимах.
        for mode in ("review", "decree"):
            case = _answered(mode)
            with self.subTest(mode=mode):
                self.assertEqual(len(stages.clarify_rounds(case, "2.1")), 1)
                self.assertFalse(stages.clarify_ready(case, "2.1"))
                self.assertTrue(stages.clarify_ready(case, "2.3"))
                self.assertEqual(stages.clarify_target(case), "2.3")
                text = gcase.clarify_request(case, "2.3", PROSECUTOR)
                self.assertIn("ВОПРОСЫ ПРОКУРОРУ", text)
                self.assertIn("УТОЧНЕНИЯ ШАГОВ", text)

    def test_the_round_names_follow_the_flat_numbering(self):
        # Пин переписан в v88 (`flat_chain`): метка раунда — плоская, а размер
        # цепочки обязателен (без него служебные узлы номера не получают).
        # Пин переписан в v89 (решение пользователя `row_numbered`): нумерация
        # шагов ОДНА на оба режима — узел «2.1» везде «Шаг 2», метка раунда
        # «2-3»; шаги 1 и 2 фикстуры пройдены, поэтому открыт раунд узла «2.3» —
        # «Шаг 4» в обоих режимах.
        self.assertEqual(gcase.clarify_request_name("2.1", 1, "decree", 3),
                         "Уточнение 2-3.txt")
        self.assertEqual(gcase.clarify_request_name("2.1", 1, "review", 3),
                         "Уточнение 2-3.txt")
        self.assertEqual(stages.clarify_caption(_answered("decree")),
                         "Шаг 4 — уточнение (раунд 4-2)")
        self.assertEqual(stages.clarify_caption(_answered("review")),
                         "Шаг 4 — уточнение (раунд 4-2)")

    def test_the_dossier_and_its_clarify_round_exist_in_both_modes(self):
        for mode in ("review", "decree"):
            case = _answered(mode)
            with self.subTest(mode=mode):
                self.assertTrue(case.dossier_due())
                request = dossier.dossier_request(case, PROSECUTOR, "DJA-1",
                                                  mode=mode)
                self.assertIn("— ДЕЛО", request.splitlines()[0])
                notes = ["Ссылки из материалов дела не попали в раздел "
                         f"«VI. МАТЕРИАЛЫ ДЕЛА»: {ROUND_LINK}"]
                self.assertTrue(dossier.dossier_clarify_due(notes))
                self.assertTrue(case.dossier_clarify_allowed())
                clarify = dossier.dossier_clarify_request(
                    case, {"number": "DJA-1", "materials": ""}, notes,
                    "DJA-1", mode=mode)
                self.assertEqual(clarify.splitlines()[0],
                                 "ЗАЯВКА НА УТОЧНЕНИЕ ДЕЛА DJA-1 — "
                                 "ДЕЛО-УТОЧНЕНИЕ")
                self.assertIn("ССЫЛКИ, КОТОРЫЕ НАДО ВЕРНУТЬ В ДЕЛО:", clarify)
                self.assertIn(ROUND_LINK, clarify)

    def test_the_dossier_caption_follows_the_mode(self):
        # Пин переписан в v89 (решение пользователя `window_names`): дело
        # режима прокурора — описанная им ситуация.
        self.assertEqual(gmodes.case_caption("decree", "1"), "Ситуация №1")
        self.assertEqual(gmodes.case_caption("review", "1"), "Обращение №1")
        self.assertIn("УТОЧНЕНИЕ ДЕЛА — Ситуация №1",
                      gcase.dossier_links_text(_answered("decree"),
                                               mode="decree"))
        self.assertIn("УТОЧНЕНИЕ ДЕЛА — Обращение №1",
                      gcase.dossier_links_text(_answered("review"),
                                               mode="review"))

    def test_the_close_button_is_plain_in_both_modes(self):
        for mode in ("review", "decree"):
            case = _answered(mode)
            case.set_dossier(png="C:/x/Дело-1.png", html="C:/x/Дело-1.html")
            with self.subTest(mode=mode):
                self.assertEqual(stages.close_caption(case), "Закрыть")
                self.assertEqual(stages.close_blocked(case), "")

    def test_the_adaptive_round_exists_in_both_modes(self):
        for mode in ("review", "decree"):
            case = _answered(mode)
            with self.subTest(mode=mode):
                self.assertTrue(stages.adaptive_reason(case))
                text = gcase.adaptive_request(case, PROSECUTOR)
                self.assertIn("ПОВОД ПЕРЕСОБРАТЬ ОСТАТОК:", text)
                self.assertIn("===ПЛАН ЭТАПА 2===", text)


# --------------------------------------------------------------------------- #
#  Критерий 3: ссылки запрашиваются и доходят до итогового .html
# --------------------------------------------------------------------------- #

class LinksAreAskedAndGatedTests(unittest.TestCase):
    """`links_are_asked_and_gated`: запрос, гейт, самопроверка, возврат."""

    def test_every_link_of_the_memory_is_listed_in_the_dossier_request(self):
        for mode in ("review", "decree"):
            case = _answered(mode)
            text = dossier.dossier_request(case, PROSECUTOR, "DJA-1", mode=mode)
            with self.subTest(mode=mode):
                self.assertIn("ССЫЛКИ, КОТОРЫЕ НАДО ПОМЕСТИТЬ В РАЗДЕЛ "
                              "«VI. МАТЕРИАЛЫ ДЕЛА»", text)
                self.assertIn(ROUND_LINK, text)
                self.assertIn(PAGE_LINK, text)
                # Пин переписан в v89 (`row_numbered`): метка раунда одна на
                # оба режима — «2-2».
                self.assertIn(f"{ROUND_LINK} (Уточнение 2-2", text)

    def test_one_link_is_one_line_of_the_request(self):
        text = dossier.dossier_request(_answered("decree"), PROSECUTOR,
                                       "DJA-1", mode="decree")
        block = text[text.index("ССЫЛКИ, КОТОРЫЕ НАДО ПОМЕСТИТЬ"):]
        self.assertEqual(block.count(ROUND_LINK), 1)
        self.assertEqual(block.count(PAGE_LINK), 1)

    def test_the_page_round_gates_the_dossier_until_the_answer(self):
        for mode in ("review", "decree"):
            case = _case(mode)
            case.set_work_node("2.1", answer="Постановление вынесено",
                               input="Стало известно", done=True)
            with self.subTest(mode=mode):
                self.assertTrue(case.dossier_links_per_page_due())
                case.set_dossier_links(
                    asked="08.12.2026 14:00", answered="08.12.2026 14:05",
                    lines=[f"О возбуждении уголовного дела — 1 страница: "
                           f"{PAGE_LINK}"], links=[PAGE_LINK])
                self.assertFalse(case.dossier_links_per_page_due())

    def test_the_page_rows_are_named_by_the_mode(self):
        # Название постановления берётся из «ИИ-документ.txt»: в надзорном
        # режиме оно без «по обращению» (чистка заголовка в модели).
        decree = _doc("decree")
        self.assertEqual(decree.title(), "О возбуждении уголовного дела")
        self.assertEqual(_doc("review").title(),
                         "О возбуждении уголовного дела по обращению")

    def test_the_per_page_rows_reach_the_materials_section(self):
        for mode in ("review", "decree"):
            case = _answered(mode)
            fields = {"number": "DJA-1", "materials": "", "materials_links": ""}
            with self.subTest(mode=mode):
                self.assertGreaterEqual(
                    dossier.apply_per_page_materials(fields, case), 1)
                page = dossier.dossier_html(fields, "1")
                self.assertIn(PAGE_LINK, page)
                self.assertIn('<a href="' + PAGE_LINK, page)

    def test_the_self_check_flags_a_lost_link(self):
        for mode in ("review", "decree"):
            case = _answered(mode)
            fields = {"number": "DJA-08122026JR-01", "materials": "",
                      "materials_links": ""}
            dossier.apply_per_page_materials(fields, case)
            notes = dossier.check_dossier(fields, case)
            with self.subTest(mode=mode):
                self.assertTrue(any(ROUND_LINK in note and "не попали в раздел"
                                    in note for note in notes), notes)

    def test_the_lost_link_is_returned_by_the_clarify_round(self):
        for mode in ("review", "decree"):
            case = _answered(mode)
            notes = ["Ссылки из материалов дела не попали в раздел "
                     f"«VI. МАТЕРИАЛЫ ДЕЛА»: {ROUND_LINK}"]
            text = dossier.dossier_clarify_request(
                case, {"number": "DJA-1", "materials": ""}, notes, "DJA-1",
                mode=mode)
            with self.subTest(mode=mode):
                self.assertIn("ССЫЛКИ, КОТОРЫЕ НАДО ВЕРНУТЬ В ДЕЛО:", text)
                self.assertIn(ROUND_LINK, text)

    def test_a_bare_domain_is_replaced_by_the_full_link(self):
        # `restore_links`: ИИ написал «youtube.com» — клиент подставляет полную
        # ссылку прокурора из памяти дела, и она становится кликабельной.
        for mode in ("review", "decree"):
            case = _answered(mode)
            fields = {"number": "DJA-1",
                      "materials": "Видеозапись задержания: youtu.be",
                      "materials_links": ""}
            with self.subTest(mode=mode):
                self.assertEqual(dossier.restore_material_links(fields, case),
                                 1)
                self.assertIn(ROUND_LINK, fields["materials"])


# --------------------------------------------------------------------------- #
#  Находка: один номер сотрудника — одно упоминание и в «УСТАНОВИЛ»
# --------------------------------------------------------------------------- #

class OneNumberOneMentionTests(unittest.TestCase):
    """Правило v86 `one_number_one_mention` доведено до раздела «УСТАНОВИЛ»."""

    def test_the_number_is_not_repeated_by_the_requisites(self):
        doc = _doc("decree", established=(
            "07.12.2026 в 16:00 выявлен факт нарушения законодательства со "
            "стороны сотрудника Полицейского департамента г. Лос-Сантос с "
            "идентификационным знаком № 1000."))
        facts = doc.facts_text()
        self.assertEqual(facts.count("1000"), 1, facts)
        self.assertIn(f"Установлено, что {SUBJECT_DEPT} {SUBJECT}.", facts)

    def test_the_number_is_printed_when_the_ai_did_not_name_it(self):
        facts = _doc("decree").facts_text()
        self.assertEqual(facts.count(SUBJECT_ID), 1, facts)
        self.assertIn(f"Установлено, что {SUBJECT_DEPT} {SUBJECT}, "
                      f"удостоверение № {SUBJECT_ID}.", facts)

    def test_only_the_known_number_is_dropped(self):
        doc = gdata.PostanovlenieProkurora.from_dict({
            "gov_mode": "decree",
            "subject_name": "Иванов Иван; Петров Пётр",
            "subject_id": "2283; 14278",
            "subject_department": "LSCSD; Офис Генерального прокурора",
            "established": "Проверка показала: сотрудник LSCSD с "
                           "опознавательным знаком № 2283 нарушил порядок."})
        facts = doc.facts_text()
        self.assertEqual(facts.count("2283"), 1, facts)
        self.assertIn("удостоверение № 14278", facts)

    def test_the_helper_is_pinned(self):
        code = _code(_func("postanovlenie_prokuror_data.py",
                           "drop_known_numbers"))
        self.assertIn("_SUBJECT_NUMBER_RE", code)
        self.assertIn("known", code)
        appended = _code(_func("postanovlenie_prokuror_data.py",
                               "append_subject_requisites"))
        self.assertIn("drop_known_numbers(phrase, raw)", appended)


# --------------------------------------------------------------------------- #
#  Находка: локальные импорты `gov_modes` убраны во ВСЕХ модулях продукта
# --------------------------------------------------------------------------- #

class GmodesImportTests(unittest.TestCase):
    """Решение v87 `gmodes_unbound_fix` распространено на весь продукт."""

    PRODUCT = ("main.py", "gov_case.py", "dossier.py", "ogp_stages.py",
               "ai_request.py", "postanovlenie_prokuror_ui.py",
               "postanovlenie_prokuror_data.py", "doc_layout.py",
               "gov_modes.py", "law_refs.py")

    def test_no_function_imports_gov_modes_locally(self):
        for name in self.PRODUCT:
            tree = ast.parse(_src(name))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef,
                                         ast.AsyncFunctionDef)):
                    continue
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Import):
                        for alias in sub.names:
                            self.assertNotEqual(
                                alias.name.split(".")[0], "gov_modes",
                                f"{name}:{sub.lineno} в {node.name} — локальный "
                                "импорт gov_modes")

    def test_the_modules_that_use_modes_import_it_at_module_level(self):
        for name in ("main.py", "gov_case.py", "dossier.py", "ogp_stages.py",
                     "ai_request.py", "postanovlenie_prokuror_ui.py",
                     "postanovlenie_prokuror_data.py"):
            tree = ast.parse(_src(name))
            module_level = {alias.asname or alias.name.split(".")[0]
                            for node in tree.body
                            if isinstance(node, ast.Import)
                            for alias in node.names}
            with self.subTest(module=name):
                self.assertTrue(module_level & {"modes", "gmodes"},
                                f"{name}: нет модульного импорта gov_modes")


# --------------------------------------------------------------------------- #
#  Критерий 5: один и тот же документ в двух режимах
# --------------------------------------------------------------------------- #

class TheSameDecreeInBothModesTests(unittest.TestCase):
    """Постановление о возбуждении уголовного дела в обоих режимах."""

    POINTS = ["Возбудить уголовное дело в отношении сотрудника Полицейского "
              "департамента г. Лос-Сантос с идентификационным знаком № 1000 по "
              "признакам преступлений, предусмотренных частью 2 статьи 16.1.1 "
              "Уголовного кодекса штата San-Andreas.",
              "Поручить проведение предварительного следствия следственному "
              "подразделению Полицейского департамента г. Лос-Сантос.",
              "Уведомить прокурора о принятом решении в течение 24 часов."]

    def texts(self, mode):
        doc = _doc(mode)
        doc.points = list(self.POINTS)
        return doc.title(), doc.preamble(), doc.to_document_txt()

    def test_the_titles_differ_only_by_the_mode_wording(self):
        review_title, decree_title = self.texts("review")[0], \
            self.texts("decree")[0]
        self.assertEqual(review_title,
                         "О возбуждении уголовного дела по обращению")
        self.assertEqual(decree_title, "О возбуждении уголовного дела")

    def test_the_preambles_differ_by_the_mode(self):
        review, decree = self.texts("review")[1], self.texts("decree")[1]
        self.assertIn("рассмотрев обращение гражданина Levi Killas от "
                      "06.12.2026", review)
        self.assertIn("главой II Регламента подачи обращений", review)
        self.assertNotIn("надзорн", review.lower())
        self.assertIn("осуществляя надзорную деятельность", decree)
        # Дата надзорной вводной — дата и время события, а не дата обращения.
        self.assertIn("рассмотрев материалы надзорной деятельности от "
                      "07.12.2026", decree)
        self.assertNotIn("Регламента подачи обращений", decree)
        self.assertNotIn("Levi Killas", decree)

    def test_the_numbers_follow_the_mode(self):
        self.assertIn("ПОСТАНОВЛЕНИЕ № 0001-2", self.texts("review")[2])
        self.assertIn("ПОСТАНОВЛЕНИЕ № 0001-1", self.texts("decree")[2])

    def test_the_resolution_is_the_same_in_both_modes(self):
        # Пункты ИИ клиент не переписывает: решение `ai_only_documents`.
        for mode in ("review", "decree"):
            text = self.texts(mode)[2]
            with self.subTest(mode=mode):
                for point in self.POINTS:
                    self.assertIn(point.rstrip("."), text)

    def test_the_established_section_is_the_same_in_both_modes(self):
        review, decree = self.texts("review")[2], self.texts("decree")[2]
        marker = "УСТАНОВИЛ:"
        self.assertEqual(review.split(marker, 1)[1].split("ПОСТАНОВИЛ:", 1)[0],
                         decree.split(marker, 1)[1].split("ПОСТАНОВИЛ:", 1)[0])

    def test_the_handwritten_field_never_reaches_the_document(self):
        for mode in ("review", "decree"):
            text = self.texts(mode)[2]
            with self.subTest(mode=mode):
                self.assertNotIn("Рукописное поле обстоятельств", text)
                self.assertNotIn("Обстоятельства:", text)


# --------------------------------------------------------------------------- #
#  Документы правки
# --------------------------------------------------------------------------- #

class DocsTests(unittest.TestCase):
    """Правка описана там же, где и выпуск: README, «НАВИГАЦИЯ», АУДИТ §25."""

    def test_the_release_readme_carries_the_correction(self):
        text = _src("README.md")
        self.assertIn("Ran 2824", text)
        self.assertIn("РАБОТА НАД ОШИБКАМИ ВЫПУСКА (правка 2)", text)
        self.assertIn("tests/test_v87_1_audit.py", text)
        self.assertIn("ПРИМЕР_два_режима.md", text)

    def test_the_fixes_file_carries_the_correction(self):
        text = _src("ИСПРАВЛЕНИЯ_v87.md")
        self.assertIn("Работа над ошибками выпуска v87 — разделение двух "
                      "режимов (правка 2)", text)
        for mark in ("mode_split_documents", "one_round_label",
                     "one_number_in_facts", "decree_numbering_only",
                     "Ran 2824", "ПРИМЕР_два_режима.md"):
            self.assertIn(mark, text)

    def test_the_example_file_shows_both_modes(self):
        path = ROOT / "ПРИМЕР_два_режима.md"
        self.assertTrue(path.is_file(), "нет ПРИМЕР_два_режима.md")
        text = path.read_text(encoding="utf-8")
        # Пин переписан в v89 (решения пользователя `mode_names` и
        # `row_numbered`): разделы примера зовутся по именам каталога —
        # «Постановление по обращению» и «Постановление по ситуации», — а
        # постановление первого шага цепочки в обоих режимах имеет номер
        # «0001-2» (шаг 1 прокурора — описание ситуации, постановления по нему
        # нет). Язык режимов в документе сохранён.
        self.assertIn("## Режим «Постановление по обращению»", text)
        self.assertIn("## Режим «Постановление по ситуации»", text)
        self.assertIn("ПОСТАНОВЛЕНИЕ № 0001-2", text)
        self.assertIn("О возбуждении уголовного дела по обращению", text)
        self.assertIn("рассмотрев материалы надзорной деятельности", text)
        self.assertIn("Шаг 1 — Описание ситуации", text)

    def test_navigation_carries_the_correction(self):
        path = REPO / "НАВИГАЦИЯ.md"
        if not path.is_file():
            self.skipTest("нет НАВИГАЦИЯ.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("### 5.18 Итоги работы над ошибками выпуска v87", text)
        self.assertIn("v87 = 2824", text)
        self.assertIn("РАБОТА НАД ОШИБКАМИ ВЫПУСКА v87 (правка 2)", text)
        self.assertIn("gov_modes.shown_round_label", text)
        self.assertIn("drop_known_numbers", text)

    def test_the_audit_carries_section_25(self):
        path = REPO / "АУДИТ_отвергнутые_решения.md"
        if not path.is_file():
            self.skipTest("нет АУДИТ_отвергнутые_решения.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("## 25. Работа над ошибками выпуска v87", text)
        for mark in ("### 25.1 `same_release_folder`",
                     "### 25.2 `mode_split_documents`",
                     "### 25.5 `one_round_label`",
                     "### 25.6 `one_number_in_facts`",
                     "### 25.8 `links_are_asked_and_gated`",
                     "### 25.10 Грабли работы над ошибками"):
            self.assertIn(mark, text)

    def test_the_material_archive_carries_the_example(self):
        # Общий архив материала в «Ответ» (правило v85 `docs_plus_promt`):
        # пример двух режимов прокурор получает вместе с документами выпуска.
        archive = REPO / "Ответ" / "Документы_выпуска_v87.tar.gz"
        if not archive.is_file():
            self.skipTest("общий архив материала ещё не собран")
        import tarfile
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        for required in ("ПРИМЕР_два_режима.md", "ИСПРАВЛЕНИЯ_v87.md",
                         "promt 1.52.txt"):
            self.assertIn(required, names)

    def test_the_programme_archive_carries_the_new_pins(self):
        archive = REPO / "Ответ" / "TestLegalUniversal_v92_полная_версия.tar.gz"
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        import tarfile
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        for required in ("tests/test_v87_1_audit.py", "ПРИМЕР_два_режима.md"):
            self.assertIn(prefix + required, names)

    def test_the_release_marks_are_untouched(self):
        # Пин переписан в v88 (АУДИТ §25.1): правка выпуска v87 отметки
        # своего выпуска не меняла — они заморожены в папке v87, а текущая
        # папка несёт отметки нового выпуска.
        import config
        frozen = REPO / "TestLegalUniversal_v87"
        if (frozen / "config.py").is_file():
            text = (frozen / "config.py").read_text(encoding="utf-8")
            self.assertIn('CURRENT_VERSION = "2.43.0"', text)
            self.assertIn("universal-embedded-v87",
                          (frozen / "diagnostics.py")
                          .read_text(encoding="utf-8"))
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn("2.48.0.0", _src("СБОРКА_NUITKA.txt"))
        self.assertTrue((REPO / "Для новой версии" / "Текущий промт" /
                         "promt 1.52.txt").is_file())


if __name__ == "__main__":
    unittest.main()
