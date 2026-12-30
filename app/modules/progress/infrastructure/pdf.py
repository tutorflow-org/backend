"""Печать сохранённого отчёта с кириллицей и переносом длинного текста."""

from html import escape
from io import BytesIO
from threading import Lock

from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate

from ..application.ports import Snapshot


_render_lock = Lock()


def render(report: Snapshot) -> bytes:
    with _render_lock:
        if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(
                TTFont("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
            )

        out = BytesIO()
        style = ParagraphStyle("result", fontName="DejaVu", fontSize=11, leading=16, spaceAfter=8)
        text = [
            report.name,
            f"{report.start:%d.%m.%Y} — {report.end:%d.%m.%Y}",
            f"Сформировано {report.created_at:%d.%m.%Y} UTC",
            *report.lines,
            report.comment,
        ]
        story: list[Flowable] = [
            Paragraph(escape(line).replace("\n", "<br/>"), style) for line in text if line
        ]

        SimpleDocTemplate(out, title="Учебный отчёт").build(story)

        return out.getvalue()
