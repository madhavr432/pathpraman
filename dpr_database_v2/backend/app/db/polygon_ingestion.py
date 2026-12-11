"""Bounded KML/KMZ polygon discovery and source-bound reviewer mapping."""
from pathlib import Path
from .local_ingestion import checked_zip,verified_bytes,xml_coords
from .engineering_validation import parse
from .gis_validation import scope,finite

def polygon_rows(file_id,data,ext,digest):
    from defusedxml.ElementTree import fromstring
    limit=20*1024*1024
    if ext==".kmz":
        with checked_zip(data) as z:
            entries=[e for e in z.infolist() if e.filename.lower().endswith(".kml")]
            if not entries or len(entries)>20 or sum(e.file_size for e in entries)>limit:raise ValueError("Polygon KML expansion budget exceeded")
            payloads=[(e.filename,z.read(e)) for e in entries]
    elif ext==".kml" and len(data)<=limit:payloads=[("source.kml",data)]
    else:raise ValueError("Bounded KML or KMZ source required")
    rows=[];skipped=0;vertices=0;polygons=0
    for name,payload in payloads:
        root=fromstring(payload)
        if root.tag not in ("{http://www.opengis.net/kml/2.2}kml","kml"):raise ValueError("Unsupported KML root")
        for i,pm in enumerate(root.findall(".//{*}Placemark"),1):
            for j,p in enumerate(pm.findall(".//{*}Polygon"),1):
                polygons+=1
                if polygons>1000:raise ValueError("Polygon count budget exceeded")
                outer=p.findall("{*}outerBoundaryIs")
                holes=p.findall("{*}innerBoundaryIs")
                try:
                    if len(outer)!=1:raise ValueError("One exterior required")
                    rings=outer[0].findall("{*}LinearRing")
                    if len(rings)!=1:raise ValueError("One exterior ring required")
                    coords=xml_coords(rings[0].findtext("{*}coordinates"))
                    if not 4<=len(coords)<=10000 or coords[0]!=coords[-1]:raise ValueError("Closed bounded ring required")
                except ValueError:
                    skipped+=1;continue
                vertices+=len(coords)
                if vertices>100000:raise ValueError("Polygon vertex budget exceeded")
                loc=f"{name}: placemark {i}, polygon {j}"
                rows.append(dict(file_id=file_id,feature_id=f"{name}:{i}:polygon:{j}",geometry_type="Polygon",source_locator=loc,raw=dict(crs="EPSG:4326",coordinates=coords,has_holes=bool(holes),interior_ring_count=len(holes),source_sha256=digest,polygon_candidate_version=1),extraction_status="unverified"))
    return rows,skipped

def extract_polygons(db,run,fid):
    with db.lock:
        f,data=verified_bytes(db,run,fid)
        rows,skipped=polygon_rows(fid,data,Path(f["relative_path"]).suffix.lower(),f["sha256"])
        ids=db.analytical.save_rows(run,"kmz_features",rows) if rows else []
        return dict(polygon_candidates=len(ids),polygon_skipped=skipped,record_ids=ids,review_required=True)

def review_polygon(db,run,rid,body,principal):
    from shapely.geometry import Polygon
    with db.lock:
        candidates=[r for r in db.analytical.list_rows(run,"kmz_features") if r["record_id"]==rid]
        if len(candidates)!=1:raise ValueError("Polygon candidate not found in run")
        row=candidates[0];fid=row["file_id"]
        f,data=verified_bytes(db,run,fid)
        if f["ingestion_status"] in ("failed","protected") or f["sha256"]!=body["sha256"]:raise ValueError("Source unavailable or digest mismatch")
        fresh,_=polygon_rows(fid,data,Path(f["relative_path"]).suffix.lower(),f["sha256"])
        source=next((r for r in fresh if r["source_locator"]==row["source_locator"] and r["feature_id"]==row["feature_id"]),None)
        raw=parse(row["raw_json"])
        if source is None or source["raw"]!=raw or row["extraction_status"]!="unverified" or row["geometry_type"]!="Polygon":raise ValueError("Candidate differs from actual source polygon")
        if raw["has_holes"]:raise ValueError("Polygons with holes require a separate reviewed method")
        coords=raw["coordinates"]
        if any(not -80<=c[1]<=84 for c in coords) or max(c[0] for c in coords)-min(c[0] for c in coords)>2 or max(c[1] for c in coords)-min(c[1] for c in coords)>2:raise ValueError("Local UTM extent required")
        p=Polygon(coords)
        if not p.is_valid or p.is_empty or p.area<=0:raise ValueError("Invalid polygon geometry")
        scope(body)
        role=body["geometry_role"]
        if not body["review_note"].strip():raise ValueError("Reviewer note required")
        context={k:body[k] for k in ("geometry_role","alignment_id","revision","chainage_basis","coverage_id","review_note")}
        if role=="earthwork_corridor":
            if not body.get("vertical_datum") or body.get("elevation_unit")!="m" or body.get("volume_basis")!="unadjusted_in_situ_geometric":raise ValueError("Explicit earthwork datum and volume basis required")
            for k in ("stated_cut_m3","stated_fill_m3"):
                v=body.get(k)
                if v is not None and (not finite(v) or not 0<=v<=1e12):raise ValueError("Invalid stated volume")
            context.update({k:body.get(k) for k in ("vertical_datum","elevation_unit","volume_basis","stated_cut_m3","stated_fill_m3")})
        elif role not in ("required_land","documented_acquired_land"):raise ValueError("Unsupported polygon role")
        elif any(body.get(k) is not None for k in ("vertical_datum","elevation_unit","volume_basis","stated_cut_m3","stated_fill_m3")):raise ValueError("Land polygon must not include earthwork metadata")
        reviewed={**raw,**context,"polygon_review_version":1,"candidate_record_id":rid,"reviewed_by":principal}
        prior=[r for r in db.analytical.list_rows(run,"kmz_features") if r["file_id"]==fid and parse(r["raw_json"]).get("candidate_record_id")==rid]
        if prior:
            if len(prior)!=1 or parse(prior[0]["raw_json"])!=reviewed:raise ValueError("Conflicting polygon review; create new run")
            return dict(record_id=prior[0]["record_id"],reused=True,review_required=True)
        reviewed_row={**source,"raw":reviewed,"extraction_status":"verified"}
        out=db.analytical.save_rows(run,"kmz_features",[reviewed_row])[0]
        db.log_event(run,"polygon_review","info","Polygon metadata attested by "+principal)
        return dict(record_id=out,reused=False,review_required=True)
