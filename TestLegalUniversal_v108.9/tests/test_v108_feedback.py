"""Regression coverage for the v108 parser and static evidence links."""
from pathlib import Path
from types import SimpleNamespace

import dossier
import postanovlenie_prokuror_data as gov_data


def test_user_page_links_keep_distinct_captions_even_when_urls_repeat():
    url = "https://example.test/shared-page.jpg"
    case = SimpleNamespace(dossier_links={
        "lines": [
            f"Постановление № 0001-1 — 1 страница · файл: page-1.png: {url}",
            f"Постановление № 0001-1 — 2 страница · файл: page-2.png: {url}",
            f"Постановление № 0001-1 — 2 страница · файл: page-2.png: {url}",
        ],
        "imported_from_clarify": False,
        "skipped": False,
    })

    rows = dossier.manual_material_rows(case)
    assert len(rows) == 2
    assert "1 страница" in rows[0]
    assert "2 страница" in rows[1]
    assert all(url in row for row in rows)

    fields = {"number": "DJA-11122026MN-01", "materials": "\n".join(rows)}
    page = dossier.dossier_html(fields)
    assert page.count(f'href="{url}"') == 4  # two page labels, two links each


def test_compact_document_labels_are_not_printed_as_facts_or_resolution():
    answer = """ПОСТАНОВЛЕНИЕ № 0001-3
УСТАНОВИЛ:
Название: О запросе ордера Arrest and Search (AS) Кому: В Офис Генерального прокурора штата San-Andreas Мотивировочная часть: Установлено, что основание для обращения за ордером подтверждено материалами дела. Резолюция: Направить ходатайство на утверждение. Составил: Прокурор Marcus Nomad.
ПОСТАНОВИЛ:
1. Обратиться за ордером Arrest and Search (AS) в установленном порядке.
===КОНЕЦ ПОСТАНОВЛЕНИЯ===
"""
    base = gov_data.PostanovlenieProkurora()
    base.gov_mode = "decree"
    base.doc_type = "Об утверждении обвинительного заключения и назначении наказания"

    doc = gov_data.parse_gov_answer(answer, base=base)

    assert doc is not None
    assert doc.doc_type == "О запросе ордера Arrest and Search (AS)"
    assert "Основание для обращения за ордером подтверждено" in doc.established
    assert all(label not in doc.established for label in (
        "Название:", "Кому:", "Мотивировочная часть:", "Резолюция:",
        "Составил:"))
    assert "Направить ходатайство на утверждение" not in doc.established
    assert doc.points == [
        "Обратиться за ордером Arrest and Search (AS) в установленном порядке."
    ]


def test_compact_resolution_without_formal_marker_becomes_document_points():
    answer = """ПОСТАНОВЛЕНИЕ № 0001-1
УСТАНОВИЛ:
Название: О возбуждении уголовного дела Кому: Сотруднику LSPD
Мотивировочная часть: Установлены достаточные основания для возбуждения дела.
Резолюция:
1. Возбудить уголовное дело в отношении установленного лица.
2. Приобщить видеозапись к материалам дела.
Составил: Прокурор Marcus Nomad
Подпись: M. Nomad
===КОНЕЦ ПОСТАНОВЛЕНИЯ===
"""
    base = gov_data.PostanovlenieProkurora()
    base.gov_mode = "decree"
    base.doc_type = "Старое название"

    doc = gov_data.parse_gov_answer(answer, base=base)

    assert doc is not None
    assert doc.doc_type == "О возбуждении уголовного дела"
    assert doc.points == [
        "Возбудить уголовное дело в отношении установленного лица.",
        "Приобщить видеозапись к материалам дела.",
    ]
    assert "Составил" not in "\n".join(doc.points)


def test_government_instruction_keeps_identity_rule_internal_and_uses_id_card():
    instruction = (Path(__file__).parents[1] / "data" / "instructions"
                   / "gov_common.txt").read_text(encoding="utf-8")
    assert "ОПЗ" in instruction and "ID-карты" in instruction
    assert "удостоверения" in instruction
    assert "лицензии частного адвоката" in instruction
    assert "не раскрывай его" in instruction
    assert "ID-карта»; не называй этот" in instruction
    assert "паспортом" in instruction
