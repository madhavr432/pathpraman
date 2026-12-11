"""Deterministic engineering checks; no LLM arithmetic or automatic DPR approval."""
import json
from decimal import Decimal, InvalidOperation
from collections import Counter
from .common import js,sid,now

ERRORS={"#REF!","#N/A","#DIV/0!","#VALUE!","#NAME?","#NUM!","#NULL!","#SPILL!","#CALC!"}
PARAMETERS={"curve_rows":{"radius_m","design_speed_kmph"},"tcs_rows":{"width_m"},"schedule_rows":{"length_m"},"kmz_features":{"length_m"}}
CONTEXT={"curve_rows":{"curve_type","chainage_basis","alignment_id","revision","design_speed_kmph"},
"tcs_rows":{"road_element","side","tcs_id","chainage_basis","alignment_id","revision"},
"schedule_rows":{"schedule_name","item_code","chainage_basis","alignment_id","revision"},
"kmz_features":{"geometry_type","feature_id"}}
def dec(v):
    if v is None or isinstance(v,bool): return None
    try:
        x=Decimal(str(v))
        return x if x.is_finite() else None
    except (InvalidOperation,ValueError): return None
def source(r):
    return dict(file_id=r["file_id"],record_id=r["record_id"],locator=r["source_locator"])
def parse(s):
    return json.loads(s or "{}")
def status_ok(r):
    return r["extraction_status"]=="verified"

class EngineeringValidation:
    def __init__(self,db): self.db=db
    def _result(self,run,check,r,left,right,delta,unit,result,method,right_source=None):
        fields=dict(run_id=run,check_id=check,left_source=js(source(r)),right_source=js(right_source or source(r)),
            left_value=js(left),right_value=js(right),delta=float(delta) if delta is not None else None,
            unit=unit,result_status=result,method=method)
        cid=sid("CMP",fields)
        return dict(comparison_id=cid,**fields)
    def _persist(self,results):
        # Bounded transactions on memory-constrained systems; deterministic IDs allow safe retry.
        for offset in range(0,len(results),100):
            batch=results[offset:offset+100]
            def work():
                for row in batch: self.db.analytical.insert("comparison_results",dict(row,created_at=now()),"comparison_id")
            self.db.analytical.transaction(work)
        return results
    def cost_checks(self,run_id,file_id,*,tolerance_inr="0.01"):
        tol=dec(tolerance_inr)
        if tol is None or tol<0: raise ValueError("Explicit nonnegative INR tolerance required")
        with self.db.lock:
            self.db.op.file(run_id,file_id)
            rows=[r for r in self.db.analytical.list_rows(run_id,"cost_rows") if r["file_id"]==file_id]
            counts=Counter((r["sheet_name"],r["row_ref"]) for r in rows if parse(r["raw_json"]).get("record_kind")!="cached_error")
            mapped=[r for r in rows if parse(r["raw_json"]).get("boq_review_version")==1]
            if mapped:
                from .local_ingestion import verified_bytes
                f,_=verified_bytes(self.db,run_id,file_id)
                if f["ingestion_status"] in ("failed","protected") or any(parse(r["raw_json"]).get("source_sha256")!=f["sha256"] for r in mapped):raise ValueError("Reviewed BOQ source no longer valid")
            results=[]
            for r in rows:
                raw=parse(r["raw_json"]); units=parse(r["units_json"])
                flag=r["formula_status"]; cell_errors=raw.get("cached_errors",[])
                errors=[x for x in cell_errors if isinstance(x,dict) and x.get("error") in ERRORS] if isinstance(cell_errors,list) else []
                if flag in ERRORS or errors:
                    results.append(self._result(run_id,"cost_cached_error_v1",r,errors or flag,None,None,None,
                        "difference" if status_ok(r) else "not_evaluated","Cached Excel error; impact and recalculation not established"))
                if raw.get("record_kind")=="cached_error": continue
                if raw.get("boq_review_version")==1 and flag=="cached_ok":
                    calc=raw.get("recalculation",{});a=dec(r["amount"]);v=dec(calc.get("value"))
                    comparable=status_ok(r) and counts[(r["sheet_name"],r["row_ref"])]==1 and units.get("amount")=="INR" and calc.get("status")=="recalculated_subset" and a is not None and v is not None
                    delta=a-v if comparable else None
                    results.append(self._result(run_id,"cost_formula_cache_v1",r,str(a) if a is not None else None,str(v) if comparable else None,delta,"INR","not_evaluated" if not comparable else "match" if abs(delta)<=tol else "difference","Cached amount versus safe local arithmetic subset; unsupported formulas not evaluated"))
                if raw.get("boq_review_version")==1 and raw.get("record_kind") in ("subtotal","grand_total"):continue
                q,rate,amount=(dec(r[k]) for k in ("quantity","rate","amount"))
                if raw.get("record_kind")!="line_item" or not status_ok(r) or counts[(r["sheet_name"],r["row_ref"])]!=1 or flag not in ("ok","cached_ok","literal") or None in (q,rate,amount):
                    result="not_evaluated"; expected=delta=None; why="Missing/unverified/duplicate row, non-line-item or unavailable formula result"
                elif not units.get("quantity") or units.get("rate")!="INR/"+units["quantity"] or units.get("amount")!="INR":
                    result="not_evaluated"; expected=delta=None; why="Unit mismatch or unknown currency"
                else:
                    expected=q*rate; delta=amount-expected
                    result="match" if abs(delta)<=tol else "difference"
                    why="Quantity times rate versus stated amount; explicit arithmetic tolerance INR "+str(tol)
                results.append(self._result(run_id,"cost_line_arithmetic_v1",r,str(amount) if amount is not None else None,
                    str(expected) if expected is not None else None,delta,"INR",result,why))
            return self._persist(results)
    def evaluate_rule(self,run_id,requirement_id,file_id):
        """Evaluate only approved, applicable, source-linked numeric rules; fail closed."""
        with self.db.lock:
            self.db.op.file(run_id,file_id)
            rule=self.db.op.one("SELECT * FROM requirements WHERE run_id=? AND requirement_id=?",(run_id,requirement_id))
            if rule["verification_status"]!="verified" or rule["applicability"]!="applicable" or not all(rule[k] for k in ("edition_year","clause_ref","authoritative_source","units")):
                return {"status":"not_evaluated","reason":"Rule not verified/applicable with complete citation and units","results":[]}
            from .rule_registry import validate_logic
            from .local_ingestion import verified_bytes
            cfg=parse(rule["rule_logic_json"])
            # Contract exceptions require separately resolved approved applicability, not guessed precedence.
            if rule["exception_source"]:
                exc_res=cfg.get("_exception_resolution") if isinstance(cfg,dict) else None
                if isinstance(exc_res,dict) and exc_res.get("status")=="approved" and exc_res.get("approved_by") and exc_res.get("exception_file_id") and exc_res.get("exception_locator"):
                    try:
                        exc_file=self.db.op.file(run_id,exc_res["exception_file_id"])
                        if exc_file["ingestion_status"]=="processed":
                            _,_=verified_bytes(self.db,run_id,exc_file["file_id"])
                            if exc_res.get("exception_sha256")==exc_file["sha256"]:
                                return {"status":"exception","reason":"Verified contract exception applies","exception_source":rule["exception_source"],"exception_locator":exc_res["exception_locator"],"results":[]}
                    except Exception:
                        pass
                return {"status":"not_evaluated","reason":"Contract exception requires explicit resolution","results":[]}
            table,param,op,lo,hi,context=validate_logic(cfg,rule["units"],stored=True)
            if cfg.get("rule_source_type")=="curated_registry" and not cfg.get("standard_file_id"):
                target_file,_=verified_bytes(self.db,run_id,file_id)
                if target_file["ingestion_status"] in ("failed","protected"):raise ValueError("Engineering source unavailable")
                target=dict(locator=cfg["standard_locator"],requirement_id=requirement_id,edition=rule["edition_year"],clause=rule["clause_ref"],authoritative_source=rule["authoritative_source"])
            else:
                standard=self.db.op.file(run_id,cfg["standard_file_id"])
                if standard["ingestion_status"]!="processed": return {"status":"not_evaluated","reason":"Standard source not processed","results":[]}
                if standard["file_id"]==file_id: raise ValueError("Standard and engineering source must be distinct")
                std,_=verified_bytes(self.db,run_id,standard["file_id"])
                reviewed=cfg.get("_review")
                if reviewed is not None:
                    if not isinstance(reviewed,dict) or reviewed.get("standard_sha256")!=std["sha256"]:raise ValueError("Approved standard digest mismatch")
                    target_file,_=verified_bytes(self.db,run_id,file_id)
                    if target_file["ingestion_status"] in ("failed","protected"):raise ValueError("Engineering source unavailable")
                target=dict(file_id=standard["file_id"],locator=cfg["standard_locator"],requirement_id=requirement_id,edition=rule["edition_year"],clause=rule["clause_ref"],source_sha256=standard["sha256"])
            results=[]
            for r in self.db.analytical.list_rows(run_id,table):
                if r["file_id"]!=file_id: continue
                value=dec(r[param]); applicable=all(r.get(k)==v for k,v in context.items())
                comparable=applicable and status_ok(r) and value is not None and parse(r["units_json"]).get(param)==rule["units"]
                if comparable:
                    ok=(op=="min" and value>=lo) or (op=="max" and value<=hi) or (op=="range" and lo<=value<=hi)
                    result="match" if ok else "difference"
                else: result="not_evaluated"
                results.append(self._result(run_id,"rule_numeric_v1:"+requirement_id,r,str(value) if value is not None else None,
                    dict(operator=op,minimum=str(lo) if lo is not None else None,maximum=str(hi) if hi is not None else None,context=context),
                    None,rule["units"],result,"Registered rule evaluation; officer review required",target))
            return {"status":"evaluated" if any(r["result_status"]!="not_evaluated" for r in results) else "not_evaluated","results":self._persist(results)}

    def total_checks(self,run_id,file_id,*,tolerance_inr="0.01"):
        from .engineering_extended import total_checks
        return total_checks(self,run_id,file_id,tolerance_inr=tolerance_inr)
    def geometry_checks(self,run_id,file_id,*,tolerance_m="0.01"):
        from .engineering_extended import geometry_checks
        return geometry_checks(self,run_id,file_id,tolerance_m=tolerance_m)
