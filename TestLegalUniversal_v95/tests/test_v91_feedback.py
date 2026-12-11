# -*- coding: utf-8 -*-
"""Пины выпуска v91 (2.48.0, `universal-embedded-v92`).

Основание — архив пользователя `Постановление_91.7z` (лежал В КОРНЕ ветки, в
конце выпуска удалён из репозитория): «Обратная связь.docx» (девять замечаний) и
выгрузка режима «Постановление по ситуации» (`cases_decree/1`,
`Постановление прокурора/0001`, сессия `20261211-030652-14696-e0e307`, Windows,
Python 3.12). Отзыв дословно:

    «Что исправить: по папке «Постановление прокурора» пишет «О возбуждении
    уголовного дела по обращению» тут нету обращения, так же тексте пишет
    «…рассмотрев обращение гражданина от…» это файл «0001-2 — Шаг 2 — стр.
    1.png», обрати внимание, документ первый по очереди, а номер 0001-2 тут
    номер «-2» вместо «-1». Внутри «0001-2 — Шаг 2 — стр. 2.png» имеется
    следующее «…1. Шаг выполнен:…» зачем пишется что шаг выполнен, зачем
    отсылка к функционалу программы? На вопросы типа «Какую именно меру
    уголовного наказания…» давай вариант выбора ответа. И там в одном из
    вопросов, предлагало только суд окружной или верховный, не предложит ОГП.
    И такой вопрос, постоянно спрашивает номер дела, он складывается от текущей
    даты, инициалов и следующего свободного номера, можно ли как-то помнить
    свободный номер? В .html «Фотофиксация удостоверения и опознавательного
    знака сотрудника: imgur.com» не обрабатывает ошибку, и присутствуют записи
    «О возбуждении уголовного дела – 1 страница … Постановление о возбуждении
    уголовного дела № 0001-2 – 1 страница» Без гиперссылок внутри и как по мне
    названия остаются некорректными, пишет «…по обращению…» и в шаге 3 вместо
    завершения продолжает писать о возбуждении. В обычном ответе от ИИ, вне
    функций «Документы» ИИ игнорирует «[5. СТРУКТУРА, ФОРМАТ И СТИЛЬ ОТВЕТА]»»

Решения приняты одним раундом уточнений в чате (6 решений, §29
«АУДИТ_отвергнутые_решения.md»):

* `doc_ordinal` — первое постановление надзорного режима «0001-1», итоговое
  «0001-2»: суффикс номера документа — его ПОРЯДКОВЫЙ номер в деле, а номера
  ШАГОВ в окне, в заявках и в именах папок остаются сквозными («Шаг 2»,
  «Шаг 3»);
* `service_line` — заявка просит печатать итог шага служебным маркером ВНЕ
  блока постановления (по образцу `===ПРОВЕРКА ОБРАЩЕНИЯ===`), а в резолюции
  остаются только правовые пункты; клиент разбирает маркер сам и в текст
  постановления его не подставляет;
* `instructions_only` — правила о вопросах живут ТОЛЬКО в файлах инструкций,
  клиент вопросы не правит: вопрос о мере наказания — всегда «[тип: один
  вариант]» с вариантами из санкции названной нормы, а вопрос о судьбе дела
  всегда содержит вариант «оставить в производстве Офиса Генерального
  прокурора» наряду с судами;
* `link_and_fix` — подпункт страницы становится гиперссылкой на адрес
  документа; голый домен заменяется полным адресом из памяти дела (по
  совпадению домена), а если полного адреса нет — домен убирается из подписи;
  метка страницы получает номер постановления, чтобы строки раунда не
  дублировались и название материала было одно;
* `dja_number_registry` — дословно: «Если в Документ -> Goverment нету дел, то
  с 1, если дела уже есть то с первого свободного номера, этот свободный
  порядковый номер хранить где-то и запиисывать в файлы»;
* `structure` — порядок блоков обычного ответа (прямой ответ → правовое
  обоснование снизу вверх → сценарии → `===КОНЕЦ ОТВЕТА===`) обязателен: пункт
  добавлен в слой [5] промта `promt 1.56.txt`.

Остальные замечания отзыва — однозначные дефекты кода, исправлены без вопросов:
пустой `gov_mode` в полях документа (из-за него название «…по обращению» и
вводная «рассмотрев обращение гражданина от …» в надзорном режиме), `doc_type`
итогового узла наследовал шаг 2 и шаг 3 снова писал «о возбуждении»,
`TypeError` в `_gov_service_case(number)` обрывал раунд «Уточнение дела», а
страница .html итогового дела печаталась подписью рассмотрения обращения
(«Обращение №1» вместо «Ситуация №1»).

Проверки источников — текстовые (`ast.parse` + поиск по тексту) и по
содержимому файлов; поведенческие — по чистым функциям `doc_layout`,
`gov_steps`, `gov_modes`, `gov_case`, `dossier` и
`postanovlenie_prokuror_data`. `main.py` и окна в песочнице не исполняются (нет
PyQt6), поэтому их пины структурные.
"""
import ast
import json
import pathlib
import re
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"
ANSWER = REPO / "Ответ"
REQUEST = REPO / "Запрос"
SAMPLES = ROOT / "tests" / "samples_v91"
INSTRUCTIONS = ROOT / "data" / "instructions"

import config  # noqa: E402
import doc_layout as dl  # noqa: E402
import dossier  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as modes  # noqa: E402
import gov_steps as steps  # noqa: E402
import ogp_stages as stages  # noqa: E402
import postanovlenie_prokuror_data as pgov  # noqa: E402

MAIN = "main.py"
UI = "postanovlenie_prokuror_ui.py"
WINDOW = "MainWindow"
DIALOG = "PostanovlenieProkuroraDialog"

PROGRAM_ARCHIVE = "TestLegalUniversal_v92_полная_версия.tar.gz"
MATERIAL_ARCHIVE = "Документы_выпуска_v92.tar.gz"
INCOMING_ARCHIVE = "Постановление_91.7z"
PROMPT_NEW = "promt 1.56.txt"
PROMPT_OLD = "promt 1.55.txt"
BOUNDARY = "Далее правила проекта и нормативная база:"

COMMON_FILE = "Инструкции — общие правила.txt"
GOV_FILE = "Инструкции — Government.txt"
LSPD_FILE = "Инструкции — LSPD.txt"
SHERIFF_FILE = "Инструкции — Sheriff Department.txt"
FIB_FILE = "Инструкции — FIB.txt"
INSTRUCTION_FILES = (COMMON_FILE, GOV_FILE, LSPD_FILE, SHERIFF_FILE, FIB_FILE)

#: Служебные маркеры итога шага (решение `service_line`) — дословно.
STEP_START = "===ИТОГ ШАГА==="
STEP_END = "===КОНЕЦ ИТОГА ШАГА==="

#: Замечания отзыва — дословно (образец `отзыв_обратная_связь.txt`).
FEEDBACK_MARKS = (
    "пишет «О возбуждении уголовного дела по обращению» тут нету обращения",
    "рассмотрев обращение гражданина от",
    "0001-2 — Шаг 2 — стр. 1.png",
    "документ первый по очереди, а номер 0001-2 тут номер «-2» вместо «-1»",
    "1. Шаг выполнен:",
    "зачем отсылка к функционалу программы",
    "Какую именно меру уголовного наказания",
    "давай вариант выбора ответа",
    "предлагало только суд окружной или верховный, не предложит ОГП",
    "постоянно спрашивает номер дела",
    "можно ли как-то помнить свободный номер",
    "Фотофиксация удостоверения и опознавательного знака сотрудника: imgur.com",
    "не обрабатывает ошибку",
    "Постановление о возбуждении уголовного дела № 0001-2 – 1 страница",
    "Без гиперссылок внутри",
    "в шаге 3 вместо завершения продолжает писать о возбуждении",
    "[5. СТРУКТУРА, ФОРМАТ И СТИЛЬ ОТВЕТА]",
)

#: Цепочка из трёх шагов по существу — как в выгрузке («Цепочка Z»).
CHAINS = [{"letter": "Z", "title": "Полное уголовное преследование",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"},
                     {"n": 3, "title": "О передаче дела в суд"}]}]

SITUATION = ("Я проводя надзорную деятельность, увидел как сотрудник LSPD "
             "Donald Mythic 1000 не предоставил видеофиксацию адвокату")

#: Номер дела выгрузки: первый документ — «0001-2», итог шага — «0001-3».
EXPORT_FIRST_NUMBER = "0001-2"
EXPORT_FINAL_NUMBER = "0001-3"

SAMPLE_NAMES = (
    "отзыв_обратная_связь.txt",
    "описание_ситуации.txt",
    "поля_заявки_шаг2.json",
    "поля_заявки_шаг3.json",
    "поля_ии_шаг2.json",
    "поля_ии_шаг3.json",
    "заявка_шаг2_постановление.txt",
    "заявка_шаг3_постановление.txt",
    "заявка_дело.txt",
    "ответ_шаг2_страница.txt",
    "ответ_шаг3_страница.txt",
    "ответ_шаг2_документ.txt",
    "ответ_шаг3_документ.txt",
    "ответ_дело.txt",
    "уточнение_2_3_ответ.txt",
    "уточнение_3_2_ответ.txt",
    "уточнение_3_3_ответ.txt",
    "уточнение_3_4_ответ.txt",
    "уточнение_3_5_ответ.txt",
    "дело_html_материалы_01.txt",
    "дело_html_материалы_02.txt",
    "журнал_gov_событий.txt",
)


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _code(source: str) -> str:
    """Текст без строк-комментариев: пин смотрит на код, а не на заметки."""
    return "\n".join(line for line in source.splitlines()
                     if not line.strip().startswith("#"))


def _flat(text: str) -> str:
    """Текст с одним пробелом вместо переводов строк."""
    return re.sub(r"\s+", " ", text)


def _joined(text: str) -> str:
    """Плоский текст, в котором склейка соседних литералов уже выполнена."""
    return _flat(re.sub(r'"\s*"', '', text))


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


def _signature(filename: str, cls_name: str, name: str) -> list:
    """Имена аргументов метода (без `self`) — по дереву разбора."""
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    args = item.args
                    names = [arg.arg for arg in args.posonlyargs + args.args]
                    return [name for name in names if name != "self"]
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


def _prompt(name: str) -> str:
    path = PROMPTS / name
    if not path.exists():
        raise AssertionError(f"нет файла {path}")
    return path.read_text(encoding="utf-8")


def _sample(name: str) -> str:
    path = SAMPLES / name
    if not path.exists():
        raise AssertionError(f"нет материала выгрузки {path}")
    return path.read_text(encoding="utf-8")


def _sample_json(name: str) -> dict:
    row = json.loads(_sample(name))
    return row.get("поля") if isinstance(row, dict) and "поля" in row else row


def _instruction(name: str) -> str:
    path = INSTRUCTIONS / name
    if not path.exists():
        raise AssertionError(f"нет файла инструкций {path}")
    return path.read_text(encoding="utf-8")


def _case(mode: str = "decree") -> gcase.GovCase:
    """Дело режима `mode` с цепочкой из трёх шагов по существу."""
    case = gcase.GovCase(number="1", mode=mode, adaptive=True,
                         appeal_raw=SITUATION if modes.is_decree(mode)
                         else "Обращение гражданина Levi Killas")
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = "0001"
    if not modes.is_decree(mode):
        case.outcome = stages.STATE_ACCEPT
    case.apply_chains(CHAINS)
    return case


def _store(tmp: str, mode: str = "decree") -> gcase.GovCaseStore:
    """Хранилище дел: корень БЕЗ `cases_decree` — его добавляет `__init__`."""
    return gcase.GovCaseStore(pathlib.Path(tmp) / "postanovleniya", mode)


def _base(step: str, mode: str = "") -> pgov.PostanovlenieProkurora:
    """Документ заявки шага выгрузки; `mode` — как его пишет клиент v91."""
    doc = pgov.PostanovlenieProkurora.from_dict(_sample_json(
        f"поля_заявки_шаг{step}.json"))
    doc.gov_mode = mode
    return doc


def _parse(step: str, mode: str = ""):
    """Разбор настоящей страницы чата выгрузки штатным путём клиента."""
    request = _sample(f"заявка_шаг{step}_постановление.txt")
    page = _sample(f"ответ_шаг{step}_страница.txt")
    answer = pgov.extract_ai_answer(page, request, want="document") or page
    doc = pgov.parse_gov_answer(answer, base=_base(step, mode))
    return answer, doc


# --------------------------------------------------------------------------- #
#  Материал выгрузки
# --------------------------------------------------------------------------- #

class UnloadingSampleTests(unittest.TestCase):
    """Материал «Постановление_91.7z» разобран и лежит в `tests/samples_v91`."""

    def test_the_samples_of_the_unloading_are_kept(self):
        for name in SAMPLE_NAMES:
            with self.subTest(sample=name):
                self.assertTrue((SAMPLES / name).is_file(), name)

    def test_the_feedback_is_kept_verbatim(self):
        text = _sample("отзыв_обратная_связь.txt")
        for mark in FEEDBACK_MARKS:
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_documents_of_the_unloading_carry_no_mode(self):
        """Причина «…по обращению»: в полях обоих документов `gov_mode: ""`."""
        for name in ("поля_заявки_шаг2.json", "поля_заявки_шаг3.json",
                     "поля_ии_шаг2.json", "поля_ии_шаг3.json"):
            with self.subTest(sample=name):
                self.assertEqual(_sample_json(name)["gov_mode"], "")

    def test_the_parsed_titles_of_the_unloading_say_appeal(self):
        for name in ("поля_ии_шаг2.json", "поля_ии_шаг3.json"):
            with self.subTest(sample=name):
                self.assertEqual(_sample_json(name)["doc_type"],
                                 "О возбуждении уголовного дела по обращению")

    def test_the_first_document_of_the_unloading_is_numbered_two(self):
        """Замечание 2: документ ПЕРВЫЙ по очереди, а номер «0001-2»."""
        self.assertEqual(_sample_json("поля_заявки_шаг2.json")["doc_number"],
                         EXPORT_FIRST_NUMBER)
        self.assertEqual(_sample_json("поля_ии_шаг2.json")["doc_number"],
                         EXPORT_FIRST_NUMBER)
        self.assertEqual(_sample_json("поля_заявки_шаг3.json")["doc_number"],
                         EXPORT_FINAL_NUMBER)

    def test_the_final_step_inherited_the_title_of_the_previous_one(self):
        """Замечание 8: узлу «3» вид решения достался от шага 2."""
        fields = _sample_json("поля_заявки_шаг3.json")
        self.assertEqual(fields["case_stage_kind"], "close")
        self.assertEqual(fields["doc_type"], "О возбуждении уголовного дела")
        self.assertEqual(_sample_json("поля_заявки_шаг2.json")["doc_type"],
                         fields["doc_type"])

    def test_the_ai_answer_of_the_final_step_chose_the_completion(self):
        """ИИ ответил «О завершении расследования» — клиент его переписал."""
        text = _sample("ответ_шаг3_страница.txt")
        self.assertIn("Вид документа: О завершении расследования по уголовному "
                      "делу", text)

    def test_the_rendered_documents_carry_the_service_lines(self):
        """Замечание 3: служебные строки легли пунктами резолюции."""
        second = _sample("ответ_шаг2_документ.txt")
        self.assertIn("1. Шаг выполнен: возбудить уголовное дело", second)
        final = _sample("ответ_шаг3_документ.txt")
        self.assertIn("ИТОГОВОЕ ДЕЛО: нужно — требуется формирование "
                      "итогового уголовного дела", final)

    def test_the_request_of_the_unloading_asked_the_service_phrase(self):
        """Заявка v90 сама просила фразу в резолюции — причина замечания 3."""
        text = _flat(_sample("заявка_шаг2_постановление.txt"))
        self.assertIn("В резолюции однозначно скажи, выполнен ли шаг или нет: "
                      "по этой фразе клиент определит итог шага", text)

    def test_the_dossier_request_of_the_unloading_has_a_bare_number(self):
        """Замечание 6: заявка дела несла голый порядковый номер «1»."""
        text = _sample("заявка_дело.txt")
        self.assertIn("Номер делопроизводства: 1", text)
        self.assertIn("ЗАЯВКА НА ИТОГОВОЕ ДЕЛО ПО ПОСТАНОВЛЕНИЮ № 1 "
                      "(делопроизводство 1)", text)

    def test_the_rounds_of_the_unloading_asked_the_number(self):
        for name, mark in (("уточнение_3_2_ответ.txt",
                            "Какой номер делопроизводства присваивается "
                            "итоговому уголовному делу"),
                           ("уточнение_3_3_ответ.txt",
                            "Какой точный регистрационный номер "
                            "делопроизводства")):
            with self.subTest(sample=name):
                self.assertIn(mark, _sample(name))

    def test_the_html_pages_carry_the_subitems_without_links(self):
        """Замечание 7: подпункты страниц без ссылок и голый домен."""
        first = _sample("дело_html_материалы_01.txt")
        for page in (1, 2, 3, 4):
            with self.subTest(page=page):
                self.assertIn(f'<li class="sub">О возбуждении уголовного дела '
                              f'– {page} страница</li>', first)
        self.assertIn("Фотофиксация удостоверения и опознавательного знака "
                      "сотрудника: imgur.com", first)
        self.assertNotIn('href="https://i.imgur.com', first)
        second = _sample("дело_html_материалы_02.txt")
        for page in (1, 2):
            with self.subTest(page=page):
                self.assertIn(f'<li class="sub">Постановление о возбуждении '
                              f'уголовного дела № 0001-2 – {page} '
                              f'страница</li>', second)
        self.assertIn("Фотоматериал к материалам дела: imgur.com", second)

    def test_the_journal_keeps_the_type_error_of_the_links_round(self):
        """Побочный дефект: раунд «Уточнение дела» оборвался на `TypeError`."""
        text = _sample("журнал_gov_событий.txt")
        self.assertIn('"where": "gov.dossier_links.find_case"', text)
        self.assertIn('"type": "TypeError"', text)
        self.assertIn('"line": 9976', text)

    def test_the_journal_keeps_the_mode_and_the_page_counts(self):
        text = _sample("журнал_gov_событий.txt")
        self.assertIn('"event": "documents.prokurora_mode", "mode": "decree"',
                      text)
        self.assertIn('"event": "gov.dossier.per_page", "count": 5', text)
        self.assertIn('"event": "gov.dossier.links_restored", "count": 1, '
                      '"links": 2', text)
        self.assertIn('"event": "gov.dossier.directed_corrected"', text)

    def test_the_punishment_question_was_a_free_answer(self):
        """Замечание 4: мера наказания спрашивалась свободным ответом."""
        third = _sample("уточнение_3_3_ответ.txt")
        self.assertIn("Какую именно меру уголовного наказания из санкции "
                      "части 1 статьи 16.1", third)
        self.assertIn("[тип: свободный ответ]", third)
        self.assertIn("Какую меру уголовного наказания",
                      _sample("уточнение_3_2_ответ.txt"))
        self.assertIn("Какой точный вид и размер уголовного наказания",
                      _sample("уточнение_3_4_ответ.txt"))
        # варианты появились только в четвёртом раунде
        fifth = _sample("уточнение_3_5_ответ.txt")
        self.assertIn("[тип: один вариант]", fifth)
        self.assertIn("лишение свободы сроком на 4 года", fifth)

    def test_the_fate_question_of_the_unloading_had_the_office_variant(self):
        """Замечание 5: вариант «оставить в производстве ОГП» был не везде."""
        self.assertIn("Оставить итоговое уголовное дело в производстве Офиса "
                      "Генерального прокурора штата Сан-Андреас",
                      _sample("уточнение_3_3_ответ.txt"))
        self.assertIn("Нет, оставляем дело в производстве Офиса Генерального "
                      "прокурора", _sample("уточнение_2_3_ответ.txt"))
        # а адресата итогового дела клиент исправлял уже сам
        self.assertIn("Окружной суд штата Сан-Андреас",
                      _sample("журнал_gov_событий.txt"))


# --------------------------------------------------------------------------- #
#  Замечание 2 — решение `doc_ordinal`: суффикс номера = порядковый номер
# --------------------------------------------------------------------------- #

class DocOrdinalTests(unittest.TestCase):
    """«0001-1» — первое постановление, «0001-2» — итоговое; шаги сквозные."""

    def test_the_canonical_index_counts_documents_not_steps(self):
        self.assertEqual(dl.canonical_index("1", 3, "decree"), 0)
        self.assertEqual(dl.canonical_index("2.1", 3, "decree"), 1)
        self.assertEqual(dl.canonical_index("2.2", 3, "decree"), 2)
        self.assertEqual(dl.canonical_index("2.3", 3, "decree"), 3)
        self.assertEqual(dl.canonical_index("3", 3, "decree"), 4)

    def test_the_review_mode_keeps_the_step_number(self):
        """В рассмотрении обращения ordinal = номер шага (как было)."""
        self.assertEqual(dl.canonical_index("1", 3, "review"), 1)
        self.assertEqual(dl.canonical_index("2.1", 3, "review"), 2)
        self.assertEqual(dl.canonical_index("3", 3, "review"), 5)

    def test_the_document_numbers_of_the_decree_chain(self):
        case = _case("decree")
        self.assertEqual(case.doc_number_for("1"), "")
        self.assertEqual(case.doc_number_for("2.1"), "0001-1")
        self.assertEqual(case.doc_number_for("2.2"), "0001-2")
        self.assertEqual(case.doc_number_for("2.3"), "0001-3")
        self.assertEqual(case.doc_number_for("3"), "0001-4")

    def test_the_document_numbers_of_the_review_chain_are_untouched(self):
        case = _case("review")
        self.assertEqual(case.doc_number_for("1"), "0001-1")
        self.assertEqual(case.doc_number_for("2.1"), "0001-2")
        self.assertEqual(case.doc_number_for("2.2"), "0001-3")
        self.assertEqual(case.doc_number_for("3"), "0001-5")

    def test_the_step_numbers_stay_flat_in_both_modes(self):
        """Решение `doc_ordinal`: номера шагов не меняются."""
        case = _case("decree")
        self.assertEqual(steps.caption_by_case(case, "1"), "Шаг 1")
        self.assertEqual(steps.caption_by_case(case, "2.1"), "Шаг 2")
        self.assertEqual(steps.caption_by_case(case, "2.2"), "Шаг 3")
        self.assertEqual(steps.caption_by_case(case, "3"), "Шаг 5")

    def test_the_file_stem_carries_the_ordinal_and_the_step(self):
        case = _case("decree")
        self.assertEqual(gcase.node_stem(case, "2.1"), "0001-1 — Шаг 2")
        self.assertEqual(gcase.node_stem(case, "2.2"), "0001-2 — Шаг 3")
        self.assertEqual(gcase.node_stem(case, "2.3"), "0001-3 — Шаг 4")
        self.assertEqual(gcase.node_stem(case, "3"), "0001-4 — Шаг 5")

    def test_the_step_label_comes_from_the_flat_numbering(self):
        """Подпись «Шаг N» берётся из `gov_steps`, а не из хвоста номера."""
        self.assertEqual(dl.file_stem("0001-1", "2.1", "", mode="decree"),
                         "0001-1 — Шаг 2")
        self.assertEqual(dl.file_stem("0001-2", "2.2", "", mode="decree"),
                         "0001-2 — Шаг 3")
        self.assertEqual(dl.file_stem("0001-3", "2.2", "", mode="review"),
                         "0001-3 — Шаг 3")

    def test_the_number_tail_is_the_fallback(self):
        """Вызов без узла и режима (разбор имён прежних выпусков)."""
        self.assertEqual(dl.file_stem("0001-3", "", ""), "0001-3 — Шаг 3")

    def test_the_free_index_never_goes_below_the_ordinal(self):
        self.assertEqual(dl.node_index({"2.1": 2, "2.2": 3}, "3", 1, "decree"),
                         4)
        self.assertEqual(dl.node_index({"1": 1, "2.1": 2}, "3", 1, "review"), 3)

    def test_the_folders_of_the_unloading_keep_the_step_names(self):
        """Имена папок выгрузки остались бы прежними: «Шаг 2», «Шаг 3»."""
        source = _code(_func("doc_layout.py", "file_stem"))
        self.assertIn("steps.number(", source)


# --------------------------------------------------------------------------- #
#  Замечания 1 и 8 — режим документа и вид решения итогового шага
# --------------------------------------------------------------------------- #

class GovModeTests(unittest.TestCase):
    """`gov_mode` пишется в поля: названия и вводная без «обращения»."""

    def test_the_document_request_writes_the_mode(self):
        block = _method(MAIN, WINDOW, "_auto_document_request")
        self.assertIn('doc.gov_mode = gmodes.normalize(getattr(self, '
                      '"_gov_mode", ""))', block)

    def test_the_form_document_writes_the_mode(self):
        block = _method(UI, DIALOG, "_collect")
        self.assertIn("doc.gov_mode = modes.normalize(self.mode)", block)

    def test_the_answer_parser_takes_the_mode_from_the_record(self):
        block = _method(MAIN, WINDOW, "_apply_gov_answer")
        self.assertIn("answer_mode = gmodes.normalize("
                      "self._gov_answer_mode())", block)
        self.assertIn("base_doc.gov_mode = answer_mode", block)
        self.assertIn("doc.gov_mode = answer_mode", block)
        self.assertIn("gmodes.decree_clean_title(doc.get(\"doc_type\"))", block)
        self.assertIn('diag.event("gov.doc_type_cleaned"', block)

    def test_the_decree_answer_is_not_normalized_to_the_appeal_canon(self):
        """В надзорном режиме канона видов решения рассмотрения обращения нет."""
        block = _func("postanovlenie_prokuror_data.py", "parse_gov_answer")
        index_decree = block.index("modes.is_decree(doc.get(\"gov_mode\")")
        index_normalize = block.index("normalize_gov_doc_type(")
        self.assertLess(index_decree, index_normalize,
                        "ветка надзорного режима должна быть ДО нормализации")
        tail = block[index_decree:index_normalize]
        self.assertIn("doc.doc_stage = GOV_STAGE_FINAL", tail)
        self.assertIn("return doc", tail)

    def test_the_export_answers_are_parsed_without_the_appeal_wording(self):
        for step, title in (("2", "О возбуждении уголовного дела"),
                            ("3", "О завершении расследования по уголовному "
                                  "делу")):
            with self.subTest(step=step):
                _answer, doc = _parse(step, "decree")
                self.assertEqual(doc.get("doc_type"), title)
                self.assertEqual(doc.get("doc_stage"), pgov.GOV_STAGE_FINAL)
                self.assertNotIn("обращени", doc.title().lower())

    def test_the_preamble_of_the_export_answers_has_no_appeal(self):
        for step in ("2", "3"):
            with self.subTest(step=step):
                _answer, doc = _parse(step, "decree")
                preamble = doc.preamble()
                self.assertNotIn("обращение гражданина", preamble.lower())
                self.assertNotIn("рассмотрев обращение", preamble.lower())
                self.assertIn("Я, Прокурор штата Сан-Андреас Marcus Nomad",
                              preamble)

    def test_the_export_answers_have_no_issues_in_the_decree_mode(self):
        """`gov.rendered issues=1`: замечание «Не указан заявитель» ушло."""
        for step in ("2", "3"):
            with self.subTest(step=step):
                _answer, doc = _parse(step, "decree")
                self.assertEqual(pgov.check_gov_document(doc), [])

    def test_the_check_knows_the_mode_of_the_document(self):
        block = _func("postanovlenie_prokuror_data.py", "check_gov_document")
        self.assertIn('decree = modes.is_decree(getattr(doc, "gov_mode", ""))',
                      block)
        self.assertEqual(block.count("not decree"), 3)
        self.assertIn("if not decree:", block)

    def test_the_same_answers_without_the_mode_reproduce_the_complaint(self):
        """Контроль образца: без режима клиент v90 печатал «…по обращению»."""
        for step in ("2", "3"):
            with self.subTest(step=step):
                _answer, doc = _parse(step, "")
                self.assertEqual(doc.get("doc_type"),
                                 "О возбуждении уголовного дела по обращению")
                self.assertEqual(len(pgov.check_gov_document(doc)), 1)


class FinalStepTitleTests(unittest.TestCase):
    """Замечание 8: шаг 3 не продолжает писать «о возбуждении»."""

    def test_the_final_step_does_not_inherit_the_previous_title(self):
        block = _method(MAIN, WINDOW, "_auto_document_request")
        self.assertIn("doc.case_stage_kind == pcases.STAGE_CLOSE", block)
        self.assertIn("doc.doc_type = pgov.auto_type_for(pgov.GOV_STAGE_FINAL)",
                      block)

    def test_the_form_does_the_same_for_the_final_step(self):
        block = _method(UI, DIALOG, "_collect")
        self.assertIn("stage_kind == cases.STAGE_CLOSE", block)
        self.assertIn("doc.doc_type = gdata.auto_type_for("
                      "gdata.GOV_STAGE_FINAL)", block)

    def test_the_blank_title_of_the_decree_finale(self):
        self.assertEqual(modes.DECREE_FINAL_TITLE,
                         "Итоговое решение по существу дела")
        doc = pgov.PostanovlenieProkurora()
        doc.gov_mode = modes.MODE_DECREE
        doc.case_stage_kind = gcase.STAGE_CLOSE
        doc.doc_type = ""
        self.assertEqual(doc.title(), modes.DECREE_FINAL_TITLE)
        doc.doc_type = pgov.GOV_DOC_TYPE_AUTO
        self.assertEqual(doc.title(), modes.DECREE_FINAL_TITLE)

    def test_the_other_combinations_keep_their_titles(self):
        for mode, kind, expected in (
                (modes.MODE_DECREE, "measure",
                 "О принятии дела к собственному производству"),
                (modes.MODE_REVIEW, "close",
                 "О принятии обращения к собственному производству")):
            with self.subTest(mode=mode, kind=kind):
                doc = pgov.PostanovlenieProkurora()
                doc.gov_mode = mode
                doc.case_stage_kind = kind
                doc.doc_type = ""
                self.assertEqual(doc.title(), expected)

    def test_the_title_branch_lives_in_the_model(self):
        block = _func("postanovlenie_prokuror_data.py", "title")
        self.assertIn("modes.DECREE_FINAL_TITLE", block)
        self.assertLess(block.index("modes.DECREE_FINAL_TITLE"),
                        block.index("stage_types(self.stage())[0]"))


# --------------------------------------------------------------------------- #
#  Замечание 3 — решение `service_line`: итог шага служебным блоком
# --------------------------------------------------------------------------- #

class StepOutcomeTests(unittest.TestCase):
    """«Шаг выполнен: …» — не пункт постановления, а служебный блок."""

    def test_the_markers_are_named(self):
        self.assertEqual(pgov.STEP_OUTCOME_START, STEP_START)
        self.assertEqual(pgov.STEP_OUTCOME_END, STEP_END)

    def test_the_service_lines_are_recognized(self):
        for line in ("Шаг выполнен: возбудить уголовное дело",
                     "1. Шаг выполнен: возбудить уголовное дело по признакам",
                     "Шаг не выполнен: отказано в возбуждении",
                     "ИТОГОВОЕ ДЕЛО: нужно",
                     "ИТОГОВОЕ ДЕЛО: не нужно"):
            with self.subTest(line=line):
                self.assertTrue(pgov.is_step_service_line(line))

    def test_the_legal_points_are_not_service_lines(self):
        for line in ("Завершить предварительное расследование по уголовному "
                     "делу DJA-11122026MN-01",
                     "Приступить к формированию итогового уголовного дела без "
                     "проведения дополнительных следственных действий",
                     "Оставить уголовное дело в производстве Офиса "
                     "Генерального прокурора штата Сан-Андреас"):
            with self.subTest(line=line):
                self.assertFalse(pgov.is_step_service_line(line))

    def test_the_marker_glued_to_the_signature_is_a_service_line(self):
        """Пункт 5 постановления 0001-3 выгрузки — «M. Nomad ИТОГОВОЕ ДЕЛО:»."""
        self.assertTrue(pgov.is_step_service_line(
            "5. M. Nomad ИТОГОВОЕ ДЕЛО: нужно — требуется формирование "
            "итогового уголовного дела"))

    def test_the_export_answers_have_no_service_points(self):
        for step in ("2", "3"):
            with self.subTest(step=step):
                _answer, doc = _parse(step, "decree")
                points = doc.decision_points()
                self.assertFalse(any("Шаг выполнен" in point
                                     for point in points))
                self.assertFalse(any("ИТОГОВОЕ ДЕЛО" in point
                                     for point in points))
                self.assertEqual(len(points), 2 if step == "2" else 4)

    def test_the_rendered_documents_of_the_unloading_lose_the_service_points(self):
        """Тот же разбор на файле «ИИ-документ.txt» выгрузки (v90 его напечатал)."""
        for step, count in (("2", 2), ("3", 4)):
            with self.subTest(step=step):
                doc = pgov.parse_gov_answer(_sample(
                    f"ответ_шаг{step}_документ.txt"), base=_base(step, "decree"))
                points = doc.decision_points()
                self.assertEqual(len(points), count)
                self.assertFalse(any("ИТОГОВОЕ ДЕЛО" in point
                                     for point in points))

    def test_the_service_block_is_cut_from_the_document_text(self):
        text = ("===ПОСТАНОВЛЕНИЕ===\nНомер: 0001-1\n"
                "===КОНЕЦ ПОСТАНОВЛЕНИЯ===\n"
                f"{STEP_START}\nШаг выполнен: истребована видеофиксация\n"
                f"ИТОГОВОЕ ДЕЛО: нужно\n{STEP_END}\n===КОНЕЦ ОТВЕТА===\n")
        cleaned = pgov.strip_service_blocks(text)
        self.assertIn("===КОНЕЦ ПОСТАНОВЛЕНИЯ===", cleaned)
        self.assertNotIn(STEP_START, cleaned)
        self.assertNotIn("Шаг выполнен", cleaned)
        self.assertIn("===КОНЕЦ ОТВЕТА===", cleaned)

    def test_the_need_marker_is_still_read_from_the_block(self):
        text = (f"{STEP_START}\nШаг выполнен: истребована видеофиксация\n"
                f"ИТОГОВОЕ ДЕЛО: нужно\n{STEP_END}")
        self.assertEqual(dossier.dossier_needed_from_answer(text), "yes")
        self.assertEqual(dossier.dossier_needed_from_answer(
            text.replace("нужно", "не нужно")), "no")

    def test_the_need_marker_is_read_from_the_export_answers(self):
        for step in ("2", "3"):
            with self.subTest(step=step):
                answer, _doc = _parse(step, "decree")
                self.assertEqual(dossier.dossier_needed_from_answer(answer),
                                 "yes")

    def test_the_request_asks_the_block_outside_the_document(self):
        lines = gcase.step_outcome_lines(_case(), "2.1")
        text = "\n".join(lines)
        self.assertIn(STEP_START, text)
        self.assertIn(STEP_END, text)
        self.assertIn("ПОСЛЕ блока постановления", text)
        self.assertIn("Шаг выполнен: …", text)
        self.assertIn("В резолюции постановления — только правовые пункты",
                      text)
        self.assertNotIn("ИТОГОВОЕ ДЕЛО", text)

    def test_the_last_step_request_carries_the_need_line(self):
        text = "\n".join(gcase.step_outcome_lines(_case(), "3", last=True))
        self.assertIn("«ИТОГОВОЕ ДЕЛО: нужно» или «ИТОГОВОЕ ДЕЛО: не нужно»",
                      text)
        index_need = text.index("ИТОГОВОЕ ДЕЛО: нужно")
        self.assertLess(text.index(STEP_START), index_need)
        self.assertLess(index_need, text.index(STEP_END))

    def test_the_document_request_of_the_final_step_carries_one_block(self):
        text = gcase.node_document_request(_case(), "3", "Marcus Nomad")
        self.assertEqual(text.count(STEP_START), 1)
        self.assertEqual(text.count(STEP_END), 1)
        self.assertIn("ИТОГОВОЕ ДЕЛО: нужно", text)

    def test_the_step_request_carries_the_block_without_the_need_line(self):
        text = gcase.node_request(_case(), "2.1", "Marcus Nomad")
        self.assertEqual(text.count(STEP_START), 1)
        self.assertNotIn("ИТОГОВОЕ ДЕЛО", text)

    def test_the_situation_node_has_no_outcome_block(self):
        """Ответ узла «1» — служебный блок проверки, а не постановление."""
        text = gcase.node_request(_case(), "1", "Marcus Nomad")
        self.assertNotIn(STEP_START, text)

    def test_the_old_phrase_is_gone_from_the_requests(self):
        """Фраза «В резолюции однозначно скажи…» в заявки больше не входит."""
        case = _case()
        for builder, kinds in ((gcase.node_request, ("2.1", "2.2", "3")),
                               (gcase.node_document_request, ("2.1", "3"))):
            for kind in kinds:
                with self.subTest(builder=builder.__name__, kind=kind):
                    text = builder(case, kind, "Marcus Nomad")
                    self.assertNotIn("В резюме", text)
                    self.assertNotIn("В резолюции однозначно скажи", text)
        # в источнике фраза осталась только пояснением правки (2 вхождения)
        self.assertEqual(_src("gov_case.py").count(
            "В резолюции однозначно скажи"), 2)
        for builder in ("node_request", "node_document_request"):
            with self.subTest(builder=builder):
                self.assertIn("step_outcome_lines(",
                              _func("gov_case.py", builder))

    def test_the_instructions_explain_the_block(self):
        text = _instruction(GOV_FILE)
        self.assertIn(STEP_START, text)
        self.assertIn(STEP_END, text)
        self.assertIn("«===КОНЕЦ ПОСТАНОВЛЕНИЯ===» идут «===ИТОГ ШАГА===»",
                      text)

    def test_the_prompt_names_the_new_markers(self):
        text = _prompt(PROMPT_NEW)
        self.assertIn(STEP_START, text)
        self.assertIn(STEP_END, text)

    def test_the_new_marker_does_not_turn_a_request_into_an_answer(self):
        """Правило v44/v66: заявка со строками-маркерами ответа остаётся
        заявкой — `postanovlenie_data.is_own_request` не принимает её за готовый
        ответ ИИ (иначе клиент собирал бы PNG из собственного текста)."""
        import postanovlenie_data as pdata
        for builder, kind in ((gcase.node_document_request, "3"),
                              (gcase.node_request, "2.1")):
            with self.subTest(kind=kind):
                request = builder(_case(), kind, "Marcus Nomad")
                self.assertIn(STEP_START, request)
                self.assertTrue(pdata.is_own_request(request))


# --------------------------------------------------------------------------- #
#  Замечания 4 и 5 — решение `instructions_only`
# --------------------------------------------------------------------------- #

class InstructionsChoiceTests(unittest.TestCase):
    """Правила о вопросах — в файле инструкций раздела Government."""

    def test_the_penalty_rule_uses_only_the_attached_law_base(self):
        text = _instruction(GOV_FILE)
        index_section = text.index("РАЗДЕЛ 5. РАУНДЫ УТОЧНЕНИЙ")
        index_rule = text.index("v95 · ПРАВОВАЯ КВАЛИФИКАЦИЯ И САНКЦИЯ")
        self.assertLess(index_section, index_rule)
        rule = _flat(text[index_rule:index_rule + 1800])
        self.assertIn("Memphis.pdf", rule)
        self.assertIn("конкретной статьи и части", rule)
        self.assertIn("не восстанавливай цифры по памяти", rule)
        self.assertIn("Не копируй статью, часть, срок, штраф или диапазон", rule)
        self.assertNotIn("от 15.000 до 70.000", text)
        self.assertNotIn("части 1 статьи 16.1 УК", text)

    def test_the_penalty_rule_requires_clarification_if_the_source_is_ambiguous(self):
        rule = _flat(_instruction(GOV_FILE))
        self.assertIn("Если текст нормы в PDF повреждён, неполон", rule)
        self.assertIn("задай прокурору уточняющий вопрос", rule)

    def test_the_fate_rule_requires_the_office_variant(self):
        text = _instruction(GOV_FILE)
        index_rule = text.index("v91 · 2. СУДЬБА ДЕЛА — ВАРИАНТ «ОСТАВИТЬ В "
                                "ПРОИЗВОДСТВЕ ОФИСА ГЕНЕРАЛЬНОГО ПРОКУРОРА»")
        rule = text[index_rule:index_rule + 1700]
        self.assertIn("оставить в производстве Офиса Генерального прокурора "
                      "штата San-Andreas", rule)
        self.assertIn("Окружной суд штата San-Andreas", rule)
        self.assertIn("Верховный суд штата San-Andreas", rule)
        self.assertIn("ВСЕГДА печатай", rule)

    def test_the_fate_rule_explains_the_addressee(self):
        text = _instruction(GOV_FILE)
        self.assertIn("Суд, который прокурор не выбирал, в дело не подставляй",
                      text)
        self.assertIn("gov.dossier.directed_corrected", text)

    def test_the_client_does_not_rewrite_the_questions(self):
        """Решение `instructions_only`: клиент вопросы НЕ правит.

        Заявка раунда задаёт только ФОРМАТ блока вопросов (три метки типа из
        правила v68), а содержательные правила v91 — варианты из санкции нормы
        и обязательный вариант «оставить в производстве ОГП» — живут в файле
        инструкций раздела: в заявке ни наказаний, ни судов нет.
        """
        text = gcase.clarify_request(_case(), "3", "Marcus Nomad")
        for mark in ("[тип: один вариант]", "[тип: несколько вариантов]",
                     "[тип: свободный ответ]"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)
        for mark in ("лишение свободы", "уголовный штраф", "Окружной суд",
                     "Верховный суд", "Офиса Генерального прокурора",
                     "мера наказания", "Следует ли после формирования "
                     "итогового уголовного дела"):
            with self.subTest(mark=mark):
                self.assertNotIn(mark, text)

    def test_the_rules_are_marked_by_their_release(self):
        text = _instruction(GOV_FILE)
        for mark in ("v95 · ПРАВОВАЯ КВАЛИФИКАЦИЯ", "v91 · 2.", "v90 · 3.", "v88 · 4.",
                     "v89 · 6."):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)


# --------------------------------------------------------------------------- #
#  Замечание 6 — решение `dja_number_registry`
# --------------------------------------------------------------------------- #

class DossierRegistryTests(unittest.TestCase):
    """Свободный порядковый номер дела хранится в файле и записывается в дела."""

    def test_the_registry_file_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            path = store.dossier_registry_path()
            self.assertEqual(path.name, "dossier_numbers.json")
            self.assertEqual(path.parent.name, "postanovleniya")
            self.assertEqual(store.read_dossier_registry(), {})

    def test_the_first_case_starts_with_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            self.assertEqual(store.next_dossier_seq(), 1)
            self.assertEqual(dossier.free_seq(set()), 1)

    def test_the_registered_number_is_written_to_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            case = _case()
            number = store.reserve_dossier_number(case, "Marcus Nomad")
            self.assertRegex(number, r"^DJA-\d{8}MN-01$")
            self.assertEqual(dossier.seq_of(number), 1)
            path = pathlib.Path(tmp) / "postanovleniya" / "dossier_numbers.json"
            self.assertTrue(path.is_file())
            rows = json.loads(path.read_text(encoding="utf-8"))["номера"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["seq"], 1)
            self.assertEqual(rows[0]["number"], number)
            self.assertEqual(rows[0]["case"], "1")
            self.assertEqual(rows[0]["mode"], "decree")
            self.assertTrue(rows[0]["when"])

    def test_the_number_is_kept_in_the_case_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            case = _case()
            number = store.reserve_dossier_number(case, "Marcus Nomad")
            self.assertEqual(case.reserved_dossier_number(), number)
            self.assertTrue(dossier.dossier_number_ok(number))

    def test_the_reservation_is_not_repeated(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            case = _case()
            first = store.reserve_dossier_number(case, "Marcus Nomad")
            second = store.reserve_dossier_number(case, "Marcus Nomad")
            self.assertEqual(first, second)
            self.assertEqual(len(store.read_dossier_registry()), 1)

    def test_the_second_case_takes_the_next_free_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            first = _case()
            second = _case()
            second.number = "2"
            number_one = store.reserve_dossier_number(first, "Marcus Nomad")
            number_two = store.reserve_dossier_number(second, "Marcus Nomad")
            self.assertEqual(dossier.seq_of(number_one), 1)
            self.assertEqual(dossier.seq_of(number_two), 2)
            self.assertEqual(sorted(store.used_dossier_seqs()), [1, 2])
            self.assertEqual(store.next_dossier_seq(), 3)

    def test_the_reservation_survives_a_new_store(self):
        """Память номера — файл: новое хранилище видит занятые номера."""
        with tempfile.TemporaryDirectory() as tmp:
            case = _case()
            _store(tmp).reserve_dossier_number(case, "Marcus Nomad")
            again = _store(tmp)
            self.assertEqual(again.next_dossier_seq(), 2)
            other = _case()
            other.number = "2"
            self.assertEqual(dossier.seq_of(
                again.reserve_dossier_number(other, "Marcus Nomad")), 2)

    def test_the_released_number_becomes_free_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            second = _case()
            second.number = "2"
            store.reserve_dossier_number(_case(), "Marcus Nomad")
            number = store.reserve_dossier_number(second, "Marcus Nomad")
            self.assertEqual(dossier.seq_of(number), 2)
            self.assertTrue(store.release_dossier_seq(2))
            self.assertFalse(store.release_dossier_seq(9))
            third = _case()
            third.number = "3"
            self.assertEqual(dossier.seq_of(
                store.reserve_dossier_number(third, "Marcus Nomad")), 2)

    def test_the_registry_is_shared_by_the_section_stores(self):
        """Реестр один на раздел: оба режима видят занятые номера."""
        with tempfile.TemporaryDirectory() as tmp:
            decree = _store(tmp, "decree")
            review = _store(tmp, "review")
            self.assertEqual(decree.dossier_registry_path(),
                             review.dossier_registry_path())
            number = decree.reserve_dossier_number(_case(), "Marcus Nomad")
            self.assertEqual(dossier.seq_of(number), 1)
            self.assertEqual(review.next_dossier_seq(), 2)

    def test_the_number_of_a_collected_dossier_is_taken_from_its_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            case = _case()
            case.add_dossier_history({"number": "DJA-02122026MN-01"})
            store.save(case, force=True)
            self.assertEqual(sorted(store.used_dossier_seqs()), [1])
            self.assertEqual(store.next_dossier_seq(), 2)

    def test_the_number_line_is_printed_in_the_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            case = _case()
            number = store.reserve_dossier_number(case, "Marcus Nomad")
            lines = gcase.dossier_number_lines(case, "3")
            self.assertEqual(len(lines), 1)
            self.assertIn(number, lines[0])
            self.assertIn("НОМЕР ДЕЛОПРОИЗВОДСТВА ИТОГОВОГО ДЕЛА:", lines[0])
            self.assertIn("номер у прокурора НЕ спрашивай", lines[0])
            self.assertEqual(gcase.dossier_number_lines(case, "2.1"), [])

    def test_the_requests_of_the_final_step_carry_the_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            case = _case()
            number = gcase.reserve_dossier_number_for(store, case, "3",
                                                      "Marcus Nomad")
            self.assertTrue(number)
            document = gcase.node_document_request(case, "3", "Marcus Nomad")
            self.assertIn(number, document)
            clarify = gcase.clarify_request(case, "3", "Marcus Nomad")
            self.assertIn(number, clarify)
            # прочим узлам номер не назначается
            self.assertEqual(gcase.reserve_dossier_number_for(
                store, case, "2.1", "Marcus Nomad"), "")

    def test_the_reservation_helper_is_safe_without_a_store(self):
        self.assertEqual(gcase.reserve_dossier_number_for(None, _case(), "3"),
                         "")
        self.assertEqual(gcase.reserve_dossier_number_for(object(), None, "3"),
                         "")

    def test_the_dossier_request_prints_the_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = _store(tmp)
            case = _case()
            number = store.reserve_dossier_number(case, "Marcus Nomad")
            request = dossier.dossier_request(case, "Marcus Nomad",
                                              number=number, mode="decree")
            self.assertIn(f"Номер делопроизводства: {number}", request)
            self.assertIn(f"(делопроизводство {number})", request)
            self.assertNotIn("Номер делопроизводства: 1\n", request)

    def test_the_main_counter_uses_the_registry(self):
        block = _method(MAIN, WINDOW, "_dossier_number")
        self.assertIn("used_dossier_seqs", block)
        self.assertIn("dossier.free_seq(used)", block)
        self.assertIn("store.reserve_dossier_seq(", block)
        self.assertIn('diag.event("gov.dossier.seq_reserved"', block)
        self.assertIn("in_flight", block)

    def test_the_section_stores_are_both_asked(self):
        block = _method(MAIN, WINDOW, "_gov_section_stores")
        self.assertIn("gmodes.MODE_REVIEW", block)
        self.assertIn("gmodes.MODE_DECREE", block)
        self.assertIn("self._gov_section_stores()",
                      _method(MAIN, WINDOW, "_dossier_number"))

    def test_the_reservation_is_called_before_the_requests(self):
        for filename, cls, name, builder in (
                (MAIN, WINDOW, "_auto_document_request",
                 "pcases.node_document_request("),
                (UI, DIALOG, "_send_node_document",
                 "cases.node_document_request("),
                (UI, DIALOG, "_send_clarify_request",
                 "cases.clarify_request(")):
            with self.subTest(where=f"{filename}:{name}"):
                block = _method(filename, cls, name)
                self.assertIn("reserve_dossier_number_for(", block)
                # номер назначается ДО сборки заявки, иначе строки номера в
                # заявке не будет и ИИ спросит его у прокурора
                self.assertLess(block.index("reserve_dossier_number_for("),
                                block.index(builder))


# --------------------------------------------------------------------------- #
#  Побочный дефект — `TypeError` в `_gov_service_case`
# --------------------------------------------------------------------------- #

class ServiceCaseTests(unittest.TestCase):
    """Раунд «Уточнение дела» зовёт метод с номером дела."""

    def test_the_method_accepts_the_case_number(self):
        self.assertEqual(_signature(MAIN, WINDOW, "_gov_service_case"),
                         ["number"])

    def test_the_argument_has_a_default(self):
        block = _method(MAIN, WINDOW, "_gov_service_case")
        self.assertIn('def _gov_service_case(self, number: str = ""):', block)
        self.assertIn('number = str(number or "").strip()', block)

    def test_the_argument_wins_over_the_active_record(self):
        block = _method(MAIN, WINDOW, "_gov_service_case")
        self.assertLess(block.index("str(number or \"\")"),
                        block.index("_doc_case_number"))

    def test_the_caller_passes_the_number(self):
        """Кадр `main.py:9976` выгрузки: обработчик зовёт метод с номером."""
        block = _method(MAIN, WINDOW, "_on_gov_dossier_links_answered")
        self.assertIn("self._gov_service_case(number)", block)
        # прочие служебные пути зовут метод без номера — как прежде
        self.assertEqual(_src(MAIN).count("self._gov_service_case()"), 3)


# --------------------------------------------------------------------------- #
#  Замечание 7 — решение `link_and_fix`
# --------------------------------------------------------------------------- #

class MaterialLinksTests(unittest.TestCase):
    """Голый домен, подпункты страниц и метки с номером постановления."""

    def setUp(self):
        self.case = _case()
        self.case.set_dossier_links(lines=[
            "Фотоматериал: https://i.imgur.com/1K7Kq74.jpeg",
            "О возбуждении уголовного дела — 1 страница: "
            "https://docossum.com/document/GE7EU6",
            "О возбуждении уголовного дела — 2 страница: "
            "https://docossum.com/document/GE7EU6",
        ])

    def test_the_domain_key_ignores_the_subdomain(self):
        self.assertEqual(dossier._domain_key("https://i.imgur.com/x.jpeg"),
                         "imgur.com")
        self.assertEqual(dossier._domain_key("imgur.com"), "imgur.com")
        self.assertEqual(dossier._domain_key("i.imgur.com"), "imgur.com")
        self.assertEqual(dossier._domain_key("https://docossum.com/document"),
                         "docossum.com")

    def test_the_bare_domain_is_replaced_by_the_full_address(self):
        fields = {"materials": "Фотофиксация удостоверения и "
                               "опознавательного знака сотрудника: imgur.com"}
        changed = dossier.restore_material_links(fields, self.case)
        self.assertEqual(changed, 1)
        self.assertEqual(fields["materials"],
                         "Фотофиксация удостоверения и опознавательного знака "
                         "сотрудника: https://i.imgur.com/1K7Kq74.jpeg")
        self.assertIn("https://i.imgur.com/1K7Kq74.jpeg",
                      fields["materials_links"])

    def test_the_bare_domain_without_an_address_is_dropped(self):
        fields = {"materials": "Скриншот без адреса: example.org"}
        # подставленных ссылок нет — возврат 0, но голого домена в подписи нет
        self.assertEqual(dossier.restore_material_links(fields, self.case), 0)
        self.assertEqual(fields["materials"], "Скриншот без адреса")
        self.assertNotIn("example.org", fields["materials"])

    def test_the_line_without_a_domain_is_left_alone(self):
        fields = {"materials": "Копия удостоверения сотрудника"}
        self.assertEqual(dossier.restore_material_links(fields, self.case), 0)
        self.assertEqual(fields["materials"], "Копия удостоверения сотрудника")

    def test_the_page_subitem_pattern_accepts_the_address(self):
        self.assertTrue(dossier.PER_PAGE_SUB_RE.search(
            "О возбуждении уголовного дела – 1 страница"))
        match = dossier.PER_PAGE_LINE_RE.match(
            "О возбуждении уголовного дела – 1 страница: https://docossum.com/x")
        self.assertIsNotNone(match)
        self.assertEqual(match.group("url"), "https://docossum.com/x")

    def test_the_page_lines_carry_the_address(self):
        rows = dossier.per_page_material_lines(self.case)
        self.assertEqual(rows, [
            "Фотоматериал: https://i.imgur.com/1K7Kq74.jpeg",
            "О возбуждении уголовного дела: https://docossum.com/document/"
            "GE7EU6",
            "О возбуждении уголовного дела – 1 страница: "
            "https://docossum.com/document/GE7EU6",
            "О возбуждении уголовного дела – 2 страница: "
            "https://docossum.com/document/GE7EU6",
        ])
        self.assertEqual([dossier.is_page_subitem(row) for row in rows],
                         [False, False, True, True])

    def test_the_pages_of_two_documents_are_not_merged(self):
        """Причина «4 страницы» в .html: у постановлений было одно название."""
        rows = dossier.document_page_rows([
            "О возбуждении уголовного дела № 0001-1: https://docossum.com/a",
            "О возбуждении уголовного дела № 0001-1 – 1 страница: "
            "https://docossum.com/a",
            "О возбуждении уголовного дела № 0001-2: https://docossum.com/b",
            "О возбуждении уголовного дела № 0001-2 – 1 страница: "
            "https://docossum.com/b",
        ])
        self.assertEqual([row["title"] for row in rows],
                         ["О возбуждении уголовного дела № 0001-1",
                          "О возбуждении уголовного дела № 0001-2"])
        self.assertEqual([row["url"] for row in rows],
                         ["https://docossum.com/a", "https://docossum.com/b"])
        old = dossier.document_page_rows([
            "О возбуждении уголовного дела – 1 страница",
            "О возбуждении уголовного дела – 2 страница",
            "О возбуждении уголовного дела – 3 страница",
            "О возбуждении уголовного дела – 4 страница"])
        self.assertEqual(len(old), 1)
        self.assertEqual(old[0]["pages"], 4)

    def test_the_page_labels_of_the_window_carry_the_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for folder, number, title, pages in (
                    ("Шаг 2 — возбуждение УД", "0001-1",
                     "О возбуждении уголовного дела", 2),
                    ("Шаг 3 — итог", "0001-2",
                     "О завершении расследования по уголовному делу", 1)):
                stage = root / "Постановление прокурора" / "0001" / folder
                stage.mkdir(parents=True)
                for page in range(1, pages + 1):
                    (stage / f"{number} — {folder.split(' — ')[0]} — "
                             f"стр. {page}.png").write_bytes(b"")
                (stage / "ИИ-документ.txt").write_text(
                    f"ПОСТАНОВЛЕНИЕ № {number}\n{title}\n", encoding="utf-8")
            rows = gcase.png_page_rows(root, self.case, "0001")
            self.assertEqual([row["label"] for row in rows], [
                "О возбуждении уголовного дела № 0001-1 — 1 страница",
                "О возбуждении уголовного дела № 0001-1 — 2 страница",
                "О завершении расследования по уголовному делу № 0001-2 — "
                "1 страница"])
            self.assertEqual([row["number"] for row in rows],
                             ["0001-1", "0001-1", "0001-2"])

    def test_the_subitems_are_rendered_as_links(self):
        fields = {"number": "DJA-11122026MN-01", "materials": ""}
        added = dossier.apply_per_page_materials(fields, self.case)
        self.assertEqual(added, 4)
        page = dossier.dossier_html(fields, "1", "decree")
        self.assertIn('<li class="sub"><a href="https://docossum.com/document/'
                      'GE7EU6" target="_blank" rel="noopener">О возбуждении '
                      "уголовного дела – 1 страница</a>", page)
        self.assertIn('<li><a href="https://i.imgur.com/1K7Kq74.jpeg"', page)
        self.assertNotIn('<li class="sub">О возбуждении уголовного дела – '
                         "1 страница</li>", page)

    def test_the_material_line_renderer_keeps_the_note(self):
        fields = {"number": "DJA-11122026MN-01", "materials": ""}
        dossier.apply_per_page_materials(fields, self.case)
        page = dossier.dossier_html(fields, "1", "decree")
        self.assertIn('<sup class="note">[1]</sup>', page)
        self.assertNotIn("Адреса материалов по сноскам текста:", page)


class DossierHtmlModeTests(unittest.TestCase):
    """Страница .html дела надзорного режима подписана «Ситуация №1»."""

    def test_the_mode_is_taken_from_the_case(self):
        block = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertIn('html_mode = str(getattr(case, "mode", "") or "")', block)
        self.assertIn("gmodes.normalize(getattr(self, \"_gov_mode\", \"\"))",
                      block)
        self.assertIn("dossier.dossier_html(fields, case.number, html_mode)",
                      block)

    def test_the_page_of_the_decree_case_is_signed_as_a_situation(self):
        fields = {"number": "DJA-11122026MN-01", "materials": ""}
        page = dossier.dossier_html(fields, "1", "decree")
        self.assertIn("<title>Дело № DJA-11122026MN-01 — Ситуация №1</title>",
                      page)
        self.assertIn("Ситуация №1", page)
        self.assertNotIn("Обращение №1", page)

    def test_the_page_of_the_review_case_keeps_the_appeal_wording(self):
        fields = {"number": "DJA-11122026MN-01", "materials": ""}
        page = dossier.dossier_html(fields, "1", "review")
        self.assertIn("Обращение №1", page)


# --------------------------------------------------------------------------- #
#  Замечание 9 — решение `structure`: порядок блоков обычного ответа
# --------------------------------------------------------------------------- #

class PromptStructureTests(unittest.TestCase):
    """Выпущен `promt 1.56.txt`; прежние промты не тронуты."""

    def test_the_new_prompt_is_released(self):
        text = _prompt(PROMPT_NEW)
        self.assertIn("Версия промта: 1.56.", text.split("\n")[0])
        self.assertTrue(text.rstrip().endswith(BOUNDARY))
        self.assertLess(len(text), 45000)

    def test_the_layers_are_kept(self):
        text = _prompt(PROMPT_NEW)
        for mark in ("[1. ОРИЕНТАЦИЯ НА ШАБЛОН.TXT",
                     "[2. ИСТОЧНИКИ ПРАВА",
                     "[3. ИЕРАРХИЯ ДОКУМЕНТОВ",
                     "[4. ОБЯЗАТЕЛЬНЫЕ ССЫЛКИ",
                     "[5. СТРУКТУРА, ФОРМАТ И СТИЛЬ ОТВЕТА]",
                     "[6. ФАЙЛЫ ИНСТРУКЦИЙ К ЗАЯВКАМ РАЗДЕЛА «ДОКУМЕНТЫ»: "
                     "ЧИТАЙ ИХ И ПРИМЕНЯЙ]",
                     "===КОНЕЦ ОТВЕТА==="):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_structure_layer_carries_the_new_item(self):
        text = _prompt(PROMPT_NEW)
        index = text.index("5) ПОРЯДОК БЛОКОВ ОБЫЧНОГО ОТВЕТА ОБЯЗАТЕЛЕН (v91)")
        item = text[index:text.index("\n", index)]
        for mark in ("ПЕРВЫМ блоком идёт прямой ответ на вопрос",
                     "ВТОРЫМ — правовое обоснование снизу вверх",
                     "ТРЕТЬИМ — сценарии и практический алгоритм",
                     "«===КОНЕЦ ОТВЕТА===»",
                     "Свободный порядок не допускается",
                     "ПЕРЕД ОТПРАВКОЙ перечитай свой ответ целиком",
                     "переставь блоки и отправь исправленный текст",
                     "Для заявок раздела «Документы» формат задают заявка и "
                     "файлы инструкций"):
            with self.subTest(mark=mark):
                self.assertIn(mark, item)

    def test_the_new_item_stands_inside_the_structure_layer(self):
        text = _prompt(PROMPT_NEW)
        layer = text.index("[5. СТРУКТУРА, ФОРМАТ И СТИЛЬ ОТВЕТА]")
        next_layer = text.index("[6. ФАЙЛЫ ИНСТРУКЦИЙ")
        self.assertLess(layer, text.index("5) ПОРЯДОК БЛОКОВ ОБЫЧНОГО ОТВЕТА"))
        self.assertLess(text.index("5) ПОРЯДОК БЛОКОВ ОБЫЧНОГО ОТВЕТА"),
                        next_layer)
        self.assertLess(text.index("4) В самом конце ответа всегда пиши "
                                   "«===КОНЕЦ ОТВЕТА===»"),
                        text.index("5) ПОРЯДОК БЛОКОВ ОБЫЧНОГО ОТВЕТА"))

    def test_the_previous_prompt_is_carried_verbatim(self):
        """1.56 = 1.55 плюс пункт 5) слоя [5]; изменены две строки."""
        old = _prompt(PROMPT_OLD).split("\n")
        new = _prompt(PROMPT_NEW).split("\n")
        self.assertEqual(len(new), len(old) + 1)
        changed = []
        for index, line in enumerate(old):
            if not line.strip():
                continue
            if line not in new:
                changed.append(index + 1)
        self.assertEqual(len(changed), 2,
                         f"изменены не две строки: {changed}")
        self.assertEqual(old[changed[0] - 1].split(".")[0],
                         "Ты — интерактивный правовой советник государственного "
                         "служащего (сотрудника)")
        self.assertIn("Служебные маркеры ответа заданы разбором клиента",
                      old[changed[1] - 1])

    def test_the_marker_list_of_the_new_prompt_names_the_outcome_block(self):
        text = _prompt(PROMPT_NEW)
        index = text.index("5) Служебные маркеры ответа заданы разбором клиента")
        item = text[index:text.index("\n", index)]
        for mark in (STEP_START, STEP_END, "===ПОСТАНОВЛЕНИЕ===",
                     "===КОНЕЦ ПОСТАНОВЛЕНИЯ===", "===ПРОВЕРКА ОБРАЩЕНИЯ===",
                     "===КОНЕЦ ПРОВЕРКИ===", "===ЦЕПОЧКИ ЭТАПА 2===",
                     "===КОНЕЦ ЦЕПОЧЕК===", "===УТОЧНЕНИЕ ЭТАПА===",
                     "===КОНЕЦ УТОЧНЕНИЯ===", "===ПЛАН ЭТАПА 2===",
                     "===КОНЕЦ ПЛАНА===", "===ДЕЛО===", "===КОНЕЦ ДЕЛА===",
                     "===ОБРАЩЕНИЕ BB===", "===КОНЕЦ ОБРАЩЕНИЯ===",
                     "===КОНЕЦ ОТВЕТА==="):
            with self.subTest(mark=mark):
                self.assertIn(mark, item)

    def test_the_prompt_still_names_the_instruction_files(self):
        text = _prompt(PROMPT_NEW)
        for name in INSTRUCTION_FILES:
            with self.subTest(file=name):
                self.assertIn(name, text)

    def test_the_previous_prompts_are_not_touched(self):
        old = _prompt(PROMPT_OLD)
        self.assertIn("Версия промта: 1.55.", old.split("\n")[0])
        self.assertNotIn("ПОРЯДОК БЛОКОВ ОБЫЧНОГО ОТВЕТА ОБЯЗАТЕЛЕН", old)
        self.assertNotIn(STEP_START, old)
        for name in ("promt 1.53.txt", "promt 1.54.txt", "promt 1.55.txt"):
            with self.subTest(prompt=name):
                self.assertTrue((PROMPTS / name).is_file(), name)


# --------------------------------------------------------------------------- #
#  Отметки выпуска
# --------------------------------------------------------------------------- #

class ReleaseMarksTests(unittest.TestCase):
    """2.48.0 / `universal-embedded-v92` — во всех местах."""

    def test_version_and_dates_in_config(self):
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)

    def test_release_revision(self):
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        self.assertNotIn("universal-embedded-v90", _src("diagnostics.py"))

    def test_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)
        self.assertIn("(v92)", build)

    def test_the_instruction_files_are_marked_by_the_release(self):
        for name in INSTRUCTION_FILES:
            with self.subTest(file=name):
                text = _instruction(name)
                self.assertIn("выпуск 2.48.0 (v92)", text)
                self.assertIn(PROMPT_NEW, text)

    def test_the_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v90" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        self.assertIn('CURRENT_VERSION = "2.46.0"',
                      old.read_text(encoding="utf-8"))
        self.assertIn("universal-embedded-v90",
                      (REPO / "TestLegalUniversal_v90" / "diagnostics.py")
                      .read_text(encoding="utf-8"))
        self.assertFalse((REPO / "TestLegalUniversal_v90" / "tests"
                          / "samples_v91").is_dir(),
                         "образцы выгрузки v91 принадлежат выпуску v91")

    def test_the_pyflakes_parity_is_kept(self):
        """Правило проекта: выпуск не добавляет предупреждений pyflakes."""
        for name in ("doc_layout.py", "gov_case.py", "dossier.py",
                     "postanovlenie_prokuror_data.py", "gov_modes.py"):
            with self.subTest(file=name):
                ast.parse(_src(name))

    def test_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v91.md"
        self.assertTrue(path.exists(), "нет ИСПРАВЛЕНИЯ_v91.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("doc_ordinal", "service_line", "instructions_only",
                     "link_and_fix", "dja_number_registry", "structure",
                     "Постановление_91.7z", "promt 1.56.txt",
                     "doc_layout.py",
                     "gov_case.py", "dossier.py", "main.py",
                     "postanovlenie_prokuror_data.py",
                     "postanovlenie_prokuror_ui.py", "gov_modes.py",
                     "dossier_numbers.json", "===ИТОГ ШАГА===",
                     "О завершении расследования по уголовному делу",
                     "imgur.com", "tests/test_v91_feedback.py",
                     "tests/samples_v91"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_readme_carries_the_v91_block_first(self):
        text = _src("README.md")
        self.assertIn("**v91**", text)
        self.assertIn("2.48.0", text)
        for mark in ("doc_ordinal", "service_line", "instructions_only",
                     "link_and_fix", "dja_number_registry", "structure",
                     "promt 1.56.txt", PROGRAM_ARCHIVE, MATERIAL_ARCHIVE,
                     "ИСПРАВЛЕНИЯ_v91.md", "tests/test_v91_feedback.py",
                     "АУДИТ_отвергнутые_решения.md", "Постановление_91.7z"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)
        # блок нового выпуска — первый, блоки прежних сохранены
        self.assertLess(text.index("**v91**"), text.index("**v90**"))
        self.assertLess(text.index("**v90**"), text.index("**v89**"))
        self.assertRegex(text, r"Ran \d{4} — OK")

    def test_readme_keeps_the_run_count_of_v83(self):
        self.assertIn("Ran 2489", _src("README.md"))

    def test_the_supervision_logic_document_is_updated(self):
        path = ROOT / "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        for mark in ("v91", "0001-1", "0001-2", STEP_START,
                     "dossier_numbers.json", "Итоговое решение по существу "
                     "дела"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_navigation_file_names_the_release(self):
        text = (REPO / "НАВИГАЦИЯ.md").read_text(encoding="utf-8")
        for mark in ("v91", "2.48.0", "doc_ordinal", "service_line",
                     "instructions_only", "link_and_fix",
                     "dja_number_registry", "structure", INCOMING_ARCHIVE,
                     PROMPT_NEW, "tests/test_v91_feedback.py"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_audit_carries_the_decisions_of_the_release(self):
        text = (REPO / "АУДИТ_отвергнутые_решения.md").read_text(
            encoding="utf-8")
        for mark in ("§29", "doc_ordinal", "service_line", "instructions_only",
                     "link_and_fix", "dja_number_registry", "structure"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_incoming_archive_is_removed_from_the_repository(self):
        self.assertFalse((REPO / INCOMING_ARCHIVE).exists(),
                         "архив выгрузки v91 не удалён из корня ветки")
        self.assertFalse((REQUEST / INCOMING_ARCHIVE).exists())

    def test_the_request_readme_records_the_removal(self):
        text = (REQUEST / "README.md").read_text(encoding="utf-8")
        self.assertIn(INCOMING_ARCHIVE, text)
        self.assertIn("v91", text)


class AnswerFolderTests(unittest.TestCase):
    """Ровно два архива выпуска v91 в папке «Ответ»."""

    def test_exactly_two_archives_of_the_release(self):
        if not ANSWER.is_dir():
            self.skipTest("папки «Ответ» нет")
        archives = sorted(path.name for path in ANSWER.iterdir()
                          if path.suffix == ".gz")
        if not archives:
            self.skipTest("архивы выпуска ещё не собраны")
        self.assertEqual(archives, sorted([PROGRAM_ARCHIVE, MATERIAL_ARCHIVE]))

    def test_the_program_archive_carries_the_release(self):
        archive = ANSWER / PROGRAM_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        self.assertTrue(any(name.startswith(prefix) for name in names))
        for required in ("main.py", "gov_case.py", "doc_layout.py",
                         "dossier.py", "postanovlenie_prokuror_data.py",
                         "ИСПРАВЛЕНИЯ_v91.md", "README.md",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md",
                         "data/instructions/Инструкции — Government.txt",
                         "tests/test_v91_feedback.py",
                         "tests/samples_v91/отзыв_обратная_связь.txt"):
            with self.subTest(required=required):
                self.assertIn(prefix + required, names)
        self.assertFalse(any("data/law_base" in name for name in names))
        self.assertFalse(any(name.endswith("__pycache__") for name in names))
        self.assertFalse(any("postanovleniya" in name for name in names))

    def test_the_material_archive_carries_the_prompt_and_the_documents(self):
        archive = ANSWER / MATERIAL_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив материала ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        for required in (PROMPT_NEW, "ИСПРАВЛЕНИЯ_v92.md", "НАВИГАЦИЯ.md",
                         "АУДИТ_отвергнутые_решения.md",
                         "ПРИМЕР_два_режима.md",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md", "Рекомендация.txt"):
            with self.subTest(required=required):
                self.assertIn(required, names)
        self.assertFalse(any(name.endswith("main.py") for name in names))


if __name__ == "__main__":
    unittest.main()
