"""Bounded offline extraction from registered, hash-verified local uploads.

Candidates are not engineering-verified. No cloud calls, OCR downloads, macros,
or assumed alignment/currency/units. Retrying the same file is idempotent.
"""
import hashlib,io,json,math,os,re,zipfile
from pathlib import Path
from .common import path_in,safe_relative,js
from .engineering_validation import EngineeringValidation
from .pdf_io import read_pdf_info

MAX_FILE=512*1024*1024
MAX_EXPANDED=1024*1024*1024
MAX_TEXT=20*1024*1024
PAT=re.compile(r"(?m)^\s*(\d+)\s+(\d{1,5}\+\d{3})\s+(\d{1,5}\+\d{3})\s+(\d+)\s+(TCS\s*-\s*\d+[A-Z]?)\b")
class ProtectedFile(ValueError): pass
def metres(s):
    a,b=s.split("+"); return int(a)*1000+int(b)
def verified_bytes(db,run_id,file_id):
    f=db.op.file(run_id,file_id)
    if f["ingestion_status"]=="protected": raise ProtectedFile("Protected source")
    p=path_in(db.op.run_root(run_id),f["relative_path"],exists=True)
    if not f["relative_path"].startswith("uploads/") or not p.is_file(): raise ValueError("Invalid registered source")
    if p.stat().st_size>MAX_FILE or p.stat().st_size!=f["size_bytes"]: raise ValueError("Source size mismatch or limit")
    with p.open("rb") as stream: data=stream.read(MAX_FILE+1)
    if len(data)!=f["size_bytes"] or hashlib.sha256(data).hexdigest()!=f["sha256"]: raise ValueError("Source hash mismatch")
    return f,data
def checked_zip(data):
    z=zipfile.ZipFile(io.BytesIO(data))
    try:
        entries=z.infolist()
        if len(entries)>10000 or sum(x.file_size for x in entries)>MAX_EXPANDED: raise ValueError("Archive expansion limit")
        names=set()
        for x in entries:
            safe_relative(x.filename.rstrip("/"))
            if x.filename in names or x.flag_bits&1: raise ValueError("Duplicate or encrypted archive entry")
            names.add(x.filename)
        return z
    except Exception: z.close(); raise
def xml_coords(s):
    out=[]
    for item in (s or "").split():
        parts=item.split(",")
        if len(parts) not in (2,3): raise ValueError("Invalid coordinate")
        v=[float(x) for x in parts]
        if not all(math.isfinite(x) for x in v) or not(-180<=v[0]<=180 and -90<=v[1]<=90): raise ValueError("Invalid coordinate")
        out.append(v[:2])
        if len(out)>100000: raise ValueError("Coordinate limit")
    return out
class LocalIngestion:
    def __init__(self,db): self.db=db
    def extract(self,run_id,file_id,*,max_cad_pages=4):
        db=self.db
        with db.lock:
            initial=db.op.file(run_id,file_id)
            if initial["ingestion_status"]=="protected": return dict(file_id=file_id,status="protected",summary={},warnings=["Protected source"],review_required=True)
            db.update_file_status(run_id,file_id,"processing")
            try:
                f,data=verified_bytes(db,run_id,file_id)
                ext=Path(f["relative_path"]).suffix.lower()
                if ext not in (".pdf",".xlsx",".pptx",".kmz",".kml"): raise ValueError("Unsupported file format")
                docs=[]; rows={}; warnings=[]; totals={}
                if ext==".pdf":
                    cad_cap = max_cad_pages if (max_cad_pages is not None and len(data) > 50 * 1024 * 1024) else None
                    try: total_pages,_,texts=read_pdf_info(data,extract_text=True,max_text_bytes=MAX_TEXT,max_text_pages=cad_cap)
                    except PermissionError as exc: raise ProtectedFile("Password protected PDF") from exc
                    if total_pages>1500: raise ValueError("Page limit")
                    if f["page_count"] is not None and f["page_count"]!=total_pages: raise ValueError("Page count mismatch")
                    from .schedule_parsers import (
                        parse_schedule_a_pdf_pages,
                        parse_schedule_b_pdf_pages,
                        parse_tcs_pdf_pages,
                    )
                    missing=0
                    for i,text in enumerate(texts,1):
                        if cad_cap is not None and i > cad_cap:
                            docs.append({"locator":f"page {i}","text":"","status":"cad_sheet_deferred"})
                            continue
                        if not text.strip(): missing+=1
                        docs.append({"locator":f"page {i}","text":text,"status":"uncertain" if not text.strip() else "unverified"})
                    fname=Path(f["relative_path"]).name
                    parse_pages=texts[:cad_cap] if cad_cap is not None else texts
                    joined_head="\n".join(parse_pages[:2]).lower()
                    if "schedule b" in joined_head or "schedule_b" in fname.lower() or "schedule-b" in fname.lower():
                        parsed=parse_schedule_b_pdf_pages(parse_pages,fname,file_id=file_id)
                    elif "schedule a" in joined_head or "schedule_a" in fname.lower() or "schedule-a" in fname.lower():
                        parsed=parse_schedule_a_pdf_pages(parse_pages,fname,file_id=file_id)
                    else:
                        parsed=parse_tcs_pdf_pages(parse_pages,fname,file_id=file_id)
                    candidates=[
                        {**r,"extraction_status":"unverified" if r["extraction_status"]=="verified" else "uncertain"}
                        for r in parsed["schedule_rows"]
                    ]
                    tcs_candidates=[
                        {**r,"extraction_status":"unverified" if r["extraction_status"]=="verified" else "uncertain"}
                        for r in parsed.get("tcs_rows",[])
                    ]
                    rows["schedule_rows"]=candidates
                    if tcs_candidates:
                        rows["tcs_rows"]=tcs_candidates
                    totals.update(pages=total_pages,empty_text_pages=missing,schedule_candidates=len(candidates),tcs_candidates=len(tcs_candidates))
                    if cad_cap is not None and total_pages > cad_cap:
                        totals["cad_deferred_pages"]=total_pages-cad_cap
                        warnings.append(f"Large CAD PDF (>50 MiB): extracted first {cad_cap} pages cleanly; remaining {total_pages-cad_cap} A1 sheets require targeted CropBox/visual review")
                    warnings.append("Native text only; visual tables/OCR and alignment context require review")
                elif ext==".xlsx":
                    import openpyxl
                    from .boq_extract import candidates
                    with checked_zip(data): pass
                    w=openpyxl.load_workbook(io.BytesIO(data),data_only=False,keep_links=False)
                    c=openpyxl.load_workbook(io.BytesIO(data),data_only=True,keep_links=False)
                    try:
                        if len(c.worksheets)>200 or sum(len(s._cells) for s in c)>2_000_000: raise ValueError("Workbook cell budget")
                        if f["sheet_count"] is not None and f["sheet_count"]!=len(c.worksheets): raise ValueError("Sheet count mismatch")
                        cand=list(candidates(w,c,max_rows=50000))
                        # Unknown units make these unsuitable for normalized numerical rows.
                        docs.extend({"locator":r["source_locator"],"candidate":r} for r in cand)
                        errors=[]; sheet_row_caps={}
                        for s in c:
                            sheet_row_caps[s.title]=max(5000,max((r for r,_ in s._cells),default=0)+500)
                            for (_,_),cell in sorted(s._cells.items()):
                                if cell.data_type=="e":
                                    errors.append(dict(file_id=file_id,sheet_name=s.title,row_ref=cell.coordinate,source_locator=s.title+"!"+cell.coordinate,formula_status=cell.value,raw={"record_kind":"cached_error","sheet_state":s.sheet_state},extraction_status="verified"))
                        normal_count=len(errors); normal_keys={(r["sheet_name"],r["row_ref"]) for r in errors}
                        stream=openpyxl.load_workbook(io.BytesIO(data),read_only=True,data_only=True,keep_links=False)
                        extra=0
                        try:
                            for s in stream:
                                row_cap=sheet_row_caps.get(s.title,5000)
                                for r_idx,row in enumerate(s.iter_rows(),1):
                                    if r_idx>row_cap: break
                                    for cell in row:
                                        if cell.data_type!="e" or (s.title,cell.coordinate) in normal_keys: continue
                                        extra+=1
                                        docs.append({"locator":s.title+"!"+cell.coordinate,"status":"uncertain","cached_error":cell.value,"reason":"Raw streaming reader exposes cell suppressed by normal workbook view; verify merged range"})
                                        errors.append(dict(file_id=file_id,sheet_name=s.title,row_ref=cell.coordinate,source_locator=s.title+"!"+cell.coordinate,formula_status=cell.value,raw={"record_kind":"cached_error","sheet_state":s.sheet_state,"stream_only":True},extraction_status="uncertain"))
                        finally: stream.close()
                        rows["cost_rows"]=errors
                        totals.update(sheets=len(c.worksheets),boq_candidates=len(cand),cached_errors=len(errors),normal_view_errors=normal_count,stream_only_errors=extra)
                        warnings.append("BOQ currency, units and membership unverified; cached errors are not fresh recalculation")
                    finally: w.close(); c.close()
                elif ext==".pptx":
                    from pptx import Presentation
                    with checked_zip(data): pass
                    deck=Presentation(io.BytesIO(data))
                    if len(deck.slides)>1000: raise ValueError("Slide limit")
                    if f["slide_count"] is not None and f["slide_count"]!=len(deck.slides): raise ValueError("Slide count mismatch")
                    for i,slide in enumerate(deck.slides,1):
                        text="\n".join(s.text for s in slide.shapes if s.has_text_frame)
                        docs.append({"locator":f"slide {i}","text":text,"status":"unverified"})
                    totals["slides"]=len(deck.slides); warnings.append("Text shapes only; charts, images and visual tables not verified")
                else:
                    from defusedxml.ElementTree import fromstring
                    if ext==".kmz":
                        with checked_zip(data) as z:
                            names=[x for x in z.namelist() if x.lower().endswith(".kml")]
                            if not names or len(names)>20: raise ValueError("Unsupported KMZ layout")
                            payloads=[(n,z.read(n)) for n in names]
                    else: payloads=[("source.kml",data)]
                    from geographiclib.geodesic import Geodesic
                    geoms=[]
                    for name,payload in payloads:
                        root=fromstring(payload)
                        for i,element in enumerate(root.findall(".//{*}Placemark"),1):
                            for j,line in enumerate(element.findall(".//{*}LineString"),1):
                                coords=xml_coords(line.findtext("{*}coordinates"))
                                if len(coords)<2: continue
                                length=sum(Geodesic.WGS84.Inverse(a[1],a[0],b[1],b[0])["s12"] for a,b in zip(coords,coords[1:]))
                                loc=f"{name}: placemark {i}, line {j}"
                                geoms.append(dict(file_id=file_id,feature_id=f"{name}:{i}:{j}",geometry_type="LineString",length_m=length,start_coord=coords[0],end_coord=coords[-1],source_locator=loc,raw={"crs":"EPSG:4326","coordinates":coords,"length_basis":"horizontal_geodesic","derived_length":True},units={"length_m":"m"},extraction_status="unverified"))
                                if len(geoms)>10000: raise ValueError("Geometry limit")
                    rows["kmz_features"]=geoms; totals["line_candidates"]=len(geoms); warnings.append("Derived horizontal length only; alignment identity and altitude not verified")
                payload={"version":"local-ingestion-v1","source_sha256":f["sha256"],"format":ext,"documents":docs,"summary":totals,"warnings":warnings}
                content=js(payload).encode("utf-8")
                if len(content)>MAX_TEXT: raise ValueError("Extraction artifact limit")
                relative=f"extracted/{file_id}-local-v1.json"
                p=path_in(db.op.run_root(run_id),relative)
                can_upgrade=False
                if p.exists() and p.read_bytes()!=content:
                    try:
                        prev=json.loads(p.read_bytes().decode("utf-8"))
                        if (
                            prev.get("source_sha256")==f["sha256"]
                            and int((prev.get("summary") or {}).get("cad_deferred_pages") or 0) > int(totals.get("cad_deferred_pages") or 0)
                        ):
                            can_upgrade=True
                    except Exception:
                        can_upgrade=False
                    if not can_upgrade:
                        raise ValueError("Extraction artifact differs; create new run for revised extraction")
                if not p.exists() or can_upgrade:
                    tmp=p.with_suffix(".tmp"); tmp.write_bytes(content); os.replace(tmp,p)
                for table,batch in rows.items():
                    for start in range(0,len(batch),100): db.analytical.save_rows(run_id,table,batch[start:start+100])
                db.save_extracted_records(run_id,[dict(file_id=file_id,extractor_name="local-ingestion-v1",record_type="candidate_document",source_locator="document",output_path=relative,status="uncertain")])
                if ext in (".kml",".kmz"):
                    from .polygon_ingestion import extract_polygons
                    try:
                        polygons=extract_polygons(db,run_id,file_id)
                        totals.update(polygon_candidates=polygons["polygon_candidates"],polygon_skipped=polygons["polygon_skipped"])
                        if polygons["polygon_candidates"]:warnings.append("Polygon candidates require explicit review; holes unsupported for area checks")
                        if polygons["polygon_skipped"]:warnings.append("Invalid or unsupported polygons skipped")
                    except ValueError:
                        warnings.append("Polygon extraction deferred; source exceeds bounds or is unsupported")
                db.update_file_status(run_id,file_id,"uncertain","Partial extraction; domain review required")
                return dict(file_id=file_id,status="uncertain",summary=totals,warnings=warnings,artifact=relative,review_required=True)
            except ProtectedFile:
                db.update_file_status(run_id,file_id,"protected","Protected source")
                return dict(file_id=file_id,status="protected",summary={},warnings=["Protected source"],review_required=True)
            except Exception:
                db.update_file_status(run_id,file_id,"failed","Local extraction failed; retry identical source after review")
                raise
