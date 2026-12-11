"""Local GIS checks with explicitly verified geometry, datum and tolerances.
No IRC limits inferred. DEM samples are nearest-pixel values, not survey approval.
"""
import math
from pathlib import Path
from .engineering_validation import EngineeringValidation,parse,source
from .local_ingestion import verified_bytes

def finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def number(x,positive=False):
    if not finite(x) or (positive and x<=0):raise ValueError("Invalid numeric GIS input")
    return float(x)
def coordinates(raw):
    coords=raw.get("coordinates")
    if raw.get("crs")!="EPSG:4326" or not isinstance(coords,list) or not 2<=len(coords)<=10000:raise ValueError("Verified WGS84 line required")
    if not all(isinstance(c,list) and len(c)==2 and all(finite(x) for x in c) and -180<=c[0]<=180 and -80<=c[1]<=84 for c in coords):raise ValueError("Invalid longitude/latitude")
    return coords
def scope(raw):
    vals=tuple(raw.get(k) for k in ("alignment_id","revision","chainage_basis","coverage_id"))
    if not all(isinstance(v,str) and v.strip() for v in vals) or vals[2] not in ("Design","Existing","Reverse"):raise ValueError("Explicit alignment, revision, basis and coverage required")
    return vals
class GISValidation:
    def __init__(self,db): self.db=db; self.engine=EngineeringValidation(db)
    def _row(self,run,rid):
        rows=[r for r in self.db.analytical.list_rows(run,"kmz_features") if r["record_id"]==rid]
        if len(rows)!=1:raise ValueError("GIS record not found in run")
        r=rows[0];f,_=verified_bytes(self.db,run,r["file_id"])
        if f["ingestion_status"] in ("failed","protected"):raise ValueError("GIS source unavailable")
        if r["geometry_type"]!="LineString" or r["extraction_status"]!="verified":raise ValueError("Verified line record required")
        raw=parse(r["raw_json"]);scope(raw);coordinates(raw)
        return r,raw
    def alignment(self,run,left_id,right_id,*,tolerance_m):
        tol=number(tolerance_m,True)
        with self.db.lock:
            a,ar=self._row(run,left_id);b,br=self._row(run,right_id)
            if a["file_id"]==b["file_id"] or scope(ar)!=scope(br):raise ValueError("Distinct sources with identical verified alignment coverage required")
            ac,bc=coordinates(ar),coordinates(br)
            from pyproj import Transformer,CRS
            from shapely.geometry import LineString
            allc=ac+bc
            def zone(c):return min(60,int((c[0]+180)//6)+1)
            zones={zone(c) for c in allc}; hemis={c[1]>=0 for c in allc}
            if len(zones)!=1 or len(hemis)!=1:raise ValueError("Single UTM zone and hemisphere required")
            if max(c[0] for c in allc)-min(c[0] for c in allc)>2 or max(c[1] for c in allc)-min(c[1] for c in allc)>2:raise ValueError("Alignment extent exceeds local projection budget")
            epsg=(32600 if next(iter(hemis)) else 32700)+next(iter(zones))
            t=Transformer.from_crs(CRS.from_epsg(4326),CRS.from_epsg(epsg),always_xy=True)
            la=LineString([t.transform(*c,errcheck=True) for c in ac]);lb=LineString([t.transform(*c,errcheck=True) for c in bc])
            if not la.is_valid or not lb.is_valid or min(la.length,lb.length)<=0:raise ValueError("Invalid projected geometry")
            # Discrete symmetric Hausdorff on densified projected polylines.
            # Bound approximation by sample spacing (distance-to-line is 1-Lipschitz).
            step=min(5.0,tol/4)
            if max(la.length,lb.length)/step>100000:raise ValueError("Alignment sampling budget exceeded")
            def directed(x,y):
                n=math.ceil(x.length/step)
                return max(x.interpolate(i/n,normalized=True).distance(y) for i in range(n+1))
            lower=max(directed(la,lb),directed(lb,la));upper=lower+step/2
            status="difference" if lower>tol else "match" if upper<=tol else "not_evaluated"
            method=f"Symmetric sampled projected polyline distance EPSG:{epsg}; bounded sampling, not legal boundary or IRC approval"
            result=self.engine._result(run,"geometry_alignment_v1",a,{"lower_m":lower,"upper_m":upper,"sample_spacing_m":step},{"tolerance_m":tol},None,"m",status,method,source(b))
            return self.engine._persist([result])
    def profile(self,run,record_id,*,gradient_tolerance_pct):
        tol=number(gradient_tolerance_pct,True)
        with self.db.lock:
            r,raw=self._row(run,record_id)
            pts=raw.get("verified_profile")
            if raw.get("station_equations") is not False or raw.get("profile_distance_basis")!="horizontal_chainage_m" or not raw.get("vertical_datum") or raw.get("elevation_unit")!="m" or not isinstance(pts,list) or not 2<=len(pts)<=10000:raise ValueError("Verified profile with horizontal distance and vertical datum required")
            if any(not isinstance(p,dict) or not finite(p.get("chainage_m")) or not finite(p.get("elevation_m")) for p in pts):raise ValueError("Invalid elevation profile")
            if any(b["chainage_m"]<=a["chainage_m"] for a,b in zip(pts,pts[1:])):raise ValueError("Profile chainages must strictly increase")
            out=[]
            for i,(a,b) in enumerate(zip(pts,pts[1:])):
                grade=100*(b["elevation_m"]-a["elevation_m"])/(b["chainage_m"]-a["chainage_m"])
                if not math.isfinite(grade):raise ValueError("Nonfinite gradient")
                stated=a.get("stated_gradient_pct")
                status="not_evaluated" if not finite(stated) else "match" if abs(grade-stated)<=tol else "difference"
                out.append(self.engine._result(run,"geometry_gradient_v1",r,{"from_m":a["chainage_m"],"to_m":b["chainage_m"],"calculated_pct":grade},{"stated_pct":stated if finite(stated) else None,"tolerance_pct":tol},grade-stated if finite(stated) else None,"percent",status,"Signed rise / horizontal chainage difference times 100; segment "+str(i+1)+"; arithmetic only"))
            return self.engine._persist(out)
    def terrain(self,run,record_id,dem_file_id,*,tolerance_m):
        tol=number(tolerance_m,True)
        with self.db.lock:
            r,raw=self._row(run,record_id)
            if dem_file_id==r["file_id"]:raise ValueError("Independent DEM source required")
            f,data=verified_bytes(self.db,run,dem_file_id)
            if f["ingestion_status"]!="processed" or Path(f["relative_path"]).suffix.lower() not in (".tif",".tiff"):raise ValueError("Reviewed registered GeoTIFF required")
            meta=parse(f["metadata_json"])
            if not raw.get("vertical_datum") or meta.get("vertical_datum")!=raw["vertical_datum"] or meta.get("elevation_unit")!="m" or raw.get("elevation_unit")!="m" or meta.get("surface_type")!="existing_ground" or raw.get("profile_surface")!="existing_ground":raise ValueError("Matching verified vertical datum, metre units and existing ground required")
            pts=raw.get("terrain_samples")
            if not isinstance(pts,list) or not 1<=len(pts)<=1000 or any(not isinstance(p,dict) or not all(finite(p.get(k)) for k in ("lon","lat","elevation_m")) or not -180<=p["lon"]<=180 or not -80<=p["lat"]<=84 for p in pts):raise ValueError("Verified terrain sample coordinates/elevations required")
            import rasterio
            from rasterio.io import MemoryFile
            from pyproj import Transformer
            import numpy as np
            out=[]
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",PROJ_NETWORK="OFF"):
                with MemoryFile(data) as mem:
                    with mem.open() as ds:
                        if ds.driver!="GTiff" or ds.count!=1 or ds.crs is None or ds.width*ds.height>100_000_000 or ds.transform.is_degenerate:raise ValueError("Unsupported raster metadata")
                        if ds.scales!=(1.0,) or ds.offsets!=(0.0,):raise ValueError("Scaled/offset raster not supported")
                        transform=Transformer.from_crs("EPSG:4326",ds.crs,always_xy=True)
                        for i,p in enumerate(pts):
                            x,y=transform.transform(p["lon"],p["lat"],errcheck=True);row,col=ds.index(x,y)
                            value=None
                            if 0<=row<ds.height and 0<=col<ds.width:
                                cell=next(ds.sample([(x,y)],masked=True))[0]
                                if not np.ma.is_masked(cell) and finite(float(cell)):value=float(cell)
                            delta=p["elevation_m"]-value if value is not None else None
                            if delta is not None and not math.isfinite(delta):raise ValueError("Nonfinite elevation difference")
                            status="not_evaluated" if delta is None else "match" if abs(delta)<=tol else "difference"
                            locator=f"band 1 pixel row {row}, col {col} (zero-based)"
                            out.append(self.engine._result(run,"geometry_terrain_v1",r,{"sample":i+1,"lon":p["lon"],"lat":p["lat"],"stated_m":p["elevation_m"]},{"dem_m":value,"tolerance_m":tol},delta,"m",status,"Nearest-pixel existing-ground DEM comparison; matching declared datum; no survey approval",{"file_id":dem_file_id,"locator":locator,"source_sha256":f["sha256"]}))
            return self.engine._persist(out)
