"""Tests for CropBox CAD text clipping, mirrored/raster page triage, and local Ollama VLM client."""
from __future__ import annotations

import base64
import io
import json

import httpx
import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from app_v2.cad_vlm_extractor import (
    DEFAULT_KEEP_ALIVE,
    DEFAULT_NUM_CTX,
    DEFAULT_OLLAMA_URL,
    DEFAULT_TEXT_MODEL,
    DEFAULT_VLM_MODEL,
    LocalOllamaVLMClient,
    detect_mirrored_or_raster_pages,
    extract_cropbox_clipped_text,
)


def _build_pdf_with_pages(specs: list[dict]) -> bytes:
    """Create a synthetic multi-page PDF with optional CropBox, /Rotate, and transformed text."""
    writer = PdfWriter()
    for spec in specs:
        w, h = spec.get("mediabox", (800, 600))
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(w, h))
        for x, y, text in spec.get("texts", []):
            c.drawString(x, y, text)
        for x, y, text in spec.get("mirrored_matrix_texts", []):
            c.saveState()
            c.translate(x, y)
            c.scale(-1, 1)
            c.drawString(0, 0, text)
            c.restoreState()
        c.showPage()
        c.save()

        reader = PdfReader(io.BytesIO(buf.getvalue()))
        page = reader.pages[0]
        if "cropbox" in spec:
            llx, lly, urx, ury = spec["cropbox"]
            page.cropbox.lower_left = (llx, lly)
            page.cropbox.upper_right = (urx, ury)
        if spec.get("rotate"):
            page.rotate(spec["rotate"])
        writer.add_page(page)

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_extract_cropbox_clipped_text_discards_offpage_cad_text() -> None:
    offpage_leak = "MODELSPACE_CAD_LEAK_" * 50  # synthetic off-page model-space noise
    pdf_bytes = _build_pdf_with_pages(
        [
            {
                "mediabox": (1200, 800),
                "cropbox": (50, 50, 550, 350),
                "texts": [
                    (120, 260, "CHAINAGE 10+500"),
                    (120, 220, "PROPOSED 4-LANE HIGHWAY"),
                    (780, 220, offpage_leak),
                    (120, 480, "ABOVE_CROPBOX_NOISE"),
                    (10, 220, "LEFT_OF_CROPBOX_NOISE"),
                ],
            }
        ]
    )

    result = extract_cropbox_clipped_text(pdf_bytes, 1)
    assert result["rotate"] == 0
    assert result["cropbox"] == [50.0, 50.0, 550.0, 350.0]
    assert result["display_size"] == [500.0, 300.0]
    assert "CHAINAGE 10+500" in result["text"]
    assert "PROPOSED 4-LANE HIGHWAY" in result["text"]
    assert "MODELSPACE_CAD_LEAK" not in result["text"]
    assert "ABOVE_CROPBOX_NOISE" not in result["text"]
    assert "LEFT_OF_CROPBOX_NOISE" not in result["text"]
    assert result["discarded_chunks"] == 3
    assert result["discarded_chars"] >= len(offpage_leak)


@pytest.mark.parametrize("rotate", [90, 270])
def test_extract_cropbox_clipped_text_handles_90_and_270_rotation(rotate: int) -> None:
    pdf_bytes = _build_pdf_with_pages(
        [
            {
                "mediabox": (800, 600),
                "cropbox": (50, 100, 450, 500),  # 400 x 400 -> rotated still 400 x 400; let's vary aspect
                "rotate": rotate,
                "texts": [
                    (100, 250, "INSIDE_ROTATED_LABEL"),
                    (620, 250, "OUTSIDE_ROTATED_LEAK"),
                ],
            },
            {
                "mediabox": (1000, 600),
                "cropbox": (50, 50, 450, 350),  # 400 x 300 unrotated -> 300 x 400 rotated
                "rotate": rotate,
                "texts": [(150, 200, "ASPECT_CHECK")],
            },
        ]
    )

    res1 = extract_cropbox_clipped_text(pdf_bytes, 1)
    assert res1["rotate"] == rotate
    assert "INSIDE_ROTATED_LABEL" in res1["text"]
    assert "OUTSIDE_ROTATED_LEAK" not in res1["text"]
    assert res1["discarded_chunks"] == 1

    res2 = extract_cropbox_clipped_text(pdf_bytes, 2)
    assert res2["rotate"] == rotate
    assert res2["display_size"] == [300.0, 400.0]
    assert "ASPECT_CHECK" in res2["text"]

    with pytest.raises(ValueError):
        extract_cropbox_clipped_text(pdf_bytes, 3)


def test_detect_mirrored_or_raster_pages_targets_only_flagged_pages() -> None:
    pdf_bytes = _build_pdf_with_pages(
        [
            {
                # Page 1: normal legible CAD vector text inside CropBox -> NOT flagged
                "mediabox": (800, 600),
                "cropbox": (0, 0, 600, 400),
                "texts": [(100, 200, "TCS-1 KM 12+000 TO KM 15+500 EXIT ENTRY")],
            },
            {
                # Page 2: blank inside CropBox (only off-page model-space leak) -> raster/blank flagged
                "mediabox": (1200, 600),
                "cropbox": (0, 0, 600, 400),
                "texts": [(850, 200, "OFFPAGE_ONLY_TEXT")],
            },
            {
                # Page 3: reversed/mirrored token anomalies ('TIXE', 'YRTNE') -> flagged
                "mediabox": (800, 600),
                "cropbox": (0, 0, 600, 400),
                "texts": [(100, 200, "RAMP TIXE AND YRTNE SIGNAGE")],
            },
            {
                # Page 4: negative-determinant mirrored text matrix -> flagged
                "mediabox": (800, 600),
                "cropbox": (0, 0, 600, 400),
                "mirrored_matrix_texts": [(300, 200, "CHAINAGE")],
            },
        ]
    )

    triage = detect_mirrored_or_raster_pages(pdf_bytes)
    assert triage["total_pages"] == 4
    assert triage["flagged_pages"] == [2, 3, 4]

    p1, p2, p3, p4 = triage["pages"]
    assert p1["needs_vlm"] is False
    assert p1["reasons"] == []

    assert p2["needs_vlm"] is True
    assert p2["chars"] == 0
    assert "blank_or_raster_page" in p2["reasons"]

    assert p3["needs_vlm"] is True
    assert "mirrored_text_tokens" in p3["reasons"]
    assert p3["mirrored_tokens"] == ["TIXE", "YRTNE"]

    assert p4["needs_vlm"] is True
    assert "mirrored_text_matrix" in p4["reasons"]


def test_local_ollama_vlm_client_enforces_vram_bounds_and_models() -> None:
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == DEFAULT_OLLAMA_URL
        body = json.loads(request.content.decode("utf-8"))
        captured.append(body)
        return httpx.Response(
            200,
            json={"model": body["model"], "response": "KM 10+500 EXIT", "done": True},
        )

    client = LocalOllamaVLMClient(
        num_ctx=8192,  # must clamp to 2048 for 6 GB VRAM safety
        transport=httpx.MockTransport(handler),
    )
    assert client.endpoint == DEFAULT_OLLAMA_URL
    assert client.vlm_model == DEFAULT_VLM_MODEL == "qwen2.5vl:3b"
    assert client.text_model == DEFAULT_TEXT_MODEL == "qwen2.5:7b"
    assert client.keep_alive == DEFAULT_KEEP_ALIVE == 0
    assert client.num_ctx == DEFAULT_NUM_CTX == 2048

    crop_res = client.extract_crop_text(b"fake-png-bytes")
    assert crop_res["status"] == "ok"
    assert crop_res["model"] == "qwen2.5vl:3b"
    assert crop_res["keep_alive"] == 0
    assert crop_res["num_ctx"] == 2048
    assert crop_res["response"] == "KM 10+500 EXIT"

    norm_res = client.normalize_label("TIXE KM 10+500", context="Signage")
    assert norm_res["status"] == "ok"
    assert norm_res["model"] == "qwen2.5:7b"
    assert norm_res["keep_alive"] == 0
    assert norm_res["num_ctx"] == 2048

    assert len(captured) == 2
    assert captured[0]["model"] == "qwen2.5vl:3b"
    assert captured[0]["keep_alive"] == 0
    assert captured[0]["options"] == {"num_ctx": 2048}
    assert captured[0]["images"] == [base64.b64encode(b"fake-png-bytes").decode("ascii")]

    assert captured[1]["model"] == "qwen2.5:7b"
    assert captured[1]["keep_alive"] == 0
    assert captured[1]["options"] == {"num_ctx": 2048}
    assert "images" not in captured[1]


def test_local_ollama_vlm_client_offline_unavailable_gracefully() -> None:
    def fail_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    offline_client = LocalOllamaVLMClient(transport=httpx.MockTransport(fail_connect))
    res = offline_client.extract_crop_text(b"fake-png")
    assert res["status"] == "unavailable"
    assert res["model"] == "qwen2.5vl:3b"
    assert res["keep_alive"] == 0
    assert res["num_ctx"] == 2048
    assert res["response"] == ""
    assert "ConnectError" in res["reason"]

    def fail_http_503(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    err_client = LocalOllamaVLMClient(transport=httpx.MockTransport(fail_http_503))
    res2 = err_client.normalize_label("YRTNE")
    assert res2["status"] == "unavailable"
    assert res2["model"] == "qwen2.5:7b"
    assert "503" in res2["reason"]

    with pytest.raises(ValueError):
        LocalOllamaVLMClient(endpoint="https://api.example.com/api/generate")
