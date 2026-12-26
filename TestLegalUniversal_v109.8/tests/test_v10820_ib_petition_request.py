from pathlib import Path

from PIL import Image

import ib_documents
import ib_render
import postanovlenie_prokuror_data as pgov


ROOT = Path(__file__).resolve().parents[1]


USER_ANSWER = """===IB-ЗАПРОС ОГП===
В Офис Генерального прокурора штата San-Andreas
От: Сотрудника Intelligence Branch (IB) Федерального Расследовательского Бюро штата San-Andreas Marcus Nomad (номер ID-карты: 85028)

ХОДАТАЙСТВО
о передаче обращения гражданина в Intelligence Branch (IB) Федерального Расследовательского Бюро

В Офис Генерального прокурора штата San-Andreas 13.12.2026 поступило обращение гражданина Marat Cortez (номер ID-карты: 203345) в отношении сотрудника Los Santos County Sheriff's Department (SHPD) в должности Advisor Sheriff с номером удостоверения 51165 по факту событий, произошедших 13.12.2026 в 15:07 (предположительно незаконное задержание, неразъяснение прав задержанного, изъятие личных вещей и заключение под стражу).

В соответствии с положениями Главы III Статьи 19 (ст. 19.1, ст. 19.2, ст. 19.3 п. 2, 3, 5) Закона «О Федеральном Расследовательском Бюро» штата San-Andreas, к направлениям деятельности и полномочиям отдела Intelligence Branch (IB) отнесено выявление, предупреждение, пресечение и расследование правонарушений и преступлений, совершённых сотрудниками региональных государственных структур, в том числе Los Santos County Sheriff's Department (SHPD). [1]

На основании изложенного, руководствуясь Законом «О Федеральном Расследовательском Бюро» штата San-Andreas,

ПРОШУ:

1. Одобрить настоящее ходатайство и официально переадресовать (передать) обращение гражданина Marat Cortez от 13.12.2026 в отношении сотрудника SHPD с номером удостоверения 51165 (должность Advisor Sheriff) в отдел Intelligence Branch (IB) Федерального Расследовательского Бюро штата San-Andreas для проведения проверки и дальнейшего расследования в пределах установленной компетенции.
2. Рассмотреть настоящее ходатайство и направить материалы обращения в течение 24 часов с момента его получения. [1]

Дата: 17.12.2026
Подпись: Сотрудник IB — Marcus Nomad (ID: 85028)
===КОНЕЦ IB-ЗАПРОСА ОГП===
"""

# The copied chat reply had two trailing spaces on these exact lines.
for _line in (
    "===IB-ЗАПРОС ОГП===",
    "В Офис Генерального прокурора штата San-Andreas",
    "ХОДАТАЙСТВО",
    "Дата: 17.12.2026",
    "Подпись: Сотрудник IB — Marcus Nomad (ID: 85028)",
):
    USER_ANSWER = USER_ANSWER.replace(_line + "\n", _line + "  \n", 1)


def test_exact_user_reply_becomes_standalone_petition_png_even_with_chat_history(
        tmp_path, monkeypatch):
    old_decree = (
        "Ответ в режиме ИИ\n"
        "===ПОСТАНОВЛЕНИЕ===\nУСТАНОВИЛ:\nСтарый Government-ответ.\n"
        "ПОСТАНОВИЛ:\nСтарое решение.\n===КОНЕЦ ОТВЕТА===\n"
    )
    earlier_petition = (
        "===IB-ЗАПРОС ОГП===\nСтарая версия ходатайства.\n"
        "===КОНЕЦ IB-ЗАПРОСА ОГП===\n"
    )
    captured_page = (
        old_decree
        + "Вы отправили 3 файла и сделали запрос\n"
        + earlier_petition
        + "Ответ в режиме ИИ\nВы отправили 6 файлов и сделали запрос\n"
        + USER_ANSWER
        + "\nСообщение скопировано\n"
    )

    selected = ib_documents.extract_ogp_request_block(captured_page)
    body = ib_render.extract_petition_text(selected)

    assert USER_ANSWER.startswith("===IB-ЗАПРОС ОГП===  \n")
    assert selected.startswith("===IB-ЗАПРОС ОГП===")
    assert "Marcus Nomad" in selected
    assert "Старая версия ходатайства" not in selected
    assert "Старое решение" not in body
    assert body.startswith("В Офис Генерального прокурора штата San-Andreas")
    assert "ХОДАТАЙСТВО" in body and "ПРОШУ:" in body
    assert not ib_documents.contains_decree_structure(body)

    # Mirror the exact dispatch contract in _apply_ib_petition_answer: a raw
    # marked petition wins before generic Government answer extraction.
    raw_marked = ib_documents.extract_ogp_request_block(captured_page)
    answer = raw_marked or pgov.extract_ai_answer(
        captured_page, "", want="document") or captured_page
    assert answer == selected

    draw_calls = []
    original_draw = ib_render.ImageDraw.Draw

    class DrawRecorder:
        def __init__(self, image):
            self.delegate = original_draw(image)

        def text(self, xy, value, *args, **kwargs):
            draw_calls.append((str(value), xy, kwargs.get("anchor")))
            return self.delegate.text(xy, value, *args, **kwargs)

        def __getattr__(self, name):
            return getattr(self.delegate, name)

    monkeypatch.setattr(ib_render.ImageDraw, "Draw", DrawRecorder)
    pages = ib_render.render_ib_petition_text(
        answer, tmp_path, "Ходатайство в ОГП о передаче обращения",
        assets=pgov.gov_assets(ROOT).for_ib(),
    )
    assert len(pages) == 1
    page_center = ib_render.layout.PAGE_W // 2
    page_right = ib_render.layout.PAGE_W - ib_render.layout.MARGIN_X
    assert any(value == "ФЕДЕРАЛЬНОЕ РАССЛЕДОВАТЕЛЬСКОЕ БЮРО"
               and xy[0] == page_center and anchor == "ma"
               for value, xy, anchor in draw_calls)
    assert any(value == "ХОДАТАЙСТВО" and xy[0] == page_center and anchor == "ma"
               for value, xy, anchor in draw_calls)
    assert any(value == "ПРОШУ:" and xy[0] == page_center and anchor == "ma"
               for value, xy, anchor in draw_calls)
    assert any(value.startswith("В Офис Генерального прокурора")
               and xy[0] == page_right and anchor == "ra"
               for value, xy, anchor in draw_calls)
    assert any(value.startswith("Подпись:") and xy[0] == page_right
               and anchor == "ra" for value, xy, anchor in draw_calls)
    assert pages[0].is_file() and pages[0].stat().st_size > 0
    with Image.open(pages[0]) as image:
        assert image.format == "PNG"
        image.verify()


def test_incomplete_latest_marker_pair_never_falls_back_to_an_old_petition():
    page = (
        "===IB-ЗАПРОС ОГП===\nСтарое ходатайство.\n"
        "===КОНЕЦ IB-ЗАПРОСА ОГП===\n"
        "Ответ в режиме ИИ\n===IB-ЗАПРОС ОГП===\nНовый ответ ещё печатается"
    )
    assert ib_documents.extract_ogp_request_block(page) == ""


def test_handler_and_ib_catalog_name_the_action_as_a_petition_not_a_decree():
    main_source = (ROOT / "main.py").read_text(encoding="utf-8")
    handler = main_source.split("def _apply_ib_petition_answer", 1)[1].split(
        "@pyqtSlot(str)\n    @diag.trace\n    def _apply_gov_answer", 1)[0]
    menu_source = (ROOT / "documents_menu.py").read_text(encoding="utf-8")
    mode_source = (ROOT / "gov_modes.py").read_text(encoding="utf-8")
    case_source = (ROOT / "gov_case.py").read_text(encoding="utf-8")

    assert "extract_ogp_request_block(text)" in handler
    assert handler.index("extract_ogp_request_block(text)") < handler.index(
        "pgov.extract_ai_answer(text, request_text, want=\"document\")")
    assert "Ходатайство IB не создано" in handler
    assert "Постановление не сформировано" not in handler
    assert 'ACTION_IB_APPEAL, "Ходатайство в ОГП о передаче обращения"' in menu_source
    assert '"window_title": "Документы — FIB — Ходатайство в ОГП о передаче обращения"' in mode_source
    assert '"document_label": "Ходатайство в ОГП о передаче обращения"' in mode_source
    assert '"folder_name": "Ходатайства в ОГП по обращениям IB"' in mode_source
    assert '"Постановление по обращению IB"' in case_source
