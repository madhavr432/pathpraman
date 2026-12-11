"""Local offline-only Docling visual table extraction adapter.

Gracefully reports unavailable when local Docling model artifacts are absent,
never downloading weights from the internet or asserting compliance approval.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Any, Callable

import pymupdf

from app_v2.evidence_crops import EvidenceCropper
from dpr_database_v2.backend.app.db.common import js, path_in
from dpr_database_v2.backend.app.db.local_ingestion import ProtectedFile, verified_bytes

MAX_DOCLING_PAGES = 20
MAX_DOCLING_TABLES = 100


def _set_offline_env() -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def _bbox_from_prov(prov_item: Any) -> tuple[list[float] | None, str]:
    bbox_obj = getattr(prov_item, "bbox", None)
    if bbox_obj is None and isinstance(prov_item, dict):
        bbox_obj = prov_item.get("bbox")
    if bbox_obj is None:
        return None, "pdf_points"

    if isinstance(bbox_obj, (list, tuple)) and len(bbox_obj) == 4:
        return [float(v) for v in bbox_obj], "pdf_points"

    # Docling BoundingBox typically exposes l, t, r, b and coord_origin.
    if all(hasattr(bbox_obj, k) for k in ("l", "t", "r", "b")):
        l_val = float(bbox_obj.l)
        t_val = float(bbox_obj.t)
        r_val = float(bbox_obj.r)
        b_val = float(bbox_obj.b)
        x0, x1 = min(l_val, r_val), max(l_val, r_val)
        y0, y1 = min(t_val, b_val), max(t_val, b_val)
        return [x0, y0, x1, y1], "pdf_points"
    return None, "pdf_points"


class LocalDoclingTableAdapter:
    """Offline visual table candidate extractor wrapping Docling with graceful fallback."""

    def __init__(
        self,
        db: Any,
        *,
        artifacts_path: str | Path | None = None,
        converter_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.db = db
        raw_path = (
            artifacts_path
            if artifacts_path is not None
            else os.environ.get("DPR_DOCLING_ARTIFACTS_PATH")
        )
        self._artifacts_path = Path(raw_path).resolve() if raw_path else None
        self._converter_factory = converter_factory
        self._converter: Any | None = None

    @property
    def is_available(self) -> bool:
        if self._converter_factory is not None:
            return True
        if self._artifacts_path is None or not self._artifacts_path.is_dir():
            return False
        return any(self._artifacts_path.iterdir())

    def status(self) -> dict[str, Any]:
        if not self.is_available:
            return {
                "available": False,
                "artifacts_path": str(self._artifacts_path) if self._artifacts_path else None,
                "offline_only": True,
                "reason": (
                    "Local Docling artifacts directory is not configured or empty; "
                    "offline mode prevents remote model downloads"
                ),
            }
        return {
            "available": True,
            "artifacts_path": str(self._artifacts_path) if self._artifacts_path else None,
            "offline_only": True,
            "loaded": self._converter is not None,
            "reason": None,
        }

    def _get_converter(self) -> Any:
        _set_offline_env()
        if self._converter is not None:
            return self._converter
        if self._converter_factory is not None:
            self._converter = self._converter_factory()
            return self._converter
        if not self.is_available:
            raise RuntimeError("Local Docling artifacts unavailable")

        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        opts = PdfPipelineOptions(
            artifacts_path=self._artifacts_path,
            do_ocr=False,
            do_table_structure=True,
        )
        self._converter = DocumentConverter(
            allowed_formats=[InputFormat.PDF],
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)},
        )
        return self._converter

    def extract_tables(
        self,
        run_id: str,
        file_id: str,
        *,
        start_page: int = 1,
        end_page: int | None = None,
        crop_tables: bool = True,
    ) -> dict[str, Any]:
        """Extract visual table candidates from a verified PDF; never fails when model absent."""
        if type(start_page) is not int or start_page < 1:
            raise ValueError("start_page must be a positive integer")
        if end_page is not None and (type(end_page) is not int or end_page < start_page):
            raise ValueError("end_page must be >= start_page")

        with self.db.lock:
            f, data = verified_bytes(self.db, run_id, file_id)
            if Path(f["relative_path"]).suffix.lower() != ".pdf":
                raise ValueError("Docling visual table extraction supports PDF files only")

            if not self.is_available:
                return {
                    "file_id": file_id,
                    "status": "unavailable",
                    "available": False,
                    "tables": [],
                    "warnings": [
                        "Local Docling artifacts unavailable; skipped visual table extraction (offline mode)"
                    ],
                    "review_required": True,
                }

            with pymupdf.open(stream=data, filetype="pdf") as pdf_doc:
                if pdf_doc.needs_pass:
                    raise ProtectedFile("Password protected PDF")
                total_pages = len(pdf_doc)
                if f["page_count"] is not None and f["page_count"] != total_pages:
                    raise ValueError("Page count mismatch")
                eff_end = total_pages if end_page is None else end_page
                if eff_end > total_pages:
                    raise ValueError("Requested page range exceeds PDF page count")
                if eff_end - start_page + 1 > MAX_DOCLING_PAGES:
                    raise ValueError(f"Page range exceeds {MAX_DOCLING_PAGES}-page Docling budget")

            converter = self._get_converter()
            if self._converter_factory is not None:
                raw_result = converter.convert(
                    data=data,
                    filename=Path(f["relative_path"]).name,
                    page_range=(start_page, eff_end),
                )
            else:
                from docling_core.types.io import DocumentStream

                stream = DocumentStream(
                    name=Path(f["relative_path"]).name,
                    stream=io.BytesIO(data),
                )
                raw_result = converter.convert(
                    stream,
                    page_range=(start_page, eff_end),
                    max_num_pages=MAX_DOCLING_PAGES,
                )

            tables = self._normalize_tables(
                run_id, file_id, raw_result, crop_tables=crop_tables
            )
            payload = {
                "version": "docling-local-v1",
                "source_sha256": f["sha256"],
                "page_range": [start_page, eff_end],
                "tables": tables,
                "status": "uncertain",
                "warnings": [
                    "Visual table candidate only; numbers, units, and headers require domain verification"
                ],
            }
            content = js(payload).encode("utf-8")
            rel = f"extracted/{file_id}-docling-p{start_page}-{eff_end}.json"
            dest = path_in(self.db.op.run_root(run_id), rel)
            if dest.exists():
                if dest.read_bytes() != content:
                    raise ValueError("Existing Docling artifact differs; create a new run")
            else:
                tmp = dest.with_suffix(".tmp")
                tmp.write_bytes(content)
                os.replace(tmp, dest)

            self.db.save_extracted_records(
                run_id,
                [
                    {
                        "file_id": file_id,
                        "extractor_name": "docling-local-v1",
                        "record_type": "visual_table_candidate",
                        "source_locator": f"pages {start_page}-{eff_end}",
                        "output_path": rel,
                        "status": "uncertain",
                    }
                ],
            )
            return {
                "file_id": file_id,
                "status": "uncertain",
                "available": True,
                "page_range": [start_page, eff_end],
                "table_count": len(tables),
                "tables": tables,
                "artifact": rel,
                "warnings": payload["warnings"],
                "review_required": True,
            }

    def _normalize_tables(
        self,
        run_id: str,
        file_id: str,
        raw_result: Any,
        *,
        crop_tables: bool,
    ) -> list[dict[str, Any]]:
        doc_obj = getattr(raw_result, "document", raw_result)
        raw_tables = getattr(doc_obj, "tables", None)
        if raw_tables is None and isinstance(doc_obj, dict):
            raw_tables = doc_obj.get("tables", [])
        raw_tables = list(raw_tables or [])[:MAX_DOCLING_TABLES]

        cropper = EvidenceCropper(self.db) if crop_tables else None
        normalized: list[dict[str, Any]] = []
        for idx, tbl in enumerate(raw_tables, 1):
            if isinstance(tbl, dict):
                rows = tbl.get("rows", [])
                page = tbl.get("page")
                bbox = tbl.get("bbox")
                coord_space = tbl.get("coord_space", "pdf_points")
            else:
                df = tbl.export_to_dataframe(doc=doc_obj) if hasattr(tbl, "export_to_dataframe") else None
                rows = (
                    [list(df.columns)] + df.values.tolist()
                    if df is not None
                    else []
                )
                prov = getattr(tbl, "prov", None) or []
                first_prov = prov[0] if prov else None
                page = getattr(first_prov, "page_no", None) if first_prov is not None else None
                bbox, coord_space = _bbox_from_prov(first_prov) if first_prov is not None else (None, "pdf_points")

            crop_rel: str | None = None
            crop_error: str | None = None
            if cropper is not None and isinstance(page, int) and bbox is not None:
                try:
                    crop_meta = cropper.crop_pdf_region(
                        run_id,
                        file_id,
                        page=page,
                        bbox=bbox,
                        coord_space=coord_space,
                        source_label=f"docling_table_{idx}",
                        record_extraction=False,
                    )
                    crop_rel = crop_meta["evidence_relative_path"]
                except Exception as exc:
                    crop_error = str(exc)

            normalized.append(
                {
                    "table_index": idx,
                    "page": page,
                    "bbox": bbox,
                    "rows": rows,
                    "evidence_relative_path": crop_rel,
                    "crop_warning": crop_error,
                    "extraction_status": "uncertain",
                }
            )
        return normalized
