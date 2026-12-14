# -*- coding: utf-8 -*-
"""Regression tests for the v95 clarification, link and law-source fixes."""
from pathlib import Path
from types import SimpleNamespace

import dossier

ROOT = Path(__file__).resolve().parents[1]


PAGES = [
    "О возбуждении уголовного дела № 0002-1 — 1 страница",
    "О возбуждении уголовного дела № 0002-1 — 2 страница",
    "О запросе ордера Arrest and Search (AS) № 0002-2 — 1 страница",
    "О запросе ордера Arrest and Search (AS) № 0002-2 — 2 страница",
]
LINK_LINES = [
    PAGES[0] + ": https://doc.example/case-p1",
    PAGES[1] + ": https://doc.example/case-p2",
    PAGES[2] + ": https://doc.example/warrant-p1",
    PAGES[3] + ": https://doc.example/warrant-p2",
    "Видеофиксация надзорной деятельности: https://video.example/recording",
]


class TestPerPageLinksV95:
    def test_each_subpage_keeps_its_own_address_and_no_wrong_document_link(self):
        case = SimpleNamespace(dossier_links={"lines": LINK_LINES})
        rows = dossier.per_page_material_lines(case)
        rendered_pages = [line.replace("—", "–") for line in PAGES]
        assert rows == [
            "О возбуждении уголовного дела № 0002-1",
            rendered_pages[0] + ": https://doc.example/case-p1",
            rendered_pages[1] + ": https://doc.example/case-p2",
            "О запросе ордера Arrest and Search (AS) № 0002-2",
            rendered_pages[2] + ": https://doc.example/warrant-p1",
            rendered_pages[3] + ": https://doc.example/warrant-p2",
            LINK_LINES[4],
        ]

    def test_ai_mislabelled_link_is_replaced_by_the_page_mapping(self):
        case = SimpleNamespace(dossier_links={"lines": LINK_LINES})
        fields = {"materials": "\n".join([
            "О возбуждении уголовного дела № 0002-1 — 2 страница: "
            "https://doc.example/warrant-p2",
            "О запросе ордера Arrest and Search (AS) № 0002-2 — 2 страница: "
            "https://doc.example/case-p2",
        ])}
        dossier.apply_per_page_materials(fields, case)
        lines = fields["materials"].splitlines()
        rendered_pages = [line.replace("—", "–") for line in PAGES]
        assert rendered_pages[1] + ": https://doc.example/case-p2" in lines
        assert rendered_pages[3] + ": https://doc.example/warrant-p2" in lines
        assert not any(line.startswith(rendered_pages[1] + ":")
                       and "warrant-p2" in line for line in lines)
        assert not any(line.startswith(rendered_pages[3] + ":")
                       and "case-p2" in line for line in lines)

    def test_one_missing_page_url_is_not_guessed_from_the_other_page(self):
        case = SimpleNamespace(dossier_links={"lines": [
            "О возбуждении уголовного дела — 1 страница: https://doc.example/p1",
            "О возбуждении уголовного дела — 2 страница",
        ]})
        rows = dossier.per_page_material_lines(case)
        assert rows == [
            "О возбуждении уголовного дела",
            "О возбуждении уголовного дела – 1 страница: https://doc.example/p1",
            "О возбуждении уголовного дела – 2 страница",
        ]

    def test_single_shared_document_url_keeps_legacy_rendering(self):
        case = SimpleNamespace(dossier_links={"lines": [
            "О возбуждении уголовного дела — 1 страница: https://doc.example/one",
            "О возбуждении уголовного дела — 2 страница: https://doc.example/one",
        ]})
        rows = dossier.per_page_material_lines(case)
        assert rows[0] == "О возбуждении уголовного дела: https://doc.example/one"
        assert rows[1].endswith("https://doc.example/one")
        assert rows[2].endswith("https://doc.example/one")


class TestReuseClarificationLinksV95:
    def test_multiline_answer_prefills_pages_and_video(self):
        answer = "\n".join(LINK_LINES)
        case = SimpleNamespace(
            dossier_links={},
            prosecutor_answer_rows=lambda: [{
                "question": "Укажите прямые ссылки на страницы и видео",
                "text": answer,
            }],
        )
        found = dossier.dossier_links_from_history(case, PAGES)
        assert found["page_answers"] == dict(zip(PAGES, [
            "https://doc.example/case-p1",
            "https://doc.example/case-p2",
            "https://doc.example/warrant-p1",
            "https://doc.example/warrant-p2",
        ]))
        assert found["video_url"] == "https://video.example/recording"

    def test_unlabelled_url_is_never_guessed_as_a_page_url(self):
        case = SimpleNamespace(
            dossier_links={},
            prosecutor_answer_rows=lambda: [{
                "question": "Дайте ссылку на материал",
                "text": "https://doc.example/unknown",
            }],
        )
        found = dossier.dossier_links_from_history(case, PAGES)
        assert found["page_answers"] == {}
        assert found["video_url"] == ""
        assert found["other_lines"] == ["https://doc.example/unknown"]


class TestUiDiagnosticsAndLegalSourceV95:
    def test_duplicate_order_url_field_removed_and_video_has_dedicated_input(self):
        ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
        assert "_dossier_as_request_edit" not in ui
        assert "_dossier_video_edit" in ui
        assert "Видеофиксация надзорной деятельности — URL" in ui
        assert "Запрос о выдаче ордера AS — URL" not in ui

    def test_window_snapshot_logs_question_options_and_user_input(self):
        ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
        assert "ui.gov.clarify.snapshot" in ui
        assert "ui.gov.clarify.question" in ui
        for field in ("question", "question_parts", "options", "options_parts",
                      "selected", "free_answer", "free_answer_parts", "known_text",
                      "known_text_parts"):
            assert f'"{field}"' in ui
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        assert "gov.clarify.question_parsed" in main
        assert "gov.dossier_links.ask_suppressed" in main

    def test_government_instruction_does_not_embed_stale_penalty_example(self):
        text = (ROOT / "data/instructions/Инструкции — Government.txt").read_text(
            encoding="utf-8")
        assert "v95 · ПРАВОВАЯ КВАЛИФИКАЦИЯ И САНКЦИЯ" in text
        assert "от 15.000 до 70.000 по" not in text
        assert "части 1 статьи 16.1 УК" not in text
        assert "Memphis.pdf" in text
        assert "Memphis.pdf — единственный источник" in text
        assert "при расхождении с ответом прокурора" in text
        assert "не восстанавливай цифры по" in text
