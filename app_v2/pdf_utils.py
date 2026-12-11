"""Re-export pure pypdf + pypdfium2 PDF utilities from dpr_database_v2."""
from dpr_database_v2.backend.app.db.pdf_io import (
    PageRect,
    get_pdf_page_rect,
    read_pdf_info,
    render_pdf_page_or_crop,
)

__all__ = ["PageRect", "get_pdf_page_rect", "read_pdf_info", "render_pdf_page_or_crop"]
