"""Modular runner wiring NH-753B hygiene, KMZ/workbook scanners, CAD CropBox + local VLM, and curated rules into MasterPipeline."""
from __future__ import annotations

import json
import math
import re
import shutil
from pathlib import Path
from typing import Any

from app_v2.cad_vlm_extractor import (
    LocalOllamaVLMClient,
    detect_mirrored_or_raster_pages,
    extract_cropbox_clipped_text,
)
from app_v2.evidence_crops import EvidenceCropper
from dpr_database_v2.backend.app.db.common import path_in, uid
from dpr_database_v2.backend.app.db.local_ingestion import verified_bytes
from dpr_database_v2.backend.app.db.nh753b_hygiene import (
    check_completeness_package,
    extract_dpr_cost_figures,
    parse_kmz_alignment,
    reconcile_cost_figures,
    scan_pdf_metadata_leaks,
    scan_pptx_deck,
    scan_workbook_hygiene,
)
from dpr_database_v2.backend.app.db.engineering_checks_ext import (
    check_pptx_slide_36_vs_39_length,
    extract_dpr_corridor_lengths,
    extract_dpr_structure_counts,
    extract_pavement_traffic_summary,
    extract_pptx_structure_counts,
    reconcile_alignment_lengths,
    reconcile_pavement_traffic,
    reconcile_structure_counts,
    summarize_schedule_design_length,
)
from dpr_database_v2.backend.app.db.schedule_parsers import (
    check_chainage_compatibility,
    parse_schedule_a_pdf_pages,
    parse_schedule_b_pdf_pages,
    parse_tcs_pdf_pages,
)

_FINDING_FIELDS = frozenset(
    {
        "run_id",
        "domain",
        "severity",
        "tier",
        "status",
        "title",
        "description",
        "code_clause_ref",
        "requirement_id",
        "confidence",
        "rule_or_method",
        "suggested_action",
        "applicability_assumptions",
        "extraction_status",
    }
)
_SOURCE_FIELDS = frozenset(
    {
        "file_id",
        "source_label",
        "source_role",
        "sort_order",
        "page_number",
        "sheet_name",
        "cell_ref",
        "slide_number",
        "source_locator",
        "feature_id",
        "extracted_value",
        "evidence_relative_path",
        "bbox",
        "extraction_status",
    }
)
_EXCEL_ERRORS = frozenset({"#REF!", "#N/A", "#DIV/0!", "#VALUE!", "#NAME?", "#NUM!", "#NULL!"})
_CHAINAGE_PLUS_RE = re.compile(r"(-?\d+)\s*\+\s*(\d+(?:\.\d+)?)")
_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def persist_scanner_finding(
    db: Any,
    record: dict[str, Any],
    *,
    fallback_file_id: str | None = None,
) -> str | None:
    """Validate and store a hygiene/completeness finding dict using operational Finding/Source contracts."""
    raw_finding = record.get("finding") if isinstance(record.get("finding"), dict) else record
    raw_sources = record.get("sources") or []
    sources: list[dict[str, Any]] = []
    seen_labels: set[str] = set()
    for idx, src in enumerate(raw_sources):
        clean = {k: v for k, v in src.items() if k in _SOURCE_FIELDS and v is not None}
        if not clean.get("file_id") and fallback_file_id:
            clean["file_id"] = fallback_file_id
        label = clean.get("source_label") or f"source_{idx + 1}"
        while label in seen_labels:
            label = f"{label}_{idx + 1}"
        seen_labels.add(label)
        clean["source_label"] = label
        clean.setdefault("sort_order", idx)
        clean.setdefault("extraction_status", "verified")
        sources.append(clean)

    payload = {k: v for k, v in raw_finding.items() if k in _FINDING_FIELDS}
    # Without a registered requirement row, code_clause_ref must remain None to satisfy save_finding guard.
    if not payload.get("requirement_id"):
        payload["code_clause_ref"] = None
    if not sources and payload.get("status") not in ("not_evaluated", "evidence_pending", "needs_review"):
        return None
    if payload.get("status") == "confirmed_document_difference":
        distinct = {
            (
                s.get("file_id"),
                s.get("page_number"),
                s.get("sheet_name"),
                s.get("cell_ref"),
                s.get("slide_number"),
                s.get("feature_id"),
                s.get("source_locator"),
            )
            for s in sources
        }
        if len(distinct) < 2 or payload.get("tier") != "tier_1" or any(s.get("extraction_status") != "verified" for s in sources):
            payload["status"] = "potential_discrepancy"
    return db.op.save_finding(payload, sources)


def _parse_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    if isinstance(value, str):
        match = _NUM_RE.search(value.replace(",", ""))
        if match:
            num = float(match.group(0))
            return num if math.isfinite(num) else None
    return None


def _parse_chainage_m(value: Any) -> float | None:
    if isinstance(value, str):
        plus = _CHAINAGE_PLUS_RE.search(value)
        if plus:
            km_part = float(plus.group(1))
            m_part = float(plus.group(2))
            total = km_part * 1000.0 + m_part
            return total if math.isfinite(total) and total >= 0 else None
    num = _parse_float(value)
    if num is None or num < 0:
        return None
    return num


def _curve_entry_to_row(file_id: str, entry: dict[str, Any]) -> dict[str, Any] | None:
    fields = entry.get("fields") or {}
    radius_m: float | None = None
    speed_kmph: float | None = None
    chainage_m: float | None = None
    for key, val in fields.items():
        low = str(key).lower()
        if "radius" in low and radius_m is None:
            parsed = _parse_float(val)
            if parsed is not None and parsed >= 0:
                radius_m = parsed
        elif "speed" in low and speed_kmph is None:
            parsed = _parse_float(val)
            if parsed is not None and parsed >= 0:
                speed_kmph = parsed
        elif "chainage" in low and chainage_m is None:
            chainage_m = _parse_chainage_m(val)

    if radius_m is None and speed_kmph is None:
        return None

    units: dict[str, str] = {}
    if chainage_m is not None:
        units["chainage"] = "m"
    if radius_m is not None:
        units["radius_m"] = "m"
    if speed_kmph is not None:
        units["design_speed_kmph"] = "km/h"

    curve_kind = entry.get("curve_category")
    curve_type = curve_kind if curve_kind in ("HCR", "VCR") else "HCR"
    sheet = entry.get("sheet_name", "Curve")
    row_num = entry.get("row", 0)
    return {
        "file_id": file_id,
        "curve_type": curve_type,
        "chainage": chainage_m,
        "radius_m": radius_m,
        "design_speed_kmph": speed_kmph,
        "source_locator": f"{sheet} row {row_num}",
        "raw": entry,
        "units": units,
        "chainage_basis": entry.get("chainage_basis") or "Unknown",
        "alignment_id": None,
        "revision": None,
        "extraction_status": "verified",
    }


def _existing_cost_error_cells(db: Any, run_id: str, file_id: str) -> set[tuple[str, str]]:
    """Collect (sheet_name, cell_ref) error coordinates already tracked in cost_rows to prevent duplicates."""
    seen: set[tuple[str, str]] = set()
    rows = [r for r in db.analytical.list_rows(run_id, "cost_rows") if r["file_id"] == file_id]
    for row in rows:
        sheet = row.get("sheet_name") or ""
        try:
            raw = json.loads(row.get("raw_json") or "{}")
        except Exception:
            raw = {}
        if row.get("formula_status") in _EXCEL_ERRORS and row.get("row_ref"):
            seen.add((sheet, str(row["row_ref"])))
        for err in raw.get("cached_errors") or []:
            if isinstance(err, dict) and err.get("cell"):
                seen.add((sheet, str(err["cell"])))
    return seen


def _cross_check_pptx_vs_kmz(
    db: Any,
    run_id: str,
    pptx_lengths: list[dict[str, Any]],
    kmz_summary: dict[str, Any] | None,
    counts: Any,
) -> None:
    if not pptx_lengths or not kmz_summary or (kmz_summary.get("total_length_km") or 0) <= 0:
        return
    kmz_km = float(kmz_summary["total_length_km"])
    kmz_fid = kmz_summary["file_id"]
    kmz_name = kmz_summary["file_name"]
    for item in pptx_lengths:
        pptx_km = float(item["value_km"])
        delta_km = abs(pptx_km - kmz_km)
        if delta_km <= 0.25:
            continue
        finding = {
            "run_id": run_id,
            "domain": "geometry",
            "severity": "major",
            "tier": "tier_1",
            "status": "confirmed_document_difference",
            "title": f"Presentation length ({pptx_km:.3f} km) differs from KMZ centerline ({kmz_km:.3f} km)",
            "description": (
                f"Slide {item['slide_number']} reports {item['raw']} while merged KMZ alignment "
                f"'{kmz_name}' measures {kmz_km:.3f} km (delta {delta_km:.3f} km)."
            ),
            "rule_or_method": "nh753b_pptx_vs_kmz_length_v1",
            "applicability_assumptions": "KMZ LineString geodesic horizontal centerline compared against non-chainage PPTX project length.",
            "suggested_action": "Reconcile executive presentation length figure against verified KMZ alignment centerline.",
            "extraction_status": "verified",
            "confidence": 0.96,
        }
        sources = [
            {
                "file_id": item["file_id"],
                "source_label": "source_a",
                "source_role": "source_a",
                "sort_order": 0,
                "slide_number": item["slide_number"],
                "source_locator": item["source_locator"],
                "extracted_value": item["raw"],
                "extraction_status": "verified",
            },
            {
                "file_id": kmz_fid,
                "source_label": "source_b",
                "source_role": "source_b",
                "sort_order": 1,
                "feature_id": "alignment_centerline",
                "source_locator": f"{kmz_name}: merged centerline ({kmz_summary['merged_segment_count']} segments)",
                "extracted_value": f"{kmz_km:.3f} km",
                "extraction_status": "verified",
            },
        ]
        if persist_scanner_finding(db, {**finding, "sources": sources}, fallback_file_id=item["file_id"]):
            counts["hygiene_findings_created"] += 1
        break


def run_hygiene_and_domain_scanners(
    db: Any,
    run_id: str,
    manifest: dict[str, dict[str, Any]],
    valid_ids: set[str],
    standard_ids: set[str],
    pdf_texts_by_file: dict[str, dict[int, str]],
    warnings: Any,
    counts: Any,
    *,
    max_findings_budget: int,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Run PDF metadata leaks, PPTX hygiene, workbook audit, KMZ linemerge, and completeness checks."""
    summary: dict[str, Any] = {
        "completeness_items": 0,
        "blank_appendices": [],
        "recap_summaries": {},
        "kmz_alignments": [],
    }
    created = 0

    def _save_many(records: list[dict[str, Any]], anchor_fid: str) -> None:
        nonlocal created
        for rec in records:
            if created >= max_findings_budget:
                counts["hygiene_findings_deferred"] += 1
                warnings("Hygiene finding budget reached; remaining alerts deferred")
                continue
            fid_out = persist_scanner_finding(db, rec, fallback_file_id=anchor_fid)
            if fid_out:
                created += 1
                counts["hygiene_findings_created"] += 1

    pptx_lengths: list[dict[str, Any]] = []
    all_cost_figures: list[dict[str, Any]] = []
    parsed_schedule_groups: list[list[dict[str, Any]]] = []
    corridor_length_entries: list[dict[str, Any]] = []
    structure_count_entries: list[dict[str, Any]] = []
    pavement_entries: list[dict[str, Any]] = []
    primary_kmz: dict[str, Any] | None = None
    soffice_available = bool(shutil.which("soffice") or shutil.which("libreoffice"))
    seen_hygiene_hashes: set[str] = set()
    unique_fids: list[str] = []

    for fid in sorted(valid_ids - standard_ids):
        info = manifest[fid]
        file_sha = str(info.get("sha256") or "").strip().lower()
        if file_sha:
            if file_sha in seen_hygiene_hashes:
                counts["duplicate_files_skipped"] += 1
                continue
            seen_hygiene_hashes.add(file_sha)
        unique_fids.append(fid)

    for fid in unique_fids:
        info = manifest[fid]
        fname = Path(info["relative_path"]).name
        ext = Path(info["relative_path"]).suffix.lower()
        if progress_cb is not None:
            progress_cb("intake", fname)
        try:
            _, data = verified_bytes(db, run_id, fid)
        except Exception:
            warnings("A verified document could not be re-read for hygiene scan")
            continue

        if ext == ".pdf":
            pdf_res = scan_pdf_metadata_leaks(data, fname, run_id=run_id, file_id=fid)
            counts["pdf_leaks"] += len(pdf_res["leaks"])
            _save_many(pdf_res["findings"], fid)
            pages_map = pdf_texts_by_file.get(fid) or pdf_texts_by_file.get(fname)
            if pages_map:
                all_cost_figures.extend(
                    extract_dpr_cost_figures(pages_map, fname, file_id=fid)
                )
                head_blob = "\n".join(pages_map[p] for p in sorted(pages_map)[:2]).lower()
                if "schedule b" in head_blob or "schedule_b" in fname.lower() or "schedule-b" in fname.lower():
                    sched_parsed = parse_schedule_b_pdf_pages(pages_map, fname, file_id=fid)
                elif "schedule a" in head_blob or "schedule_a" in fname.lower() or "schedule-a" in fname.lower():
                    sched_parsed = parse_schedule_a_pdf_pages(pages_map, fname, file_id=fid)
                else:
                    sched_parsed = parse_tcs_pdf_pages(pages_map, fname, file_id=fid)
                if sched_parsed.get("schedule_rows"):
                    parsed_schedule_groups.append(sched_parsed["schedule_rows"])
                    design_len = summarize_schedule_design_length(
                        sched_parsed["schedule_rows"], file_name=fname, file_id=fid
                    )
                    if design_len:
                        corridor_length_entries.append(design_len)
                corridor_length_entries.extend(
                    extract_dpr_corridor_lengths(pages_map, fname, file_id=fid)
                )
                structure_count_entries.extend(
                    extract_dpr_structure_counts(pages_map, fname, file_id=fid)
                )
                pavement_entries.extend(
                    extract_pavement_traffic_summary(pages_map, fname, file_id=fid)
                )

        elif ext in (".pptx", ".ppt"):
            try:
                ppt_res = scan_pptx_deck(data, fname, run_id=run_id, file_id=fid)
            except Exception:
                warnings("Presentation hygiene scan failed; inspect PPTX manually")
                continue
            counts["pptx_leaks"] += len(ppt_res["leaks"])
            for entry in ppt_res["reported_lengths_km"]:
                pptx_lengths.append({**entry, "file_id": fid})
            all_cost_figures.extend(ppt_res.get("cost_figures") or [])
            try:
                structure_count_entries.extend(extract_pptx_structure_counts(data, fname, file_id=fid))
            except Exception:
                pass
            _save_many(ppt_res["findings"], fid)

        elif ext == ".xlsx":
            try:
                wb_res = scan_workbook_hygiene(
                    data, fname, libreoffice_recalc=soffice_available, run_id=run_id, file_id=fid
                )
            except Exception:
                warnings("Workbook hygiene scan failed; inspect XLSX manually")
                continue
            summary.setdefault("libreoffice_recalc", {})[fname] = wb_res["recalc_status"]
            if wb_res["recalc_status"] != "recalculated":
                warnings(
                    f"LibreOffice recalculation not available/completed ({wb_res['recalc_status']}); "
                    "cached Excel values should not be assumed fresh"
                )
            counts["workbook_leaks"] += len(wb_res["leaks"])
            counts["workbook_errors_scanned"] += len(wb_res["errors"])
            existing_cost_errors = _existing_cost_error_cells(db, run_id, fid)
            filtered_findings: list[dict[str, Any]] = []
            for rec in wb_res["findings"]:
                rf = rec.get("finding") if isinstance(rec.get("finding"), dict) else rec
                if rf.get("rule_or_method") == "nh753b_workbook_error_audit_v1":
                    src0 = (rec.get("sources") or [{}])[0]
                    if (src0.get("sheet_name") or "", src0.get("cell_ref") or "") in existing_cost_errors:
                        continue
                filtered_findings.append(rec)
            _save_many(filtered_findings, fid)

            if wb_res["recap_summaries"]:
                summary["recap_summaries"][fname] = wb_res["recap_summaries"]
            all_cost_figures.extend(wb_res.get("cost_figures") or [])

            curve_entries = (wb_res.get("curve_reports") or {}).get("entries") or []
            curve_rows = [
                row
                for entry in curve_entries
                for row in [_curve_entry_to_row(fid, entry)]
                if row is not None
            ]
            if curve_rows:
                db.analytical.save_rows(run_id, "curve_rows", curve_rows)
                counts["curve_rows_persisted"] += len(curve_rows)

        elif ext in (".kmz", ".kml"):
            try:
                kmz_res = parse_kmz_alignment(data, file_name=fname, run_id=run_id, file_id=fid)
            except Exception:
                warnings("KMZ/KML alignment scan failed; inspect GIS package manually")
                continue
            _save_many(kmz_res["findings"], fid)
            kmz_record = {
                "file_id": fid,
                "feature_id": "alignment_centerline",
                "geometry_type": "LineString" if kmz_res["is_contiguous"] else "MultiLineString",
                "length_m": round(float(kmz_res["total_length_m"]), 3),
                "start_coord": None,
                "end_coord": None,
                "source_locator": f"{fname}: merged alignment centerline",
                "properties": {
                    "folders": kmz_res["folders"],
                    "raw_linestring_count": kmz_res["raw_linestring_count"],
                    "merged_segment_count": kmz_res["merged_segment_count"],
                    "chainage_min": kmz_res["chainage_min"],
                    "chainage_max": kmz_res["chainage_max"],
                },
                "raw": {
                    "total_length_km": round(float(kmz_res["total_length_km"]), 4),
                    "is_contiguous": kmz_res["is_contiguous"],
                },
                "units": {"length_m": "m"},
                "extraction_status": "verified" if kmz_res["raw_linestring_count"] > 0 else "uncertain",
            }
            db.analytical.save_rows(run_id, "kmz_features", [kmz_record])
            counts["kmz_features_persisted"] += 1
            kmz_summary = {"file_id": fid, **kmz_res}
            summary["kmz_alignments"].append(
                {
                    "file_id": fid,
                    "file_name": fname,
                    "total_length_km": round(float(kmz_res["total_length_km"]), 4),
                    "merged_segment_count": kmz_res["merged_segment_count"],
                    "is_contiguous": kmz_res["is_contiguous"],
                }
            )
            if primary_kmz is None:
                primary_kmz = kmz_summary

    if progress_cb is not None:
        progress_cb("engineering", "Cross-Doc RECAP / Schedule / Structure / KMZ checks")
    _cross_check_pptx_vs_kmz(db, run_id, pptx_lengths, primary_kmz, counts)

    if all_cost_figures:
        cost_rec = reconcile_cost_figures(all_cost_figures, run_id=run_id)
        summary["cost_reconciliation"] = {
            "extracted_figures": len(all_cost_figures),
            "comparisons": len(cost_rec["comparisons"]),
            "findings": len(cost_rec["findings"]),
        }
        anchor_cost_fid = str(all_cost_figures[0].get("file_id") or sorted(manifest)[0])
        _save_many(cost_rec["findings"], anchor_cost_fid)

    if len(parsed_schedule_groups) >= 2:
        for i in range(len(parsed_schedule_groups)):
            for j in range(i + 1, len(parsed_schedule_groups)):
                compat = check_chainage_compatibility(
                    parsed_schedule_groups[i],
                    parsed_schedule_groups[j],
                    run_id=run_id,
                )
                if compat["findings"]:
                    anchor_sched_fid = str(parsed_schedule_groups[i][0]["file_id"])
                    _save_many(compat["findings"], anchor_sched_fid)

    if primary_kmz and corridor_length_entries:
        len_rec = reconcile_alignment_lengths(primary_kmz, corridor_length_entries, run_id=run_id)
        summary["alignment_length_reconciliation"] = len(len_rec["comparisons"])
        if len_rec["findings"]:
            _save_many(len_rec["findings"], str(primary_kmz["file_id"]))

    if pptx_lengths:
        s36_39 = check_pptx_slide_36_vs_39_length(pptx_lengths, run_id=run_id)
        if s36_39["findings"]:
            _save_many(s36_39["findings"], str(pptx_lengths[0]["file_id"]))

    if structure_count_entries:
        str_rec = reconcile_structure_counts(structure_count_entries, run_id=run_id)
        summary["structure_count_reconciliation"] = len(str_rec["comparisons"])
        if str_rec["findings"]:
            _save_many(str_rec["findings"], str(structure_count_entries[0]["file_id"]))

    if pavement_entries:
        pav_rec = reconcile_pavement_traffic(pavement_entries, run_id=run_id)
        summary["pavement_traffic_reconciliation"] = len(pav_rec["comparisons"])
        if pav_rec["findings"]:
            _save_many(pav_rec["findings"], str(pavement_entries[0]["file_id"]))

    unique_comp_hashes: set[str] = set()
    files_list: list[dict[str, str]] = []
    comp_pdf_texts: dict[str, Any] = {}
    for fid in sorted(manifest):
        file_sha = str(manifest[fid].get("sha256") or "").strip().lower()
        if file_sha:
            if file_sha in unique_comp_hashes:
                continue
            unique_comp_hashes.add(file_sha)
        fname = Path(manifest[fid]["relative_path"]).name
        files_list.append({"file_id": fid, "file_name": fname})
        if fname in pdf_texts_by_file:
            comp_pdf_texts[fname] = pdf_texts_by_file[fname]
        elif fid in pdf_texts_by_file:
            comp_pdf_texts[fid] = pdf_texts_by_file[fid]
    comp = check_completeness_package(files_list, comp_pdf_texts, run_id=run_id)
    deduped_items: dict[tuple[str, str], dict[str, Any]] = {}
    for item in comp["completeness_items"]:
        key = (item["category"], item["required_document"])
        if key not in deduped_items:
            deduped_items[key] = item
    if deduped_items:
        db.op.save_completeness_items(run_id, list(deduped_items.values()))
        summary["completeness_items"] = len(deduped_items)
    summary["blank_appendices"] = comp["blank_appendices"]
    counts["blank_appendices"] += len(comp["blank_appendices"])
    counts["missing_categories"] += len(comp["missing_categories"])

    anchor_fid = sorted(manifest)[0]
    _save_many(comp["findings"], anchor_fid)
    return summary


def run_cad_cropbox_and_vlm(
    db: Any,
    run_id: str,
    manifest: dict[str, dict[str, Any]],
    valid_ids: set[str],
    standard_ids: set[str],
    vlm_client: Any,
    max_vlm_pages: int,
    warnings: Any,
    counts: Any,
    cad_depth: str = "standard",
    progress_cb: Any = None,
) -> list[dict[str, Any]]:
    """Inspect vector/raster PDFs using CropBox clipping and run bounded sequential VLM extraction on flagged pages."""
    cad_results: list[dict[str, Any]] = []
    client = vlm_client or LocalOllamaVLMClient()
    vlm_budget_left = max(0, int(max_vlm_pages))
    if vlm_budget_left == 0:
        warnings("CAD/VLM scan skipped (max_vlm_pages=0)")
        return cad_results
    cropper = EvidenceCropper(db)
    vlm_unavailable_warned = False
    seen_cad_hashes: set[str] = set()

    for fid in sorted(valid_ids - standard_ids):
        if vlm_budget_left <= 0:
            warnings("VLM page budget reached; remaining drawing PDFs deferred")
            break
        info = manifest[fid]
        fname = Path(info["relative_path"]).name
        if Path(info["relative_path"]).suffix.lower() != ".pdf":
            continue
        file_sha = str(info.get("sha256") or "").strip().lower()
        if file_sha:
            if file_sha in seen_cad_hashes:
                continue
            seen_cad_hashes.add(file_sha)
        if progress_cb is not None:
            progress_cb("cad_vlm", f"{fname} (scanning drawing pages)")
        try:
            _, data = verified_bytes(db, run_id, fid)
            scan = detect_mirrored_or_raster_pages(
                data,
                max_pages=None
                if (cad_depth == "exhaustive" or len(data) <= 50 * 1024 * 1024)
                else min(4, max(1, vlm_budget_left)),
            )
        except Exception:
            warnings("CAD/PDF inspection skipped on unreadable file")
            continue

        counts["cad_pages_scanned"] += int(scan.get("scanned_pages", scan["total_pages"]))
        counts["cad_flagged_pages"] += len(scan["flagged_pages"])

        pages_by_no = {int(p["page_no"]): p for p in scan["pages"]}
        clipped_sample: list[dict[str, Any]] = []
        for p_entry in scan["pages"][:10]:
            counts["cad_cropbox_discarded_chars"] += int(p_entry.get("discarded_chars", 0))
            clipped_sample.append(
                {
                    "page_no": int(p_entry["page_no"]),
                    "chars": int(p_entry["chars"]),
                    "discarded_chars": int(p_entry["discarded_chars"]),
                    "rotate": int(p_entry["rotate"]),
                    "needs_vlm": bool(p_entry["needs_vlm"]),
                }
            )

        flagged_outputs: list[dict[str, Any]] = []
        for pno_raw in scan["flagged_pages"]:
            pno = int(pno_raw)
            page_meta = pages_by_no.get(pno, {})
            reasons = page_meta.get("reasons") or ["flagged_cad_page"]
            reason_label = ",".join(str(r) for r in reasons)
            if vlm_budget_left <= 0:
                counts["vlm_pages_deferred"] += 1
                warnings("VLM page budget reached; remaining flagged drawing pages deferred")
                continue

            vlm_budget_left -= 1
            if progress_cb is not None:
                progress_cb("cad_vlm", f"{fname} (page {pno})")
            crop_rel: str | None = None
            crop_bytes: bytes | None = None
            try:
                crop_meta = cropper.crop_pdf_region(
                    run_id,
                    fid,
                    page=pno,
                    bbox=[0.0, 0.0, 1.0, 1.0],
                    coord_space="normalized",
                    scale=1.5,
                    source_label="cad_vlm",
                    record_extraction=False,
                )
                crop_rel = crop_meta["evidence_relative_path"]
                crop_bytes = path_in(db.op.run_root(run_id), crop_rel, exists=True).read_bytes()
            except Exception:
                crop_rel = None

            if crop_bytes is None:
                counts["vlm_pages_deferred"] += 1
                warnings("Could not render flagged drawing crop; verify PDF page locally")
                continue

            vlm_resp = client.extract_crop_text(crop_bytes)
            if vlm_resp.get("status") == "ok":
                counts["vlm_pages_processed"] += 1
                extracted_text = str(vlm_resp.get("response") or "").strip()[:350]
                finding_status = "needs_review"
                ext_status = "ocr_verified"
                title = f"VLM-assisted inspection of {reason_label} drawing page {pno} ({fname})"
                desc = (
                    f"Page {pno} of {fname} triggered flag(s) '{reason_label}' "
                    f"(visible_chars={page_meta.get('chars', 0)}, rotate={page_meta.get('rotate', 0)}). "
                    f"Offline VLM ({vlm_resp.get('model')}) extracted text for officer confirmation."
                )
            else:
                counts["vlm_pages_deferred"] += 1
                if not vlm_unavailable_warned:
                    warnings("Local Ollama VLM unavailable; raster/mirrored drawing crops queued for visual review")
                    vlm_unavailable_warned = True
                extracted_text = f"Queued visual crop ({reason_label})"
                finding_status = "needs_review"
                ext_status = "uncertain"
                title = f"Visual drawing page {pno} requires manual / offline VLM verification ({fname})"
                desc = (
                    f"Page {pno} of {fname} triggered '{reason_label}', cropped to {crop_rel}; "
                    f"local Ollama VLM unavailable ({vlm_resp.get('error', 'unreachable')})."
                )

            finding = {
                "run_id": run_id,
                "domain": "drawing_visual",
                "severity": "advisory",
                "tier": "tier_2",
                "status": finding_status,
                "title": title,
                "description": desc,
                "rule_or_method": f"cad_vlm_cropbox_{reasons[0]}_v1",
                "applicability_assumptions": "Sequential local Qwen2.5-VL crop reading on flagged mirrored/raster pages; officer verification required.",
                "suggested_action": "Inspect the PNG crop on Tab 3 (Visual Verification Cards) and verify or edit extracted values.",
                "extraction_status": ext_status,
                "confidence": 0.75 if vlm_resp.get("status") == "ok" else 0.0,
            }
            source = {
                "file_id": fid,
                "source_label": "source_a",
                "source_role": "source_a",
                "sort_order": 0,
                "page_number": pno,
                "source_locator": f"{fname}: page {pno} (CropBox visual card)",
                "extracted_value": extracted_text,
                "evidence_relative_path": crop_rel,
                "extraction_status": "unverified" if ext_status != "verified" else "verified",
            }
            finding_id = persist_scanner_finding(db, {**finding, "sources": [source]}, fallback_file_id=fid)
            if progress_cb is not None:
                progress_cb("cad_vlm", f"{fname} (page {pno} done)")
            flagged_outputs.append(
                {
                    "page": pno,
                    "reasons": reasons,
                    "vlm_status": vlm_resp.get("status"),
                    "evidence_crop_path": crop_rel,
                    "finding_id": finding_id,
                }
            )

        cad_results.append(
            {
                "file_id": fid,
                "file_name": fname,
                "total_pages": scan["total_pages"],
                "clipped_sample": clipped_sample,
                "flagged_pages": flagged_outputs,
            }
        )

    return cad_results


def execute_digit_revalidation(
    db: Any,
    run_id: str,
    decision_id: str,
    actor_id: str,
) -> dict[str, Any]:
    """Re-evaluate an officer-edited visual/tabular digit and resolve the revalidation queue item."""
    with db.lock:
        db.get_run(run_id)
        queue_rows = [r for r in db.list_revalidation(run_id) if r["decision_id"] == decision_id]
        if not queue_rows:
            raise ValueError("Revalidation item not found in requested run")
        queue_row = queue_rows[0]
        if queue_row["status"] == "completed":
            return queue_row

        orig_finding_rows = db.op.rows(
            "SELECT * FROM findings WHERE run_id=? AND finding_id=?",
            (run_id, queue_row["finding_id"]),
        )
        if not orig_finding_rows:
            raise ValueError("Original finding missing for revalidation")
        orig = orig_finding_rows[0]
        edited_val = str(queue_row.get("edited_value") or "").strip()
        if not edited_val:
            raise ValueError("Revalidation requires non-empty edited_value")

        db.set_revalidation_status(
            run_id,
            decision_id,
            "running",
            note=f"Executed by {actor_id}",
        )
        try:
            src_rows = db.op.rows(
                "SELECT * FROM finding_sources WHERE run_id=? AND finding_id=? ORDER BY sort_order, source_label",
                (run_id, orig["finding_id"]),
            )
            sources: list[dict[str, Any]] = []
            for idx, src in enumerate(src_rows):
                clean = {k: v for k, v in src.items() if k in _SOURCE_FIELDS and v is not None}
                clean["source_label"] = clean.get("source_label") or f"source_{idx + 1}"
                if idx == 0:
                    clean["extracted_value"] = edited_val
                    clean["extraction_status"] = "verified"
                else:
                    clean["extraction_status"] = (
                        clean["extraction_status"]
                        if clean.get("extraction_status") in ("verified", "unverified", "uncertain")
                        else "unverified"
                    )
                sources.append(clean)

            status = "needs_review"
            severity = orig["severity"]
            req_id = orig.get("requirement_id")
            clause_ref = orig.get("code_clause_ref")
            num_edited = _parse_float(edited_val)
            desc = (
                f"Officer ({actor_id}) edited extracted value to '{edited_val}' for {orig['finding_id']} "
                f"(replaces '{orig.get('title')}')."
            )

            if req_id and num_edited is not None:
                req_rows = db.op.rows(
                    "SELECT * FROM requirements WHERE run_id=? AND requirement_id=?",
                    (run_id, req_id),
                )
                if req_rows and req_rows[0]["verification_status"] == "verified" and req_rows[0]["applicability"] == "applicable":
                    cfg = json.loads(req_rows[0]["rule_logic_json"])
                    op = cfg.get("operator")
                    lo = cfg.get("minimum")
                    hi = cfg.get("maximum")
                    passed = (
                        (op == "min" and lo is not None and num_edited >= float(lo))
                        or (op == "max" and hi is not None and num_edited <= float(hi))
                        or (op == "range" and lo is not None and hi is not None and float(lo) <= num_edited <= float(hi))
                    )
                    status = "no_issue_detected" if passed else "potential_discrepancy"
                    severity = "advisory" if passed else orig["severity"]
                    desc += f" Deterministic re-check against {req_rows[0]['clause_ref']}: {'within limit' if passed else 'exceeds threshold'}."

            new_finding = {
                "run_id": run_id,
                "domain": orig["domain"],
                "severity": severity,
                "tier": orig["tier"] if orig["tier"] in ("tier_1", "tier_2", "tier_3") else "tier_2",
                "status": status,
                "title": f"Revalidated after officer digit edit ({edited_val}): {orig['title']}",
                "description": desc,
                "code_clause_ref": clause_ref if req_id else None,
                "requirement_id": req_id,
                "confidence": 1.0,
                "rule_or_method": f"officer_edit_revalidation_v1:{orig['finding_id']}:{decision_id[:8]}",
                "suggested_action": "Confirm the revalidated result or add an explanatory officer note.",
                "applicability_assumptions": f"Based on officer-verified digit edit decision {decision_id}.",
                "extraction_status": "verified",
            }
            new_fid = persist_scanner_finding(db, {**new_finding, "sources": sources})
            if not new_fid:
                raise ValueError("Could not persist revalidated finding")
            db.set_revalidation_status(
                run_id,
                decision_id,
                "completed",
                result_finding_id=new_fid,
                note=f"Revalidated into {new_fid} by {actor_id}",
            )
            return next(
                row for row in db.list_revalidation(run_id) if row["decision_id"] == decision_id
            )
        except Exception as exc:
            try:
                db.set_revalidation_status(run_id, decision_id, "failed", note=str(exc)[:200])
            except Exception:
                pass
            raise
