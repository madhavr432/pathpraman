"""Unit tests verifying clean layout, grouping, and locator formatting in PDF exports."""
from __future__ import annotations

import io
import unittest

from pypdf import PdfReader

from app_v2.pdf_export import render_findings_pdf


class PdfExportFormattingTests(unittest.TestCase):
    def test_clean_locators_grouping_and_no_orphans_or_glyphs(self) -> None:
        payload = {
            "run": {
                "run_id": "run-test-1",
                "project_name": "NH-753B Audit",
                "package_mode": "HAM",
                "status": "completed_with_warnings",
            },
            "completeness": [
                {
                    "category": "schedules_appendices",
                    "required_document": "Appendix A-IV",
                    "status": "blank",
                    "effective_status": "blank",
                    "source_locator": "uploads/4c8d0cb501754315_Schedule_A_NH-753B.pdf: page 19 (Appendix A-IV)",
                }
            ],
            "judgement_checklist": [
                {
                    "item_id": "JUDG-HYDROLOGY",
                    "category": "hydrology",
                    "title": "Hydrology & Culvert Hydraulic Adequacy",
                    "source_ref": "Schedule B",
                    "officer_decision": {"decision": "pending"},
                }
            ],
            "officer_decisions": [],
            "findings": [
                {
                    "finding_id": "FIND-05b50fa6949dd7dcbae7992bc39cfacf",
                    "domain": "completeness",
                    "severity": "critical",
                    "tier": "tier_1",
                    "status": "potential_discrepancy",
                    "review_status": "confirmed",
                    "title": "Blank appendix section: ANNEXURE VI in cbaee34db1f24634_NH_753B_-_Pavement_Design_Report.pdf",
                    "rule_or_method": "nh753b_blank_appendix_v1",
                    "value_a": "ANNEXURE VI",
                    "value_b": None,
                    "suggested_action": "Populate ANNEXURE VI.",
                    "evidence_crop_path": "evidence/FILE-abc-p132-crop.png",
                    "sources": [
                        {
                            "source_label": "source_a",
                            "file": "uploads/cbaee34db1f24634_NH_753B_-_Pavement_Design_Report.pdf",
                            "page_number": 132,
                            "source_locator": "cbaee34db1f24634_NH_753B_-_Pavement_Design_Report.pdf: page 132 (ANNEXURE VI)",
                            "extraction_status": "verified",
                            "evidence_relative_path": "evidence/FILE-abc-p132-crop.png",
                        }
                    ],
                },
                # Two repetitive cross-basis chainage guard rows -> grouped cleanly
                {
                    "finding_id": "FIND-11111111111111111111111111111111",
                    "domain": "geometry",
                    "severity": "major",
                    "tier": "tier_1",
                    "status": "not_evaluated",
                    "review_status": "pending",
                    "title": "Cross-basis chainage comparison blocked: missing Appendix A-IV mapping",
                    "rule_or_method": "nh753b_chainage_basis_guard_v1",
                    "value_a": "Design",
                    "value_b": "Existing",
                    "sources": [
                        {"source_label": "source_a", "file": "uploads/aaaa111122223333_Schedule_B_NH-753B.pdf"},
                        {"source_label": "source_b", "file": "uploads/bbbb111122223333_Schedule_A_NH-753B.pdf"},
                    ],
                },
                {
                    "finding_id": "FIND-22222222222222222222222222222222",
                    "domain": "geometry",
                    "severity": "major",
                    "tier": "tier_1",
                    "status": "not_evaluated",
                    "review_status": "pending",
                    "title": "Cross-basis chainage comparison blocked: missing Appendix A-IV mapping",
                    "rule_or_method": "nh753b_chainage_basis_guard_v1",
                    "value_a": "Design",
                    "value_b": "Existing",
                    "sources": [
                        {"source_label": "source_a", "file": "uploads/aaaa111122223333_Schedule_B_NH-753B.pdf"},
                        {"source_label": "source_b", "file": "uploads/bbbb111122223333_Schedule_A_NH-753B.pdf"},
                    ],
                },
                # Repetitive bulk rule rows -> grouped cleanly
                {
                    "finding_id": "FIND-33333333333333333333333333333333",
                    "domain": "standards",
                    "severity": "advisory",
                    "tier": "tier_1",
                    "status": "needs_review",
                    "review_status": "pending",
                    "title": "Registered rule comparison difference",
                    "rule_or_method": "comparison:CMP-deadbeef1234 Registered rule evaluation; officer review required",
                    "code_clause_ref": "IRC:SP:84-2019 Cl. 2.9.2",
                    "value_a": '"230.0"',
                    "sources": [
                        {
                            "source_label": "source_a",
                            "file": "Curve_Reports_NH-753B.xlsx",
                            "source_locator": "Curve_Reports_NH-753B.xlsx: HCR Data row 139",
                        }
                    ],
                },
                {
                    "finding_id": "FIND-44444444444444444444444444444444",
                    "domain": "standards",
                    "severity": "advisory",
                    "tier": "tier_1",
                    "status": "needs_review",
                    "review_status": "pending",
                    "title": "Registered rule comparison difference",
                    "rule_or_method": "comparison:CMP-feedface5678 Registered rule evaluation; officer review required",
                    "code_clause_ref": "IRC:SP:84-2019 Cl. 2.9.2",
                    "value_a": '"230.0"',
                    "sources": [
                        {
                            "source_label": "source_a",
                            "file": "Curve_Reports_NH-753B.xlsx",
                            "source_locator": "Curve_Reports_NH-753B.xlsx: HCR Data row 140",
                        }
                    ],
                },
                # Cached Excel error -> preserves BOQ!D2 and Cached spreadsheet error
                {
                    "finding_id": "FIND-55555555555555555555555555555555",
                    "domain": "cost",
                    "severity": "advisory",
                    "tier": "tier_1",
                    "status": "confirmed_document_difference",
                    "review_status": "pending",
                    "title": "Cached spreadsheet error in BOQ!D2",
                    "rule_or_method": "cost_cached_error_v1",
                    "value_a": "#REF!",
                    "sources": [
                        {
                            "source_label": "source_a",
                            "file": "Cost_Estimate.xlsx",
                            "sheet_name": "BOQ",
                            "cell_ref": "D2",
                            "source_locator": "Cost_Estimate.xlsx: BOQ!D2",
                        }
                    ],
                },
            ],
        }

        pdf_bytes = render_findings_pdf(payload)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages_text = [p.extract_text() or "" for p in reader.pages]
        full_text = "\n".join(pages_text)

        self.assertNotIn("■", full_text)
        self.assertNotIn("file=", full_text)
        self.assertNotIn("evidence/FILE-", full_text)
        self.assertNotIn("Primary Crop:", full_text)
        self.assertNotIn("| B=", full_text)
        self.assertNotIn("comparison:CMP-", full_text)
        self.assertIn("NO ENGINEERING APPROVAL", full_text)
        self.assertIn("BOQ!D2", full_text)
        self.assertIn("Cached spreadsheet error", full_text)
        self.assertIn("2 check(s)", full_text)
        self.assertIn("2 row(s)", full_text)
        self.assertIn("Rows: 139-140", full_text)
        # Ensure Section 2 heading sits on same page as JUDG-HYDROLOGY (never orphaned)
        for pt in pages_text:
            if "Tier-3 Engineering Judgement Checklist" in pt:
                self.assertIn("JUDG-HYDROLOGY", pt)
                break
        else:
            self.fail("Tier-3 Judgement section missing")


if __name__ == "__main__":
    unittest.main()
