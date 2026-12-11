"""Synthetic tests for LocalDoclingTableAdapter (offline unavailable & mock converter)."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import pymupdf

from app_v2.db import DPRDatabase
from app_v2.docling_adapter import LocalDoclingTableAdapter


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


class DoclingAdapterTests(unittest.TestCase):
    def test_graceful_unavailable_when_artifacts_missing_or_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty_dir = tmp_path / "empty_docling"
            empty_dir.mkdir(parents=True, exist_ok=True)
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

                for path in (None, tmp_path / "missing_dir", empty_dir):
                    adapter = LocalDoclingTableAdapter(db, artifacts_path=path)
                    self.assertFalse(adapter.is_available)
                    self.assertFalse(adapter.status()["available"])
                    res = adapter.extract_tables(run_id, fid)
                    self.assertEqual(res["status"], "unavailable")
                    self.assertFalse(res["available"])
                    self.assertEqual(res["tables"], [])
                    self.assertTrue(res["review_required"])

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


if __name__ == "__main__":
    unittest.main()
