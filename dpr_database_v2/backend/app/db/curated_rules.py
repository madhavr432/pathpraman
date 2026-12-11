"""Curated IRC/MoRTH/Schedule baseline rules and Tier-3 officer judgement checklist seeds."""
from __future__ import annotations

from typing import Any

from .rule_registry import register_rule

CURATED_IRC_RULES: tuple[dict[str, Any], ...] = (
    {
        "requirement_id": "IRC-SP84-RADIUS-100",
        "standard_title": "IRC:SP:84-2019 Horizontal Curve Radius (100 km/h Ruling)",
        "edition_year": "2019",
        "clause_ref": "IRC:SP:84-2019 Cl. 2.9.2",
        "units": "m",
        "verification_status": "verified",
        "applicability": "applicable",
        "authoritative_source": "IRC:SP:84-2019 Manual of Specifications and Standards for Four Laning of Highways",
        "exception_source": None,
        "approval_note": "Curated NHAI Hackathon baseline rule for 100 km/h plain/rolling terrain horizontal curve radius (>= 400 m).",
        "rule_logic": {
            "rule_source_type": "curated_registry",
            "table": "curve_rows",
            "parameter": "radius_m",
            "operator": "min",
            "minimum": 400,
            "context": {
                "curve_type": "HCR",
                "design_speed_kmph": 100,
                "chainage_basis": "Design",
            },
            "standard_locator": "IRC:SP:84-2019 Cl. 2.9.2 (Desirable Min Radius 400 m at 100 km/h)",
        },
    },
    {
        "requirement_id": "IRC-SP84-RADIUS-80",
        "standard_title": "IRC:SP:84-2019 Horizontal Curve Radius (80 km/h Constrained/Schedule D)",
        "edition_year": "2019",
        "clause_ref": "IRC:SP:84-2019 Cl. 2.9.2 / Schedule D",
        "units": "m",
        "verification_status": "verified",
        "applicability": "applicable",
        "authoritative_source": "IRC:SP:84-2019 Manual of Specifications and Standards for Four Laning of Highways",
        "exception_source": None,
        "approval_note": "Curated NHAI Hackathon baseline rule for 80 km/h minimum horizontal curve radius (>= 250 m).",
        "rule_logic": {
            "rule_source_type": "curated_registry",
            "table": "curve_rows",
            "parameter": "radius_m",
            "operator": "min",
            "minimum": 250,
            "context": {
                "curve_type": "HCR",
                "design_speed_kmph": 80,
                "chainage_basis": "Design",
            },
            "standard_locator": "IRC:SP:84-2019 Cl. 2.9.2 (Absolute Min Radius 250 m at 80 km/h)",
        },
    },
    {
        "requirement_id": "IRC-SP84-RADIUS-65",
        "standard_title": "IRC:SP:84-2019 Horizontal Curve Radius (65 km/h Steep/Sharp Turn)",
        "edition_year": "2019",
        "clause_ref": "IRC:SP:84-2019 Cl. 2.9.2",
        "units": "m",
        "verification_status": "verified",
        "applicability": "applicable",
        "authoritative_source": "IRC:SP:84-2019 Manual of Specifications and Standards for Four Laning of Highways",
        "exception_source": None,
        "approval_note": "Curated NHAI Hackathon baseline rule for 65 km/h minimum horizontal curve radius (>= 155 m).",
        "rule_logic": {
            "rule_source_type": "curated_registry",
            "table": "curve_rows",
            "parameter": "radius_m",
            "operator": "min",
            "minimum": 155,
            "context": {
                "curve_type": "HCR",
                "design_speed_kmph": 65,
                "chainage_basis": "Design",
            },
            "standard_locator": "IRC:SP:84-2019 Cl. 2.9.2 (Min Radius 155 m at 65 km/h)",
        },
    },
    {
        "requirement_id": "IRC-SP84-CW-7000",
        "standard_title": "IRC:SP:84-2019 Minimum Carriageway Width per Side (2-Lane 7.0 m)",
        "edition_year": "2019",
        "clause_ref": "IRC:SP:84-2019 Cl. 2.4",
        "units": "m",
        "verification_status": "verified",
        "applicability": "applicable",
        "authoritative_source": "IRC:SP:84-2019 Manual of Specifications and Standards for Four Laning of Highways",
        "exception_source": None,
        "approval_note": "Curated NHAI Hackathon baseline rule verifying 7.0 m minimum 2-lane carriageway width.",
        "rule_logic": {
            "rule_source_type": "curated_registry",
            "table": "tcs_rows",
            "parameter": "width_m",
            "operator": "min",
            "minimum": 7.0,
            "context": {
                "road_element": "Carriageway",
                "chainage_basis": "Design",
            },
            "standard_locator": "IRC:SP:84-2019 Cl. 2.4 (Min 7.0 m Carriageway Width per Direction)",
        },
    },
    {
        "requirement_id": "IRC-SP84-PS-1500",
        "standard_title": "IRC:SP:84-2019 Minimum Paved Shoulder Width (1.5 m)",
        "edition_year": "2019",
        "clause_ref": "IRC:SP:84-2019 Cl. 2.6",
        "units": "m",
        "verification_status": "verified",
        "applicability": "applicable",
        "authoritative_source": "IRC:SP:84-2019 Manual of Specifications and Standards for Four Laning of Highways",
        "exception_source": None,
        "approval_note": "Curated NHAI Hackathon baseline rule verifying 1.5 m minimum paved shoulder width on 4-lane highways.",
        "rule_logic": {
            "rule_source_type": "curated_registry",
            "table": "tcs_rows",
            "parameter": "width_m",
            "operator": "min",
            "minimum": 1.5,
            "context": {
                "road_element": "Paved Shoulder",
                "chainage_basis": "Design",
            },
            "standard_locator": "IRC:SP:84-2019 Cl. 2.6 (Min 1.5 m Paved Shoulder Width)",
        },
    },
)

# Proposed rules left pending verification because authoritative clause tables,
# terrain/context discriminators, or analytical schema columns are not yet verified.
PENDING_VERIFICATION_RULES: tuple[dict[str, Any], ...] = (
    {
        "requirement_id": "IRC-SP84-VCR-KVALUE",
        "standard_title": "Vertical Curve K-Value Check",
        "proposed_standard": "IRC:SP:84-2019",
        "verification_status": "pending_verification",
        "reason": "curve_rows schema lacks a k_value column and authoritative K-value tables/clauses are not bundled in repo.",
        "required_inputs": ["k_value", "curve_type", "design_speed_kmph"],
    },
    {
        "requirement_id": "IRC-SP84-MEDIAN-WIDTH",
        "standard_title": "Minimum Median Width Check",
        "proposed_standard": "IRC:SP:84-2019",
        "verification_status": "pending_verification",
        "reason": "Median width depends on median type (raised/depressed/flush), urban vs rural, and structure approaches; no single universal threshold applies.",
        "required_inputs": ["median_width_m", "median_type", "terrain_or_land_use"],
    },
    {
        "requirement_id": "IRC-SP84-DESIGN-SPEED",
        "standard_title": "Design Speed & Terrain Applicability Check",
        "proposed_standard": "IRC:SP:84-2019",
        "verification_status": "pending_verification",
        "reason": "Ruling vs minimum design speed depends on terrain class and approved Schedule D deviations not yet modeled in tcs_rows/curve_rows.",
        "required_inputs": ["design_speed_kmph", "terrain_class", "schedule_d_exception"],
    },
)


def list_curated_rules_catalog() -> dict[str, list[dict[str, Any]]]:
    """Return both executable curated rules and pending-verification rules."""
    return {
        "executable": [dict(r) for r in CURATED_IRC_RULES],
        "pending_verification": [dict(r) for r in PENDING_VERIFICATION_RULES],
    }

DEFAULT_JUDGEMENT_ITEMS: tuple[tuple[str, str, str, str], ...] = (
    (
        "JUDG-HYDROLOGY",
        "Hydrology, Bridge & Culvert Hydraulic Adequacy",
        "Schedule B / Major & Minor Bridge and Culvert Design Chapters",
        "hydrology",
    ),
    (
        "JUDG-GEOTECH",
        "Geotechnical, Slope Stability & RE Wall Foundation Safety",
        "Geotechnical / Soil Investigation Reports & High Embankment Chapters",
        "geotechnical",
    ),
    (
        "JUDG-MASS-HAUL",
        "Earthwork Balance & Mass-Haul Diagram Verification",
        "Cross-Section Earthwork Quantities & Borrow Area Schedules",
        "earthwork",
    ),
    (
        "JUDG-WILDLIFE",
        "Wildlife / Forest Sanctuary Alignment Mitigation Appraisal",
        "Environmental / Forest & Wildlife Mitigation Chapters / KMZ Overlay",
        "environmental",
    ),
    (
        "JUDG-NONSOR",
        "Non-SOR Rate Analysis & Market Justification Review",
        "Cost Estimate Workbook Rate Analysis & Lead Chart Tabs",
        "cost",
    ),
    (
        "JUDG-PATSC",
        "PATSC Statutory Committee Review & Approval Disposition",
        "PATSC Presentation & Appraisal Agenda Minutes",
        "statutory",
    ),
)


def seed_curated_rules_and_judgement(
    db: Any,
    run_id: str,
    principal_id: str = "system:curated_registry",
    *,
    seed_rules: bool = True,
    seed_judgement: bool = True,
) -> dict[str, int]:
    """Idempotently register curated IRC rules and Tier-3 officer judgement checklist items."""
    rules_seeded = 0
    rules_existing = 0
    judgement_seeded = 0

    with db.lock:
        db.get_run(run_id)
        if seed_rules:
            existing_ids = {
                row["requirement_id"]
                for row in db.op.rows(
                    "SELECT requirement_id FROM requirements WHERE run_id=?",
                    (run_id,),
                )
            }
            for rule in CURATED_IRC_RULES:
                if rule["requirement_id"] in existing_ids:
                    rules_existing += 1
                    continue
                register_rule(db, run_id, dict(rule), principal_id)
                rules_seeded += 1

        if seed_judgement:
            before_ids = {row["item_id"] for row in db.op.list_judgement(run_id)}
            for item_id, title, source_ref, category in DEFAULT_JUDGEMENT_ITEMS:
                db.op.add_judgement_item(
                    run_id,
                    item_id,
                    title,
                    source_ref=source_ref,
                    category=category,
                )
                if item_id not in before_ids:
                    judgement_seeded += 1

    return {
        "rules_seeded": rules_seeded,
        "rules_existing": rules_existing,
        "judgement_seeded": judgement_seeded,
    }
