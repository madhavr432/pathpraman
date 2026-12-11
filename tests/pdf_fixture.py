"""Synthetic PDF helper for unit tests using ReportLab + pypdf (zero PyMuPDF)."""
from __future__ import annotations

import io
from reportlab.pdfgen import canvas
from pypdf import PdfReader, PdfWriter


def make_synthetic_pdf(
    pages: list[str] | None = None,
    *,
    width: float = 400.0,
    height: float = 300.0,
    encrypt: bool = False,
) -> bytes:
    page_texts = pages if pages is not None else ["Synthetic test page"]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    for text in page_texts:
        y = height - 50.0
        for line in (text or "").splitlines() or [""]:
            c.drawString(40.0, y, line)
            y -= 14.0
        c.showPage()
    c.save()
    raw = buf.getvalue()
    if not encrypt:
        return raw
    reader = PdfReader(io.BytesIO(raw))
    writer = PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    writer.encrypt("user-synth", "owner-synth", algorithm="AES-256")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
