"""CropBox-clipped CAD PDF text extraction, mirrored/raster page triage, and local Ollama VLM client.

Pure offline utility:
- Uses pypdf visitor_text to discard off-page model-space CAD text outside the visible CropBox.
- Respects /Rotate (0, 90, 180, 270) when mapping visible coordinates and display dimensions.
- Flags blank/raster (chars == 0) or mirrored-text pages so only targeted pages are rendered for VLM.
- Provides a 6 GB VRAM-safe local Ollama HTTP client (keep_alive=0, num_ctx=2048) that degrades
  gracefully offline when Ollama is not running.
"""
from __future__ import annotations

import base64
import io
import logging
import math
import re
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image
from pypdf import PdfReader
from pypdf._configuration import apply_configuration
from pypdf.errors import LimitReachedError

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_VLM_MODEL = "qwen2.5vl:3b"
DEFAULT_TEXT_MODEL = "qwen2.5:7b"
DEFAULT_NUM_CTX = 2048
MAX_NUM_CTX = 2048
DEFAULT_KEEP_ALIVE = 0

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_CROPBOX_EPS = 1e-3
_LINE_TOLERANCE_PT = 2.5
_TOKEN_RE = re.compile(r"[A-Za-z]{4,}")

# Unambiguous reversed CAD / highway signage / drawing tokens (length >= 4, uppercase).
MIRRORED_TOKEN_ANOMALIES = frozenset(
    {
        "TIXE",      # EXIT
        "YRTNE",     # ENTRY
        "DAOR",      # ROAD
        "EGDIRB",    # BRIDGE
        "TREVLUC",   # CULVERT
        "EGANIAHC",  # CHAINAGE
        "NALP",      # PLAN
        "ELIFORP",   # PROFILE
        "NOITCES",   # SECTION
        "ELACS",     # SCALE
        "HTRON",     # NORTH
        "EVRUC",     # CURVE
        "SUIDAR",    # RADIUS
        "GNITSIXE",  # EXISTING
        "DESOPORP",  # PROPOSED
        "TNEMNGILA", # ALIGNMENT
        "LATOT",     # TOTAL
        "ELBAT",     # TABLE
        "SETON",     # NOTES
        "TFEL",      # LEFT
        "THGIR",     # RIGHT
        "EPOLS",     # SLOPE
        "EDARG",     # GRADE
        "HTDIW",     # WIDTH
        "NIARD",     # DRAIN
        "REDLUOHS",  # SHOULDER
        "NAIDEM",    # MEDIAN
        "NOITCNUJ",  # JUNCTION
        "YAWHGIH",   # HIGHWAY
        "NGISED",    # DESIGN
        "DEEPS",     # SPEED
        "TEEHS",     # SHEET
        "GNIWARD",   # DRAWING
        "ELTIT",     # TITLE
        "TCEJORP",   # PROJECT
    }
)


def _normalize_rotation(raw_rotate: Any) -> int:
    try:
        rot = int(raw_rotate or 0) % 360
    except (TypeError, ValueError):
        return 0
    return rot if rot in (0, 90, 180, 270) else 0


def _display_coords(
    x: float,
    y: float,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    rotate: int,
) -> tuple[float, float]:
    """Map unrotated PDF user-space (x, y) inside CropBox to top-left display (dx, dy_top)."""
    if rotate == 90:
        return (y - y0, x - x0)
    if rotate == 180:
        return (x1 - x, y - y0)
    if rotate == 270:
        return (y1 - y, x1 - x)
    return (x - x0, y1 - y)


def _matrix_det(m: list[float] | tuple[float, ...]) -> float:
    return float(m[0]) * float(m[3]) - float(m[1]) * float(m[2])


def _assemble_lines(spans: list[tuple[float, float, str]]) -> str:
    """Group positioned spans into top-to-bottom, left-to-right display lines."""
    if not spans:
        return ""
    ordered = sorted(spans, key=lambda item: (item[0], item[1]))
    lines: list[list[tuple[float, str]]] = []
    line_anchors: list[float] = []

    for dy_top, dx, text in ordered:
        if not line_anchors or abs(dy_top - line_anchors[-1]) > _LINE_TOLERANCE_PT:
            line_anchors.append(dy_top)
            lines.append([(dx, text)])
        else:
            lines[-1].append((dx, text))

    rendered_lines: list[str] = []
    for line in lines:
        line.sort(key=lambda item: item[0])
        parts: list[str] = []
        for _, chunk in line:
            if not parts:
                parts.append(chunk)
                continue
            prev = parts[-1]
            if prev[-1].isspace() or chunk[0].isspace():
                parts.append(chunk)
            else:
                parts.append(" " + chunk)
        joined = "".join(parts).strip()
        if joined:
            rendered_lines.append(joined)
    return "\n".join(rendered_lines)


def _extract_page_cropbox(page: Any, page_no: int) -> dict[str, Any]:
    box = page.cropbox or page.mediabox
    x0 = min(float(box.left), float(box.right))
    x1 = max(float(box.left), float(box.right))
    y0 = min(float(box.bottom), float(box.top))
    y1 = max(float(box.bottom), float(box.top))

    rotate = _normalize_rotation(page.get("/Rotate"))
    width = x1 - x0
    height = y1 - y0
    display_w, display_h = (height, width) if rotate in (90, 270) else (width, height)

    kept_spans: list[tuple[float, float, str]] = []
    discarded_chunks = 0
    discarded_chars = 0
    negative_det_chunks = 0

    def visitor_text(
        text: str,
        cm: list[float],
        tm: list[float],
        _font_dict: Any,
        _font_size: float,
    ) -> None:
        nonlocal discarded_chunks, discarded_chars, negative_det_chunks
        if not text or not text.strip():
            return
        x = float(tm[4]) * float(cm[0]) + float(tm[5]) * float(cm[2]) + float(cm[4])
        y = float(tm[4]) * float(cm[1]) + float(tm[5]) * float(cm[3]) + float(cm[5])
        if not (math.isfinite(x) and math.isfinite(y)):
            discarded_chunks += 1
            discarded_chars += len(text.strip())
            return

        if (x0 - _CROPBOX_EPS <= x <= x1 + _CROPBOX_EPS) and (
            y0 - _CROPBOX_EPS <= y <= y1 + _CROPBOX_EPS
        ):
            dx, dy_top = _display_coords(x, y, x0, y0, x1, y1, rotate)
            kept_spans.append((dy_top, dx, text))
            if (_matrix_det(cm) * _matrix_det(tm)) < 0.0:
                negative_det_chunks += 1
        else:
            discarded_chunks += 1
            discarded_chars += len(text.strip())

    stream_limit_hit = False
    pypdf_logger = logging.getLogger("pypdf")
    prev_level = pypdf_logger.level
    pypdf_logger.setLevel(logging.ERROR)
    try:
        with apply_configuration(
            stream_parsing_work_maximum_count=50_000_000,
            xform_maximum_invocations_per_extraction=50_000,
        ):
            page.extract_text(visitor_text=visitor_text)
    except LimitReachedError:
        stream_limit_hit = True
    finally:
        pypdf_logger.setLevel(prev_level)
    clipped_text = _assemble_lines(kept_spans)
    return {
        "page_no": page_no,
        "rotate": rotate,
        "cropbox": [x0, y0, x1, y1],
        "display_size": [display_w, display_h],
        "text": clipped_text,
        "chars": len(clipped_text.strip()),
        "kept_chunks": len(kept_spans),
        "discarded_chunks": discarded_chunks,
        "discarded_chars": discarded_chars,
        "mirrored_matrix_chunks": negative_det_chunks,
        "stream_limit_hit": stream_limit_hit,
    }


def _has_large_technical_figure(
    page: Any,
    clipped_text: str,
    display_w: float,
    display_h: float,
) -> bool:
    """Detect A4/A3 report pages embedding screenshots/IITPAVE/raster TCS figures alongside header text."""
    if max(display_w, display_h) > 1300.0:
        return False
    try:
        imgs = page.images
        if not imgs:
            return False
    except Exception:
        return False

    low = (clipped_text or "").lower()
    has_tech_caption = any(
        tok in low for tok in ("iitpave", "tcs", "fig", "figure", "typical cross section", "traffic", "tmc")
    )
    for img_file in imgs:
        try:
            with Image.open(io.BytesIO(img_file.data)) as im:
                w, h = im.size
        except Exception:
            continue
        if w >= 600 and h >= 300:
            return True
        if w >= 750 and h >= 150 and len(low.strip()) < 1200 and has_tech_caption:
            return True
    return False


def extract_cropbox_clipped_text(pdf_bytes: bytes, page_no: int) -> dict[str, Any]:
    """Extract text on 1-based page_no discarding coordinates outside the page CropBox."""
    pypdf_logger = logging.getLogger("pypdf")
    prev_level = pypdf_logger.level
    pypdf_logger.setLevel(logging.ERROR)
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        if reader.is_encrypted:
            raise PermissionError("Password protected PDF")
        total_pages = len(reader.pages)
        if page_no < 1 or page_no > total_pages:
            raise ValueError("Requested page exceeds PDF page count")
        return _extract_page_cropbox(reader.pages[page_no - 1], page_no)
    finally:
        pypdf_logger.setLevel(prev_level)


def _find_mirrored_tokens(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in _TOKEN_RE.finditer(text or ""):
        tok = match.group(0).upper()
        if tok in MIRRORED_TOKEN_ANOMALIES and tok not in seen:
            seen.add(tok)
            found.append(tok)
    return found


def detect_mirrored_or_raster_pages(
    pdf_bytes: bytes,
    *,
    max_pages: int | None = None,
) -> dict[str, Any]:
    """Flag pages with zero visible CropBox chars, large raster figures, CAD stream overflow, or mirrored text."""
    pypdf_logger = logging.getLogger("pypdf")
    prev_level = pypdf_logger.level
    pypdf_logger.setLevel(logging.ERROR)
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        if reader.is_encrypted:
            raise PermissionError("Password protected PDF")

        pages: list[dict[str, Any]] = []
        flagged_pages: list[int] = []
        limit = len(reader.pages) if max_pages is None else min(len(reader.pages), max(0, int(max_pages)))

        for idx, page in enumerate(reader.pages[:limit], start=1):
            info = _extract_page_cropbox(page, idx)
            mirrored_tokens = _find_mirrored_tokens(info["text"])
            reasons: list[str] = []
            if info.get("stream_limit_hit"):
                reasons.append("cad_stream_limit")
            if info["chars"] == 0:
                reasons.append("blank_or_raster_page")
            elif _has_large_technical_figure(page, info["text"], info["display_size"][0], info["display_size"][1]):
                reasons.append("large_raster_figure")
            if mirrored_tokens:
                reasons.append("mirrored_text_tokens")
            if info["mirrored_matrix_chunks"] > 0:
                reasons.append("mirrored_text_matrix")

            needs_vlm = bool(reasons)
            if needs_vlm:
                flagged_pages.append(idx)
            pages.append(
                {
                    "page_no": idx,
                    "chars": info["chars"],
                    "rotate": info["rotate"],
                    "discarded_chars": info["discarded_chars"],
                    "needs_vlm": needs_vlm,
                    "reasons": reasons,
                    "mirrored_tokens": mirrored_tokens,
                }
            )

        return {
            "total_pages": len(reader.pages),
            "scanned_pages": limit,
            "flagged_pages": flagged_pages,
            "pages": pages,
        }
    finally:
        pypdf_logger.setLevel(prev_level)


def _validate_loopback_endpoint(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in _LOOPBACK_HOSTS:
        raise ValueError("Ollama endpoint must be a loopback http/https URL")
    return endpoint


def _bound_vlm_image_bytes(image_bytes: bytes, max_side: int = 1280) -> bytes:
    """Downscale oversized PNGs safely before Ollama VLM inference while passing non-image test blobs untouched."""
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            if max(img.size) <= max_side:
                return image_bytes
            resized = img.copy()
            resized.thumbnail((max_side, max_side))
            out = io.BytesIO()
            resized.save(out, format="PNG")
            return out.getvalue()
    except Exception:
        return image_bytes


class LocalOllamaVLMClient:
    """Lightweight offline-safe local Ollama client enforcing 6 GB VRAM bounds."""

    def __init__(
        self,
        *,
        endpoint: str = DEFAULT_OLLAMA_URL,
        vlm_model: str = DEFAULT_VLM_MODEL,
        text_model: str = DEFAULT_TEXT_MODEL,
        num_ctx: int = DEFAULT_NUM_CTX,
        timeout: float = 90.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.endpoint = _validate_loopback_endpoint(endpoint)
        self.vlm_model = vlm_model
        self.text_model = text_model
        self.keep_alive = DEFAULT_KEEP_ALIVE
        self.num_ctx = min(max(int(num_ctx), 256), MAX_NUM_CTX)
        self.timeout = float(timeout)
        self._transport = transport

    def _unavailable(self, model: str, reason: str) -> dict[str, Any]:
        return {
            "status": "unavailable",
            "model": model,
            "endpoint": self.endpoint,
            "keep_alive": self.keep_alive,
            "num_ctx": self.num_ctx,
            "response": "",
            "reason": reason,
        }

    def generate(
        self,
        *,
        prompt: str,
        model: str | None = None,
        images: list[bytes | str] | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        """Call local /api/generate with keep_alive=0 and num_ctx<=2048; fail gracefully offline."""
        resolved_model = model or (self.vlm_model if images else self.text_model)
        options: dict[str, Any] = {"num_ctx": self.num_ctx}
        if temperature is not None:
            options["temperature"] = float(temperature)
        payload: dict[str, Any] = {
            "model": resolved_model,
            "prompt": prompt,
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": options,
        }
        if images:
            encoded: list[str] = []
            for img in images:
                if isinstance(img, (bytes, bytearray)):
                    encoded.append(base64.b64encode(bytes(img)).decode("ascii"))
                elif isinstance(img, str):
                    encoded.append(img)
                else:
                    raise TypeError("images must contain bytes or base64 strings")
            payload["images"] = encoded

        client_kwargs: dict[str, Any] = {"timeout": self.timeout, "trust_env": False}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        try:
            with httpx.Client(**client_kwargs) as client:
                resp = client.post(self.endpoint, json=payload)
        except (httpx.HTTPError, OSError) as exc:
            return self._unavailable(resolved_model, f"Local Ollama unreachable: {type(exc).__name__}")

        if resp.status_code != 200:
            return self._unavailable(resolved_model, f"Local Ollama HTTP {resp.status_code}")

        try:
            data = resp.json()
        except ValueError:
            return self._unavailable(resolved_model, "Invalid JSON response from local Ollama")

        if not isinstance(data, dict):
            return self._unavailable(resolved_model, "Unexpected payload type from local Ollama")

        return {
            "status": "ok",
            "model": str(data.get("model") or resolved_model),
            "endpoint": self.endpoint,
            "keep_alive": self.keep_alive,
            "num_ctx": self.num_ctx,
            "response": str(data.get("response") or ""),
            "done": bool(data.get("done", True)),
        }

    def extract_crop_text(
        self,
        image_bytes: bytes,
        *,
        prompt: str = (
            "Read ONLY the text, dimensions, and numbers visibly printed in this image verbatim. "
            "List only what is actually written. Never guess or fill missing fields."
        ),
        model: str | None = None,
    ) -> dict[str, Any]:
        """Run bounded VLM extraction on a single targeted page/crop image."""
        bounded = _bound_vlm_image_bytes(image_bytes)
        return self.generate(
            prompt=prompt,
            model=model or self.vlm_model,
            images=[bounded],
        )

    def normalize_label(
        self,
        raw_label: str,
        *,
        context: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        """Normalize a noisy CAD/OCR label using the local text model."""
        prompt = (
            f"Normalize this highway DPR label concisely without inventing values.\n"
            f"Context: {context or 'N/A'}\nLabel: {raw_label}"
        )
        return self.generate(prompt=prompt, model=model or self.text_model)


__all__ = [
    "DEFAULT_KEEP_ALIVE",
    "DEFAULT_NUM_CTX",
    "DEFAULT_OLLAMA_URL",
    "DEFAULT_TEXT_MODEL",
    "DEFAULT_VLM_MODEL",
    "LocalOllamaVLMClient",
    "MIRRORED_TOKEN_ANOMALIES",
    "detect_mirrored_or_raster_pages",
    "extract_cropbox_clipped_text",
]
