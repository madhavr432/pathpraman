"""Validate numeric rule definitions and source-bound administrative attestations."""
import math,re
from pathlib import Path
from .common import now,uid,js
from .engineering_validation import PARAMETERS,CONTEXT,dec
from .local_ingestion import verified_bytes
from .pdf_io import read_pdf_info

def validate_logic(cfg,units,*,stored=False):
    if not isinstance(cfg,dict):raise ValueError("Numeric rule object required")
    allowed={"table","parameter","operator","minimum","maximum","context","standard_file_id","standard_locator","rule_source_type"}
    if stored:allowed.update({"_review","_exception_resolution"})
    if set(cfg)-allowed:raise ValueError("Unknown or reserved rule fields")
    table=cfg.get("table");param=cfg.get("parameter");op=cfg.get("operator")
    if not isinstance(table,str) or table not in PARAMETERS or not isinstance(param,str) or param not in PARAMETERS[table] or op not in ("min","max","range"):raise ValueError("Unsupported rule table, parameter or operator")
    if units!=("km/h" if param=="design_speed_kmph" else "m"):raise ValueError("Rule units must match normalized parameter units")
    lo=dec(cfg.get("minimum"));hi=dec(cfg.get("maximum"))
    for key,value in (("minimum",lo),("maximum",hi)):
        if key in cfg and (value is None or not 0<=value<=10**9):raise ValueError("Invalid bounded nonnegative rule limit")
    if (op in ("min","range") and lo is None) or (op in ("max","range") and hi is None) or (op=="range" and lo>hi) or (op=="min" and hi is not None) or (op=="max" and lo is not None):raise ValueError("Invalid rule limits")
    context=cfg.get("context")
    if not isinstance(context,dict) or not context or set(context)-CONTEXT[table]:raise ValueError("Explicit supported applicability context required")
    for k,v in context.items():
        if k=="design_speed_kmph":
            if type(v) not in (int,float) or not math.isfinite(v) or not 0<v<=1000:raise ValueError("Invalid speed context")
        elif not isinstance(v,str) or not v.strip() or len(v)>128 or (k=="chainage_basis" and v not in ("Design","Existing","Reverse")):raise ValueError("Invalid applicability context")
    if cfg.get("rule_source_type")=="curated_registry":
        if not isinstance(cfg.get("standard_locator"),str) or not cfg["standard_locator"].strip():raise ValueError("Standard locator required for curated rule")
    elif not all(isinstance(cfg.get(k),str) and cfg[k].strip() and len(cfg[k])<=512 for k in ("standard_file_id","standard_locator")):
        raise ValueError("Registered standard source and locator required")
    return table,param,op,lo,hi,context

def register_rule(db,run,body,principal):
    if body["verification_status"] not in ("verified","unverified") or body["applicability"] not in ("applicable","unknown","not_applicable"):raise ValueError("Unsupported rule status")
    cfg=dict(body["rule_logic"])
    if "_review" in cfg:raise ValueError("Rule review metadata is server generated")
    with db.lock:
        db.get_run(run)
        if body["verification_status"]=="verified":
            if not all(body.get(k) for k in ("edition_year","clause_ref","authoritative_source","units","approval_note")):raise ValueError("Verified rule requires edition, clause, authoritative reference, units and approval note")
            validate_logic(cfg,body["units"])
            if cfg.get("rule_source_type")=="curated_registry" and not cfg.get("standard_file_id"):
                cfg["_review"]=dict(approved_by=principal,approved_at=now(),approval_note=body["approval_note"],source_mode="curated_registry")
            else:
                f,data=verified_bytes(db,run,cfg["standard_file_id"])
                if f["ingestion_status"]!="processed" or Path(f["relative_path"]).suffix.lower()!=".pdf":raise ValueError("Processed registered standard PDF required")
                m=re.match(r"^page ([1-9][0-9]{0,5})(?:\b|$)",cfg["standard_locator"],re.I)
                if not m:raise ValueError("Standard locator must start with page number")
                try: total_pages,_,_=read_pdf_info(data,extract_text=False)
                except PermissionError as exc: raise ValueError("Standard PDF is password protected") from exc
                if total_pages>1500 or int(m.group(1))>total_pages:raise ValueError("Standard page unavailable or out of range")
                cfg["_review"]=dict(approved_by=principal,approved_at=now(),approval_note=body["approval_note"],standard_sha256=f["sha256"],page=int(m.group(1)))
        fields=dict(run_id=run,requirement_id=body["requirement_id"],standard_title=body["standard_title"],edition_year=body["edition_year"],clause_ref=body["clause_ref"],rule_logic_json=js(cfg),units=body["units"],verification_status=body["verification_status"],applicability=body["applicability"],authoritative_source=body["authoritative_source"],exception_source=body["exception_source"])
        with db.op.conn:
            db.op.insert("requirements",fields)
            db.op.insert("pipeline_events",dict(event_id=uid(),run_id=run,stage="rule_registration",level="info",message=f"requirement={body['requirement_id']} verification={body['verification_status']} applicability={body['applicability']} approved_by={principal}",created_at=now()))
        return dict(run_id=run,requirement_id=body["requirement_id"],approved_by=principal,verification_status=body["verification_status"],applicability=body["applicability"],review_required=True)
