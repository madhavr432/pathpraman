"""Synthetic tests for LocalDoclingTableAdapter (offline unavailable & mock converter)."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import pymupdf

from app_v2.db import DPRDatabase
from app_v2.docling_adapter import LocalDoclingTableAdapter
from app_v2.resource_monitor import ResourceMonitor


def _make_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((30, 50), "Synthetic Visual Table")
    data = doc.tobytes()
    doc.close()
    return data


class _SyntheticConverter:
    def convert(self, *, data: bytes, filename: str, page_range: tuple[int, int]):
        return {
            "tables": [
                {
                    "page": page_range[0],
                    "bbox": [20, 20, 220, 120],
                    "coord_space": "pdf_points",
                    "rows": [["Item", "Value"], ["Row1", "100"]],
                }
            ]
        }


class _BottomLeftProv:
    def __init__(self) -> None:
        self.page_no = 1
        self.bbox = {"l": 20, "t": 280, "r": 220, "b": 180, "coord_origin": "BOTTOMLEFT"}


class _BottomLeftTable:
    def __init__(self) -> None:
        self.prov = [_BottomLeftProv()]

    def export_to_dataframe(self, doc=None):
        import pandas as pd

        return pd.DataFrame([{"Item": "RowBL", "Value": "200"}])


class _BottomLeftConverter:
    def convert(self, *, data: bytes, filename: str, page_range: tuple[int, int]):
        return {"tables": [_BottomLeftTable()]}


class _MissingModelConverter:
    def convert(self, *args, **kwargs):
        raise FileNotFoundError("Offline model missing")


class DoclingAdapterTests(unittest.TestCase):
    def test_graceful_unavailable_when_artifacts_missing_or_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty_dir = tmp_path / "empty_docling"
            empty_dir.mkdir(parents=True, exist_ok=True)
            non_model_dir = tmp_path / "non_model_docling"
            non_model_dir.mkdir(parents=True, exist_ok=True)
            (non_model_dir / "README.txt").write_text("placeholder", encoding="utf-8")
            with DPRDatabase(tmp_path / "data", engine="duckdb") as db:
                run_id = db.create_run("Synthetic Docling Unavailable", "HAM")
                pdf_bytes = _make_pdf()
                rel = "uploads/synthetic.pdf"
                (db.op.run_root(run_id) / rel).write_bytes(pdf_bytes)
                fid = db.register_uploaded_files(
                    run_id,
                    [
                        {
                            "original_name": "synthetic.pdf",
                            "relative_path": rel,
                            "extension": "pdf",
                            "size_bytes": len(pdf_bytes),
                            "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                            "page_count": 1,
                        }
                    ],
                )[0]

                # Partial dir with layout weights only (missing docling-project--docling-models) stays unavailable.
                partial_dir = tmp_path / "partial_docling"
                (partial_dir / "docling-project--docling-layout-heron").mkdir(parents=True)
                (partial_dir / "docling-project--docling-layout-heron" / "model.safetensors").write_bytes(b"0")

                # Complete dir shape with both layout + tableformer weight files reports available=True.
                complete_dir = tmp_path / "complete_docling"
                (complete_dir / "docling-project--docling-layout-heron").mkdir(parents=True)
                (complete_dir / "docling-project--docling-layout-heron" / "model.safetensors").write_bytes(b"0")
                (complete_dir / "docling-project--docling-models").mkdir(parents=True)
                (complete_dir / "docling-project--docling-models" / "model.pt").write_bytes(b"0")

                for path in (None, tmp_path / "missing_dir", empty_dir, non_model_dir, partial_dir):
                    adapter = LocalDoclingTableAdapter(db, artifacts_path=path)
                    self.assertFalse(adapter.is_available)
                    self.assertFalse(adapter.status()["available"])
                    res = adapter.extract_tables(run_id, fid)
                    self.assertEqual(res["status"], "unavailable")
                    self.assertFalse(res["available"])
                    self.assertEqual(res["tables"], [])
                    self.assertTrue(res["review_required"])

                # Low available RAM cleanly defers inference without loading weights or crashing.
                low_ram_monitor = ResourceMonitor(
                    min_available_ram_mb=512.0,
                    probe=lambda: {
                        "process_rss_mb": 100.0,
                        "system_available_ram_mb": 600.0,
                        "system_total_ram_mb": 8000.0,
                        "telemetry_source": "synthetic",
                    },
                )
                deferred_adapter = LocalDoclingTableAdapter(
                    db,
                    artifacts_path=complete_dir,
                    resource_monitor=low_ram_monitor,
                    required_headroom_mb=256.0,
                )
                self.assertTrue(deferred_adapter.is_available)
                def_res = deferred_adapter.extract_tables(run_id, fid)
                self.assertEqual(def_res["status"], "deferred")
                self.assertFalse(def_res["available"])
                self.assertEqual(def_res["tables"], [])
                self.assertTrue(def_res["review_required"])

                with self.assertRaises(ValueError):
                    LocalDoclingTableAdapter(db, num_threads=8)

                # Runtime missing-model exception also degrades gracefully.
                bad_adapter = LocalDoclingTableAdapter(
                    db, converter_factory=lambda: (_ for _ in ()).throw(FileNotFoundError("missing"))
                )
                self.assertEqual(bad_adapter.extract_tables(run_id, fid)["status"], "unavailable")

    def test_synthetic_converter_writes_artifact_and_evidence_crop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="duckdb") as db:
                run_id = db.create_run("Synthetic Docling Table", "HAM")
                pdf_bytes = _make_pdf()
                rel = "uploads/synthetic.pdf"
                (db.op.run_root(run_id) / rel).write_bytes(pdf_bytes)
                fid = db.register_uploaded_files(
                    run_id,
                    [
                        {
                            "original_name": "synthetic.pdf",
                            "relative_path": rel,
                            "extension": "pdf",
                            "size_bytes": len(pdf_bytes),
                            "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                            "page_count": 1,
                        }
                    ],
                )[0]

                adapter = LocalDoclingTableAdapter(
                    db, converter_factory=lambda: _SyntheticConverter()
                )
                self.assertTrue(adapter.is_available)
                res = adapter.extract_tables(run_id, fid, start_page=1, end_page=1, crop_tables=True)
                self.assertEqual(res["status"], "uncertain")
                self.assertEqual(res["table_count"], 1)
                self.assertTrue(res["review_required"])
                self.assertTrue((db.op.run_root(run_id) / res["artifact"]).is_file())
                crop_rel = res["tables"][0]["evidence_relative_path"]
                self.assertTrue(crop_rel.startswith("evidence/"))
                self.assertTrue((db.op.run_root(run_id) / crop_rel).is_file())

                with self.assertRaises(ValueError):
                    adapter.extract_tables(run_id, fid, start_page=1, end_page=5)

                # BOTTOMLEFT Docling provenance converts to top-left [20, 20, 220, 120] on 300pt page.
                run2 = db.create_run("Synthetic Docling BL", "HAM")
                (db.op.run_root(run2) / rel).write_bytes(pdf_bytes)
                fid2 = db.register_uploaded_files(
                    run2,
                    [
                        {
                            "original_name": "synthetic.pdf",
                            "relative_path": rel,
                            "extension": "pdf",
                            "size_bytes": len(pdf_bytes),
                            "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                            "page_count": 1,
                        }
                    ],
                )[0]
                bl_adapter = LocalDoclingTableAdapter(
                    db, converter_factory=lambda: _BottomLeftConverter()
                )
                bl_res = bl_adapter.extract_tables(run2, fid2, start_page=1, end_page=1, crop_tables=True)
                self.assertEqual(bl_res["tables"][0]["bbox"], [20.0, 20.0, 220.0, 120.0])
                self.assertEqual(
                    bl_res["tables"][0]["evidence_relative_path"].split("-")[-1],
                    res["tables"][0]["evidence_relative_path"].split("-")[-1],
                )
                self.assertTrue(bl_res["tables"][0]["evidence_relative_path"].startswith("evidence/"))


if __name__ == "__main__":
    unittest.main()
