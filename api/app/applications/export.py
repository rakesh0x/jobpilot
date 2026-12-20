from __future__ import annotations

import io
import re

from docx import Document
from docx.shared import Pt
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

BULLET = re.compile(r"^\s*[-*•]\s+(.*)$")
HEADING = re.compile(r"^(#{1,4})\s+(.*)$")


def parse_blocks(md: str) -> list[tuple[str, object]]:
    """Tiny markdown subset -> [('h1'|'h2'|'h3'|'p', text) | ('ul', [items])]. Everything else is plain text."""
    blocks: list[tuple[str, object]] = []
    bullets: list[str] = []
    para: list[str] = []

    def flush() -> None:
        nonlocal bullets, para
        if bullets:
            blocks.append(("ul", bullets))
            bullets = []
        if para:
            blocks.append(("p", " ".join(para)))
            para = []

    for line in md.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            flush()
        elif m := HEADING.match(line):
            flush()
            blocks.append((f"h{min(len(m.group(1)), 3)}", m.group(2).strip()))
        elif m := BULLET.match(line):
            if para:
                flush()
            bullets.append(m.group(1).strip())
        else:
            if bullets:
                flush()
            para.append(line.strip())
    flush()
    return blocks


def _runs(text: str) -> list[tuple[str, bool, bool]]:
    """Split inline **bold** / *italic* into (text, bold, italic) runs."""
    out: list[tuple[str, bool, bool]] = []
    pos = 0
    for m in re.finditer(r"\*\*(.+?)\*\*|(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", text):
        if m.start() > pos:
            out.append((text[pos : m.start()], False, False))
        out.append((m.group(1) or m.group(2), bool(m.group(1)), bool(m.group(2))))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], False, False))
    return out or [("", False, False)]


def to_docx(md: str, title: str | None = None) -> bytes:
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)
    if title:
        doc.core_properties.title = title
    for kind, value in parse_blocks(md):
        if kind in ("h1", "h2", "h3"):
            doc.add_heading(str(value), level=int(kind[1]) - 1 if kind != "h1" else 0)
        elif kind == "ul":
            for item in value:  # type: ignore[union-attr]
                para = doc.add_paragraph(style="List Bullet")
                for text, bold, italic in _runs(item):
                    run = para.add_run(text)
                    run.bold, run.italic = bold, italic
        else:
            para = doc.add_paragraph()
            for text, bold, italic in _runs(str(value)):
                run = para.add_run(text)
                run.bold, run.italic = bold, italic
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _escape_runs(text: str) -> str:
    from xml.sax.saxutils import escape

    parts = []
    for t, bold, italic in _runs(text):
        t = escape(t)
        if bold:
            t = f"<b>{t}</b>"
        if italic:
            t = f"<i>{t}</i>"
        parts.append(t)
    return "".join(parts)


def to_pdf(md: str, title: str | None = None) -> bytes:
    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=10, leading=13.5, spaceAfter=4)
    heads = {
        "h1": ParagraphStyle("h1", parent=styles["Heading1"], fontSize=18, spaceAfter=6),
        "h2": ParagraphStyle("h2", parent=styles["Heading2"], fontSize=13, spaceBefore=8, spaceAfter=3),
        "h3": ParagraphStyle("h3", parent=styles["Heading3"], fontSize=11, spaceBefore=4, spaceAfter=2),
    }
    story: list = []
    for kind, value in parse_blocks(md):
        if kind in heads:
            story.append(Paragraph(_escape_runs(str(value)), heads[kind]))
        elif kind == "ul":
            story.append(
                ListFlowable(
                    [ListItem(Paragraph(_escape_runs(i), body)) for i in value],  # type: ignore[union-attr]
                    bulletType="bullet", leftIndent=14,
                )
            )
        else:
            story.append(Paragraph(_escape_runs(str(value)), body))
        story.append(Spacer(1, 1))
    buf = io.BytesIO()
    SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
        title=title or "Document",
    ).build(story or [Paragraph(" ", body)])
    return buf.getvalue()
