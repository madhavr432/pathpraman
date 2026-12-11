"""Source-linked visual PDF evidence crops with bounded page/bbox and hash verification."""
from __future__ import annotations

import hashlib
import math
import os
import uuid
from pathlib import Path
from typing import Any

import pymupdf

from dpr_database_v2.backend.app.db.common import path_in
from dpr_database_v2.backend.app.db.local_ingestion import ProtectedFile, verified_bytes
from dpr_database_v2.backend.app.db.models import Source

MAX_CROP_SCALE = 3.0
MIN_CROP_SCALE = 0.5
MAX_CROP_SIDE_PX = 2048
MAX_CROP_PIXELS = 4_000_000
MAX_CROPS_PER_BATCH = 25
VALID_COORD_SPACES = frozenset({"pdf_points", "pdf_bottom_left", "normalized"})
_BBOX_EPS = 1e-3


def _validate_bbox(
    raw_bbox: list[float] | tuple[float, ...],
    page_rect: pymupdf.Rect,
    coord_space: str,
) -> list[float]:
    if coord_space not in VALID_COORD_SPACES:
        raise ValueError("coord_space must be 'pdf_points', 'pdf_bottom_left', or 'normalized'")
    if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
        raise ValueError("bbox requires 4 finite coordinates [x0, y0, x1, y1]")
    vals: list[float] = []
    for item in raw_bbox:
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
            raise ValueError("bbox coordinates must be finite numbers")
        vals.append(float(item))

    x0, y0, x1, y1 = vals
    if x0 >= x1 or y0 >= y1:
        raise ValueError("bbox requires x0 < x1 and y0 < y1")

    pw = float(page_rect.width)
    ph = float(page_rect.height)
    if pw <= 0 or ph <= 0:
        raise ValueError("Invalid PDF page dimensions")

    if coord_space == "normalized":
        if x0 < 0.0 or y0 < 0.0 or x1 > 1.0 or y1 > 1.0:
            raise ValueError("normalized bbox coordinates must be within [0, 1]")
        x0 = float(page_rect.x0) + x0 * pw
        y0 = float(page_rect.y0) + y0 * ph
        x1 = float(page_rect.x0) + x1 * pw
        y1 = float(page_rect.y0) + y1 * ph
    elif coord_space == "pdf_bottom_left":
        # Bottom-left user-space points: [x0, y_bottom, x1, y_top] with y=0 at bottom of page_rect.
        if x0 < -_BBOX_EPS or y0 < -_BBOX_EPS or x1 > pw + _BBOX_EPS or y1 > ph + _BBOX_EPS:
            raise ValueError("pdf_bottom_left bbox extends outside PDF page bounds")
        x0_tl = float(page_rect.x0) + max(0.0, x0)
        x1_tl = float(page_rect.x0) + min(pw, x1)
        y0_tl = float(page_rect.y1) - min(ph, y1)
        y1_tl = float(page_rect.y1) - max(0.0, y0)
        x0, y0, x1, y1 = x0_tl, y0_tl, x1_tl, y1_tl
    else:
        if (
            x0 < page_rect.x0 - _BBOX_EPS
            or y0 < page_rect.y0 - _BBOX_EPS
            or x1 > page_rect.x1 + _BBOX_EPS
            or y1 > page_rect.y1 + _BBOX_EPS
        ):
            raise ValueError("bbox extends outside PDF page bounds")
        x0 = max(float(page_rect.x0), x0)
        y0 = max(float(page_rect.y0), y0)
        x1 = min(float(page_rect.x1), x1)
        y1 = min(float(page_rect.y1), y1)

    if x1 - x0 < 1.0 or y1 - y0 < 1.0:
        raise ValueError("bbox crop region is too small")
    return [round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)]


def _bounded_scale(clip: pymupdf.Rect, requested_scale: float) -> float:
    if (
        isinstance(requested_scale, bool)
        or not isinstance(requested_scale, (int, float))
        or not math.isfinite(requested_scale)
        or not (MIN_CROP_SCALE <= requested_scale <= MAX_CROP_SCALE)
    ):
        raise ValueError("scale must be between 0.5 and 3.0")
    w = max(1.0, float(clip.width))
    h = max(1.0, float(clip.height))
    side_cap = min(MAX_CROP_SIDE_PX / w, MAX_CROP_SIDE_PX / h)
    area_cap = math.sqrt(MAX_CROP_PIXELS / (w * h))
    return min(float(requested_scale), side_cap * 0.999, area_cap * 0.999)


class EvidenceCropper:
    """Renders verified, bounded PDF page+bbox crops under runs/<run_id>/evidence/."""

    def __init__(self, db: Any) -> None:
        self.db = db

    def crop_pdf_region(
        self,
        run_id: str,
        file_id: str,
        *,
        page: int,
        bbox: list[float] | tuple[float, ...],
        coord_space: str = "pdf_points",
        scale: float = 2.0,
        source_label: str = "crop_a",
        record_extraction: bool = True,
    ) -> dict[str, Any]:
        """Verify source bytes, crop bounded PDF region, and return Source-compatible metadata."""
        if type(page) is not int or page < 1:
            raise ValueError("page must be a positive integer")
        if not isinstance(source_label, str) or not source_label.strip():
            raise ValueError("source_label must be nonempty")

        with self.db.lock:
            f, data = verified_bytes(self.db, run_id, file_id)
            if Path(f["relative_path"]).suffix.lower() != ".pdf":
                raise ValueError("Evidence cropping supports registered PDF files only")

            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass:
                    raise ProtectedFile("Password protected PDF")
                if f["page_count"] is not None and f["page_count"] != len(doc):
                    raise ValueError("Page count mismatch")
                if page > len(doc):
                    raise ValueError("Requested page exceeds PDF page count")

                pdf_page = doc[page - 1]
                page_rect = pdf_page.rect
                if not math.isfinite(page_rect.width) or not math.isfinite(page_rect.height):
                    raise ValueError("Invalid PDF page geometry")

                pdf_bbox = _validate_bbox(bbox, page_rect, coord_space)
                clip = pymupdf.Rect(*pdf_bbox)
                eff_scale = _bounded_scale(clip, scale)
                pix = pdf_page.get_pixmap(
                    matrix=pymupdf.Matrix(eff_scale, eff_scale),
                    clip=clip,
                    colorspace=pymupdf.csRGB,
                    alpha=False,
                )
                if pix.width < 1 or pix.height < 1:
                    raise ValueError("Rendered crop has empty dimensions")
                if max(pix.width,pix.height)>MAX_CROP_SIDE_PX or pix.width*pix.height>MAX_CROP_PIXELS:raise ValueError("Crop exceeds pixel budget")
                png_bytes = pix.tobytes("png")

            png_sha256 = hashlib.sha256(png_bytes).hexdigest()
            bbox_tag = hashlib.sha256(
                f"{f['sha256']}:{page}:{pdf_bbox}:{round(eff_scale, 4)}".encode("utf-8")
            ).hexdigest()[:16]
            rel_path = f"evidence/{file_id}-p{page}-{bbox_tag}.png"
            run_root = self.db.op.run_root(run_id)
            dest = path_in(run_root, rel_path)
            dest.parent.mkdir(parents=True, exist_ok=True)

            if dest.exists():
                if dest.read_bytes() != png_bytes:
                    raise ValueError("Existing evidence crop differs; create a new run")
            else:
                tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
                try:
                    tmp.write_bytes(png_bytes)
                    os.replace(tmp, dest)
                finally:
                    tmp.unlink(missing_ok=True)

            # Validate against V2 Source Pydantic contract before returning.
            source_obj = Source(
                file_id=file_id,
                source_label=source_label.strip(),
                page_number=page,
                source_locator=f"page {page} bbox {pdf_bbox}",
                evidence_relative_path=rel_path,
                bbox=pdf_bbox,
                extraction_status="unverified",
            )
            self.db.op.validate_source(run_id, source_obj)

            if record_extraction:
                self.db.save_extracted_records(
                    run_id,
                    [
                        {
                            "file_id": file_id,
                            "extractor_name": "evidence-crop-v1",
                            "record_type": "evidence_crop",
                            "source_locator": f"page {page} bbox {pdf_bbox}",
                            "output_path": None,
                            "status": "uncertain",
                        }
                    ],
                )

            return {
                "run_id": run_id,
                "file_id": file_id,
                "source_sha256": f["sha256"],
                "page": page,
                "bbox_pdf_points": pdf_bbox,
                "coord_space": coord_space,
                "effective_scale": round(eff_scale, 4),
                "width_px": pix.width,
                "height_px": pix.height,
                "evidence_relative_path": rel_path,
                "png_sha256": png_sha256,
                "source_patch": source_obj.model_dump(),
                "review_required": True,
            }

    def crop_batch(
        self,
        run_id: str,
        file_id: str,
        regions: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Crop a bounded batch (1..25) of regions from a verified PDF."""
        if not isinstance(regions, list) or not (1 <= len(regions) <= MAX_CROPS_PER_BATCH):
            raise ValueError(f"Select 1 to {MAX_CROPS_PER_BATCH} crop regions per batch")
        results = []
        for idx, reg in enumerate(regions, 1):
            if not isinstance(reg, dict):
                raise ValueError("Each crop region must be a dictionary")
            results.append(
                self.crop_pdf_region(
                    run_id,
                    file_id,
                    page=reg["page"],
                    bbox=reg["bbox"],
                    coord_space=reg.get("coord_space", "pdf_points"),
                    scale=reg.get("scale", 2.0),
                    source_label=reg.get("source_label") or f"crop_{idx}",
                    record_extraction=reg.get("record_extraction", True),
                )
            )
        return results
