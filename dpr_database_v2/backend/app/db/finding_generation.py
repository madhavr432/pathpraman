"""Convert persisted differences to traceable, pending review findings.

No compliance approval, financial loss inference, or fabricated evidence.
"""
import json
from .local_ingestion import verified_bytes, ProtectedFile
from .engineering_validation import parse

class FindingsGenerator:
    def __init__(self,db): self.db=db
    def generate(self,run_id,comparison_ids=None,limit=200):
        if type(limit) is not int or not 1<=limit<=2000: raise ValueError("limit must be 1..2000")
        if comparison_ids is not None and (not isinstance(comparison_ids,list) or len(comparison_ids)>limit or any(not isinstance(x,str) for x in comparison_ids) or len(set(comparison_ids))!=len(comparison_ids)): raise ValueError("Invalid comparison selection")
        db=self.db
        with db.lock:
            db.get_run(run_id)
            comparisons=db.analytical.list_comparisons(run_id)
            by_id={r["comparison_id"]:r for r in comparisons}
            if comparison_ids is not None:
                if any(x not in by_id for x in comparison_ids): raise ValueError("Comparison not registered in run")
                selected=[by_id[x] for x in comparison_ids]
            else: selected=[r for r in comparisons if r["result_status"]=="difference"]
            # Stable idempotency from existing comparison marker, without re-emitting reviewed findings.
            existing={}
            for f in db.op.rows("SELECT finding_id,rule_or_method FROM findings WHERE run_id=?",(run_id,)):
                method=f["rule_or_method"]
                if method.startswith("comparison:"): existing[method.split(" ",1)[0][11:]]=f["finding_id"]
            verified={}; row_index={}
            for table in ("schedule_rows","cost_rows","curve_rows","tcs_rows","kmz_features"):
                row_index.update({r["record_id"]:r for r in db.analytical.list_rows(run_id,table)})
            def evidence(src,label,value):
                fid=src.get("file_id"); loc=src.get("locator"); rid=src.get("record_id")
                if not fid or not loc: raise ValueError("Missing locator")
                if fid not in verified:
                    f,_=verified_bytes(db,run_id,fid)
                    if f["ingestion_status"] in ("failed","protected"): raise ValueError("Unavailable source")
                    verified[fid]=f
                row=row_index.get(rid)
                if rid is not None and (not row or row["file_id"]!=fid or row["source_locator"]!=loc): raise ValueError("Source record mismatch")
                if src.get("source_sha256") and src["source_sha256"]!=verified[fid]["sha256"]: raise ValueError("Source digest mismatch")
                out=dict(file_id=fid,source_label=label,source_locator=loc,extracted_value=value,extraction_status="verified" if row and row["extraction_status"]=="verified" else "unverified")
                if row and "sheet_name" in row:
                    out["sheet_name"]=row["sheet_name"]
                    ref=row["row_ref"]
                    import re
                    if re.fullmatch(r"[A-Za-z]{1,3}[1-9]\d*",ref): out["cell_ref"]=ref
                return out
            out=[]; skipped=0; pending=0; reused=0
            for r in selected:
                if r["result_status"]!="difference": skipped+=1;continue
                cid=r["comparison_id"]
                if cid in existing: reused+=1;continue
                if len(out)>=limit: pending+=1;continue
                left=parse(r["left_source"]);right=parse(r["right_source"])
                try:
                    sources=[evidence(left,"source_a",r["left_value"])]
                    if right.get("members") is not None:
                        for i,member in enumerate(right["members"],1):
                            if i>100: raise ValueError("Evidence member limit")
                            sources.append(evidence(member,"member_"+str(i),None))
                    elif right.get("file_id") and (right.get("file_id"),right.get("locator"))!=(left.get("file_id"),left.get("locator")):
                        sources.append(evidence(right,"source_b",r["right_value"]))
                    elif right.get("file_id") and right.get("record_id")!=left.get("record_id"):
                        sources.append(evidence(right,"source_b",r["right_value"]))
                except (ValueError,OSError,ProtectedFile):
                    skipped+=1;continue
                check=r["check_id"]
                title="Engineering comparison requires review";domain="engineering"
                description="Stored comparison indicates a difference. Review original evidence and assumptions. No engineering approval or financial impact inferred."
                suggested_action="Verify source location and applicable context before deciding."
                if check=="cost_cached_error_v1":
                    domain="cost"
                    raw_err=parse(r["left_value"])
                    tokens=[]
                    if isinstance(raw_err,list):
                        for item in raw_err:
                            if isinstance(item,dict) and item.get("error"):
                                tok=str(item["error"])
                                if tok not in tokens: tokens.append(tok)
                    elif raw_err:
                        tokens.append(str(raw_err))
                    tok_label=", ".join(tokens) if tokens else "formula error"
                    loc_label=str(left.get("locator") or "workbook cell")
                    title=f"Cached spreadsheet error ({tok_label}) at {loc_label}"
                    description=(
                        f"Submitted Excel cell {loc_label} contains cached error {tok_label}; "
                        "downstream totals/calculations are unreliable until repaired in the source workbook."
                    )
                    suggested_action=f"Repair the broken formula ({tok_label}) at {loc_label} in the consultant workbook before accepting totals."
                elif check.startswith("cost_"):
                    title="Cost arithmetic discrepancy";domain="cost"
                elif check.startswith("schedule_"):
                    title="Schedule comparison difference";domain="schedule"
                elif check.startswith("rule_numeric"):
                    title="Registered rule comparison difference";domain="standards"
                elif check.startswith("geometry_"):
                    title="Geometry consistency difference";domain="geometry"
                f=dict(run_id=run_id,domain=domain,severity="advisory",tier="tier_1",status="needs_review",title=title,description=description,rule_or_method="comparison:"+cid+" "+r["method"],suggested_action=suggested_action,applicability_assumptions="Automated comparison, pending officer review")
                if check.startswith("rule_numeric_v1:"):
                    rid=right.get("requirement_id")
                    if rid and db.op.rows("SELECT requirement_id FROM requirements WHERE run_id=? AND requirement_id=?",(run_id,rid)):
                        f.update(requirement_id=rid,code_clause_ref=right.get("clause"))
                fid=db.save_finding(f,sources); existing[cid]=fid;out.append(fid)
            return dict(created=len(out),finding_ids=out,reused=reused,skipped=skipped,remaining=pending,review_required=True)
