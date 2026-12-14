"""Regressions for the IAD/ID PNG form restored in v103."""
from pathlib import Path
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import doc_render  # noqa: E402
import postanovlenie_data as pdoc  # noqa: E402
import postanovlenie_prokuror_data as gdoc  # noqa: E402


def _capture_rendered_assets(document, assets):
    seen = []
    real_new_page = doc_render._new_page

    def capture(selected):
        seen.append((Path(selected.coat).name, Path(selected.stamp).name))
        return real_new_page(selected)

    # Exercise the production dispatcher and drawing path, observing the asset
    # profile that actually reaches page creation.
    try:
        doc_render._new_page = capture
        doc_render.render_document(document, assets)
    finally:
        doc_render._new_page = real_new_page
    assert seen
    return seen[0]


def _rendered_assets(document, key):
    return _capture_rendered_assets(
        document, doc_render.DocAssets(ROOT).for_department(key))


def test_iad_and_id_keep_department_coat_and_stamp_after_render_dispatch():
    cases = (
        ("LSCSD", "LSCSD-IAD-1", "gerb_lscsd.png", "stamp_lscsd.png"),
        ("LSPD", "LSPD-IAD-1", "gerb_lspd.png", "stamp_lspd.png"),
        ("FIB", "FIB-ID-1", "gerb_id.png", "stamp_id.png"),
    )
    for department, number, coat, stamp in cases:
        document = pdoc.Postanovlenie(
            department=department,
            doc_number=number,
            doc_date="13.12.2026",
            vedomstvo=department,
            podrazdelenie="INTERNAL AFFAIRS",
            author_name="Marcus Nomad",
            author_rank="Спикер сената",
            subject_name="Aliya Nomad",
            penalty="выговор",
            established="Проверкой установлено нарушение.",
            points=["Назначить сотруднику дисциплинарное взыскание."],
        )
        assert callable(document.facts_text)
        assert not callable(getattr(document, "number_line", None))
        assert _rendered_assets(document, department) == (coat, stamp)


def test_split_footer_name_and_title_are_not_decision_points():
    document = pdoc.Postanovlenie(
        author_name="Marcus Nomad",
        author_rank="Спикер сената",
        points=[
            "Назначить сотруднику дисциплинарное взыскание.",
            "Marcus Nomad",
            "Спикер сената",
        ],
    )
    assert document.decision_points() == [
        "Назначить сотруднику дисциплинарное взыскание."
    ]


def test_government_marker_is_not_the_shared_iad_facts_text_method():
    source = (ROOT / "doc_render.py").read_text(encoding="utf-8")
    body = source.split("def render_document(", 1)[1].split("\n\ndef ", 1)[0]
    assert 'callable(getattr(doc, "number_line", None))' in body
    assert 'hasattr(doc, "facts_text") and callable' not in body


def test_government_documents_keep_their_attorney_general_assets():
    document = gdoc.PostanovlenieProkurora()
    assets = doc_render.DocAssets(ROOT)
    assert callable(getattr(document, "number_line", None))
    assert _capture_rendered_assets(document, assets) == (
        "gerb_gov.png", "stamp_gov.png")


def test_archive_ai_ui_lines_and_missing_info_boilerplate_do_not_reach_png_text():
    response = """===ПОСТАНОВЛЕНИЕ===
Ведомство: FEDERAL INVESTIGATION BUREAU
Подразделение: INTERNAL DISCIPLINE (ID)
Номер: FIB-ID-1
Дата: 13.12.2026
Постановление вынес: Marcus Nomad
Должность: Спикер Сената
В отношении: Aliya Nomad
УСТАНОВИЛ:
Проверкой установлено нарушение дресс-кода. Сведения о звании, отделе сотрудника, а также дополнительные материалы в заявке не представлены.
ПОСТАНОВИЛ:
1. Назначить сотруднику выговор.
2. Marcus Nomad, Спикер Сената
Обстоятельства: Нарушение дресс-кода.
Чат в режиме ИИ
Ответ режима ИИ на следующие входные данные: 5 файлов
===КОНЕЦ ПОСТАНОВЛЕНИЯ===
===КОНЕЦ ОТВЕТА===
"""
    document = pdoc.parse_ai_answer(response)
    assert document is not None
    rendered_text = document.to_document_txt()
    assert "Сведения о звании" not in document.facts_text()
    assert "Чат в режиме ИИ" not in document.get("situation")
    assert "Ответ режима ИИ" not in document.get("situation")
    assert "Чат в режиме ИИ" not in rendered_text
    assert "Ответ режима ИИ" not in rendered_text
    assert "5 файлов" not in rendered_text
    assert "УСТАНОВИЛ:" not in rendered_text
    assert "Обстоятельства:" in rendered_text
    assert rendered_text.index("ПОСТАНОВИЛ:") < rendered_text.index("Обстоятельства:")
    assert len(document.decision_points()) == 1
    assert "Marcus Nomad, Спикер Сената" not in " ".join(document.decision_points())
    # Substantive AI findings and the actual resolution remain untouched.
    assert "Проверкой установлено нарушение дресс-кода" in document.facts_text()
    assert "Назначить сотруднику выговор" in document.decision_points()[0]
