"""Local offline-only Docling visual table extraction adapter.

Gracefully reports unavailable when local Docling model artifacts are absent or
when available host RAM is insufficient for safe CPU-bounded execution. Never
downloads weights from the internet or asserts compliance approval.
"""
from __future__ import annotations

import io
import os
import uuid
from pathlib import Path
from typing import Any, Callable

from app_v2.evidence_crops import EvidenceCropper
from app_v2.pdf_utils import read_pdf_info
from app_v2.resource_monitor import ResourceMonitor
from dpr_database_v2.backend.app.db.common import js, path_in
from dpr_database_v2.backend.app.db.local_ingestion import ProtectedFile, verified_bytes

MAX_DOCLING_PAGES = 20
MAX_DOCLING_TABLES = 100
MAX_DOCLING_FILE_BYTES = 100 * 1024 * 1024
DEFAULT_DOCLING_THREADS = 2
DEFAULT_DOCLING_TIMEOUT_S = 60.0
DEFAULT_DOCLING_HEADROOM_MB = 256.0
_WEIGHT_SUFFIXES = frozenset({".safetensors", ".onnx", ".bin", ".pt"})


def _set_offline_env() -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def _dir_has_weights(directory: Path) -> bool:
    try:
        if not directory.is_dir():
            return False
        return any(p.is_file() and p.suffix.lower() in _WEIGHT_SUFFIXES for p in directory.rglob("*"))
    except OSError:
        return False


def _has_offline_artifacts(root: Path | None) -> bool:
    """Require both layout (Heron) and TableFormer weight folders under root."""
    try:
        if root is None or not root.is_dir():
            return False
        has_layout = any(
            _dir_has_weights(d)
            for d in root.iterdir()
            if d.is_dir() and d.name.startswith("docling-project--docling-layout")
        )
        has_tableformer = _dir_has_weights(root / "docling-project--docling-models")
        return has_layout and has_tableformer
    except OSError:
        return False


def _origin_name(bbox_obj: Any) -> str:
    origin = getattr(bbox_obj, "coord_origin", None)
    if origin is None and isinstance(bbox_obj, dict):
        origin = bbox_obj.get("coord_origin")
    if origin is None:
        return "TOPLEFT"
    val = getattr(origin, "value", origin)
    return str(val).upper()


def _bbox_from_prov(
    prov_item: Any,
    page_height: float | None,
) -> tuple[list[float] | None, str]:
    bbox_obj = getattr(prov_item, "bbox", None)
    if bbox_obj is None and isinstance(prov_item, dict):
        bbox_obj = prov_item.get("bbox")
    if bbox_obj is None:
        return None, "pdf_points"

    if isinstance(bbox_obj, (list, tuple)) and len(bbox_obj) == 4:
        return [float(v) for v in bbox_obj], "pdf_points"

    if isinstance(bbox_obj, dict) and all(k in bbox_obj for k in ("l", "t", "r", "b")):
        l_val = float(bbox_obj["l"])
        t_val = float(bbox_obj["t"])
        r_val = float(bbox_obj["r"])
        b_val = float(bbox_obj["b"])
    elif all(hasattr(bbox_obj, k) for k in ("l", "t", "r", "b")):
        l_val = float(bbox_obj.l)
        t_val = float(bbox_obj.t)
        r_val = float(bbox_obj.r)
        b_val = float(bbox_obj.b)
    else:
        return None, "pdf_points"

    x0, x1 = min(l_val, r_val), max(l_val, r_val)
    y_lo, y_hi = min(t_val, b_val), max(t_val, b_val)
    origin = _origin_name(bbox_obj)
    if origin == "BOTTOMLEFT":
        if page_height is not None:
            return [x0, page_height - y_hi, x1, page_height - y_lo], "pdf_points"
        return [x0, y_lo, x1, y_hi], "pdf_bottom_left"
    return [x0, y_lo, x1, y_hi], "pdf_points"


class LocalDoclingTableAdapter:
    """Offline visual table candidate extractor wrapping Docling with graceful fallback."""

    def __init__(
        self,
        db: Any,
        *,
        artifacts_path: str | Path | None = None,
        converter_factory: Callable[[], Any] | None = None,
        num_threads: int = DEFAULT_DOCLING_THREADS,
        timeout_seconds: float = DEFAULT_DOCLING_TIMEOUT_S,
        resource_monitor: ResourceMonitor | None = None,
        required_headroom_mb: float = DEFAULT_DOCLING_HEADROOM_MB,
    ) -> None:
        if type(num_threads) is not int or not (1 <= num_threads <= 4):
            raise ValueError("num_threads must be 1..4 for bounded CPU execution")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.db = db
        raw_path = (
            artifacts_path
            if artifacts_path is not None
            else os.environ.get("DPR_DOCLING_ARTIFACTS_PATH")
        )
        self._artifacts_path = Path(raw_path).resolve() if raw_path else None
        self._converter_factory = converter_factory
        self._num_threads = num_threads
        self._timeout_seconds = float(timeout_seconds)
        self._resource_monitor = resource_monitor
        self._required_headroom_mb = float(required_headroom_mb)
        self._converter: Any | None = None

    @property
    def is_available(self) -> bool:
        if self._converter_factory is not None:
            return True
        return _has_offline_artifacts(self._artifacts_path)

    def status(self) -> dict[str, Any]:
        if not self.is_available:
            return {
                "available": False,
                "artifacts_path": str(self._artifacts_path) if self._artifacts_path else None,
                "offline_only": True,
                "num_threads": self._num_threads,
                "reason": (
                    "Local Docling layout+tableformer artifacts missing or not configured; "
                    "offline mode prevents remote model downloads"
                ),
            }
        return {
            "available": True,
            "artifacts_path": str(self._artifacts_path) if self._artifacts_path else None,
            "offline_only": True,
            "num_threads": self._num_threads,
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
            raise FileNotFoundError("Local Docling artifacts unavailable")

        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        pdf_backend = None
        try:
            import docling_parse.pdf_parser  # noqa: F401
        except (ImportError, OSError):
            # Fallback when native docling_parse DLLs are blocked by host policy.
            from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend

            pdf_backend = PyPdfiumDocumentBackend

        opts = PdfPipelineOptions(
            artifacts_path=self._artifacts_path,
            accelerator_options=AcceleratorOptions(
                device=AcceleratorDevice.CPU,
                num_threads=self._num_threads,
            ),
            enable_remote_services=False,
            allow_external_plugins=False,
            do_ocr=False,
            do_table_structure=True,
            do_picture_classification=False,
            do_picture_description=False,
            do_code_enrichment=False,
            do_formula_enrichment=False,
            do_chart_extraction=False,
            layout_batch_size=1,
            table_batch_size=1,
            max_pages_in_flight=1,
            document_timeout=self._timeout_seconds,
        )
        pdf_fmt = (
            PdfFormatOption(pipeline_options=opts, backend=pdf_backend)
            if pdf_backend is not None
            else PdfFormatOption(pipeline_options=opts)
        )
        self._converter = DocumentConverter(
            allowed_formats=[InputFormat.PDF],
            format_options={InputFormat.PDF: pdf_fmt},
        )
        return self._converter

    def _check_memory_gate(self) -> tuple[bool, str | None]:
        monitor = self._resource_monitor
        if monitor is None and self._converter_factory is None:
            monitor = ResourceMonitor()
        if monitor is None:
            return True, None
        decision = monitor.check_budget(required_headroom_mb=self._required_headroom_mb)
        if decision["snapshot"]["system_available_ram_mb"] is None or decision["snapshot"]["process_rss_mb"] is None:
            return False, "Memory telemetry unavailable"
        return decision["allowed"], decision["reason"]

    def extract_tables(
        self,
        run_id: str,
        file_id: str,
        *,
        start_page: int = 1,
        end_page: int | None = None,
        crop_tables: bool = True,
    ) -> dict[str, Any]:
        """Extract visual table candidates from a verified PDF; gracefully unavailable if model absent or RAM low."""
        if type(start_page) is not int or start_page < 1:
            raise ValueError("start_page must be a positive integer")
        if end_page is not None and (type(end_page) is not int or end_page < start_page):
            raise ValueError("end_page must be >= start_page")

        with self.db.lock:
            f, data = verified_bytes(self.db, run_id, file_id)
            if Path(f["relative_path"]).suffix.lower() != ".pdf":
                raise ValueError("Docling visual table extraction supports PDF files only")
            if len(data) > MAX_DOCLING_FILE_BYTES:
                raise ValueError("PDF exceeds bounded Docling file size limit")

            if not self.is_available:
                return self._unavailable_response(
                    file_id,
                    "Local Docling artifacts unavailable; skipped visual table extraction (offline mode)",
                )

            mem_ok, mem_reason = self._check_memory_gate()
            if not mem_ok:
                return self._unavailable_response(
                    file_id,
                    f"Docling inference deferred due to memory budget: {mem_reason}",
                    status="deferred",
                )

            page_heights: dict[int, float] = {}
            try:
                total_pages, rects, _ = read_pdf_info(data, extract_text=False)
            except PermissionError as exc:
                raise ProtectedFile("Password protected PDF") from exc
            if f["page_count"] is not None and f["page_count"] != total_pages:
                raise ValueError("Page count mismatch")
            eff_end = total_pages if end_page is None else end_page
            if eff_end > total_pages:
                raise ValueError("Requested page range exceeds PDF page count")
            if eff_end - start_page + 1 > MAX_DOCLING_PAGES:
                raise ValueError(f"Page range exceeds {MAX_DOCLING_PAGES}-page Docling budget")
            for pno in range(start_page, eff_end + 1):
                page_heights[pno] = float(rects[pno - 1].height)

            try:
                converter = self._get_converter()
            except (ImportError, FileNotFoundError, OSError, RuntimeError):
                return self._unavailable_response(
                    file_id,
                    "Local Docling artifacts unavailable; skipped visual table extraction (offline mode)",
                )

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
                try:
                    raw_result = converter.convert(
                        stream,
                        page_range=(start_page, eff_end),
                        max_num_pages=MAX_DOCLING_PAGES,
                    )
                except (ImportError, FileNotFoundError, OSError, RuntimeError):
                    return self._unavailable_response(
                        file_id,
                        "Local Docling artifacts unavailable; skipped visual table extraction (offline mode)",
                    )

            tables = self._normalize_tables(
                run_id,
                file_id,
                raw_result,
                page_heights=page_heights,
                crop_tables=crop_tables,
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
            if len(content)>10*1024*1024:raise ValueError("Visual table artifact exceeds 10 MiB budget")
            rel = f"extracted/{file_id}-docling-p{start_page}-{eff_end}.json"
            dest = path_in(self.db.op.run_root(run_id), rel)
            if dest.exists():
                if dest.read_bytes() != content:
                    raise ValueError("Existing Docling artifact differs; create a new run")
            else:
                tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
                try:
                    tmp.write_bytes(content)
                    os.replace(tmp, dest)
                finally:
                    tmp.unlink(missing_ok=True)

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

    @staticmethod
    def _unavailable_response(
        file_id: str,
        warning: str,
        *,
        status: str = "unavailable",
    ) -> dict[str, Any]:
        return {
            "file_id": file_id,
            "status": status,
            "available": False,
            "tables": [],
            "warnings": [warning],
            "review_required": True,
        }

    def _normalize_tables(
        self,
        run_id: str,
        file_id: str,
        raw_result: Any,
        *,
        page_heights: dict[int, float],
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
                if "bbox" in tbl and isinstance(tbl["bbox"], (list, tuple)):
                    bbox = [float(v) for v in tbl["bbox"]]
                    coord_space = tbl.get("coord_space", "pdf_points")
                else:
                    bbox, coord_space = _bbox_from_prov(
                        tbl, page_heights.get(page) if isinstance(page, int) else None
                    )
            else:
                df = tbl.export_to_dataframe(doc=doc_obj) if hasattr(tbl, "export_to_dataframe") else None
                rows = [list(df.columns)] + df.values.tolist() if df is not None else []
                prov = getattr(tbl, "prov", None) or []
                first_prov = prov[0] if prov else None
                page = getattr(first_prov, "page_no", None) if first_prov is not None else None
                bbox, coord_space = (
                    _bbox_from_prov(
                        first_prov, page_heights.get(page) if isinstance(page, int) else None
                    )
                    if first_prov is not None
                    else (None, "pdf_points")
                )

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
                    bbox = crop_meta["bbox_pdf_points"]
                except Exception as exc:
                    crop_error = "Crop unavailable; inspect source coordinates locally"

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
