from __future__ import annotations

"""Build fictional, visibly watermarked v112 layout demos (HTML + PNG)."""
from html import escape
from pathlib import Path
import textwrap

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
APP = ROOT.parent / "TestLegalUniversal_v112"
OUT = ROOT
W, H = 1654, 2339
MARGIN = 150
FONT_DIR = APP / "data" / "fonts"
SERIF = FONT_DIR / "PTSerif-Regular.ttf"
BOLD = FONT_DIR / "PTSerif-Bold.ttf"
SANS = APP / "data" / "DejaVuSans.ttf"

INK = (36, 42, 54)
BLUE = (25, 49, 92)
MUTED = (92, 102, 119)
RULE = (190, 198, 210)
PAPER = (255, 255, 255)
DEMO_RED = (176, 47, 47)


def font(path, size):
    return ImageFont.truetype(str(path), size)


def wrap(text, face, max_width):
    words = str(text).split()
    lines, current = [], ""
    for word in words:
        proposal = f"{current} {word}".strip()
        if current and face.getlength(proposal) > max_width:
            lines.append(current)
            current = word
        else:
            current = proposal
    if current:
        lines.append(current)
    return lines or [""]


def base_page(title, number, page_no, page_count):
    image = Image.new("RGB", (W, H), PAPER)
    draw = ImageDraw.Draw(image)
    # Pale diagonal watermark makes it impossible to mistake the sample for an
    # issued/legal document even when an individual page is detached.
    mark = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    md = ImageDraw.Draw(mark)
    mf = font(BOLD, 94)
    md.text((W // 2, H // 2), "ДЕМО · НЕ ОФИЦИАЛЬНЫЙ ДОКУМЕНТ",
            font=mf, fill=(177, 54, 54, 38), anchor="mm")
    mark = mark.rotate(35, resample=Image.Resampling.BICUBIC, expand=False)
    image = Image.alpha_composite(image.convert("RGBA"), mark).convert("RGB")
    draw = ImageDraw.Draw(image)
    # A deliberately neutral emblem, not a state seal.
    draw.ellipse((W // 2 - 44, 74, W // 2 + 44, 162), outline=BLUE, width=3)
    draw.text((W // 2, 118), "Д", font=font(BOLD, 48), fill=BLUE, anchor="mm")
    draw.text((W // 2, 192), "ДЕМОНСТРАЦИОННЫЙ МАКЕТ · НЕ ДЛЯ ПОДПИСАНИЯ",
              font=font(SANS, 20), fill=DEMO_RED, anchor="mt")
    draw.text((W // 2, 245), "ОФИС ГЕНЕРАЛЬНОГО ПРОКУРОРА · ПРИМЕР ВЁРСТКИ",
              font=font(BOLD, 27), fill=BLUE, anchor="mt")
    draw.text((W // 2, 286), f"ОБРАЗЕЦ № {number} · {title.upper()}",
              font=font(SANS, 22), fill=MUTED, anchor="mt")
    draw.line((MARGIN, 330, W - MARGIN, 330), fill=RULE, width=2)
    draw.text((W - MARGIN, H - 82), f"стр. {page_no} из {page_count}",
              font=font(SANS, 20), fill=MUTED, anchor="ra")
    draw.text((MARGIN, H - 82), "СИНТЕТИЧЕСКИЕ ДАННЫЕ · ПРАВОВАЯ ОЦЕНКА НЕ МОДЕЛИРУЕТСЯ",
              font=font(SANS, 17), fill=MUTED, anchor="la")
    return image


def render_pages(title, number, blocks):
    body = font(SERIF, 29)
    head = font(BOLD, 31)
    title_font = font(BOLD, 37)
    pages = [base_page(title, number, 1, 1)]
    y = 382

    def new_page():
        nonlocal y
        pages.append(base_page(title, number, len(pages) + 1, 1))
        y = 390

    for kind, heading, text in blocks:
        draw = ImageDraw.Draw(pages[-1])
        if kind == "title":
            lines = wrap(text, title_font, W - 2 * MARGIN)
            if y + 62 * len(lines) > H - 210:
                new_page()
                draw = ImageDraw.Draw(pages[-1])
            for line in lines:
                draw.text((W // 2, y), line, font=title_font, fill=INK, anchor="ma")
                y += 55
            y += 24
            continue
        if kind == "section":
            if y > H - 340:
                new_page()
                draw = ImageDraw.Draw(pages[-1])
            draw.text((W // 2, y), heading.upper(), font=head, fill=BLUE, anchor="ma")
            y += 56
        else:
            maxw = W - 2 * MARGIN
            lines = wrap(text, body, maxw)
            label_height = 38 if heading else 0
            if y + label_height + len(lines) * 43 + 22 > H - 175:
                new_page()
                draw = ImageDraw.Draw(pages[-1])
            if heading:
                draw.text((MARGIN, y), heading, font=font(BOLD, 26), fill=INK, anchor="la")
                y += 38
            draw = ImageDraw.Draw(pages[-1])
            for line in lines:
                draw.text((MARGIN + 46, y), line, font=body, fill=INK, anchor="la")
                y += 43
            y += 22
    # Set the actual page count into every repeated footer.
    count = len(pages)
    for i, page in enumerate(pages, 1):
        d = ImageDraw.Draw(page)
        d.rectangle((W - 360, H - 112, W - MARGIN + 5, H - 56), fill=PAPER)
        d.text((W - MARGIN, H - 82), f"стр. {i} из {count}",
               font=font(SANS, 20), fill=MUTED, anchor="ra")
    return pages


def html_doc(title, number, blocks, kind_label="Демонстрационный документ"):
    pieces = []
    for kind, heading, text in blocks:
        if kind == "title":
            pieces.append(f'<h1>{escape(text)}</h1>')
        elif kind == "section":
            pieces.append(f'<h2>{escape(heading)}</h2>')
        else:
            label = f'<strong>{escape(heading)}</strong> ' if heading else ""
            pieces.append(f'<p>{label}{escape(text)}</p>')
    body = "\n".join(pieces)
    return f'''<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(kind_label)} — {escape(title)}</title>
<style>
@page {{ size:A4; margin:18mm 18mm 20mm }}
* {{ box-sizing:border-box }} body {{ margin:0; color:#242a36; font:12pt/1.55 Georgia,"PT Serif",serif; background:#e9edf3 }}
.sheet {{ position:relative; width:210mm; min-height:297mm; margin:18px auto; padding:16mm 18mm 22mm; background:white; box-shadow:0 5px 24px #22334a22; overflow:hidden }}
.sheet:before {{ content:"ДЕМО · НЕ ОФИЦИАЛЬНЫЙ ДОКУМЕНТ"; position:absolute; top:45%; left:7%; color:#b1363620; font:bold 24pt Arial,sans-serif; transform:rotate(-32deg); white-space:nowrap; pointer-events:none }}
header {{ text-align:center; border-bottom:1px solid #bec6d2; padding-bottom:10px; margin-bottom:24px; font:10pt Arial,sans-serif; color:#19315c }}
.seal {{ width:30px; height:30px; margin:0 auto 7px; border:2px solid #19315c; border-radius:50%; line-height:28px; font-weight:bold }}
.warning {{ color:#b02f2f; font:bold 9pt Arial,sans-serif; letter-spacing:.04em }}
header .minor {{ color:#5c6677; margin-top:5px }} h1 {{ font-size:16pt; text-align:center; line-height:1.3; margin:22px 0 }} h2 {{ text-align:center; text-transform:uppercase; color:#19315c; font-size:13pt; margin:23px 0 12px }}
p {{ text-indent:12mm; text-align:justify; margin:8px 0 }} .meta {{ text-indent:0; font:10pt Arial,sans-serif; color:#5c6677 }}
footer {{ position:absolute; bottom:10mm; left:18mm; right:18mm; display:flex; justify-content:space-between; color:#5c6677; font:8pt Arial,sans-serif; border-top:1px solid #d8dde5; padding-top:5px }}
@media print {{ body {{ background:white }} .sheet {{ margin:0; box-shadow:none; page-break-after:always }} }}
</style></head><body><article class="sheet"><header><div class="seal">Д</div><div class="warning">ДЕМОНСТРАЦИОННЫЙ МАКЕТ · НЕ ДЛЯ ПОДПИСАНИЯ</div><strong>ОФИС ГЕНЕРАЛЬНОГО ПРОКУРОРА · ПРИМЕР ВЁРСТКИ</strong><div class="minor">ОБРАЗЕЦ № {escape(number)} · {escape(title.upper())}</div></header>{body}<footer><span>СИНТЕТИЧЕСКИЕ ДАННЫЕ · ПРАВОВАЯ ОЦЕНКА НЕ МОДЕЛИРУЕТСЯ</span><span>Пагинация — по PNG-версии</span></footer></article></body></html>'''


def save_doc(slug, title, number, blocks, label, mode="pages"):
    pages = render_pages(title, number, blocks)
    # Re-render footer page count correctly and store per-page PNG previews.
    if len(pages) > 1:
        for index, page in enumerate(pages, 1):
            page.save(OUT / f"{slug}-page-{index:02d}.png", "PNG", dpi=(200, 200), optimize=True)
    if mode == "long":
        width = max(page.width for page in pages)
        long = Image.new("RGB", (width, sum(page.height for page in pages)), PAPER)
        y = 0
        for page in pages:
            long.paste(page, (0, y))
            y += page.height
        long.save(OUT / f"{slug}-long.png", "PNG", dpi=(200, 200), optimize=True)
        long.close()
    elif len(pages) == 1:
        pages[0].save(OUT / f"{slug}.png", "PNG", dpi=(200, 200), optimize=True)
    else:
        # First page is the quick visual preview; full individual pages remain
        # available as sibling files and in the HTML/long-image version.
        pages[0].save(OUT / f"{slug}.png", "PNG", dpi=(200, 200), optimize=True)
    for page in pages:
        page.close()
    (OUT / f"{slug}.html").write_text(html_doc(title, number, blocks, label), encoding="utf-8")


def report_html(items):
    cards = []
    for title, filename, detail, extra in items:
        page_links = ""
        if title == "Длинный документ":
            page_files = sorted(OUT.glob("03-long-document-page-*.png"))
            page_links = " · Страницы: " + " ".join(
                f'<a class="link" href="{escape(path.name)}">{path.stem[-2:]}</a>'
                for path in page_files)
        cards.append(f'''<section class="card"><a href="{escape(filename)}"><img src="{escape(filename)}" alt="Превью: {escape(title)}"></a><div><h2>{escape(title)}</h2><p>{escape(detail)}</p><a class="link" href="{escape(filename)}">Открыть PNG</a> · <a class="link" href="{escape(extra)}">HTML-версия</a>{page_links}</div></section>''')
    return '''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Демо PNG и HTML · v112</title><style>
*{box-sizing:border-box}body{margin:0;background:#eef2f7;color:#202b3b;font:16px/1.5 Arial,sans-serif}.wrap{max-width:1120px;margin:auto;padding:36px 24px}header{background:#19315c;color:white;border-radius:16px;padding:30px 34px}h1{margin:0 0 8px}.notice{background:#fff4df;border-left:5px solid #d39724;padding:14px 18px;margin:20px 0;border-radius:6px}.card{display:grid;grid-template-columns:minmax(210px,320px) 1fr;gap:24px;background:white;padding:18px;border-radius:12px;margin:16px 0;box-shadow:0 4px 18px #19315c12}.card img{width:100%;height:260px;object-fit:contain;background:#f7f8fa;border:1px solid #e0e4ea}.card h2{margin:4px 0 8px;color:#19315c}.link{color:#1b5790;font-weight:700}.foot{color:#596579;font-size:13px}@media(max-width:650px){.card{grid-template-columns:1fr}.card img{height:340px}}
</style></head><body><main class="wrap"><header><h1>Демо документов · v112</h1><div>Сравнение PNG и HTML: постраничный режим, единое длинное изображение, custom-название и отдельный административный черновик.</div></header><div class="notice"><strong>Важно:</strong> все показанные документы — синтетические макеты для просмотра интерфейса. Они не являются официальными постановлениями, не содержат проверенных правовых оснований, реальных лиц или подтверждённых фактов. Печать и подписи не моделируются.</div>''' + "\n".join(cards) + '''<p class="foot">PNG листов — A4, 200 dpi; длинный PNG — последовательное объединение страниц по вертикали. HTML — адаптивное визуальное представление той же демонстрационной структуры. Для полного комплекта длинного примера откройте соответствующий HTML и файлы page-01/page-02/page-03.</p></main></body></html>'''


def render_report_png(items):
    im = Image.new("RGB", (1654, 2339), (247, 249, 252))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((85, 80, 1569, 300), radius=24, fill=(25, 49, 92))
    d.text((130, 122), "Демо документов · v112", font=font(BOLD, 58), fill="white")
    d.text((130, 208), "PNG + HTML · страницы / длинное полотно / custom / admin draft", font=font(SANS, 25), fill=(225, 232, 244))
    d.rounded_rectangle((85, 335, 1569, 515), radius=16, fill=(255, 244, 223), outline=(211, 151, 36), width=3)
    warning = "Все материалы синтетические. Не официальные документы, не правовая оценка, не для подписи или отправки."
    for i, line in enumerate(wrap(warning, font(SANS, 25), 1370)):
        d.text((120, 382 + i * 40), line, font=font(SANS, 25), fill=(112, 70, 13))
    y = 565
    for idx, (title, filename, detail, _html) in enumerate(items, 1):
        d.rounded_rectangle((90, y, 1564, y + 300), radius=18, fill="white", outline=(216, 222, 231), width=2)
        im_thumb = Image.open(OUT / filename).convert("RGB")
        im_thumb.thumbnail((280, 280))
        im.paste(im_thumb, (110, y + 10))
        im_thumb.close()
        d.text((430, y + 28), f"{idx:02d}. {title}", font=font(BOLD, 31), fill=BLUE)
        for j, line in enumerate(wrap(detail, font(SANS, 23), 1060)):
            d.text((430, y + 88 + j * 36), line, font=font(SANS, 23), fill=INK)
        d.text((430, y + 235), filename, font=font(SANS, 20), fill=MUTED)
        y += 320
    im.save(OUT / "report.png", "PNG", dpi=(160, 160), optimize=True)
    im.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # Page exports are deterministic; clear only this builder's generated
    # page-named artifacts so a changed page count cannot leave stale examples.
    for stale in OUT.glob("*-page-*.png"):
        stale.unlink(missing_ok=True)
    standard = [
        ("title", "", "ПРОЕКТ ПОСТАНОВЛЕНИЯ О ПРОВЕДЕНИИ ПРОВЕРКИ"),
        ("text", "Дата и номер", "Демо-номер D-001 · дата условная · заявитель: Анна Примерова (вымышленное лицо)."),
        ("section", "УСТАНОВИЛ", ""),
        ("text", "Исходные сведения", "В демонстрационном обращении сообщается о событии, требующем проверки. Содержание не описывает реальное событие; доказательства и правовая квалификация не моделируются."),
        ("text", "Статус факта", "Сообщено заявителем; независимо не подтверждено. Материалы: демонстрационный набор, не является доказательством."),
        ("section", "ПОСТАНОВИЛ", ""),
        ("text", "1.", "Принять материалы к проверке в рамках демонстрационного сценария; данный пункт не создаёт реального производства."),
        ("text", "2.", "Перед переходом к следующему действию запросить и проверить недостающие материалы."),
        ("text", "Подпись", "Не предусмотрена: макет не подлежит подписанию или направлению."),
    ]
    custom = [
        ("title", "", "АКТ ФИКСАЦИИ МАТЕРИАЛОВ И ИХ СТАТУСА"),
        ("text", "Код решения", "custom · название показано без подмены стандартным типом."),
        ("text", "Тип пакета", "unknown — отдельный вид дела в демо не установлен."),
        ("section", "УСТАНОВИЛ", ""),
        ("text", "Предмет макета", "Проверка сохранения свободного названия и разделения машинного кода решения, этапа и типа пакета."),
        ("text", "Основание", "Не моделируется. В реальной работе основание и компетенция должны быть установлены по фактически приложенному материалу."),
        ("section", "ПОСТАНОВИЛ", ""),
        ("text", "1.", "Сохранить предложенное название без нормализации к знакомому типу."),
        ("text", "2.", "До печати получить отдельное подтверждение оператора; подтверждение не заменяет правовую проверку."),
    ]
    long_blocks = [
        ("title", "", "ДЛИННЫЙ МАКЕТ · ПОСТРАНИЧНЫЙ И ЕДИНЫЙ PNG"),
        ("text", "Примечание", "Это синтетический длинный документ для демонстрации переноса, колонтитулов и имён файлов. Ни один абзац не является выводом по делу."),
        ("section", "УСТАНОВИЛ", ""),
    ]
    for i in range(1, 15):
        long_blocks.append(("text", f"Фрагмент {i:02d}", f"Демонстрационный абзац {i:02d}: вопрос уточнения сохраняется отдельно от ответа; ответ обозначен как сообщённый источник; подтверждение требует самостоятельного материала; неизвестное не превращается в установленный факт. Этот повторяемый текст позволяет увидеть межстраничный перенос и единый длинный PNG."))
    long_blocks += [
        ("section", "ПОСТАНОВИЛ", ""),
        ("text", "1.", "Продолжить макетирование только после проверки полей и ограничений. Реальное решение по делу отсутствует."),
        ("text", "2.", "Сохранить разницу между созданием файла, его ручной отправкой и подтверждением получения."),
    ]
    admin = [
        ("title", "", "АДМИНИСТРАТИВНОЕ ДЕЛО · ЧЕРНОВИК"),
        ("text", "Статус", "ЧЕРНОВИК ДЛЯ ПРОВЕРКИ · НЕ ОФИЦИАЛЬНОЕ ПОСТАНОВЛЕНИЕ · НЕ УСТАНОВЛЕНИЕ СОСТАВА ИЛИ ВИНЫ."),
        ("section", "ФАКТИЧЕСКИЕ ПОЛЯ", ""),
        ("text", "Субъект", "Вымышленное лицо «Сотрудник Примеров» · идентификатор не задан."),
        ("text", "Событие", "Демо-описание обстоятельства; сообщено участником, не подтверждено материалами."),
        ("text", "Дата и место", "Не установлено в макете."),
        ("text", "Предполагаемая норма", "Не определена; правовая база к демонстрации не приложена."),
        ("text", "Компетенция", "Не подтверждена; требуется проверка по применимому материалу."),
        ("text", "Факты о вине", "Не установлены. Сообщение участника само по себе не является доказательством."),
        ("text", "Возражения / исключающие обстоятельства", "Неизвестно — вопросов и материалов для вывода недостаточно."),
        ("text", "Доказательства и источники", "Источник: демонстрационный ответ; первичный материал отсутствует."),
        ("text", "Следующий шаг", "Проверить компетенцию и получить первичные материалы; это не решение о взыскании."),
    ]

    save_doc("01-standard-resolution", "Проверка · стандартный макет", "D-001", standard, "Стандартный документ")
    save_doc("02-custom-title", "Акт фиксации материалов", "D-002", custom, "Custom-название")
    save_doc("03-long-document", "Длинный документ", "D-003", long_blocks, "Длинный документ", mode="long")
    save_doc("04-administrative-draft", "Административное дело · черновик", "ADM-DEMO", admin, "Административный черновик")
    items = [
        ("Стандартный макет", "01-standard-resolution.png", "Одностраничный демонстрационный документ в A4-макете; поля и подпись явно помечены как синтетические.", "01-standard-resolution.html"),
        ("Свободное название / custom", "02-custom-title.png", "Показывает отдельное название, код custom и этап подтверждения оператором.", "02-custom-title.html"),
        ("Длинный документ", "03-long-document-long.png", "В папке лежат page-01/page-02/… и один вертикально объединённый long PNG; HTML сохраняет структуру.", "03-long-document.html"),
        ("Административный черновик", "04-administrative-draft.png", "Отдельный administrative draft с незаполненными/неподтверждёнными полями и предупреждением.", "04-administrative-draft.html"),
    ]
    (OUT / "report.html").write_text(report_html(items), encoding="utf-8")
    render_report_png(items)
    print("Generated:", len(list(OUT.glob("*.png"))), "PNG and", len(list(OUT.glob("*.html"))), "HTML files")


if __name__ == "__main__":
    main()
