"""Hash-checked GeoTIFF metadata inspection and explicit reviewer attestation.
Inspection confirms physical raster structure; vertical datum and surface role are human attestations.
"""
import math
from pathlib import Path
from .common import js,now,uid
from .local_ingestion import verified_bytes
from .engineering_validation import parse
from .gis_validation import scope

def is_raster(f):
    return Path(f["relative_path"]).suffix.lower() in (".tif",".tiff")

def inspect_raster(db,run,fid):
    f,data=verified_bytes(db,run,fid)
    if not is_raster(f):raise ValueError("Registered GeoTIFF required")
    import rasterio
    from rasterio.io import MemoryFile
    from rasterio.errors import RasterioError
    try:
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",PROJ_NETWORK="OFF"):
            with MemoryFile(data) as mem:
                # Restrict GDAL driver selection to GeoTIFF; no VRT or remote dataset.
                with mem.open(driver="GTiff") as ds:
                    if ds.driver!="GTiff" or ds.count!=1 or ds.crs is None or ds.width*ds.height>4_000_000:raise ValueError("Single-band georeferenced raster within 4 million pixels required")
                    t=ds.transform
                    if not all(math.isfinite(x) for x in tuple(t)) or t.is_degenerate or t.b!=0 or t.d!=0 or t.a<=0 or t.e>=0:raise ValueError("North-up raster required")
                    if ds.scales!=(1.0,) or ds.offsets!=(0.0,) or ds.dtypes[0] not in ("int16","uint16","int32","uint32","float32","float64"):raise ValueError("Unsupported elevation storage")
                    epsg=ds.crs.to_epsg()
                    if epsg is None:raise ValueError("Identifiable EPSG CRS required")
                    return dict(file_id=fid,sha256=f["sha256"],epsg=epsg,width=ds.width,height=ds.height,transform=list(t)[:6],dtype=ds.dtypes[0],band_unit=ds.units[0] or None,review_required=True)
    except RasterioError as exc:
        raise ValueError("Invalid or unreadable GeoTIFF") from exc

def review_raster(db,run,fid,attestation,principal_id):
    if not principal_id or not isinstance(principal_id,str):raise ValueError("Reviewer identity required")
    with db.lock:
        f=db.op.file(run,fid)
        actual=inspect_raster(db,run,fid)
        a=dict(attestation);scope(a)
        if not all(isinstance(a.get(k),str) and a[k].strip() for k in ("vertical_datum","source_locator","review_note")):raise ValueError("Datum and supporting source reference required")
        if a.get("sha256")!=actual["sha256"] or a.get("epsg")!=actual["epsg"]:raise ValueError("Review digest or CRS does not match source")
        if a.get("elevation_unit")!="m" or a.get("surface_type") not in ("existing_ground","proposed_formation"):raise ValueError("Explicit metric elevation and surface role required")
        if actual["band_unit"] and actual["band_unit"].strip().lower() not in ("m","metre","metres","meter","meters"):raise ValueError("Embedded band units contradict metre declaration")
        prior=parse(f["metadata_json"])
        if "raster_review" in prior:
            old=prior["raster_review"]
            if old.get("attestation")!=a:raise ValueError("Conflicting raster review; create a new run for revised metadata")
            if f["ingestion_status"]!="processed":raise ValueError("Reviewed raster no longer processed")
            return dict(file_id=fid,status="processed",inspection=actual,review_required=True)
        review=dict(attestation=a,reviewed_by=principal_id,reviewed_at=now(),inspection=actual)
        metadata={**prior,**{k:a[k] for k in ("alignment_id","revision","chainage_basis","coverage_id","vertical_datum","elevation_unit","surface_type")},"raster_review":review}
        with db.op.conn:
            db.op.conn.execute("UPDATE files SET metadata_json=?,ingestion_status='processed',error_message=NULL WHERE run_id=? AND file_id=?",(js(metadata),run,fid))
            db.op.insert("pipeline_events",dict(event_id=uid(),run_id=run,stage="raster_review",level="info",message="Raster metadata attested by "+principal_id,created_at=now()))
        return dict(file_id=fid,status="processed",inspection=actual,review_required=True)
