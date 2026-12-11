"""Phase 4 deterministic engineering checks: alignment lengths, structure counts, and pavement/traffic summaries.

Lightweight, CPU-only, zero LLM/OCR/GPU dependencies. Preserves Finding/Source schema contracts.
"""
from __future__ import annotations

import io
import math
import re
from typing import Any

from pptx import Presentation

from .nh753b_hygiene import (
    CHAINAGE_PREFIX_RE,
    LENGTH_KM_RE,
    _build_finding_record,
    _build_source,
    _iter_pptx_shape_texts,
    _normalize_chainage_basis,
    _normalize_pdf_pages,
    _snippet,
)

# ---------------------------------------------------------------------------
# 1. Alignment & Corridor Length Extraction & Reconciliation
# ---------------------------------------------------------------------------

_CORRIDOR_LENGTH_CTX_RE = re.compile(
    r"(?:total\s+(?:project|corridor|alignment|design|highway|road)\s+length|"
    r"length\s+of\s+(?:the\s+)?(?:project|corridor|alignment|highway|road)|"
    r"project\s+length|corridor\s+length|design\s+length)",
    re.IGNORECASE,
)


def extract_dpr_corridor_lengths(
    pdf_pages: str | list[str] | tuple[str, ...] | dict[int, str],
    file_name: str,
    *,
    file_id: str | None = None,
) -> list[dict[str, Any]]:
    """Extract explicitly labeled corridor/project lengths from Draft DPR PDF pages."""
    fid = file_id or file_name
    results: list[dict[str, Any]] = []
    for page_no, page_text in _normalize_pdf_pages(pdf_pages):
        for line in page_text.splitlines():
            clean = " ".join(line.split())
            if not clean or not _CORRIDOR_LENGTH_CTX_RE.search(clean):
                continue
            basis = _normalize_chainage_basis(clean)
            for m in LENGTH_KM_RE.finditer(clean):
                prefix = clean[max(0, m.start() - 25) : m.start()]
                if CHAINAGE_PREFIX_RE.search(prefix):
                    continue
                val_km = float(m.group(1))
                if not math.isfinite(val_km) or val_km <= 0:
                    continue
                results.append(
                    {
                        "file_id": fid,
                        "file_name": file_name,
                        "source_type": "dpr_pdf",
                        "page_number": page_no,
                        "source_locator": f"{file_name}: page {page_no or 1}",
                        "value_km": round(val_km, 4),
                        "raw": m.group(0),
                        "unit": "km",
                        "chainage_basis": basis,
                        "extraction_status": "verified",
                        "context": _snippet(clean, m.start(), m.end()),
                    }
                )
    return results


def summarize_schedule_design_length(
    schedule_rows: list[dict[str, Any]],
    *,
    file_name: str,
    file_id: str,
) -> dict[str, Any] | None:
    """Compute total Design-basis length from verified, non-overlapping schedule rows."""
    design_intervals: set[tuple[float, float]] = set()
    total_m = 0.0
    sample_loc: str | None = None
    for r in schedule_rows:
        if r.get("extraction_status") != "verified":
            continue
        if r.get("chainage_basis") != "Design":
            continue
        cs = r.get("chainage_start")
        ce = r.get("chainage_end")
        lm = r.get("length_m")
        if cs is not None and ce is not None and ce > cs:
            key = (float(cs), float(ce))
            if key in design_intervals:
                continue
            design_intervals.add(key)
            total_m += float(lm) if lm is not None else (float(ce) - float(cs))
            if sample_loc is None:
                sample_loc = r.get("source_locator")
        elif lm is not None and float(lm) > 0:
            total_m += float(lm)
            if sample_loc is None:
                sample_loc = r.get("source_locator")
    if total_m <= 0 or not sample_loc:
        return None
    return {
        "file_id": file_id,
        "file_name": file_name,
        "source_type": "schedule_design",
        "source_locator": sample_loc,
        "value_km": round(total_m / 1000.0, 4),
        "raw": f"{total_m / 1000.0:.3f} km",
        "unit": "km",
        "chainage_basis": "Design",
        "extraction_status": "verified",
    }


def reconcile_alignment_lengths(
    kmz_summary: dict[str, Any] | None,
    length_entries: list[dict[str, Any]],
    *,
    run_id: str = "offline",
    tolerance_km: float = 0.25,
) -> dict[str, Any]:
    """Compare KMZ alignment length against Schedule B design length and Draft DPR stated lengths."""
    if tolerance_km < 0:
        raise ValueError("tolerance_km must be nonnegative")

    findings: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []

    if not kmz_summary or (kmz_summary.get("total_length_km") or 0) <= 0 or kmz_summary.get("raw_linestring_count", 0) <= 0:
        return {"comparisons": comparisons, "findings": findings}

    kmz_km = float(kmz_summary["total_length_km"])
    kmz_fid = str(kmz_summary["file_id"])
    kmz_name = str(kmz_summary["file_name"])
    kmz_loc = f"{kmz_name}: merged centerline ({kmz_summary.get('merged_segment_count', 1)} segments)"

    for entry in length_entries:
        if entry.get("file_id") == kmz_fid or not entry.get("source_locator"):
            continue
        # Never compare Existing alignment length against proposed/design KMZ without mapping.
        if entry.get("chainage_basis") == "Existing":
            comparisons.append(
                {
                    "status": "not_evaluated",
                    "reason": "existing_basis_not_compared_to_proposed_kmz",
                    "source_locator": entry["source_locator"],
                }
            )
            continue

        val_km = entry.get("value_km")
        if val_km is None or not math.isfinite(float(val_km)):
            continue
        delta_km = round(abs(float(val_km) - kmz_km), 4)
        if delta_km <= tolerance_km:
            comparisons.append(
                {
                    "status": "match",
                    "delta_km": delta_km,
                    "kmz_km": round(kmz_km, 4),
                    "other_km": float(val_km),
                    "source_locator": entry["source_locator"],
                }
            )
            continue

        both_verified = entry.get("extraction_status") == "verified"
        status = "confirmed_document_difference" if both_verified else "needs_review"
        severity = "major" if both_verified else "minor"

        src_a = _build_source(
            file_id=str(entry["file_id"]),
            source_label="source_a",
            source_role="source_a",
            sort_order=0,
            page_number=entry.get("page_number"),
            source_locator=str(entry["source_locator"]),
            extracted_value=str(entry.get("raw") or f"{val_km:.3f} km"),
            extraction_status="verified" if both_verified else "uncertain",
        )
        src_b = _build_source(
            file_id=kmz_fid,
            source_label="source_b",
            source_role="source_b",
            sort_order=1,
            feature_id="alignment_centerline",
            source_locator=kmz_loc,
            extracted_value=f"{kmz_km:.3f} km",
            extraction_status="verified",
        )
        comparisons.append(
            {
                "status": status,
                "delta_km": delta_km,
                "kmz_km": round(kmz_km, 4),
                "other_km": float(val_km),
                "source_locator": entry["source_locator"],
            }
        )
        findings.append(
            _build_finding_record(
                run_id=run_id,
                domain="geometry",
                severity=severity,
                status=status,
                title=f"Corridor length ({float(val_km):.3f} km) differs from KMZ alignment ({kmz_km:.3f} km)",
                description=(
                    f"{entry['source_locator']} reports {float(val_km):.3f} km while merged KMZ "
                    f"'{kmz_name}' measures {kmz_km:.3f} km (delta {delta_km:.3f} km, tolerance {tolerance_km:.3f} km)."
                ),
                rule_or_method="nh753b_alignment_length_reconciliation_v1",
                sources=[src_a, src_b],
                confidence=0.95 if both_verified else 0.55,
                extraction_status="verified" if both_verified else "uncertain",
                applicability_assumptions=(
                    "Horizontal geodesic KMZ centerline compared against non-Existing stated corridor/design length."
                ),
                suggested_action="Reconcile corridor/design length against verified KMZ alignment centerline.",
                extra={"delta_km": delta_km},
            )
        )

    return {"comparisons": comparisons, "findings": findings}


def check_pptx_slide_36_vs_39_length(
    pptx_lengths: list[dict[str, Any]],
    *,
    run_id: str = "offline",
    tolerance_km: float = 0.05,
) -> dict[str, Any]:
    """Check PPTX Slide 36 vs Slide 39 length drift only when both slides have verified compatible lengths."""
    s36 = [x for x in pptx_lengths if x.get("slide_number") == 36 and x.get("value_km") is not None]
    s39 = [x for x in pptx_lengths if x.get("slide_number") == 39 and x.get("value_km") is not None]
    if not s36 or not s39:
        return {"status": "not_evaluated", "findings": []}
    a, b = s36[0], s39[0]
    delta_km = round(abs(float(a["value_km"]) - float(b["value_km"])), 4)
    if delta_km <= tolerance_km:
        return {"status": "match", "delta_km": delta_km, "findings": []}

    src_a = _build_source(
        file_id=str(a["file_id"]),
        source_label="source_a",
        source_role="source_a",
        sort_order=0,
        slide_number=36,
        source_locator=str(a["source_locator"]),
        extracted_value=str(a["raw"]),
    )
    src_b = _build_source(
        file_id=str(b["file_id"]),
        source_label="source_b",
        source_role="source_b",
        sort_order=1,
        slide_number=39,
        source_locator=str(b["source_locator"]),
        extracted_value=str(b["raw"]),
    )
    finding = _build_finding_record(
        run_id=run_id,
        domain="geometry",
        severity="major",
        status="confirmed_document_difference",
        title=f"PPTX Slide 36 vs Slide 39 length drift ({a['raw']} vs {b['raw']})",
        description=(
            f"Slide 36 reports {a['raw']} ({a['source_locator']}) while Slide 39 reports {b['raw']} "
            f"({b['source_locator']}); delta = {delta_km:.3f} km."
        ),
        rule_or_method="nh753b_pptx_slide36_vs_39_v1",
        sources=[src_a, src_b],
        suggested_action="Reconcile project length figures between Slide 36 and Slide 39.",
        extra={"delta_km": delta_km},
    )
    return {"status": "confirmed_document_difference", "delta_km": delta_km, "findings": [finding]}


# ---------------------------------------------------------------------------
# 2. Structure & Culvert Count Extraction & Reconciliation
# ---------------------------------------------------------------------------

_STRUCTURE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("major_bridge", re.compile(r"\bmajor\s+bridges?\b", re.IGNORECASE)),
    ("minor_bridge", re.compile(r"\bminor\s+bridges?\b", re.IGNORECASE)),
    ("rob", re.compile(r"\b(?:rob|road\s+over\s+bridges?)\b", re.IGNORECASE)),
    ("rub", re.compile(r"\b(?:rub|road\s+under\s+bridges?)\b", re.IGNORECASE)),
    ("vup", re.compile(r"\b(?:vup|vehicular\s+underpass(?:es)?)\b", re.IGNORECASE)),
    ("lup", re.compile(r"\b(?:lup|light\s+vehicular\s+underpass(?:es)?)\b", re.IGNORECASE)),
    ("flyover", re.compile(r"\bflyovers?\b", re.IGNORECASE)),
    ("box_culvert", re.compile(r"\bbox\s+culverts?\b", re.IGNORECASE)),
    ("pipe_culvert", re.compile(r"\bpipe\s+culverts?\b", re.IGNORECASE)),
    ("culvert", re.compile(r"(?<!box\s)(?<!pipe\s)\bculverts?\b", re.IGNORECASE)),
)
_COUNT_TOKEN_RE = re.compile(r"(?:nos\.?|no\.?|count|qty|quantity|[:=\-])?\s*(\d{1,4})\b", re.IGNORECASE)


def _extract_structure_counts_from_lines(
    lines: list[str],
    *,
    file_id: str,
    file_name: str,
    source_type: str,
    source_locator: str,
    page_number: int | None = None,
    slide_number: int | None = None,
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen_in_block: set[tuple[str, int]] = set()
    for line in lines:
        clean = " ".join(line.split())
        if not clean:
            continue
        for cat, pat in _STRUCTURE_PATTERNS:
            m = pat.search(clean)
            if not m:
                continue
            # Look for count near the structure label (preferring right-hand side, then left-hand side).
            after = clean[m.end() :]
            before = clean[: m.start()]
            num_m = re.search(r"^\s*[:=\-]?\s*(\d{1,4})\b", after) or re.search(r"\b(\d{1,4})\s*(?:nos\.?)?\s*$", before)
            if not num_m:
                continue
            count_val = int(num_m.group(1))
            if (cat, count_val) in seen_in_block:
                continue
            seen_in_block.add((cat, count_val))
            entries.append(
                {
                    "file_id": file_id,
                    "file_name": file_name,
                    "source_type": source_type,
                    "page_number": page_number,
                    "slide_number": slide_number,
                    "source_locator": source_locator,
                    "category": cat,
                    "count": count_val,
                    "extraction_status": "verified",
                    "context": clean,
                }
            )
    return entries


def extract_dpr_structure_counts(
    pdf_pages: str | list[str] | tuple[str, ...] | dict[int, str],
    file_name: str,
    *,
    file_id: str | None = None,
) -> list[dict[str, Any]]:
    """Extract structure and culvert counts by distinct category from Draft DPR PDF pages."""
    fid = file_id or file_name
    results: list[dict[str, Any]] = []
    seen_doc: set[tuple[str, int]] = set()
    for page_no, page_text in _normalize_pdf_pages(pdf_pages):
        loc = f"{file_name}: page {page_no or 1}"
        for item in _extract_structure_counts_from_lines(
            page_text.splitlines(),
            file_id=fid,
            file_name=file_name,
            source_type="dpr_pdf",
            source_locator=loc,
            page_number=page_no,
        ):
            key = (item["category"], item["count"])
            if key not in seen_doc:
                seen_doc.add(key)
                results.append(item)
    return results


def extract_pptx_structure_counts(
    pptx_bytes: bytes,
    file_name: str,
    *,
    file_id: str | None = None,
) -> list[dict[str, Any]]:
    """Extract structure and culvert counts by distinct category from PPTX slides."""
    fid = file_id or file_name
    prs = Presentation(io.BytesIO(pptx_bytes))
    results: list[dict[str, Any]] = []
    seen_doc: set[tuple[str, int]] = set()
    for slide_idx, slide in enumerate(prs.slides, 1):
        for locator, text in _iter_pptx_shape_texts(slide.shapes, file_name, slide_idx):
            for item in _extract_structure_counts_from_lines(
                text.splitlines(),
                file_id=fid,
                file_name=file_name,
                source_type="pptx_slide",
                source_locator=locator,
                slide_number=slide_idx,
            ):
                key = (item["category"], item["count"])
                if key not in seen_doc:
                    seen_doc.add(key)
                    results.append(item)
    return results


def reconcile_structure_counts(
    entries: list[dict[str, Any]],
    *,
    run_id: str = "offline",
) -> dict[str, Any]:
    """Reconcile structure/culvert counts across distinct sources within identical categories only."""
    findings: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()

    for i, left in enumerate(entries):
        for right in entries[i + 1 :]:
            if left.get("file_id") == right.get("file_id"):
                continue
            if left.get("category") != right.get("category"):
                continue
            if not left.get("source_locator") or not right.get("source_locator"):
                continue

            cat = left["category"]
            pair_key = (
                cat,
                min(str(left["source_locator"]), str(right["source_locator"])),
                max(str(left["source_locator"]), str(right["source_locator"])),
            )
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            c_l, c_r = left.get("count"), right.get("count")
            if c_l is None or c_r is None:
                comparisons.append({"category": cat, "status": "not_evaluated", "reason": "missing_count"})
                continue

            if int(c_l) == int(c_r):
                comparisons.append({"category": cat, "status": "match", "count": int(c_l)})
                continue

            both_verified = (
                left.get("extraction_status") == "verified"
                and right.get("extraction_status") == "verified"
            )
            status = "confirmed_document_difference" if both_verified else "needs_review"
            severity = "major" if both_verified else "minor"

            src_a = _build_source(
                file_id=str(left["file_id"]),
                source_label="source_a",
                source_role="source_a",
                sort_order=0,
                page_number=left.get("page_number"),
                slide_number=left.get("slide_number"),
                source_locator=str(left["source_locator"]),
                extracted_value=f"{c_l} {cat}",
                extraction_status="verified" if both_verified else "uncertain",
            )
            src_b = _build_source(
                file_id=str(right["file_id"]),
                source_label="source_b",
                source_role="source_b",
                sort_order=1,
                page_number=right.get("page_number"),
                slide_number=right.get("slide_number"),
                source_locator=str(right["source_locator"]),
                extracted_value=f"{c_r} {cat}",
                extraction_status="verified" if both_verified else "uncertain",
            )
            comparisons.append(
                {
                    "category": cat,
                    "status": status,
                    "left_count": int(c_l),
                    "right_count": int(c_r),
                }
            )
            findings.append(
                _build_finding_record(
                    run_id=run_id,
                    domain="structures",
                    severity=severity,
                    status=status,
                    title=f"Structure count mismatch for {cat}: {c_l} vs {c_r}",
                    description=(
                        f"Category '{cat}' count differs between {left['source_locator']} ({c_l}) "
                        f"and {right['source_locator']} ({c_r})."
                    ),
                    rule_or_method="nh753b_structure_count_reconciliation_v1",
                    sources=[src_a, src_b],
                    confidence=0.95 if both_verified else 0.55,
                    extraction_status="verified" if both_verified else "uncertain",
                    applicability_assumptions=f"Exact category '{cat}' compared across distinct documents.",
                    suggested_action="Reconcile structure inventory tables across DPR, schedules, and presentation.",
                    extra={"category": cat, "left_count": int(c_l), "right_count": int(c_r)},
                )
            )
    return {"comparisons": comparisons, "findings": findings}


# ---------------------------------------------------------------------------
# 3. Pavement & Traffic Summary Extraction & Reconciliation
# ---------------------------------------------------------------------------

_PAVEMENT_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("design_traffic_msa", re.compile(r"(?:design\s+traffic|traffic)\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(msa)\b", re.IGNORECASE), "MSA"),
    ("cbr_percent", re.compile(r"(?:design\s+)?cbr\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(%|percent)?\b", re.IGNORECASE), "%"),
    ("design_speed_kmph", re.compile(r"(?:design\s+speed|ruling\s+speed)\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(km/?h|kmph)\b", re.IGNORECASE), "km/h"),
    ("aadt", re.compile(r"\baadt\b\s*[:=\-]?\s*([\d,]+(?:\.\d+)?)\s*(pcu(?:/day)?|vehicles(?:/day)?|veh/day)?\b", re.IGNORECASE), "vehicles/day"),
    ("gsb_mm", re.compile(r"\bgsb\b\s*(?:thickness)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(mm|cm)\b", re.IGNORECASE), "mm"),
    ("wmm_mm", re.compile(r"\bwmm\b\s*(?:thickness)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(mm|cm)\b", re.IGNORECASE), "mm"),
    ("dbm_mm", re.compile(r"\bdbm\b\s*(?:thickness)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(mm|cm)\b", re.IGNORECASE), "mm"),
    ("bc_mm", re.compile(r"\bbc\b\s*(?:thickness)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(mm|cm)\b", re.IGNORECASE), "mm"),
)


def extract_pavement_traffic_summary(
    pdf_pages: str | list[str] | tuple[str, ...] | dict[int, str],
    file_name: str,
    *,
    file_id: str | None = None,
) -> list[dict[str, Any]]:
    """Extract supported pavement & traffic design parameters with unit normalization."""
    fid = file_id or file_name
    results: list[dict[str, Any]] = []
    for page_no, page_text in _normalize_pdf_pages(pdf_pages):
        for line in page_text.splitlines():
            clean = " ".join(line.split())
            if not clean:
                continue
            for param, pat, norm_unit in _PAVEMENT_PATTERNS:
                m = pat.search(clean)
                if not m:
                    continue
                raw_num = m.group(1).replace(",", "")
                try:
                    val = float(raw_num)
                except ValueError:
                    continue
                if not math.isfinite(val) or val <= 0:
                    continue
                raw_unit = (m.group(2) or "").strip() if m.lastindex and m.lastindex >= 2 else ""

                # Normalize thickness cm -> mm; keep other units explicit.
                norm_val: float | None = val
                status = "verified"
                if norm_unit == "mm":
                    if raw_unit.lower() == "cm":
                        norm_val = round(val * 10.0, 3)
                    elif raw_unit.lower() == "mm":
                        norm_val = round(val, 3)
                    else:
                        norm_val = None
                        status = "uncertain"
                elif param == "aadt" and not raw_unit:
                    status = "uncertain"

                results.append(
                    {
                        "file_id": fid,
                        "file_name": file_name,
                        "page_number": page_no,
                        "source_locator": f"{file_name}: page {page_no or 1}",
                        "parameter": param,
                        "original_value": m.group(1),
                        "original_unit": raw_unit or None,
                        "normalized_value": norm_val,
                        "normalized_unit": norm_unit,
                        "extraction_status": status,
                        "context": clean,
                    }
                )
    return results


def reconcile_pavement_traffic(
    entries: list[dict[str, Any]],
    *,
    run_id: str = "offline",
    tolerance: float = 0.01,
) -> dict[str, Any]:
    """Compare identical pavement/traffic parameters across distinct sources."""
    findings: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()

    for i, left in enumerate(entries):
        for right in entries[i + 1 :]:
            if left.get("file_id") == right.get("file_id"):
                continue
            if left.get("parameter") != right.get("parameter"):
                continue
            if not left.get("source_locator") or not right.get("source_locator"):
                continue

            param = left["parameter"]
            pair_key = (
                param,
                min(str(left["source_locator"]), str(right["source_locator"])),
                max(str(left["source_locator"]), str(right["source_locator"])),
            )
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            vl, vr = left.get("normalized_value"), right.get("normalized_value")
            if vl is None or vr is None:
                comparisons.append({"parameter": param, "status": "not_evaluated", "reason": "missing_or_unnormalized"})
                continue

            delta = round(abs(float(vl) - float(vr)), 4)
            if delta <= tolerance:
                comparisons.append({"parameter": param, "status": "match", "value": float(vl), "unit": left["normalized_unit"]})
                continue

            both_verified = (
                left.get("extraction_status") == "verified"
                and right.get("extraction_status") == "verified"
            )
            status = "confirmed_document_difference" if both_verified else "needs_review"
            severity = "major" if both_verified else "minor"

            src_a = _build_source(
                file_id=str(left["file_id"]),
                source_label="source_a",
                source_role="source_a",
                sort_order=0,
                page_number=left.get("page_number"),
                source_locator=str(left["source_locator"]),
                extracted_value=f"{left['original_value']} {left.get('original_unit') or ''}".strip(),
                extraction_status="verified" if both_verified else "uncertain",
            )
            src_b = _build_source(
                file_id=str(right["file_id"]),
                source_label="source_b",
                source_role="source_b",
                sort_order=1,
                page_number=right.get("page_number"),
                source_locator=str(right["source_locator"]),
                extracted_value=f"{right['original_value']} {right.get('original_unit') or ''}".strip(),
                extraction_status="verified" if both_verified else "uncertain",
            )
            comparisons.append({"parameter": param, "status": status, "delta": delta, "unit": left["normalized_unit"]})
            findings.append(
                _build_finding_record(
                    run_id=run_id,
                    domain="pavement",
                    severity=severity,
                    status=status,
                    title=f"Pavement/traffic parameter mismatch for {param}: {vl} vs {vr} {left['normalized_unit']}",
                    description=(
                        f"Parameter '{param}' differs between {left['source_locator']} "
                        f"({left['original_value']} {left.get('original_unit') or ''}) and "
                        f"{right['source_locator']} ({right['original_value']} {right.get('original_unit') or ''})."
                    ),
                    rule_or_method="nh753b_pavement_traffic_reconciliation_v1",
                    sources=[src_a, src_b],
                    confidence=0.95 if both_verified else 0.55,
                    extraction_status="verified" if both_verified else "uncertain",
                    applicability_assumptions=f"Normalized unit '{left['normalized_unit']}' compared across distinct documents.",
                    suggested_action="Reconcile pavement/traffic design parameters across Schedule B and design reports.",
                    extra={"parameter": param, "delta": delta},
                )
            )
    return {"comparisons": comparisons, "findings": findings}
