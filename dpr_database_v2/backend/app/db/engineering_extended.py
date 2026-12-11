"""Explicit BOQ membership and geometry consistency; no inferred contractual thresholds."""
import math
from collections import Counter
from decimal import Decimal
from .engineering_validation import dec,parse,status_ok,source

def total_checks(engine,run_id,file_id,*,tolerance_inr="0.01"):
    tol=dec(tolerance_inr)
    if tol is None or tol<0: raise ValueError("Invalid tolerance")
    db=engine.db
    with db.lock:
        db.op.file(run_id,file_id)
        rows=[r for r in db.analytical.list_rows(run_id,"cost_rows") if r["file_id"]==file_id]
        by_id={r["record_id"]:r for r in rows}
        counts=Counter((r["sheet_name"],r["row_ref"]) for r in rows if parse(r["raw_json"]).get("record_kind")!="cached_error")
        mapped=[r for r in rows if parse(r["raw_json"]).get("boq_review_version")==1]
        if mapped:
            from .local_ingestion import verified_bytes
            f,_=verified_bytes(db,run_id,file_id)
            if f["ingestion_status"] in ("failed","protected") or any(parse(r["raw_json"]).get("source_sha256")!=f["sha256"] for r in mapped):raise ValueError("Reviewed BOQ source no longer valid")
        def validated(row):
            return status_ok(row) and counts[(row["sheet_name"],row["row_ref"])]==1 and row["formula_status"] in ("ok","cached_ok","literal") and parse(row["units_json"]).get("amount")=="INR" and dec(row["amount"]) is not None
        visits=0
        def leaves(row,trail):
            nonlocal visits
            visits+=1
            if visits>20000 or len(trail)>=32:raise ValueError("Total membership traversal limit")
            rid=row["record_id"]; raw=parse(row["raw_json"])
            if rid in trail or not validated(row): raise ValueError("Cycle or unverified member")
            kind=raw.get("record_kind")
            if kind=="line_item": return {rid}
            ids=raw.get("member_record_ids")
            if kind not in ("subtotal","grand_total") or not isinstance(ids,list) or not ids or len(ids)>10000 or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids): raise ValueError("Invalid explicit membership")
            found=set()
            for x in ids:
                if x not in by_id: raise ValueError("Missing/out-of-file member")
                child=by_id[x]
                if kind=="subtotal" and child["sheet_name"]!=row["sheet_name"]: raise ValueError("Subtotal crosses worksheets")
                sub=leaves(child,trail|{rid})
                if found&sub: raise ValueError("Overlapping total membership")
                found.update(sub)
                if len(found)>10000:raise ValueError("Total leaf budget exceeded")
            return found
        results=[]
        for row in rows:
            raw=parse(row["raw_json"]); kind=raw.get("record_kind")
            if kind not in ("subtotal","grand_total"): continue
            expected=delta=None; refs=[]; visits=0
            try:
                leaf_ids=leaves(row,set())
                members=[by_id[x] for x in raw["member_record_ids"]]
                expected=sum((dec(x["amount"]) for x in members),Decimal(0))
                delta=dec(row["amount"])-expected
                result="match" if abs(delta)<=tol else "difference"
                refs=[source(x) for x in members]
                method="Explicit verified member amounts; nested membership checked; INR tolerance "+str(tol)+"; not a completeness or pricing approval"
            except (ValueError,RecursionError) as exc:
                result="not_evaluated"; method=str(exc)
            results.append(engine._result(run_id,"cost_total_reconciliation_v1",row,str(row["amount"]),str(expected) if expected is not None else None,delta,"INR",result,method,{"members":refs}))
        return engine._persist(results)

def geometry_checks(engine,run_id,file_id,*,tolerance_m="0.01"):
    tol=dec(tolerance_m)
    if tol is None or tol<0: raise ValueError("Invalid tolerance")
    db=engine.db
    with db.lock:
        db.op.file(run_id,file_id); results=[]
        for table in ("schedule_rows","curve_rows","kmz_features"):
            rows=[r for r in db.analytical.list_rows(run_id,table) if r["file_id"]==file_id]
            counts=Counter(r["source_locator"] for r in rows)
            for r in rows:
                if table=="kmz_features" and r["geometry_type"]=="Polygon":continue
                raw=parse(r["raw_json"]); units=parse(r["units_json"]); expected=stated=delta=None
                method="Missing verified measurements, explicit geometry or units"
                if status_ok(r) and counts[r["source_locator"]]==1:
                    if table=="schedule_rows" and r["chainage_basis"] in ("Existing","Design","Reverse") and r["alignment_id"] and r["revision"] and all(units.get(x)=="m" for x in ("chainage_start","chainage_end","length_m")):
                        a,b,stated=(dec(r[k]) for k in ("chainage_start","chainage_end","length_m"))
                        if a is not None and b is not None and b>=a: expected=b-a
                        method="Stated length versus chainage difference; assumes no station equations in interval"
                        if raw.get("station_equations") is not False: expected=None; method="Station equations not explicitly excluded"
                    elif table=="curve_rows" and r["curve_type"]=="horizontal" and raw.get("geometry_model")=="simple_circular" and units.get("radius_m")=="m" and raw.get("angle_unit")=="deg" and raw.get("arc_length_unit")=="m":
                        radius=dec(r["radius_m"]); angle=dec(raw.get("deflection_angle")); stated=dec(raw.get("arc_length"))
                        if radius is not None and radius>0 and angle is not None and 0<angle<360: expected=radius*Decimal(str(math.radians(float(angle))))
                        method="Simple circular arc length R times deflection radians; no transition curves or design adequacy claim"
                    elif table=="kmz_features" and r["geometry_type"]=="LineString" and raw.get("crs")=="EPSG:4326" and units.get("length_m")=="m" and raw.get("length_basis")=="horizontal_geodesic":
                        coords=raw.get("coordinates"); stated=dec(r["length_m"])
                        if isinstance(coords,list) and 2<=len(coords)<=100000 and all(isinstance(c,list) and len(c)==2 and all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in c) and -180<=c[0]<=180 and -90<=c[1]<=90 for c in coords):
                            from geographiclib.geodesic import Geodesic
                            expected=Decimal(str(sum(Geodesic.WGS84.Inverse(a[1],a[0],b[1],b[0])["s12"] for a,b in zip(coords,coords[1:]))))
                        method="WGS84 horizontal geodesic polyline length; excludes elevation and alignment interpolation"
                if stated is None or expected is None: result="not_evaluated"
                else: delta=stated-expected; result="match" if abs(delta)<=tol else "difference"
                results.append(engine._result(run_id,"geometry_"+table+"_v1",r,str(stated) if stated is not None else None,str(expected) if expected is not None else None,delta,"m",result,method+"; explicit tolerance m "+str(tol)))
        return engine._persist(results)
