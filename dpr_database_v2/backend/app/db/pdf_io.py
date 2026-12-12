"""Pure pypdf + pypdfium2 PDF utilities (zero PyMuPDF DLL dependency)."""
from __future__ import annotations

import io
import logging
import math
from dataclasses import dataclass
from typing import Any

from PIL import Image
from pypdf import PdfReader
from pypdf._configuration import apply_configuration
from pypdf.errors import LimitReachedError
import pypdfium2 as pdfium


@dataclass(frozen=True)
class PageRect:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0


def _page_rect_from_pypdf(page: Any) -> PageRect:
    box = page.cropbox or page.mediabox
    w = float(box.width)
    h = float(box.height)
    rot = int(page.get("/Rotate") or 0) % 360
    if rot in (90, 270):
        w, h = h, w
    return PageRect(0.0, 0.0, w, h)


def read_pdf_info(
    data: bytes,
    *,
    extract_text: bool = False,
    max_text_bytes: int | None = None,
    max_text_pages: int | None = None,
) -> tuple[int, list[PageRect], list[str]]:
    """Verify PDF readability & password state; return (page_count, rects, page_texts)."""
    pypdf_logger = logging.getLogger("pypdf")
    prev_level = pypdf_logger.level
    pypdf_logger.setLevel(logging.ERROR)
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise PermissionError("Password protected PDF")
        total_pages = len(reader.pages)
        rects: list[PageRect] = []
        texts: list[str] = []
        text_bytes = 0
        with apply_configuration(
            stream_parsing_work_maximum_count=50_000_000,
            xform_maximum_invocations_per_extraction=50_000,
        ):
            for idx, page in enumerate(reader.pages, 1):
                rect = _page_rect_from_pypdf(page)
                rects.append(rect)
                if extract_text:
                    if max_text_pages is not None and idx > max_text_pages:
                        texts.append("")
                        continue
                    try:
                        txt = page.extract_text() or ""
                    except LimitReachedError:
                        # Ultra-dense CAD sheets exceed token budget; leave empty for visual VLM routing.
                        txt = ""
                    if max_text_bytes is not None:
                        text_bytes += len(txt.encode("utf-8"))
                        if text_bytes > max_text_bytes:
                            raise ValueError("Extracted text limit")
                    texts.append(txt)
        return total_pages, rects, texts
    finally:
        pypdf_logger.setLevel(prev_level)


def get_pdf_page_rect(data: bytes, page_no: int) -> tuple[int, PageRect]:
    """Open via pypdf to check encryption, page count, and top-left rect."""
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise PermissionError("Password protected PDF")
    total = len(reader.pages)
    if page_no < 1 or page_no > total:
        raise ValueError("Requested page exceeds PDF page count")
    return total, _page_rect_from_pypdf(reader.pages[page_no - 1])


def render_pdf_page_or_crop(
    data: bytes,
    page_no: int,
    *,
    scale: float,
    clip_bbox: list[float] | None = None,
) -> tuple[Image.Image, bytes]:
    """Render 1-based page_no at scale using pypdfium2 native region crop (memory-bounded)."""
    doc = pdfium.PdfDocument(data)
    try:
        if page_no < 1 or page_no > len(doc):
            raise ValueError("Requested page exceeds PDF page count")
        page = doc[page_no - 1]
        try:
            pw, ph = page.get_size()
            if not math.isfinite(pw) or not math.isfinite(ph) or pw <= 0 or ph <= 0:
                raise ValueError("Invalid PDF page geometry")
            crop = (0.0, 0.0, 0.0, 0.0)
            if clip_bbox is not None:
                x0, y0, x1, y1 = clip_bbox
                crop = (
                    max(0.0, float(x0)),
                    max(0.0, float(ph) - float(y1)),
                    max(0.0, float(pw) - float(x1)),
                    max(0.0, float(y0)),
                )
            bitmap = page.render(scale=float(scale), crop=crop)
            try:
                pil_img = bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        doc.close()

    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return pil_img, buf.getvalue()
