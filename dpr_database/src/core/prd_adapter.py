"""Database-to-PRD v2 contract adapter. No HTTP routes or extraction."""
from .database import DPRDatabase

DECISIONS = {
    "confirm": "Confirmed",
    "dismiss": "Dismissed",
    "needs_info": "Clarification required",
    "request_revision": "Revision requested",
    "edit_digit": "Clarification required",
}


def findings(db: DPRDatabase, run_id, *, severity=None, domain=None, status=None, tier=None):
    """Serialize the PRD-facing findings without modifying persisted evidence."""
    rows = db.list_findings(run_id, severity=severity, domain=domain)
    result = []
    for row in rows:
        tier_label = f"Tier-{row['tier']}"
        if status is not None and row["status"] != status:
            continue
        if tier is not None and tier_label != tier:
            continue
        item = dict(row)
        item["tier"] = tier_label
        item["evidence_crop_path"] = next(
            (src["crop_path"] for src in (row["source_a"], row["source_b"])
             if src and src.get("crop_path")), None
        )
        result.append(item)
    return result


def visual_queue(db: DPRDatabase, run_id):
    """Pending Tier-2 findings; a crop may be missing and must not be fabricated."""
    return [row for row in findings(db, run_id, tier="Tier-2")
            if row["review_status"] not in ("Confirmed", "Dismissed", "Resolved")]


def save_decision(db: DPRDatabase, run_id, finding_id, reviewer, decision,
                  *, note=None, corrected_value=None):
    """Append a review event. Corrections need upstream revalidation."""
    if decision not in DECISIONS:
        raise ValueError("Unsupported PRD decision")
    if decision == "edit_digit":
        if corrected_value is None or not str(corrected_value).strip():
            raise ValueError("A corrected value is required")
        note = ("Correction pending revalidation. " + (note or "")).strip()
    elif corrected_value is not None:
        raise ValueError("Use edit_digit for corrections")
    if decision == "edit_digit":
        db.queue_correction(run_id, finding_id, reviewer, corrected_value, note=note)
    else:
        db.review_finding(run_id, finding_id, reviewer, DECISIONS[decision], note=note)
    return next(row for row in findings(db, run_id) if row["finding_id"] == finding_id)

def export_payload(db: DPRDatabase, run_id):
    """PRD-facing snapshot; never fabricates unmeasured telemetry."""
    with db.lock:
        return {"run": db.get_run(run_id), "documents": db.list_documents(run_id),
                "completeness": db.completeness_review(run_id),
                "findings": findings(db, run_id), "tasks": db.list_tasks(run_id),
                "telemetry": db.get_status(run_id)["telemetry"],
                "judgement_checklist": db.list_judgement(run_id),
                "revalidation_queue": db.list_revalidation(run_id),
                "revision_links": db.list_revision_links(run_id),
                "review_history": db._rows(db.state, "SELECT * FROM review_events WHERE run_id=? ORDER BY event_id", (run_id,)),
                "completeness_history": db._rows(db.state, "SELECT * FROM completeness_events WHERE run_id=? ORDER BY event_id", (run_id,)),
                "judgement_history": db._rows(db.state, "SELECT * FROM judgement_events WHERE run_id=? ORDER BY event_id", (run_id,))}
