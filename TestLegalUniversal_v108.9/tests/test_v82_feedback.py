"""tests/test_v82_feedback.py — пины выпуска v82 («Обратная связь.docx»).

Блоки ТЗ выгрузок «Постановление_82-1.7z» и «Постановление_82-2.7z»:

* пункт 1 — 30-дневный лимит тестовой версии по мировому времени из сети
  (`trial_30_days`, `ntp_then_https`, `block_without_time`, `startup_only`);
* пункт 2 — папка «FIB-ID-1» внутри «Постановление FIB №1» (`fib_wrapper`);
* пункт 3 — материал пользователя вместо прежних печатей, единый размер и
  поворот печати (`material_replace`, `stamp_uniform_264`, `stamp_random_tilt`);
* пункт 4 — лишние окна браузера («Поиск в Google») при «новом диалоге»
  (`soft_fresh_chat`);
* пункт 5 — «Дело — итог по обращению» без PNG, только HTML
  (`dossier_html_only`);
* пункт 6 — надзорный режим: режим дела, подписи «Постановление №1»,
  состояние главной кнопки и автозаявка первого постановления
  (`case_mode_pinned`, `decree_titles`, `decree_flow`);
* пункт 7 — форма «Обращение в ОГП» одной колонкой (`ogp_one_column`);
* пункт 8 — надпись «обратная связь ds@insideofdead» в строке состояния
  (`feedback_label_ready`);
* пункт 9 — папки «Запрос» и «Ответ» в корне GitHub (`request_answer_folders`).
"""
import ast
import pathlib
import unittest
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent

import config  # noqa: E402
import doc_render as render  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as gmodes  # noqa: E402
import ogp_stages as stages  # noqa: E402
import postanovlenie_data as gdata  # noqa: E402
import trial_gate  # noqa: E402


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _func(source: str, name: str) -> str:
    """Текст функции/метода верхнего уровня по имени."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


# --------------------------------------------------------------------------- #
#  Пункт 1: 30-дневный лимит по мировому времени
# --------------------------------------------------------------------------- #

class TrialConfigTests(unittest.TestCase):
    """Дата выпуска, срок и сервисы мирового времени — в config."""

    def test_release_settings(self):
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)
        self.assertEqual(config.TIME_NTP_HOSTS,
                         ("time.google.com", "pool.ntp.org"))
        self.assertEqual(config.TIME_HTTPS_URLS,
                         ("https://www.google.com/",
                          "https://www.cloudflare.com/"))

    def test_release_date_moves_with_the_version(self):
        # Дата выпуска поднимается каждым выпуском вместе с версией.
        text = _src("config.py")
        at_version = text.find('CURRENT_VERSION = "2.48.0"')
        at_release = text.find('RELEASE_DATE = "2026-12-13"')
        self.assertGreater(at_version, 0)
        self.assertGreater(at_release, at_version)
        self.assertLess(at_release - at_version, 600)


class TrialGateTests(unittest.TestCase):
    """Логика срока: считается только от времени, полученного из сети."""

    RELEASE = date(2026, 12, 7)

    def test_expiry_is_thirty_days_after_release(self):
        self.assertEqual(trial_gate.expiry_date(self.RELEASE, 30),
                         date(2027, 1, 6))
        self.assertEqual(trial_gate.parse_release_date("2026-12-07"),
                         self.RELEASE)
        self.assertEqual(trial_gate.parse_release_date("07.12.2026"),
                         self.RELEASE)
        self.assertIsNone(trial_gate.parse_release_date(""))

    def test_inside_the_term_is_allowed(self):
        got = trial_gate.verdict(datetime(2026, 12, 20, tzinfo=timezone.utc),
                                 self.RELEASE, 30)
        self.assertTrue(got["allowed"])
        self.assertEqual(got["days_left"], 17)

    def test_last_day_is_allowed_and_next_is_blocked(self):
        self.assertTrue(trial_gate.verdict(date(2027, 1, 6), self.RELEASE,
                                           30)["allowed"])
        blocked = trial_gate.verdict(date(2027, 1, 7), self.RELEASE, 30)
        self.assertFalse(blocked["allowed"])
        self.assertEqual(blocked["reason"], trial_gate.REASON_EXPIRED)

    def test_without_world_time_the_start_is_blocked(self):
        # Решение `block_without_time`: локальные часы запасным путём не идут.
        got = trial_gate.verdict(None, self.RELEASE, 30)
        self.assertFalse(got["allowed"])
        self.assertEqual(got["reason"], trial_gate.REASON_NO_TIME)

    def test_missing_release_date_blocks(self):
        got = trial_gate.verdict(datetime(2026, 12, 20, tzinfo=timezone.utc),
                                 None, 30)
        self.assertFalse(got["allowed"])
        self.assertEqual(got["reason"], trial_gate.REASON_NO_RELEASE)

    def test_check_without_network_stays_pure(self):
        got = trial_gate.check(now=datetime(2026, 12, 20, tzinfo=timezone.utc),
                               source="pin", fetch=False)
        self.assertTrue(got["allowed"])
        self.assertEqual(got["source"], "pin")
        # v83 (решение `release_date_1208`): дата выпуска поднята вместе с
        # версией — 08.12.2026, срок тестовой версии до 07.01.2027. Правило v82
        # «дата выпуска поднимается каждым выпуском» сохранено, значение новое.
        # Пин переписан в v89, поднят в v92 (выпуск 13.12.2026, версия
        # 2.48.0): правило v82 то же, значение новое — срок тестовой версии
        # до 12.01.2027.
        self.assertEqual(got["release"], date(2026, 12, 13))

    def test_world_time_has_no_local_clock(self):
        source = _func(_src("trial_gate.py"), "world_time")
        for banned in ("datetime.now", "date.today", "time.time(",
                       "fromtimestamp"):
            self.assertNotIn(banned, source)

    def test_ntp_client_sends_the_sntp_packet(self):
        source = _func(_src("trial_gate.py"), "ntp_time")
        self.assertIn('b"\\x1b" + 47 * b"\\0"', source)
        self.assertIn("NTP_EPOCH_DELTA", source)
        self.assertIn("NTP_PORT", source)
        self.assertEqual(trial_gate.NTP_EPOCH_DELTA, 2208988800)
        self.assertEqual(trial_gate.NTP_PORT, 123)

    def test_https_fallback_reads_the_date_header(self):
        source = _func(_src("trial_gate.py"), "https_time")
        self.assertIn('headers.get("Date")', source)
        self.assertIn("parsedate_to_datetime", source)
        self.assertIn('"HEAD"', source)
        self.assertIn('"GET"', source)

    def test_block_texts_name_the_reason_and_the_term(self):
        expired = trial_gate.block_text(
            {"reason": trial_gate.REASON_EXPIRED, "source": "ntp:time.google.com",
             "expiry": date(2027, 1, 6)})
        self.assertIn("истёк", expired[0])
        self.assertIn("06.01.2027", expired[1])
        silent = trial_gate.block_text(
            {"reason": trial_gate.REASON_NO_TIME, "source": "",
             "expiry": date(2027, 1, 6)})
        self.assertIn("мирового времени", silent[0])
        self.assertIn("06.01.2027", silent[1])

    def test_days_left_line_for_the_status(self):
        line = trial_gate.days_left_text(
            {"days_left": 12, "expiry": date(2027, 1, 6)})
        self.assertIn("осталось 12 дн.", line)
        self.assertEqual(trial_gate.days_left_text({"days_left": None}), "")


class TrialStartupTests(unittest.TestCase):
    """Проверка стоит в запуске до рабочего окна (`startup_only`)."""

    def test_gate_runs_before_the_main_window(self):
        source = _src("main.py")
        gate_at = source.find("_trial_gate_or_exit()")
        window_at = source.find("window = MainWindow(cfg, token, user_data)")
        self.assertGreater(gate_at, 0)
        self.assertGreater(window_at, gate_at)

    def test_blocked_start_exits_with_its_own_code(self):
        source = _func(_src("main.py"), "main")
        self.assertIn("EXIT_TRIAL_BLOCKED", source)
        self.assertEqual(
            [line for line in _src("main.py").splitlines()
             if line.startswith("EXIT_TRIAL_BLOCKED")][0].split("=")[1].strip(),
            "17")

    def test_gate_handler_shows_the_reason_and_blocks(self):
        source = _func(_src("main.py"), "_trial_gate_or_exit")
        self.assertIn("trial_gate.check()", source)
        self.assertIn("block_text", source)
        self.assertIn("trial.blocked", source)
        self.assertIn("return False", source)
        # Запасного пути «по локальным часам» нет: отказ проверки — тоже блок.
        self.assertIn("diag.exception(\"main.trial_gate\")", source)

    def test_gate_is_checked_once_at_startup(self):
        source = _src("main.py")
        # Единственная точка проверки — запуск; среди сессии срок не
        # переспрашивается (решение `startup_only`).
        self.assertEqual(source.count("if not _trial_gate_or_exit():"), 1)
        self.assertEqual(source.count("trial_gate.check()"), 1)


# --------------------------------------------------------------------------- #
#  Пункт 2: «FIB-ID-1» внутри «Постановление FIB №1» (`fib_wrapper`)
# --------------------------------------------------------------------------- #

class FibWrapperTests(unittest.TestCase):
    """Обёртка выдачи — по префиксу профиля ведомства, а не по слову IAD."""

    def test_fib_number_is_recognised(self):
        self.assertTrue(gdata.is_iad_number("FIB-ID-1"))
        self.assertEqual(gdata.iad_folder_number("FIB-ID-1"), "1")
        self.assertEqual(gdata.department_of_number("FIB-ID-1"), "FIB")
        self.assertEqual(gdata.folder_department("FIB-ID-1", "LSCSD"), "FIB")

    def test_wrapper_name_is_departmental(self):
        # v84 (пункт 1 «Обратная свзяь.docx», решение `single_wrapper`):
        # обёртка ведомства ОДНА — «Постановление FIB», а выдачи различают
        # папки «FIB-ID-1», «FIB-ID-2» внутри неё. Замечание пользователя:
        # «идёт нумерация „Постановление FIB №1“ … и в ней ещё нумерация
        # „FIB-ID-1“, „FIB-ID-2“, зачем это, нужно сделать единую
        # „Постановление FIB“ и в ней уже „FIB-ID-1“, „FIB-ID-2“ и так
        # аналогично ко всем папкам».
        self.assertEqual(gdata.iad_folder_name("FIB-ID-1"),
                         "Постановление FIB")
        self.assertEqual(gdata.iad_folder_name("FIB-ID-12", "FIB"),
                         "Постановление FIB")
        self.assertEqual(gdata.iad_folder_name("LSCSD-IAD-1"),
                         "Постановление LSCSD")
        self.assertEqual(gdata.iad_folder_name("LSPD-IAD-14"),
                         "Постановление LSPD")
        # прежние имена с номером остались — по ним виден материал прежних
        # выпусков (решение `old_folders` = leave: ничего не переносится).
        self.assertEqual(gdata.legacy_iad_folder_name("FIB-ID-12", "FIB"),
                         "Постановление FIB №12")
        self.assertEqual(gdata.legacy_iad_folder_name("LSCSD-IAD-1"),
                         "Постановление LSCSD №1")

    def test_document_folder_lies_inside_the_wrapper(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            folder = gdata.doc_folder(tmp, "FIB-ID-1", department_key="FIB")
            self.assertEqual(folder.parent.name, "Постановление FIB")
            self.assertEqual(folder.name, "FIB-ID-1")
            # вторая выдача того же ведомства — в ТОЙ ЖЕ обёртке (v84)
            second = gdata.doc_folder(tmp, "FIB-ID-2", department_key="FIB")
            self.assertEqual(second.parent, folder.parent)
            self.assertEqual(second.name, "FIB-ID-2")

    def test_infixes_are_taken_from_the_profiles(self):
        self.assertEqual(gdata._IAD_INFIXES, ("IAD", "ID"))
        source = _src("postanovlenie_data.py")
        self.assertIn("def _iad_infixes()", source)
        self.assertIn('"|".join(_IAD_INFIXES)', source)

    def test_legacy_numbers_keep_their_meaning(self):
        self.assertTrue(gdata.is_iad_number("IAD-7"))
        self.assertEqual(gdata.department_of_number("IAD-7"), "LSCSD")
        self.assertFalse(gdata.is_iad_number("AG-1"))
        self.assertFalse(gdata.is_iad_number("0001-2"))


# --------------------------------------------------------------------------- #
#  Пункт 3: материал пользователя, единый размер и поворот печати
#  (`material_replace`, `stamp_uniform_264`, `stamp_random_tilt`)
# --------------------------------------------------------------------------- #

class MaterialReplaceTests(unittest.TestCase):
    """Файлы из папки «Материал» заменили прежние в `data/`."""

    SIZES = {"gerb_id.png": (2048, 2048),
             "stamp_id.png": (992, 1040),
             "stamp_lscsd.png": (2048, 2048),
             "stamp_lspd.png": (2109, 1987)}

    def test_new_material_is_in_data(self):
        from PIL import Image
        for name, size in self.SIZES.items():
            path = ROOT / "data" / name
            self.assertTrue(path.is_file(), f"нет data/{name}")
            self.assertEqual(Image.open(path).size, size, name)

    def test_department_assets_find_the_new_files(self):
        assets = render.DocAssets(ROOT).for_department("FIB")
        self.assertTrue(str(assets.coat).endswith("gerb_id.png"))
        self.assertTrue(str(assets.stamp).endswith("stamp_id.png"))
        lspd = render.DocAssets(ROOT).for_department("LSPD")
        self.assertTrue(str(lspd.stamp).endswith("stamp_lspd.png"))
        lscsd = render.DocAssets(ROOT).for_department("LSCSD")
        self.assertTrue(str(lscsd.stamp).endswith("stamp_lscsd.png"))


class StampUniformTests(unittest.TestCase):
    """Единый размер печати 264 px на обоих бланках постановлений."""

    def test_size_is_ten_percent_above_v79(self):
        self.assertEqual(render.IAD_STAMP_SIZE_V79, 240)
        self.assertEqual(render.STAMP_SIZE_STEP, 1.10)
        self.assertEqual(render.STAMP_UNIFORM_SIZE, 264)
        self.assertEqual(render.GOV_STAMP_SIZE, 264)
        self.assertEqual(render.IAD_STAMP_SIZE, 264)
        self.assertEqual(render.MIN_IAD_STAMP_SIZE, 165)

    def test_both_blanks_get_the_same_size(self):
        self.assertEqual(render.stamp_geometry(1200, True)[0], 264)
        self.assertEqual(render.stamp_geometry(1200, False)[0], 264)

    def test_stamp_never_rises_above_the_text(self):
        for text_bottom in (0, 800, 1500, 1900, 2000):
            for government in (True, False):
                size, top, center_x = render.stamp_geometry(text_bottom,
                                                            government)
                self.assertGreaterEqual(size, render.MIN_IAD_STAMP_SIZE)
                self.assertLessEqual(size, render.STAMP_UNIFORM_SIZE)
                self.assertGreaterEqual(top, text_bottom + 8)
                self.assertGreater(center_x, render.MARGIN_X)

    def test_dossier_pages_are_untouched(self):
        # Страницы «Дела» не трогаем: у «Дела» своя печать в HTML.
        source = _src("dossier.py")
        self.assertIn(".sign .stamp { width: 132px", source)
        self.assertNotIn("stamp_tilt", source)


class StampTiltTests(unittest.TestCase):
    """Поворот печати на несколько градусов при каждой печати документа."""

    def test_angle_is_small_and_varies(self):
        angles = [render.stamp_tilt() for _ in range(24)]
        for angle in angles:
            self.assertLessEqual(abs(angle), render.STAMP_TILT_MAX)
        self.assertGreater(len(set(angles)), 1)
        self.assertEqual(render.STAMP_TILT_MAX, 4.0)

    def test_tilt_goes_to_the_stamp_only(self):
        source = _src("doc_render.py")
        footer = _func(source, "_draw_footer")
        self.assertIn("tilt=stamp_tilt()", footer)
        paste = _func(source, "_paste_logo")
        self.assertIn("tilt: float | None = None", paste)
        self.assertIn("rotate(float(tilt), resample=Image.BICUBIC, expand=True)",
                      paste)
        for line in source.splitlines():
            if "assets.coat, 260" in line:
                self.assertNotIn("tilt", line)

    def test_tilted_stamp_keeps_its_place_on_the_page(self):
        import tempfile
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "stamp.png"
            # Печать как настоящая: белый фон (его `load_asset` делает
            # прозрачным по цвету углов) и красное кольцо внутри.
            picture = Image.new("RGBA", (200, 200), (255, 255, 255, 255))
            ImageDraw.Draw(picture).ellipse((20, 20, 180, 180),
                                            outline=(200, 30, 30, 255), width=12)
            picture.save(path)
            flat = Image.new("RGBA", (render.PAGE_W, render.PAGE_H),
                             (255, 255, 255, 255))
            tilted = Image.new("RGBA", (render.PAGE_W, render.PAGE_H),
                               (255, 255, 255, 255))
            bottom_flat = render._paste_logo(flat, path, 100, 400, 1000)
            bottom_tilt = render._paste_logo(tilted, path, 100, 400, 1000,
                                             tilt=4.0)
            self.assertEqual(bottom_flat, 1100)
            self.assertEqual(bottom_tilt, bottom_flat)
            self.assertNotEqual(flat.tobytes(), tilted.tobytes())


# --------------------------------------------------------------------------- #
#  Пункт 4: лишние окна браузера при «новом диалоге» (`soft_fresh_chat`)
# --------------------------------------------------------------------------- #

class FreshChatTests(unittest.TestCase):
    """Мягкая перезагрузка страницы: нового окна Chrome не появляется."""

    def test_page_is_remembered_before_the_worker_is_dropped(self):
        source = _method("main.py", "MainWindow",
                         "_restart_browser_for_fresh_chat")
        remembered = source.find('"page", None')
        dropped = source.find("\n        self.worker = None")
        self.assertGreater(remembered, 0)
        self.assertGreater(dropped, remembered)
        self.assertIn("_fresh_chat_reload_page(fresh_page)", source)

    def test_soft_path_navigates_the_existing_page(self):
        source = _method("main.py", "MainWindow", "_fresh_chat_reload_page")
        self.assertIn("def _fresh_chat_reload_page(self, page=None)", source)
        self.assertIn('page.send("Page.navigate", {"url": URL}, timeout=10)',
                      source)
        self.assertIn("_start_web_automation()", source)
        # Жёсткий перезапуск (новое окно браузера) — только сторожем, если
        # страница так и не ожила.
        self.assertNotIn("_restart_browser_hard(", source)

    def test_hard_restart_stays_the_fallback(self):
        source = _method("main.py", "MainWindow",
                         "_restart_browser_for_fresh_chat")
        hard_at = source.find("_restart_browser_hard(")
        soft_at = source.find("_fresh_chat_reload_page(fresh_page)")
        self.assertGreater(hard_at, soft_at)
        watchdog = _method("main.py", "MainWindow", "_fresh_chat_reload_watchdog")
        self.assertIn("_restart_browser_hard(", watchdog)


# --------------------------------------------------------------------------- #
#  Пункт 5: «Дело — итог по обращению» без PNG (`dossier_html_only`)
# --------------------------------------------------------------------------- #

class DossierHtmlOnlyTests(unittest.TestCase):
    """В папке дела остаётся только HTML: страницы PNG не формируются."""

    def setUp(self):
        self.block = _method("main.py", "MainWindow", "_apply_gov_dossier")

    def test_no_png_is_rendered_or_saved(self):
        self.assertNotIn("dossier.render_dossier_png(", self.block)
        self.assertNotIn("dossier.save_dossier_pages(", self.block)
        self.assertIn("png_paths = []", self.block)

    def test_html_is_written_and_not_opened_by_itself(self):
        # Пин переписан в v92 (решение пользователя `no_browser_no_auto`,
        # п.5 и п.16 «Обратная связь.docx» выгрузки «Постановление_92.7z»:
        # «Не открывай в браузере .html дело», «.html файл формируется и
        # открывается в браузере, пусть не открывается»). Страница HTML
        # по-прежнему пишется в папку дела (печать дела — только HTML, v82),
        # но клиент сам её в браузер не отправляет: открытие осталось
        # действием прокурора — кнопка «Страница дела» окна «Постановления»
        # (`postanovlenie_prokuror_ui._open_dossier_page`).
        self.assertIn("dossier.dossier_html", self.block)
        self.assertIn("html_path.write_text", self.block)
        self.assertIn('png=""', self.block)
        self.assertNotIn("self._open_dossier_page(html_path)", self.block)
        self.assertIn("def _open_dossier_page(", _src("main.py"))
        self.assertIn("def _open_dossier_page(",
                      _src("postanovlenie_prokuror_ui.py"))

    def test_status_speaks_about_html_only(self):
        self.assertIn("собрано: страница HTML", self.block)
        self.assertNotIn("стр. PNG", self.block)

    def test_render_functions_are_kept_for_history(self):
        source = _src("dossier.py")
        self.assertIn("def render_dossier_png(", source)
        self.assertIn("def save_dossier_pages(", source)


# --------------------------------------------------------------------------- #
#  Пункт 6: надзорный режим — режим дела, подписи, кнопка, автозаявка
# --------------------------------------------------------------------------- #

CHAINS = [{"title": "Вариант 1",
           "steps": [{"n": 1, "title": "Первое постановление"},
                     {"n": 2, "title": "Второе постановление"}]}]


def _decree_case(chains: bool = True):
    """Дело надзорного режима: обращение не принимается, цепочка по ситуации."""
    case = gcase.GovCase(number="1", appeal_raw="Ситуация, установленная "
                                                "прокурором самостоятельно")
    case.mode = gmodes.MODE_DECREE
    if chains:
        case.apply_chains(CHAINS)
    return case


class DecreeCaptionTests(unittest.TestCase):
    """Подпись главной кнопки в режиме постановления прокурора."""

        # Пин переписан в v88 (решения пользователя `flat_chain` и
        # `ai_names_first_step_decree`): одна плоская цепочка «Шаг N» на
        # оба режима — нумерации «Этап 1.1» больше нет.
    def test_button_moves_to_the_first_step_of_the_chain(self):
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел «1»
        # режима прокурора — «Шаг 1 — Описание ситуации», поэтому первый шаг
        # цепочки ИИ («2.1») — это Шаг 2.
        self.assertEqual(stages.node_caption(_decree_case()), "Шаг 2")

    def test_without_a_chain_the_button_still_asks_for_one(self):
        # Пока цепочки нет, кнопка зовётся по узлу: первый шаг и его название
        # определяет ИИ по описанию ситуации.
        # Пин переписан в v89 (решение пользователя `first_button_caption`):
        # подпись «Цепочка шагов» ушла — цепочка появляется после ответа ИИ, а
        # не по нажатию; кнопка называется по узлу, как «Шаг 1» в рассмотрении
        # обращения.
        self.assertEqual(stages.node_caption(_decree_case(chains=False)),
                         "Описание ситуации")

    def test_steps_are_numbered_in_the_flat_numbering(self):
        case = _decree_case()
        case.set_work_node("2.1", answer="Постановление вынесено", done=True)
        # Пин переписан в v89 (`row_numbered`): следующий шаг — Шаг 3.
        self.assertEqual(stages.node_caption(case), "Шаг 3")

    def test_review_mode_numbering_is_the_same_flat_chain(self):
        case = gcase.GovCase(number="2", appeal_raw="Обращение гражданина")
        self.assertEqual(stages.node_caption(case), "Шаг 1")
        case.outcome = "принято к производству"
        case.apply_chains(CHAINS)
        self.assertEqual(stages.node_caption(case), "Шаг 2")

    def test_clarify_label_is_shown_in_the_flat_numbering(self):
        # Метка раунда — плоская в обоих режимах: хранение служебное
        # («2.1-2»), печать окна — «2-2» (решение `one_round_before_and_after`).
        # Пин переписан в v89 (`row_numbered`): нумерация шагов одна на оба
        # режима, поэтому и метка раунда одна.
        self.assertEqual(stages.shown_clarify_label(_decree_case(), "2.1-2"),
                         "2-2")
        review = gcase.GovCase(number="3")
        self.assertEqual(stages.shown_clarify_label(review, "2.1-2"), "2-2")

    def test_clarify_layer_does_not_wait_for_an_intake_decision(self):
        source = _func(_src("ogp_stages.py"), "clarify_target")
        self.assertIn('modes.is_decree(getattr(case, "mode", ""))', source)
        self.assertLess(source.index("is_decree"),
                        source.index("stage1_from_outcome"))


class DecreeCaseModeTests(unittest.TestCase):
    """Дело режима хранится со своим режимом (`case_mode_pinned`)."""

    def test_blank_case_gets_the_dialog_mode(self):
        source = _method("postanovlenie_prokuror_ui.py",
                         "PostanovlenieProkuroraDialog", "_new_blank_case")
        self.assertIn("case.mode = self.mode", source)
        self.assertIn("case.numbering = dl.NEW_NUMBERING", source)

    def test_every_case_swap_pins_the_mode(self):
        source = _src("postanovlenie_prokuror_ui.py")
        self.assertIn("def _use_case(self, case):", source)
        self.assertGreaterEqual(source.count("self._use_case("), 6)
        pin = _method("postanovlenie_prokuror_ui.py",
                      "PostanovlenieProkuroraDialog", "_use_case")
        self.assertIn("case.mode = self.mode", pin)
        self.assertIn("self.cases.save(case)", pin)

    def test_auto_document_saves_into_the_mode_store(self):
        source = _method("main.py", "MainWindow", "_auto_document_request")
        self.assertIn('self._document_case_store(getattr(self, "_gov_mode", '
                      '"")).save(case)', source)
        self.assertNotIn("self._document_case_store().save(case)", source)


class DecreeTitleTests(unittest.TestCase):
    """Подписи берут слово из профиля режима (`decree_titles`)."""

    def test_no_hardcoded_appeal_word_left_in_the_form(self):
        source = _src("postanovlenie_prokuror_ui.py")
        self.assertNotIn("Обращение №{", source)
        self.assertIn("def _case_ref(self, number=None)", source)

    def test_case_ref_follows_the_mode(self):
        helper = _method("postanovlenie_prokuror_ui.py",
                         "PostanovlenieProkuroraDialog", "_case_ref")
        self.assertIn("modes.case_ref(self.mode, value)", helper)
        # Пин переписан в v89 (решение пользователя `window_names`): дело
        # режима прокурора — ситуация, которую он описал сам. Прежнее
        # «Постановление №1» спорило с постановлениями шагов («0001-1» …).
        self.assertEqual(gmodes.case_ref(gmodes.MODE_DECREE, 1),
                         "Ситуация №1")
        self.assertEqual(gmodes.case_ref(gmodes.MODE_REVIEW, 1),
                         "Обращение №1")

    def test_form_header_shows_the_mode_word(self):
        source = _method("postanovlenie_prokuror_ui.py",
                         "PostanovlenieProkuroraDialog", "_refresh_case_view")
        self.assertIn("self._case_ref(self.case.number or '—')", source)

    def test_auto_document_title_is_mode_aware(self):
        source = _method("main.py", "MainWindow", "_auto_document_request")
        self.assertIn("gmodes.case_ref(self._gov_mode, case.number)", source)
        self.assertNotIn("Обращение №{case.number}", source)
        # Пин переписан в v88 (`flat_chain`): номер шага считает `gov_steps`,
        # а подпись заявки — в родительном падеже («Постановление Шага 2»).
        self.assertIn("gsteps.caption_by_case(case, kind)", source)
        self.assertIn("gsteps.caption_genitive_of(", source)
        self.assertIn('f"Постановление {shown_genitive} (автоматически) · "',
                      source)
        self.assertNotIn("Постановление этапа {shown_kind}", source)

    def test_case_closed_status_is_mode_aware(self):
        source = _method("main.py", "MainWindow", "_on_gov_case_closed")
        self.assertIn("gmodes.case_ref(", source)
        self.assertNotIn('f"Обращение №{case_number}', source)


class DecreeAutoFirstTests(unittest.TestCase):
    """Первый шаг надзорного режима: кнопка прокурора, а не автозаявка.

    v84 (пункт 2 «Обратная свзяь.docx», решения пользователя `auto_first` =
    remove_auto и `wait_state` = remove_everywhere): правила v82 (`decree_flow`)
    переписаны. Автозаявка первого постановления ОТМЕНЕНА — прокурор нажимает
    «Этап 1.1» сам, как в «Рассмотреть Обращение», — а состояние «Ждём ответ
    ИИ» у главной кнопки убрано: оно и не давало сформировать «Дело».
    """

    def test_the_auto_first_helper_is_gone(self):
        source = _src("main.py")
        self.assertNotIn("_decree_auto_first_document", source)
        self.assertNotIn("gov.auto_document.decree_first", source)

    def test_gap_answer_leaves_the_first_step_to_the_prosecutor(self):
        source = _method("main.py", "MainWindow", "_apply_gov_gap")
        self.assertIn("dialog.refresh_case(case)", source)
        self.assertIn("gov.gap.first_step_ready", source)
        # Пин переписан в v88 (`flat_chain`): первый шаг называется «Шаг 1» —
        # номером окна, а не нумерацией режима.
        self.assertIn("gsteps.caption_by_case(case, kind)", source)
        self.assertIn('f"Цепочка получена — выберите вариант и нажмите «{shown}» "',
                      source)
        # ни автозаявки, ни перевода формы в ожидание
        self.assertNotIn("note_request_queued(", source)
        self.assertNotIn("_auto_document_request(", source)

    def test_auto_document_can_run_without_a_node_answer(self):
        source = _method("main.py", "MainWindow", "_auto_document_request")
        self.assertIn("allow_without_answer: bool = False", source)
        self.assertIn("case.auto_document_due(kind)", source)
        self.assertIn("case.current_plan()", source)

    def test_form_has_no_waiting_state_on_the_main_button(self):
        dialog = _src("postanovlenie_prokuror_ui.py")
        self.assertIn('def note_request_queued(self, what: str = "")', dialog)
        refresh = _method("postanovlenie_prokuror_ui.py",
                          "PostanovlenieProkuroraDialog", "_refresh_main_action")
        # v84: подпись кнопки — всегда свой этап, кнопка не гаснет от ожидания.
        self.assertNotIn('"Ждём ответ ИИ"', refresh)
        self.assertNotIn("self.form_btn.setEnabled(False)", refresh)
        self.assertIn("self.form_btn.setText(caption)", refresh)
        # ожидание осталось в подсказке кнопки и в строке статуса
        self.assertIn("waiting_for_answer", refresh)
        sent = _method("postanovlenie_prokuror_ui.py",
                       "PostanovlenieProkuroraDialog", "_mark_request_sent")
        self.assertNotIn("setEnabled(False)", sent)
        self.assertIn("self.status.setText(", sent)
        self.assertIn("self._refresh_main_action()", sent)
        # отметка ожидания снимается ЛЮБЫМ ответом, а не только «Проверкой ИИ»
        body = _method("postanovlenie_prokuror_ui.py",
                       "PostanovlenieProkuroraDialog", "refresh_case")
        self.assertIn("self.note_answer_received()", body)
        self.assertNotIn('== "Проверка ИИ"', body)

    def test_active_node_follows_the_chain_in_decree_mode(self):
        source = _method("postanovlenie_prokuror_ui.py",
                         "PostanovlenieProkuroraDialog", "_active_node_kind")
        self.assertIn("modes.is_decree(self.mode)", source)
        self.assertIn('return f"2.{number}"', source)
        self.assertLess(source.index("modes.is_decree(self.mode)"),
                        source.index("stage1_from_outcome"))

    def test_chain_tab_is_opened_after_the_gap_answer(self):
        source = _method("postanovlenie_prokuror_ui.py",
                         "PostanovlenieProkuroraDialog",
                         "_goto_chain_after_intake")
        self.assertIn("modes.is_decree(self.mode)", source)
        self.assertIn("self.tabs.setCurrentIndex(1)", source)
        self.assertIn("ogp_stages.node_caption(self.case)", source)


# --------------------------------------------------------------------------- #
#  Пункт 8: «Обращение в ОГП» — одна колонка разделов (`ogp_one_column`)
# --------------------------------------------------------------------------- #

class OgpOneColumnTests(unittest.TestCase):
    """Анкета ОГП идёт сверху вниз: справа от разделов ничего нет."""

    @classmethod
    def setUpClass(cls):
        cls.source = _src("ogp_appeal_ui.py")
        cls.build = _method("ogp_appeal_ui.py", "OgpAppealDialog", "_build")

    def test_page_layout_is_a_single_column(self):
        self.assertIn("column = QVBoxLayout(page)", self.build)
        self.assertNotIn("QHBoxLayout(page)", self.source)
        self.assertIn("column.addLayout(self._build_sections_start())",
                      self.build)
        self.assertIn("column.addLayout(self._build_sections_end())",
                      self.build)

    def test_two_column_builders_are_gone(self):
        self.assertNotIn("def _build_left(", self.source)
        self.assertNotIn("def _build_right(", self.source)
        self.assertIn("def _build_sections_start(self):", self.source)
        self.assertIn("def _build_sections_end(self):", self.source)

    def test_sections_follow_one_another_in_order(self):
        marks = ["1. Заявитель",
                 "2. Предмет обращения (Регламент подачи обращений)",
                 "3. Сведения о нарушителе",
                 "4. Событие",
                 "5. Что произошло",
                 "6. Доказательства и ссылки",
                 "7. Ссылки к форме",
                 "8. Что просите (необязательно)",
                 "Готовое обращение от ИИ (BB-код)"]
        positions = [self.source.index(mark) for mark in marks]
        self.assertEqual(positions, sorted(positions))

    def test_no_stretch_splits_the_column(self):
        first = _func(self.source, "_build_sections_start")
        self.assertNotIn("addStretch()", first)

    def test_pairs_inside_a_section_stay_side_by_side(self):
        # Пары полей раздела остаются в одном ряду: «ID-карта» и «Телефон»,
        # «Электронная почта» и «Discord», «Идентификационный знак» и
        # «Организация», «Дата и время» и «Место». Ищем внутри самих разделов,
        # а не по всему файлу: слова «Место» и «Организация» встречаются ещё и
        # в подсказках полей.
        start = _func(self.source, "_build_sections_start")
        end = _func(self.source, "_build_sections_end")
        self.assertGreaterEqual(start.count("row"), 4)
        self.assertGreaterEqual(self.source.count("QHBoxLayout()"), 4)
        for block, pair in ((start, ("ID-карта", "Телефон (из «Шаблон»)")),
                            (start, ("Электронная почта (из «Шаблон»)",
                                     "Discord (необязательно)")),
                            (start, ("Идентификационный знак", "Организация")),
                            (end, ("Дата и время", "Место"))):
            self.assertIn(pair[0], block)
            self.assertIn(pair[1], block)
            self.assertLess(block.index(pair[0]), block.index(pair[1]))


# --------------------------------------------------------------------------- #
#  Пункт 10: надпись обратной связи в строке состояния (`feedback_label`)
# --------------------------------------------------------------------------- #

class FeedbackLabelTests(unittest.TestCase):
    """«обратная связь ds@insideofdead» — между статусом и «промт:x»."""

    @classmethod
    def setUpClass(cls):
        cls.main = _src("main.py")
        cls.chrome = _method("main.py", "MainWindow", "_build_chrome_ui")

    def test_constants_carry_the_user_wording(self):
        self.assertIn('FEEDBACK_LABEL_TEXT = "обратная связь ds@insideofdead"',
                      self.main)
        self.assertIn('FEEDBACK_STATUS_READY = "Готов к работе"', self.main)

    def test_label_stands_between_status_and_prompt(self):
        status_at = self.chrome.index("bottom_layout.addWidget(self.status_label)")
        feedback_at = self.chrome.index(
            "bottom_layout.addWidget(self.feedback_label)")
        # v83 (пункт 3 «Обратная связь.docx», решение `feedback_center_gap`):
        # одиночное растягивание справа от надписи отменено — их два равных, по
        # бокам, поэтому надпись стоит ровно посередине промежутка между
        # «Готов к работе» и «промт: …». Порядок «статус → надпись → промт»
        # прежний; пин переписан, код не откатывается.
        stretch_before = self.chrome.index("bottom_layout.addStretch(1)")
        stretch_after = self.chrome.index("bottom_layout.addStretch(1)",
                                          stretch_before + 1)
        prompt_at = self.chrome.index(
            "bottom_layout.addWidget(self.prompt_label)")
        self.assertLess(status_at, stretch_before)
        self.assertLess(stretch_before, feedback_at)
        self.assertLess(feedback_at, stretch_after)
        self.assertLess(stretch_after, prompt_at)

    def test_label_is_plain_text_and_not_clickable(self):
        self.assertIn("Qt.TextInteractionFlag.NoTextInteraction", self.chrome)
        self.assertIn("Qt.CursorShape.ArrowCursor", self.chrome)
        # Надпись не кликается: ни сигнала ссылки, ни внешнего адреса, ни
        # разметки в тексте. Проверяем сам виджет и правило его показа, а не
        # весь main.py: `<a href>` законно встречается в комментарии про
        # ссылки раздела VI страницы дела.
        label_code = self.chrome + _method(
            "main.py", "MainWindow", "_update_feedback_label")
        self.assertNotIn("linkActivated", label_code)
        self.assertNotIn("setOpenExternalLinks", label_code)
        self.assertNotIn("<a href", label_code)
        self.assertNotIn("mousePressEvent", label_code)

    def test_label_starts_hidden(self):
        self.assertIn("self.feedback_label.hide()", self.chrome)

    def test_visibility_follows_the_literal_ready_status(self):
        helper = _method("main.py", "MainWindow", "_update_feedback_label")
        self.assertIn("FEEDBACK_STATUS_READY", helper)
        self.assertIn("label.setVisible(bool(ready))", helper)
        # Сравнение буквальное: без lower() и без «вхождения» подстроки.
        self.assertNotIn(".lower()", helper)
        self.assertNotIn(" in str(", helper)

    def test_status_setter_refreshes_the_label(self):
        setter = _method("main.py", "MainWindow", "_set_status")
        self.assertIn("self._update_feedback_label()", setter)
        self.assertLess(setter.index("self._update_feedback_label()"),
                        setter.index("self._elided_status(text)"))

    def test_status_room_counts_the_label_only_when_visible(self):
        room = _method("main.py", "MainWindow", "_status_room")
        self.assertIn('getattr(self, "feedback_label", None)', room)
        self.assertIn("isVisible()", room)


if __name__ == "__main__":
    unittest.main()
