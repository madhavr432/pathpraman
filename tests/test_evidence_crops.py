"""Synthetic tests for bounded, hash-verified PDF visual evidence cropping."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

import pymupdf

from app_v2.db import DPRDatabase
from app_v2.evidence_crops import EvidenceCropper, MAX_CROPS_PER_BATCH
from dpr_database_v2.backend.app.db.local_ingestion import ProtectedFile


def _make_synthetic_pdf(*, encrypt: bool = False) -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=300)
    p1.insert_text((40, 60), "Synthetic Table Cell A = 123")
    p2 = doc.new_page(width=400, height=300)
    p2.insert_text((40, 80), "Synthetic Page 2 Value = 456")
    if encrypt:
        data = doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-synth",
            user_pw="user-synth",
        )
    else:
        data = doc.tobytes()
    doc.close()
    return data


class EvidenceCropTests(unittest.TestCase):
    def test_crop_pdf_points_normalized_and_finding_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="duckdb") as db:
                run_id = db.create_run("Synthetic Crop Run", "HAM")
                pdf_bytes = _make_synthetic_pdf()
                rel = "uploads/synthetic.pdf"
                pdf_path = db.op.run_root(run_id) / rel
                pdf_path.write_bytes(pdf_bytes)
                file_id = db.register_uploaded_files(
                    run_id,
                    [
                        {
                            "original_name": "synthetic.pdf",
                            "relative_path": rel,
                            "extension": "pdf",
                            "size_bytes": len(pdf_bytes),
                            "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                            "page_count": 2,
                        }
                    ],
                )[0]

                cropper = EvidenceCropper(db)
                res_pts = cropper.crop_pdf_region(
                    run_id,
                    file_id,
                    page=1,
                    bbox=[20, 30, 220, 120],
                    coord_space="pdf_points",
                    scale=2.0,
                    source_label="crop_a",
                )
                self.assertTrue(res_pts["evidence_relative_path"].startswith("evidence/"))
                self.assertTrue((db.op.run_root(run_id) / res_pts["evidence_relative_path"]).is_file())
                self.assertTrue(res_pts["review_required"])
                self.assertEqual(res_pts["width_px"], 400)
                self.assertEqual(res_pts["height_px"], 180)

                # Idempotent retry returns identical crop path and PNG digest.
                res_again = cropper.crop_pdf_region(
                    run_id,
                    file_id,
                    page=1,
                    bbox=[20, 30, 220, 120],
                    coord_space="pdf_points",
                    scale=2.0,
                    source_label="crop_a",
                )
                self.assertEqual(res_again["png_sha256"], res_pts["png_sha256"])

                # Normalized coordinates scale cleanly to PDF points and link into save_finding.
                res_norm = cropper.crop_pdf_region(
                    run_id,
                    file_id,
                    page=2,
                    bbox=[0.1, 0.2, 0.6, 0.5],
                    coord_space="normalized",
                    source_label="crop_b",
                )
                self.assertEqual(res_norm["bbox_pdf_points"], [40.0, 60.0, 240.0, 150.0])

                # Bottom-left PDF coordinates map identically to top-left [20, 30, 220, 120] on 300pt page.
                res_bl = cropper.crop_pdf_region(
                    run_id,
                    file_id,
                    page=1,
                    bbox=[20, 180, 220, 270],
                    coord_space="pdf_bottom_left",
                    scale=2.0,
                    source_label="crop_bl",
                )
                self.assertEqual(res_bl["bbox_pdf_points"], [20.0, 30.0, 220.0, 120.0])
                self.assertEqual(res_bl["png_sha256"], res_pts["png_sha256"])

                # Large PDF page is safely clamped within MAX_CROP_SIDE_PX.
                big_doc = pymupdf.open()
                big_doc.new_page(width=3000, height=2000)
                big_bytes = big_doc.tobytes()
                big_doc.close()
                big_rel = "uploads/big.pdf"
                (db.op.run_root(run_id) / big_rel).write_bytes(big_bytes)
                big_fid = db.register_uploaded_files(
                    run_id,
                    [
                        {
                            "original_name": "big.pdf",
                            "relative_path": big_rel,
                            "extension": "pdf",
                            "size_bytes": len(big_bytes),
                            "sha256": hashlib.sha256(big_bytes).hexdigest(),
                            "page_count": 1,
                        }
                    ],
                )[0]
                big_crop = cropper.crop_pdf_region(
                    run_id, big_fid, page=1, bbox=[0, 0, 3000, 2000], scale=2.0
                )
                self.assertLessEqual(big_crop["width_px"], 2048)
                self.assertLessEqual(big_crop["height_px"], 2048)

                finding_id = db.save_finding(
                    {
                        "run_id": run_id,
                        "domain": "visual",
                        "severity": "advisory",
                        "tier": "tier_2",
                        "status": "needs_review",
                        "title": "Synthetic visual crop finding",
                        "rule_or_method": "evidence_crop_test",
                    },
                    [res_norm["source_patch"]],
                )
                saved = [f for f in db.list_findings(run_id) if f["finding_id"] == finding_id][0]
                self.assertEqual(saved["evidence_crop_path"], res_norm["evidence_relative_path"])

                # Batch crop works within bounds and rejects oversized batches.
                batch = cropper.crop_batch(
                    run_id,
                    file_id,
                    [{"page": 1, "bbox": [10, 10, 100, 80]}],
                )
                self.assertEqual(len(batch), 1)
                with self.assertRaises(ValueError):
                    cropper.crop_batch(
                        run_id,
                        file_id,
                        [{"page": 1, "bbox": [10, 10, 100, 80]}] * (MAX_CROPS_PER_BATCH + 1),
                    )

    def test_crop_rejects_invalid_bounds_tampered_hash_encrypted_and_non_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="duckdb") as db:
                run_id = db.create_run("Synthetic Validation", "HAM")
                pdf_bytes = _make_synthetic_pdf()
                rel = "uploads/synthetic.pdf"
                pdf_path = db.op.run_root(run_id) / rel
                pdf_path.write_bytes(pdf_bytes)
                fid = db.register_uploaded_files(
                    run_id,
                    [
                        {
                            "original_name": "synthetic.pdf",
                            "relative_path": rel,
                            "extension": "pdf",
                            "size_bytes": len(pdf_bytes),
                            "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                            "page_count": 2,
                        }
                    ],
                )[0]

                enc_bytes = _make_synthetic_pdf(encrypt=True)
                enc_rel = "uploads/locked.pdf"
                (db.op.run_root(run_id) / enc_rel).write_bytes(enc_bytes)
                enc_fid = db.register_uploaded_files(
                    run_id,
                    [
                        {
                            "original_name": "locked.pdf",
                            "relative_path": enc_rel,
                            "extension": "pdf",
                            "size_bytes": len(enc_bytes),
                            "sha256": hashlib.sha256(enc_bytes).hexdigest(),
                        }
                    ],
                )[0]

                xlsx_rel = "uploads/sheet.xlsx"
                (db.op.run_root(run_id) / xlsx_rel).write_bytes(b"PK-dummy")
                xlsx_fid = db.register_uploaded_files(
                    run_id,
                    [
                        {
                            "original_name": "sheet.xlsx",
                            "relative_path": xlsx_rel,
                            "extension": "xlsx",
                            "size_bytes": 8,
                            "sha256": hashlib.sha256(b"PK-dummy").hexdigest(),
                        }
                    ],
                )[0]

                cropper = EvidenceCropper(db)
                for bad_kwargs in (
                    {"page": 0, "bbox": [10, 10, 50, 50]},
                    {"page": 3, "bbox": [10, 10, 50, 50]},
                    {"page": 1, "bbox": [50, 10, 50, 50]},
                    {"page": 1, "bbox": [10, 10, 500, 50]},
                    {"page": 1, "bbox": [0.1, 0.1, 1.2, 0.5], "coord_space": "normalized"},
                    {"page": 1, "bbox": [10, 10, 50, 350], "coord_space": "pdf_bottom_left"},
                    {"page": 1, "bbox": [10, 10, 50, 50], "coord_space": "pixels"},
                    {"page": 1, "bbox": [10, 10, 50, 50], "scale": 10.0},
                ):
                    with self.assertRaises(ValueError):
                        cropper.crop_pdf_region(run_id, fid, **bad_kwargs)

                with self.assertRaises(ProtectedFile):
                    cropper.crop_pdf_region(run_id, enc_fid, page=1, bbox=[10, 10, 50, 50])
                with self.assertRaises(ValueError):
                    cropper.crop_pdf_region(run_id, xlsx_fid, page=1, bbox=[10, 10, 50, 50])

                # Tamper file bytes -> hash verification fails.
                pdf_path.write_bytes(pdf_bytes + b"tampered")
                with self.assertRaises(ValueError):
                    cropper.crop_pdf_region(run_id, fid, page=1, bbox=[10, 10, 50, 50])


if __name__ == "__main__":
    unittest.main()
