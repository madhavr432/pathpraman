"""Bounded, local polygon coverage and raster cut/fill checks. No legal or survey approval."""
from contextlib import ExitStack
from pathlib import Path
import math
from .gis_validation import finite,number,scope
from .engineering_validation import EngineeringValidation,parse,source
from .local_ingestion import verified_bytes

class AreaVolumeValidation:
    def __init__(self,db):
        self.db=db
        self.engine=EngineeringValidation(db)
    def _polygon(self,run,rid,role):
        from shapely.geometry import Polygon
        rows=[r for r in self.db.analytical.list_rows(run,"kmz_features") if r["record_id"]==rid]
        if len(rows)!=1:raise ValueError("Polygon record not registered in run")
        r=rows[0];f,_=verified_bytes(self.db,run,r["file_id"])
        if f["ingestion_status"] in ("failed","protected") or r["extraction_status"]!="verified" or r["geometry_type"]!="Polygon":raise ValueError("Verified polygon required")
        raw=parse(r["raw_json"]);scope(raw)
        if raw.get("geometry_role")!=role:raise ValueError("Explicit polygon role required")
        coords=raw.get("coordinates")
        if raw.get("crs")!="EPSG:4326" or not isinstance(coords,list) or not 4<=len(coords)<=10000:raise ValueError("WGS84 exterior ring required")
        if any(not isinstance(c,list) or len(c)!=2 or not all(finite(x) for x in c) or not -180<=c[0]<=180 or not -80<=c[1]<=84 for c in coords) or coords[0]!=coords[-1]:raise ValueError("Invalid or open ring")
        if raw.get("has_holes") is not False:raise ValueError("Only explicitly hole-free simple polygon supported")
        poly=Polygon(coords)
        if not poly.is_valid or poly.is_empty or poly.area<=0:raise ValueError("Invalid polygon")
        return r,raw,poly
    def _local_project(self,polys,crs=None):
        from shapely import transform
        from pyproj import CRS,Transformer
        coords=[c for p in polys for c in p.exterior.coords]
        zones={min(60,int((c[0]+180)//6)+1) for c in coords}
        hemis={c[1]>=0 for c in coords}
        if len(zones)!=1 or len(hemis)!=1 or max(c[0] for c in coords)-min(c[0] for c in coords)>2 or max(c[1] for c in coords)-min(c[1] for c in coords)>2:raise ValueError("Single local UTM zone and hemisphere required")
        epsg=(32600 if next(iter(hemis)) else 32700)+next(iter(zones))
        target=CRS.from_epsg(epsg)
        if crs is not None and CRS.from_user_input(crs)!=target:raise ValueError("Raster must use matching local WGS84 UTM CRS")
        tr=Transformer.from_crs(4326,target,always_xy=True)
        result=[transform(p,tr.transform,interleaved=False) for p in polys]
        if any(not p.is_valid or not math.isfinite(p.area) or p.area<=0 for p in result):raise ValueError("Invalid projected polygon")
        return epsg,result
    def land_coverage(self,run,required_id,acquired_id,*,tolerance_m2):
        tol=number(tolerance_m2,True)
        with self.db.lock:
            a,ar,ap=self._polygon(run,required_id,"required_land")
            b,br,bp=self._polygon(run,acquired_id,"documented_acquired_land")
            if a["file_id"]==b["file_id"] or scope(ar)!=scope(br):raise ValueError("Independent sources with matching verified coverage required")
            epsg,(ap,bp)=self._local_project([ap,bp])
            outside=ap.difference(bp).area
            covered=ap.intersection(bp).area
            if not all(math.isfinite(v) for v in (outside,covered)):raise ValueError("Invalid coverage area")
            result=self.engine._result(run,"geometry_land_coverage_v1",a,{"required_m2":ap.area,"covered_m2":covered,"outside_m2":outside},{"tolerance_m2":tol},outside,"m2","match" if outside<=tol else "difference",f"Projected polygon coverage EPSG:{epsg}; documented extent only, not title or acquisition approval",source(b))
            return self.engine._persist([result])
    def _raster(self,run,fid,role,raw):
        f,data=verified_bytes(self.db,run,fid)
        if f["ingestion_status"]!="processed" or Path(f["relative_path"]).suffix.lower() not in (".tif",".tiff"):raise ValueError("Reviewed registered GeoTIFF required")
        meta=parse(f["metadata_json"])
        if meta.get("surface_type")!=role or meta.get("elevation_unit")!="m" or not raw.get("vertical_datum") or meta.get("vertical_datum")!=raw["vertical_datum"] or scope(meta)!=scope(raw):raise ValueError("Raster surface, datum, units or alignment context mismatch")
        return f,data
    def earthwork(self,run,corridor_id,ground_file_id,design_file_id,*,tolerance_m3):
        """Compare claimed cut/fill against co-registered surface differences over a reviewed corridor."""
        tol=number(tolerance_m3,True)
        with self.db.lock:
            r,raw,poly=self._polygon(run,corridor_id,"earthwork_corridor")
            if len({r["file_id"],ground_file_id,design_file_id})!=3:raise ValueError("Three distinct source files required")
            if raw.get("volume_basis")!="unadjusted_in_situ_geometric" or raw.get("elevation_unit")!="m":raise ValueError("Explicit unadjusted geometric volume basis required")
            g,gb=self._raster(run,ground_file_id,"existing_ground",raw)
            d,db=self._raster(run,design_file_id,"proposed_formation",raw)
            import rasterio
            from rasterio.io import MemoryFile
            from rasterio.features import geometry_mask
            from shapely.geometry import box
            import numpy as np
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",PROJ_NETWORK="OFF"),ExitStack() as stack:
                gm=stack.enter_context(MemoryFile(gb));dm=stack.enter_context(MemoryFile(db))
                a=stack.enter_context(gm.open());b=stack.enter_context(dm.open())
                for ds in (a,b):
                    if ds.driver!="GTiff" or ds.count!=1 or ds.crs is None or ds.width*ds.height>4_000_000 or ds.transform.is_degenerate or ds.transform.b!=0 or ds.transform.d!=0 or ds.transform.a<=0 or ds.transform.e>=0 or ds.scales!=(1.0,) or ds.offsets!=(0.0,):raise ValueError("Bounded north-up unscaled raster required")
                if a.crs!=b.crs or a.transform!=b.transform or a.shape!=b.shape:raise ValueError("Identical raster grids required; no implicit resampling")
                epsg,(p,)=self._local_project([poly],a.crs)
                if not box(*a.bounds).covers(p):raise ValueError("Corridor not completely covered by raster extent")
                inside=geometry_mask([p.__geo_interface__],out_shape=a.shape,transform=a.transform,invert=True,all_touched=False)
                n=int(inside.sum())
                if not n:raise ValueError("No pixel centres inside corridor")
                ground=a.read(1,masked=True).astype("float64");design=b.read(1,masked=True).astype("float64")
                invalid=np.ma.getmaskarray(ground)|np.ma.getmaskarray(design)|~np.isfinite(ground.data)|~np.isfinite(design.data)
                missing=int((inside&invalid).sum())
                area=abs(a.transform.a*a.transform.e)
                diff=design.data[inside&~invalid]-ground.data[inside&~invalid]
                cut=float(np.maximum(-diff,0).sum()*area);fill=float(np.maximum(diff,0).sum()*area)
                if not all(math.isfinite(v) for v in (area,cut,fill)):raise ValueError("Nonfinite volume")
            refs={"members":[{"file_id":g["file_id"],"locator":"band 1, existing ground, registered common grid","source_sha256":g["sha256"]},{"file_id":d["file_id"],"locator":"band 1, proposed formation, registered common grid","source_sha256":d["sha256"]}]}
            out=[]
            for name,val in (("cut",cut),("fill",fill)):
                stated=raw.get("stated_"+name+"_m3")
                valid=finite(stated) and stated>=0 and missing==0
                delta=val-stated if valid else None
                out.append(self.engine._result(run,"geometry_earthwork_"+name+"_v1",r,{"stated_m3":stated if finite(stated) else None},{"calculated_m3":val if missing==0 else None,"valid_sample_partial_m3":val,"pixel_area_m2":area,"corridor_pixels":n,"missing_pixels":missing,"tolerance_m3":tol},delta,"m3","not_evaluated" if not valid else "match" if abs(delta)<=tol else "difference",f"Pixel-centre cut/fill EPSG:{epsg}; geometric in-situ estimate, no shrink/swell, stripping or compaction adjustment; missing pixels prevent comparison",refs))
            return self.engine._persist(out)
