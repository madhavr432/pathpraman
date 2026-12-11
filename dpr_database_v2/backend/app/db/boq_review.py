"""Source-verified, explicit officer BOQ cell mapping; no inferred units or pricing approval."""
import io, re
from pathlib import Path
from .engineering_validation import parse, dec
from .local_ingestion import verified_bytes, checked_zip
from .formula_recalc import FormulaRecalculator
from .boq_extract import numeric

def _cell_ref(ref):
    from openpyxl.utils.cell import range_boundaries
    if not isinstance(ref,str) or not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}",ref):raise ValueError("Explicit uppercase single-cell reference required")
    col,row,_,_=range_boundaries(ref)
    if not 1<=col<=16384 or not 1<=row<=1048576:raise ValueError("Cell outside Excel bounds")
    return ref

def save_reviewed_boq(db,run,fid,sha256,mappings,reviewer):
    import openpyxl
    if not reviewer or not 1<=len(mappings)<=100:raise ValueError("Reviewer and 1..100 mappings required")
    with db.lock:
        f,data=verified_bytes(db,run,fid)
        if len(data)>20*1024*1024:raise ValueError("Reviewed workbook exceeds 20 MiB budget")
        if f["sha256"]!=sha256 or Path(f["relative_path"]).suffix.lower()!=".xlsx" or f["ingestion_status"] in ("failed","protected"):raise ValueError("Reviewed source must match registered workbook hash")
        with checked_zip(data):pass
        # Bound worksheet dimensions before loading formula and cached workbooks.
        scan=openpyxl.load_workbook(io.BytesIO(data),read_only=True,data_only=True,keep_links=False)
        try:
            if len(scan.worksheets)>200 or any(s.max_row is None or s.max_column is None for s in scan) or sum(s.max_row*s.max_column for s in scan)>2_000_000:raise ValueError("Workbook dimension budget exceeded")
        finally:scan.close()
        w=openpyxl.load_workbook(io.BytesIO(data),data_only=False,keep_links=False)
        c=openpyxl.load_workbook(io.BytesIO(data),data_only=True,keep_links=False)
        try:
            if sum(s.max_row*s.max_column for s in w)>2_000_000 or sum(s.max_row*s.max_column for s in c)>2_000_000:raise ValueError("Workbook cell budget exceeded")
            previous=[r for r in db.analytical.list_rows(run,"cost_rows") if r["file_id"]==fid]
            by_id={r["record_id"]:r for r in previous}
            locations={}
            for r in previous:
                if parse(r["raw_json"]).get("record_kind")!="cached_error":locations.setdefault((r["sheet_name"],r["row_ref"]),[]).append(r)
            seen=set();new=[];results=[];new_positions=[];recalc=FormulaRecalculator(w,max_cells=10000)
            visits=0
            def members_leaves(rid,trail):
                nonlocal visits
                visits+=1
                if visits>20000:raise ValueError("Total traversal budget exceeded")
                if rid in trail or len(trail)>=32 or rid not in by_id:raise ValueError("Invalid or missing total member")
                r=by_id[rid];raw=parse(r["raw_json"])
                if r["extraction_status"]!="verified" or raw.get("boq_review_version")!=1 or raw.get("source_sha256")!=sha256 or parse(r["units_json"]).get("amount")!="INR" or dec(r["amount"]) is None:raise ValueError("Total members must be previously reviewed source-linked INR rows")
                if raw.get("record_kind")=="line_item":return {rid}
                ids=raw.get("member_record_ids")
                if raw.get("record_kind") not in ("subtotal","grand_total") or not isinstance(ids,list) or not 1<=len(ids)<=99:raise ValueError("Invalid total membership")
                leaves=set()
                for child in ids:
                    sub=members_leaves(child,trail|{rid})
                    if leaves&sub:raise ValueError("Overlapping total membership")
                    leaves.update(sub)
                    if len(leaves)>10000:raise ValueError("Total leaf budget exceeded")
                return leaves
            for m in mappings:
                sheet=m["sheet_name"];kind=m["record_kind"];a=_cell_ref(m["amount_cell"]);key=(sheet,a)
                if sheet not in w.sheetnames or sheet not in c.sheetnames or key in seen:raise ValueError("Invalid worksheet or duplicate amount cell")
                seen.add(key)
                if m.get("currency")!="INR" or not m.get("review_note","").strip():raise ValueError("Explicit INR currency and reviewer note required")
                ws=w[sheet];cs=c[sheet]
                def read(ref):
                    ref=_cell_ref(ref)
                    from openpyxl.utils.cell import range_boundaries
                    col,row,_,_=range_boundaries(ref)
                    if row>ws.max_row or col>ws.max_column:raise ValueError("Mapped cell outside source worksheet")
                    fc=ws[ref];cc=cs[ref]
                    if fc.row>ws.max_row or fc.column>ws.max_column or not numeric(cc.value) or abs(cc.value)>1e15:raise ValueError("Mapped cell requires bounded numeric source value")
                    if fc.data_type not in ("n","f"):raise ValueError("Mapped cell is not numeric or a formula")
                    return cc.value,fc
                amount,amount_fc=read(a)
                raw=dict(record_kind=kind,boq_review_version=1,source_sha256=sha256,reviewed_by=reviewer,review_note=m["review_note"],cells={"amount":a})
                units={"amount":"INR"};quantity=rate=None
                if kind=="line_item":
                    q=_cell_ref(m.get("quantity_cell"));r=_cell_ref(m.get("rate_cell"))
                    unit=m.get("quantity_unit")
                    if not isinstance(unit,str) or not unit.strip() or unit!=unit.strip() or "/" in unit or len({q,r,a})!=3 or m.get("member_record_ids"):raise ValueError("Distinct line-item cells and explicit quantity unit required")
                    quantity,qfc=read(q);rate,rfc=read(r)
                    if qfc.row!=amount_fc.row or rfc.row!=amount_fc.row:raise ValueError("Line item cells must share a worksheet row")
                    raw["cells"].update(quantity=q,rate=r);units.update(quantity=unit,rate="INR/"+unit)
                elif kind in ("subtotal","grand_total"):
                    ids=m.get("member_record_ids",[])
                    if m.get("quantity_cell") or m.get("rate_cell") or m.get("quantity_unit") or not 1<=len(ids)<=99 or len(set(ids))!=len(ids):raise ValueError("Explicit distinct prior member IDs required for total")
                    found=set()
                    for rid in ids:
                        sub=members_leaves(rid,set())
                        if found&sub:raise ValueError("Overlapping total membership")
                        found.update(sub)
                        if len(found)>10000:raise ValueError("Total leaf budget exceeded")
                        member=by_id[rid]
                        if (member["sheet_name"],member["row_ref"])==key or kind=="subtotal" and member["sheet_name"]!=sheet:raise ValueError("Self membership or cross-sheet subtotal")
                    raw["member_record_ids"]=ids
                else:raise ValueError("Unsupported BOQ record kind")
                if amount_fc.data_type=="f":
                    raw["amount_formula"]=amount_fc.value
                    raw["recalculation"]=recalc.evaluate(sheet,a)
                else:raw["recalculation"]={"status":"literal"}
                status="cached_ok" if amount_fc.data_type=="f" else "literal"
                row=dict(file_id=fid,sheet_name=sheet,row_ref=a,source_locator=sheet+"!"+a,quantity=quantity,rate=rate,amount=amount,formula_status=status,raw=raw,units=units,extraction_status="verified")
                old=locations.get(key,[])
                if old:
                    if len(old)!=1 or parse(old[0]["raw_json"])!=raw or parse(old[0]["units_json"])!=units or any(old[0][k]!=row[k] for k in ("quantity","rate","amount","formula_status","source_locator")):raise ValueError("Conflicting mapped cell; use a new run for revised review")
                    results.append(old[0]["record_id"])
                else:
                    new_positions.append(len(results));results.append(None);new.append(row)
            ids=db.analytical.save_rows(run,"cost_rows",new) if new else []
            for pos,rid in zip(new_positions,ids):results[pos]=rid
            if ids:db.log_event(run,"boq_review","info","BOQ source-cell mappings attested by "+reviewer+"; count="+str(len(ids)))
            return dict(file_id=fid,record_ids=results,created=len(ids),reused=len(results)-len(ids),review_required=True)
        finally:w.close();c.close()
