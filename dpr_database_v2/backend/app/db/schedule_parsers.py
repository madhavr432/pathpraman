"""Lightweight, deterministic PDF parsers for TCS, Schedule A, Schedule B, and chainage integrity.

Designed for CPU-only / Core i3 execution on native PDF text without OCR or LLM dependencies.
"""
from __future__ import annotations

import math
import re
from typing import Any

from .nh753b_hygiene import (
    _build_finding_record,
    _build_source,
    _normalize_chainage_basis,
    _normalize_pdf_pages,
)

# Strip Word-generated 2x2 outer box-drawing borders and table pipe artifacts.
_BORDER_STRIP_RE = re.compile(r"[┌┐└┘─│├┤┬┴┼╔╗╚╝═║]+")
_ASCII_RULE_RE = re.compile(r"^\s*[+\-=|_]{3,}\s*$")
_PAGE_FOOTER_RE = re.compile(r"^\s*(?:page\s+\d+(?:\s+of\s+\d+)?|\d+\s*/\s*\d+)\s*$", re.IGNORECASE)

_CHAINAGE_TOKEN_RE = re.compile(r"(?:ch\.?\s*|km\.?\s*)?(\d{1,5}\+\d{3}(?:\.\d+)?)\b", re.IGNORECASE)
_TCS_ID_RE = re.compile(r"\b(TCS\s*[-\s]?\s*(?:[IVXLC]+|\d+[A-Z]?))\b", re.IGNORECASE)
_CLAUSE_ID_RE = re.compile(r"\b((?:Cl\.?|Clause|Table|Para)\s*\d+(?:\.\d+)*[A-Z]?)\b", re.IGNORECASE)
_ALIGNMENT_ID_RE = re.compile(r"\b((?:NH|SH|MDR)[-\s]?\d+[A-Z]?|Main\s+Carriageway|Bypass\s+\d+|Package[-\s]?[IVXLC0-9]+)\b", re.IGNORECASE)
_TABLE_REF_RE = re.compile(r"(?i)\b(Table\s+\d+(?:\.\d+)*(?:\s*[:\-–]\s*[^\n]+)?)\b")

_HEADER_KEYWORDS = (
    "sl. no",
    "sl no",
    "s. no",
    "s.no",
    "sr. no",
    "from chainage",
    "to chainage",
    "tcs type",
    "tcs id",
    "carriageway",
    "paved shoulder",
    "service road",
    "slip road",
    "description of work",
)

_WIDTH_CW_RE = re.compile(
    r"(?:carriageway|cw|main\s+carriageway)\s*(?:width)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(m|mtr|metre|meter)s?\b",
    re.IGNORECASE,
)
_WIDTH_PS_RE = re.compile(
    r"(?:paved\s+shoulder|ps)\s*(?:width)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(m|mtr|metre|meter)s?\b",
    re.IGNORECASE,
)
_WIDTH_MEDIAN_RE = re.compile(
    r"(?:median)\s*(?:width)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(m|mtr|metre|meter)s?\b",
    re.IGNORECASE,
)
_WIDTH_SR_RE = re.compile(
    r"(?:service\s+road|slip\s+road|sr)\s*(?:width)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(m|mtr|metre|meter)s?\b",
    re.IGNORECASE,
)
_SIDE_WIDTH_RE = re.compile(
    r"\b(LHS|RHS|Both(?:\s+Sides?)?)\b[^\d\n]{0,20}?(\d+(?:\.\d+)?)\s*(m|mtr|metre|meter)s?\b",
    re.IGNORECASE,
)
_LENGTH_VAL_RE = re.compile(
    r"(?:length\s*[:=\-]?\s*)?(\d+(?:\.\d+)?)\s*(km|kms|m|mtr|metre|meter)s?\b",
    re.IGNORECASE,
)


def _clean_pdf_line(raw_line: str) -> str:
    """Remove Word border artifacts and normalize whitespace."""
    if not raw_line:
        return ""
    if _ASCII_RULE_RE.match(raw_line):
        return ""
    cleaned = _BORDER_STRIP_RE.sub(" ", raw_line)
    cleaned = cleaned.replace("|", " ")
    cleaned = " ".join(cleaned.split())
    return cleaned


def _is_repeated_header_line(line: str) -> bool:
    low = line.lower()
    if _PAGE_FOOTER_RE.match(line):
        return True
    # Lines containing numeric measurements (e.g. "7.0 m", "1.5 km") or chainages are data, not headers.
    if _CHAINAGE_TOKEN_RE.search(line) or re.search(r"\b\d+(?:\.\d+)?\s*(?:m|km|mtr|metre|meter)s?\b", low):
        return False
    hits = sum(1 for kw in _HEADER_KEYWORDS if kw in low)
    if hits >= 2:
        return True
    return False


def parse_chainage_m(token: str | None) -> float | None:
    """Parse '10+500' or '10+500.5' into metres; return None if invalid."""
    if not token or not isinstance(token, str):
        return None
    m = _CHAINAGE_TOKEN_RE.search(token.strip())
    if not m:
        return None
    parts = m.group(1).split("+")
    if len(parts) != 2:
        return None
    try:
        km = int(parts[0])
        metres = float(parts[1])
    except ValueError:
        return None
    if not math.isfinite(metres) or metres < 0 or metres >= 1000:
        return None
    return round(km * 1000.0 + metres, 3)


def _detect_page_basis(page_text: str) -> str:
    """Detect explicit chainage basis from page/table header lines only."""
    header_slice = "\n".join(page_text.splitlines()[:12])
    return _normalize_chainage_basis(header_slice)


def _merge_wrapped_rows(lines: list[str]) -> list[str]:
    """Merge wrapped continuation lines into logical table rows without dropping ambiguous text."""
    logical_rows: list[str] = []
    for line in lines:
        if not line or _is_repeated_header_line(line):
            continue
        starts_new_row = bool(
            re.match(r"^(?:\d{1,4}\s+|TCS\s*[-\s]|(?:Cl\.?|Clause|Table)\s*\d|\d{1,5}\+\d{3})", line, re.IGNORECASE)
        )
        if starts_new_row or not logical_rows:
            logical_rows.append(line)
        else:
            logical_rows[-1] = f"{logical_rows[-1]} {line}"
    return logical_rows


def _extract_width_features(line: str) -> list[dict[str, Any]]:
    """Extract explicitly labeled width/feature measurements from a line."""
    features: list[dict[str, Any]] = []
    for road_element, pattern in (
        ("Carriageway", _WIDTH_CW_RE),
        ("Paved Shoulder", _WIDTH_PS_RE),
        ("Median", _WIDTH_MEDIAN_RE),
        ("Service/Slip Road", _WIDTH_SR_RE),
    ):
        for m in pattern.finditer(line):
            val = float(m.group(1))
            if math.isfinite(val) and val > 0:
                features.append(
                    {
                        "road_element": road_element,
                        "width_m": val,
                        "side": "Both",
                        "raw_match": m.group(0),
                    }
                )
    for m in _SIDE_WIDTH_RE.finditer(line):
        side_raw = m.group(1).upper()
        side = "Both" if side_raw.startswith("BOTH") else side_raw
        val = float(m.group(2))
        if math.isfinite(val) and val > 0:
            features.append(
                {
                    "road_element": "Carriageway/Shoulder",
                    "width_m": val,
                    "side": side,
                    "raw_match": m.group(0),
                }
            )
    return features


def parse_tcs_pdf_pages(
    pdf_pages: str | list[str] | tuple[str, ...] | dict[int, str],
    file_name: str,
    *,
    file_id: str | None = None,
) -> dict[str, Any]:
    """Parse Typical Cross Section (TCS) rows across wrapped lines, repeated headers, and page breaks."""
    fid = file_id or file_name
    schedule_rows: list[dict[str, Any]] = []
    tcs_rows: list[dict[str, Any]] = []
    uncertain_rows: list[dict[str, Any]] = []

    for page_no, page_text in _normalize_pdf_pages(pdf_pages):
        page_basis = _detect_page_basis(page_text)
        cleaned_lines = [_clean_pdf_line(ln) for ln in page_text.splitlines()]
        logical_rows = _merge_wrapped_rows([ln for ln in cleaned_lines if ln])
        current_table: str | None = None

        for r_idx, row_text in enumerate(logical_rows, 1):
            tbl_m = _TABLE_REF_RE.search(row_text)
            if tbl_m and not _CHAINAGE_TOKEN_RE.search(row_text):
                current_table = tbl_m.group(1).strip()
                continue

            ch_matches = list(_CHAINAGE_TOKEN_RE.finditer(row_text))
            tcs_m = _TCS_ID_RE.search(row_text)
            if not ch_matches and not tcs_m:
                continue

            sl_m = re.match(r"^(\d{1,4})\b(?!\s*\+)", row_text)
            row_key = sl_m.group(1) if sl_m else f"p{page_no or 0}_r{r_idx}"
            tcs_id = re.sub(r"\s+", "", tcs_m.group(1).upper()) if tcs_m else None

            ch_start_raw = ch_matches[0].group(1) if len(ch_matches) >= 1 else None
            ch_end_raw = ch_matches[1].group(1) if len(ch_matches) >= 2 else None
            ch_start = parse_chainage_m(ch_start_raw)
            ch_end = parse_chainage_m(ch_end_raw)

            # Extract listed length after the second chainage (or anywhere if unit is explicit).
            length_m: float | None = None
            length_raw: str | None = None
            tail_text = row_text[ch_matches[1].end() :] if len(ch_matches) >= 2 else row_text
            len_m = _LENGTH_VAL_RE.search(tail_text)
            if len_m:
                raw_num = float(len_m.group(1))
                unit = len_m.group(2).lower()
                length_raw = len_m.group(0)
                length_m = round(raw_num * 1000.0, 3) if unit.startswith("km") else round(raw_num, 3)
            elif len(ch_matches) >= 2:
                plain_int = re.match(r"^\s*(\d+(?:\.\d+)?)\b", tail_text)
                if plain_int:
                    length_m = round(float(plain_int.group(1)), 3)
                    length_raw = plain_int.group(1)

            row_basis = _normalize_chainage_basis(row_text)
            basis = row_basis if row_basis != "Unknown" else page_basis
            align_m = _ALIGNMENT_ID_RE.search(row_text)
            alignment_id = align_m.group(1).strip() if align_m else None

            validation_errors: list[str] = []
            if tcs_id is None:
                validation_errors.append("missing_tcs_id")
            if ch_start is None or ch_end is None:
                validation_errors.append("missing_or_malformed_chainage")
            elif ch_end < ch_start:
                validation_errors.append("chainage_end_before_start")
                # Respect SQL CHECK(chainage_end IS NULL OR chainage_end >= chainage_start)
                ch_end = None
            if length_m is None:
                validation_errors.append("missing_length")

            is_valid = not validation_errors
            status = "verified" if (is_valid and basis in ("Existing", "Design", "Reverse")) else "uncertain"
            loc = f"{file_name}: page {page_no or 1}, row {row_key}"
            if current_table:
                loc = f"{loc} ({current_table})"

            units: dict[str, str] = {}
            if ch_start is not None:
                units["chainage_start"] = "m"
            if ch_end is not None:
                units["chainage_end"] = "m"
            if length_m is not None:
                units["length_m"] = "m"

            sched_rec = {
                "file_id": fid,
                "schedule_name": "TCS",
                "row_key": row_key,
                "chainage_start": ch_start,
                "chainage_end": ch_end,
                "length_m": length_m,
                "item_code": tcs_id,
                "source_locator": loc,
                "raw": {
                    "raw_text": row_text,
                    "chainage_start_raw": ch_start_raw,
                    "chainage_end_raw": ch_end_raw,
                    "length_raw": length_raw,
                    "table_ref": current_table,
                    "page_number": page_no,
                    "station_equations": False,
                    "validation_errors": validation_errors,
                },
                "units": units,
                "chainage_basis": basis,
                "alignment_id": alignment_id,
                "revision": None,
                "extraction_status": status,
            }
            schedule_rows.append(sched_rec)
            if status != "verified":
                uncertain_rows.append(sched_rec)

            for feat in _extract_width_features(row_text):
                tcs_rows.append(
                    {
                        "file_id": fid,
                        "tcs_id": tcs_id,
                        "chainage": ch_start,
                        "road_element": feat["road_element"],
                        "width_m": feat["width_m"],
                        "side": feat["side"],
                        "source_locator": loc,
                        "raw": {"raw_text": row_text, "matched": feat["raw_match"], "page_number": page_no},
                        "units": {
                            **({"chainage": "m"} if ch_start is not None else {}),
                            "width_m": "m",
                        },
                        "chainage_basis": basis,
                        "alignment_id": alignment_id,
                        "revision": None,
                        "extraction_status": status if ch_start is not None else "uncertain",
                    }
                )

    return {
        "file_name": file_name,
        "schedule_rows": schedule_rows,
        "tcs_rows": tcs_rows,
        "uncertain_rows": uncertain_rows,
        "summary": {
            "schedule_row_count": len(schedule_rows),
            "tcs_row_count": len(tcs_rows),
            "uncertain_count": len(uncertain_rows),
        },
    }


def parse_schedule_a_pdf_pages(
    pdf_pages: str | list[str] | tuple[str, ...] | dict[int, str],
    file_name: str,
    *,
    file_id: str | None = None,
) -> dict[str, Any]:
    """Parse Schedule A (existing alignment chainages, lengths, and descriptions)."""
    fid = file_id or file_name
    schedule_rows: list[dict[str, Any]] = []
    uncertain_rows: list[dict[str, Any]] = []

    for page_no, page_text in _normalize_pdf_pages(pdf_pages):
        page_basis = _detect_page_basis(page_text)
        cleaned_lines = [_clean_pdf_line(ln) for ln in page_text.splitlines()]
        logical_rows = _merge_wrapped_rows([ln for ln in cleaned_lines if ln])

        for r_idx, row_text in enumerate(logical_rows, 1):
            ch_matches = list(_CHAINAGE_TOKEN_RE.finditer(row_text))
            if not ch_matches:
                # Ambiguous Schedule A row without chainages — preserve for review if it looks like a data row.
                if re.match(r"^\d{1,4}\s+", row_text):
                    rec = {
                        "file_id": fid,
                        "schedule_name": "Schedule A",
                        "row_key": f"p{page_no or 0}_r{r_idx}",
                        "chainage_start": None,
                        "chainage_end": None,
                        "length_m": None,
                        "item_code": None,
                        "source_locator": f"{file_name}: page {page_no or 1}, row {r_idx}",
                        "raw": {"raw_text": row_text, "validation_errors": ["missing_chainage"], "page_number": page_no},
                        "units": {},
                        "chainage_basis": page_basis,
                        "alignment_id": None,
                        "revision": None,
                        "extraction_status": "uncertain",
                    }
                    schedule_rows.append(rec)
                    uncertain_rows.append(rec)
                continue

            sl_m = re.match(r"^(\d{1,4})\b(?!\s*\+)", row_text)
            row_key = sl_m.group(1) if sl_m else f"p{page_no or 0}_r{r_idx}"
            ch_start_raw = ch_matches[0].group(1)
            ch_end_raw = ch_matches[1].group(1) if len(ch_matches) >= 2 else None
            ch_start = parse_chainage_m(ch_start_raw)
            ch_end = parse_chainage_m(ch_end_raw)

            tail_text = row_text[ch_matches[-1].end() :]
            len_m = _LENGTH_VAL_RE.search(tail_text)
            length_m: float | None = None
            if len_m:
                raw_num = float(len_m.group(1))
                length_m = round(raw_num * 1000.0, 3) if len_m.group(2).lower().startswith("km") else round(raw_num, 3)

            row_basis = _normalize_chainage_basis(row_text)
            basis = row_basis if row_basis != "Unknown" else page_basis
            align_m = _ALIGNMENT_ID_RE.search(row_text)
            alignment_id = align_m.group(1).strip() if align_m else None

            validation_errors: list[str] = []
            if ch_start is None or ch_end is None:
                validation_errors.append("incomplete_chainage_range")
            elif ch_end < ch_start:
                validation_errors.append("chainage_end_before_start")
                ch_end = None
            if basis == "Unknown":
                validation_errors.append("ambiguous_chainage_basis")

            status = "verified" if (not validation_errors and basis in ("Existing", "Design", "Reverse")) else "uncertain"
            units: dict[str, str] = {}
            if ch_start is not None:
                units["chainage_start"] = "m"
            if ch_end is not None:
                units["chainage_end"] = "m"
            if length_m is not None:
                units["length_m"] = "m"

            rec = {
                "file_id": fid,
                "schedule_name": "Schedule A",
                "row_key": row_key,
                "chainage_start": ch_start,
                "chainage_end": ch_end,
                "length_m": length_m,
                "item_code": alignment_id,
                "source_locator": f"{file_name}: page {page_no or 1}, row {row_key}",
                "raw": {
                    "raw_text": row_text,
                    "chainage_start_raw": ch_start_raw,
                    "chainage_end_raw": ch_end_raw,
                    "page_number": page_no,
                    "station_equations": False,
                    "validation_errors": validation_errors,
                },
                "units": units,
                "chainage_basis": basis,
                "alignment_id": alignment_id,
                "revision": None,
                "extraction_status": status,
            }
            schedule_rows.append(rec)
            if status != "verified":
                uncertain_rows.append(rec)

    return {
        "file_name": file_name,
        "schedule_rows": schedule_rows,
        "uncertain_rows": uncertain_rows,
        "summary": {
            "schedule_row_count": len(schedule_rows),
            "uncertain_count": len(uncertain_rows),
        },
    }


def parse_schedule_b_pdf_pages(
    pdf_pages: str | list[str] | tuple[str, ...] | dict[int, str],
    file_name: str,
    *,
    file_id: str | None = None,
) -> dict[str, Any]:
    """Parse Schedule B (clause/table IDs, design chainages, carriageway, LHS/RHS, service/slip roads)."""
    fid = file_id or file_name
    schedule_rows: list[dict[str, Any]] = []
    tcs_rows: list[dict[str, Any]] = []
    uncertain_rows: list[dict[str, Any]] = []

    for page_no, page_text in _normalize_pdf_pages(pdf_pages):
        page_basis = _detect_page_basis(page_text)
        cleaned_lines = [_clean_pdf_line(ln) for ln in page_text.splitlines()]
        logical_rows = _merge_wrapped_rows([ln for ln in cleaned_lines if ln])
        current_clause: str | None = None

        for r_idx, row_text in enumerate(logical_rows, 1):
            cl_m = _CLAUSE_ID_RE.search(row_text)
            if cl_m:
                current_clause = cl_m.group(1).strip()

            ch_matches = list(_CHAINAGE_TOKEN_RE.finditer(row_text))
            width_feats = _extract_width_features(row_text)
            if not ch_matches and not width_feats:
                continue

            sl_m = re.match(r"^(\d{1,4})\b(?!\s*\+)", row_text)
            row_key = sl_m.group(1) if sl_m else (current_clause or f"p{page_no or 0}_r{r_idx}")
            ch_start = parse_chainage_m(ch_matches[0].group(1)) if len(ch_matches) >= 1 else None
            ch_end = parse_chainage_m(ch_matches[1].group(1)) if len(ch_matches) >= 2 else None

            tail_text = row_text[ch_matches[-1].end() :] if ch_matches else row_text
            len_m = _LENGTH_VAL_RE.search(tail_text)
            length_m: float | None = None
            if len_m and len_m.group(2).lower().startswith("km"):
                length_m = round(float(len_m.group(1)) * 1000.0, 3)

            row_basis = _normalize_chainage_basis(row_text)
            basis = row_basis if row_basis != "Unknown" else page_basis
            align_m = _ALIGNMENT_ID_RE.search(row_text)
            alignment_id = align_m.group(1).strip() if align_m else None

            validation_errors: list[str] = []
            if ch_start is not None and ch_end is not None and ch_end < ch_start:
                validation_errors.append("chainage_end_before_start")
                ch_end = None
            if basis == "Unknown":
                validation_errors.append("ambiguous_chainage_basis")

            status = "verified" if (not validation_errors and ch_start is not None and basis in ("Existing", "Design", "Reverse")) else "uncertain"
            loc = f"{file_name}: page {page_no or 1}, row {row_key}"
            if current_clause:
                loc = f"{loc} ({current_clause})"

            units: dict[str, str] = {}
            if ch_start is not None:
                units["chainage_start"] = "m"
            if ch_end is not None:
                units["chainage_end"] = "m"
            if length_m is not None:
                units["length_m"] = "m"

            rec = {
                "file_id": fid,
                "schedule_name": "Schedule B",
                "row_key": str(row_key),
                "chainage_start": ch_start,
                "chainage_end": ch_end,
                "length_m": length_m,
                "item_code": current_clause,
                "source_locator": loc,
                "raw": {
                    "raw_text": row_text,
                    "clause_ref": current_clause,
                    "features": width_feats,
                    "page_number": page_no,
                    "station_equations": False,
                    "validation_errors": validation_errors,
                },
                "units": units,
                "chainage_basis": basis,
                "alignment_id": alignment_id,
                "revision": None,
                "extraction_status": status,
            }
            schedule_rows.append(rec)
            if status != "verified":
                uncertain_rows.append(rec)

            for feat in width_feats:
                tcs_rows.append(
                    {
                        "file_id": fid,
                        "tcs_id": current_clause,
                        "chainage": ch_start,
                        "road_element": feat["road_element"],
                        "width_m": feat["width_m"],
                        "side": feat["side"],
                        "source_locator": loc,
                        "raw": {"raw_text": row_text, "matched": feat["raw_match"], "page_number": page_no},
                        "units": {
                            **({"chainage": "m"} if ch_start is not None else {}),
                            "width_m": "m",
                        },
                        "chainage_basis": basis,
                        "alignment_id": alignment_id,
                        "revision": None,
                        "extraction_status": status,
                    }
                )

    return {
        "file_name": file_name,
        "schedule_rows": schedule_rows,
        "tcs_rows": tcs_rows,
        "uncertain_rows": uncertain_rows,
        "summary": {
            "schedule_row_count": len(schedule_rows),
            "tcs_row_count": len(tcs_rows),
            "uncertain_count": len(uncertain_rows),
        },
    }


def check_chainage_compatibility(
    left_rows: list[dict[str, Any]],
    right_rows: list[dict[str, Any]],
    *,
    mapping_records: list[dict[str, Any]] | None = None,
    run_id: str = "offline",
    length_tolerance_m: float = 10.0,
) -> dict[str, Any]:
    """Safely compare schedule rows across documents, blocking unsafe Existing-vs-Design cross-joins."""
    findings: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []

    left_bases = {r.get("chainage_basis") or "Unknown" for r in left_rows}
    right_bases = {r.get("chainage_basis") or "Unknown" for r in right_rows}

    # Not applicable / Unknown bases cannot be cross-joined.
    if not left_rows or not right_rows:
        return {"comparisons": [], "findings": []}

    valid_mappings = [
        m
        for m in (mapping_records or [])
        if m.get("extraction_status") == "verified"
        and m.get("source_locator")
        and m.get("existing_start_m") is not None
        and m.get("existing_end_m") is not None
        and m.get("design_start_m") is not None
        and m.get("design_end_m") is not None
    ]

    # Detect incompatible Existing vs Design cross-basis attempt.
    has_cross_basis = (
        ("Existing" in left_bases and "Design" in right_bases)
        or ("Design" in left_bases and "Existing" in right_bases)
    )
    if has_cross_basis and not valid_mappings:
        left_sample = next(r for r in left_rows if r.get("chainage_basis") in ("Existing", "Design"))
        right_sample = next(r for r in right_rows if r.get("chainage_basis") in ("Existing", "Design"))
        src_a = _build_source(
            file_id=str(left_sample["file_id"]),
            source_label="source_a",
            source_role="source_a",
            sort_order=0,
            source_locator=str(left_sample["source_locator"]),
            extracted_value=str(left_sample.get("chainage_basis")),
            extraction_status="verified" if left_sample.get("extraction_status") == "verified" else "uncertain",
        )
        src_b = _build_source(
            file_id=str(right_sample["file_id"]),
            source_label="source_b",
            source_role="source_b",
            sort_order=1,
            source_locator=str(right_sample["source_locator"]),
            extracted_value=str(right_sample.get("chainage_basis")),
            extraction_status="verified" if right_sample.get("extraction_status") == "verified" else "uncertain",
        )
        comparisons.append(
            {
                "status": "not_evaluated",
                "reason": "missing_chainage_mapping_appendix_a_iv",
                "left_basis": left_sample.get("chainage_basis"),
                "right_basis": right_sample.get("chainage_basis"),
            }
        )
        findings.append(
            _build_finding_record(
                run_id=run_id,
                domain="geometry",
                severity="major",
                status="not_evaluated",
                title="Cross-basis chainage comparison blocked: missing Appendix A-IV mapping",
                description=(
                    f"Cannot compare '{left_sample.get('chainage_basis')}' chainages "
                    f"({left_sample['source_locator']}) against '{right_sample.get('chainage_basis')}' "
                    f"chainages ({right_sample['source_locator']}) without a verified Appendix A-IV mapping."
                ),
                rule_or_method="nh753b_chainage_basis_guard_v1",
                sources=[src_a, src_b],
                applicability_assumptions="Existing and Design chainage systems are distinct and require documented mapping.",
                suggested_action="Provide verified Appendix A-IV Existing-to-Design chainage mapping before comparing.",
            )
        )
        return {"comparisons": comparisons, "findings": findings}

    # If valid mapping exists for cross-basis rows, compare mapped intervals.
    if has_cross_basis and valid_mappings:
        for m in valid_mappings:
            ex_len = float(m["existing_end_m"]) - float(m["existing_start_m"])
            des_len = float(m["design_end_m"]) - float(m["design_start_m"])
            if ex_len < 0 or des_len < 0:
                continue
            delta = abs(ex_len - des_len)
            status = "match" if delta <= length_tolerance_m else "difference"
            comparisons.append(
                {
                    "status": status,
                    "mapping_locator": m["source_locator"],
                    "existing_length_m": round(ex_len, 3),
                    "design_length_m": round(des_len, 3),
                    "delta_m": round(delta, 3),
                }
            )
        return {"comparisons": comparisons, "findings": findings}

    # Same-basis comparison (excluding Unknown and Not applicable).
    for l_row in left_rows:
        l_basis = l_row.get("chainage_basis") or "Unknown"
        if l_basis in ("Unknown", "Not applicable") or l_row.get("extraction_status") != "verified":
            comparisons.append({"status": "not_evaluated", "reason": f"non_comparable_basis:{l_basis}"})
            continue
        for r_row in right_rows:
            r_basis = r_row.get("chainage_basis") or "Unknown"
            if r_basis != l_basis or r_row.get("extraction_status") != "verified":
                continue
            if l_row.get("chainage_start") == r_row.get("chainage_start") and l_row.get("chainage_end") == r_row.get("chainage_end"):
                l_len = l_row.get("length_m")
                r_len = r_row.get("length_m")
                if l_len is None or r_len is None:
                    comparisons.append({"status": "not_evaluated", "reason": "missing_length"})
                    continue
                delta = abs(float(l_len) - float(r_len))
                comparisons.append(
                    {
                        "status": "match" if delta <= length_tolerance_m else "difference",
                        "chainage_basis": l_basis,
                        "delta_m": round(delta, 3),
                    }
                )
    return {"comparisons": comparisons, "findings": findings}
