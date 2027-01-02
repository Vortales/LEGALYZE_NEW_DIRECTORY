from pathlib import Path

from PIL import Image

import doc_render
import png_output
from postanovlenie_prokuror_data import PostanovlenieProkurora

APP_DIR = Path(__file__).resolve().parents[1]


def test_legacy_configuration_keeps_separate_pages_by_default():
    assert png_output.configured_png_mode({}) == png_output.PNG_MODE_PAGES
    assert png_output.normalize_png_mode("unsupported") == png_output.PNG_MODE_PAGES


def _long_decree():
    paragraphs = [
        f"Проверяемый эпизод {index}: в материалах отражены сведения из нескольких "
        "источников, время получения каждого документа, обстоятельства проверки "
        "и пределы выводов. Неподтверждённые сведения не признаются установленным "
        "фактом; каждое сообщение сопоставляется с первичным материалом. "
        "При отсутствии оригинала отдельно отмечается, что именно ещё требуется "
        "получить и проверить перед принятием окончательного решения."
        for index in range(1, 25)
    ]
    return PostanovlenieProkurora(
        doc_type="Постановление о завершении проверки",
        doc_number="AG-TEST-112",
        doc_date="11.12.2026",
        author_name="Алексей Орлов",
        author_rank="Прокурор штата Сан-Андреас",
        author_id="0412",
        applicant_name="Александра Волкова",
        applicant_id="7341",
        appeal_number="OGP-TEST-112",
        appeal_date="10.12.2026",
        established="\n\n".join(paragraphs),
        points=["Завершить проверку по представленным материалам.",
                "Не считать неполученные материалы подтверждением версии какой-либо стороны."],
        case_number="OGP-TEST-112",
        source="test",
    )


def test_continuous_render_reflows_a_multipage_document_without_page_counters(
        tmp_path, monkeypatch):
    assets = doc_render.DocAssets(base_dir=APP_DIR)
    doc = _long_decree()
    pages = doc_render.render_document(doc, assets, continuous=False)
    try:
        assert len(pages) >= 2
        regular_height = len(pages) * doc_render.PAGE_H
    finally:
        for page in pages:
            page.close()

    watermark_calls = []
    original_watermark = doc_render._watermark

    def record_watermark(page, path, opacity=0.10, center_y=None):
        watermark_calls.append((page.height, center_y))
        return original_watermark(page, path, opacity=opacity, center_y=center_y)

    monkeypatch.setattr(doc_render, "_watermark", record_watermark)
    continuous = doc_render.render_document(doc, assets, continuous=True)
    try:
        assert len(continuous) == 1
        assert continuous[0].width == doc_render.PAGE_W
        assert continuous[0].height > doc_render.PAGE_H
        assert continuous[0].height < regular_height
        provisional, final = watermark_calls[-2:]
        assert provisional[1] is None
        assert final[1] == continuous[0].height // 2
        assert provisional[0] > continuous[0].height
        paths = doc_render.save_pages(
            continuous, tmp_path, "long-decree", numbered=True,
            mode=png_output.PNG_MODE_CONTINUOUS)
        assert [path.name for path in paths] == ["long-decree — единый.png"]
        with Image.open(paths[0]) as saved:
            assert saved.height == continuous[0].height
            assert saved.width == doc_render.PAGE_W
    finally:
        for page in continuous:
            page.close()


def test_continuous_output_has_no_application_height_cap(tmp_path):
    canvas = Image.new("RGB", (8, 60_001), "white")
    try:
        paths = png_output.save_page_images(
            [canvas], tmp_path, "tall", mode=png_output.PNG_MODE_CONTINUOUS)
        with Image.open(paths[0]) as saved:
            assert saved.size == (8, 60_001)
    finally:
        canvas.close()


def test_output_switch_removes_old_page_files_and_does_not_stack_in_save_helper(tmp_path):
    (tmp_path / "sample — стр. 1.png").write_bytes(b"old")
    continuous = Image.new("RGB", (20, 3000), "white")
    try:
        paths = png_output.save_page_images(
            [continuous], tmp_path, "sample", mode=png_output.PNG_MODE_CONTINUOUS)
        assert [path.name for path in paths] == ["sample — единый.png"]
        assert not (tmp_path / "sample — стр. 1.png").exists()
    finally:
        continuous.close()
