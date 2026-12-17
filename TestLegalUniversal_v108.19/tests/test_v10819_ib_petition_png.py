from pathlib import Path

from PIL import Image

import ib_documents
import ib_render
import postanovlenie_prokuror_data as pgov


ROOT = Path(__file__).resolve().parents[1]


AI_ANSWER = """===IB-ЗАПРОС ОГП===
В Офис Генерального прокурора штата San Andreas
От: Сотрудника Intelligence Branch (IB) Федерального Расследовательского Бюро (FIB) Marcus Nomad (номер удостоверения / ID-карты: 85028)

ХОДАТАЙСТВО
о переадресации обращения гражданина Marat Cortez от 13.12.2026 в Intelligence Branch FIB

В рамках предварительной проверки и регистрации поступившего материала по обращению гражданина Marat Cortez (номер ID-карты: 203345), поданному в Офис Генерального прокурора штата San Andreas 13.12.2026 (регистрационный номер и ссылка на тему обращения в материалах отсутствуют), установлено следующее.

Предметом обращения является проверка законности действий сотрудника Los Santos County Sheriff's Department (SHPD) с номером удостоверения 51165, замещающего должность Advisor Sheriff (установочные данные имени и фамилии в материалах отсутствуют), совершенных 13.12.2026 в 15:07, а именно:

- обоснованности требования о снятии маски и предоставленного времени на его исполнение;
- законности последующего задержания заявителя;
- соблюдения порядка разъяснения прав задержанному;
- законности изъятия личных вещей заявителя на сумму около 50 000$ и заключения его под стражу на срок 4 года;
- рассмотрения требований заявителя о компенсации морального вреда и стоимости изъятых вещей.

Учитывая, что в соответствии со статьей 12.1 Закона «О Федеральном Расследовательском Бюро штата San-Andreas» к основным направлениям деятельности отдела Intelligence Branch (IB) относится расследование преступлений и пресечение нарушений со стороны сотрудников региональных государственных структур (включая LSCSD/SHPD), предметная проверка изложенных в обращении обстоятельств входит в компетенцию Intelligence Branch. При этом на текущий момент официальная передача указанного обращения из Офиса Генерального прокурора в IB не подтверждена.

На основании изложенного, руководствуясь положениями Закона «О Федеральном Расследовательском Бюро штата San-Andreas» (ст. 12.1),

ПРОШУ ОФИС ГЕНЕРАЛЬНОГО ПРОКУРОРА ШТАТА SAN ANDREAS:

1. Рассмотреть настоящее ходатайство и официально переадресовать обращение гражданина Marat Cortez от 13.12.2026 (ID-карта № 203345) в отдел Intelligence Branch (IB) Федерального Расследовательского Бюро для проведения проверки в пределах установленной компетенции FIB.
2. Уведомить инициатора ходатайства о результатах рассмотрения настоящего запроса.

Дата: 17.12.2026
Подпись: Сотрудник IB Marcus Nomad (№ 85028)
===КОНЕЦ IB-ЗАПРОСА ОГП==="""

# Recreate the visible trailing spaces from the copied chat output without
# placing trailing whitespace in the Python source file itself.
for _line in (
    "===IB-ЗАПРОС ОГП===",
    "В Офис Генерального прокурора штата San Andreas",
    "ХОДАТАЙСТВО",
    "Дата: 17.12.2026",
    "Подпись: Сотрудник IB Marcus Nomad (№ 85028)",
):
    AI_ANSWER = AI_ANSWER.replace(_line + "\n", _line + "  \n", 1)


def test_copied_answer_selects_extracts_and_renders_a_real_ib_petition_png(tmp_path):
    assert AI_ANSWER.startswith("===IB-ЗАПРОС ОГП===  \n")
    previous_decree = (
        "===ПОСТАНОВЛЕНИЕ===\nУСТАНОВИЛ:\nСтарый ответ.\n"
        "ПОСТАНОВИЛ:\nСтарое решение.\n===КОНЕЦ ОТВЕТА===\n"
    )
    captured_chat = (
        previous_decree
        + "Ответ в режиме ИИ\nВы отправили 6 файлов и сделали запрос\n"
        + AI_ANSWER
    )
    request = (
        "Сформируй документ; ответь только внутри маркеров "
        "===IB-ЗАПРОС ОГП=== и ===КОНЕЦ IB-ЗАПРОСА ОГП==="
    )

    selected = pgov.extract_ai_answer(captured_chat, request, want="document")
    body = ib_render.extract_petition_text(selected)

    assert selected.startswith("===IB-ЗАПРОС ОГП===")
    assert "===КОНЕЦ IB-ЗАПРОСА ОГП===" in selected
    assert body.startswith("В Офис Генерального прокурора штата San Andreas")
    assert "ХОДАТАЙСТВО" in body
    assert "Старое решение" not in body
    assert not ib_documents.contains_decree_structure(body)
    # This exact letter used to be falsely parsed as a Government decree merely
    # because its ordinary letter content can populate generic decree fields.
    assert pgov.parse_gov_answer(body)

    assets = pgov.gov_assets(ROOT).for_ib()
    pages = ib_render.render_ib_petition_text(
        selected, tmp_path, "Ходатайство ОГП о передаче обращения в IB",
        assets=assets)

    assert len(pages) == 1
    assert pages[0].is_file() and pages[0].stat().st_size > 0
    with Image.open(pages[0]) as image:
        assert image.format == "PNG"
        image.verify()


def test_main_handler_reports_rejection_details_and_requires_a_written_png():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    handler = source.split("def _apply_ib_petition_answer", 1)[1].split(
        "@pyqtSlot(str)\n    @diag.trace\n    def _apply_gov_answer", 1)[0]

    assert "answer_has_start_marker" in handler
    assert "answer_has_end_marker" in handler
    assert "body_chars=len(body)" in handler
    assert "gov.ib.petition.processing_failed" in handler
    assert "pngs_written" in handler
    assert "if not valid_pages:" in handler
    assert "Path(path).stat().st_size > 0" in handler
