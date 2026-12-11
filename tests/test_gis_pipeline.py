"""Synthetic GIS acceptance: no real survey, inferred standards or network services."""
import hashlib, tempfile, unittest, importlib.util
from pathlib import Path
from collections import Counter
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from dpr_database_v2.backend.app.db.gis_validation import GISValidation

@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("pyproj","rasterio","shapely","numpy")),"optional GIS dependencies missing")
class GISPipelineTests(unittest.TestCase):
    def test_gis(self):
        import numpy as np
        import rasterio
        from rasterio.io import MemoryFile
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);auth=root/"auth.json"
            _,_,tok=provision_token(auth,principal_id="gis-admin",role="admin",run_ids=["*"])
            h={"Authorization":"Bearer "+tok}
            app=create_app(data_dir=root/"runtime",auth_file=auth)
            with TestClient(app,base_url="http://127.0.0.1") as c:
                db=app.state.db
                r=c.post("/api/runs",headers=h,json={"project_name":"Synthetic GIS fixture"}).json()["run_id"]
                prefix=f"/api/runs/{r}"
                def register(name,data,metadata=None,status="queued"):
                    rel="uploads/"+name;(db.op.run_root(r)/rel).write_bytes(data)
                    return db.register_uploaded_files(r,[dict(original_name=name,relative_path=rel,extension=Path(name).suffix[1:],size_bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),metadata=metadata or {},ingestion_status=status)])[0]
                def line(name,coords,**extra):
                    kml='<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><LineString><coordinates>'+" ".join(f"{x},{y}" for x,y in coords)+'</coordinates></LineString></Placemark></kml>'
                    f=register(name,kml.encode())
                    raw=dict(crs="EPSG:4326",coordinates=coords,alignment_id="fixture",revision="R1",chainage_basis="Design",coverage_id="same-segment",**extra)
                    rid=db.analytical.save_rows(r,"kmz_features",[dict(file_id=f,feature_id="reviewed-line",geometry_type="LineString",source_locator="reviewed placemark 1",raw=raw,extraction_status="verified")])[0]
                    return f,rid
                coords=[[77.4,23.2],[77.401,23.2]]
                f,a=line("a.kml",coords,station_equations=False,profile_distance_basis="horizontal_chainage_m",vertical_datum="synthetic datum",elevation_unit="m",profile_surface="existing_ground",
                    verified_profile=[dict(chainage_m=0,elevation_m=100,stated_gradient_pct=2),dict(chainage_m=100,elevation_m=102,stated_gradient_pct=1),dict(chainage_m=200,elevation_m=99)],
                    terrain_samples=[dict(lon=77.4001,lat=23.2009,elevation_m=100),dict(lon=77.4011,lat=23.2009,elevation_m=110),dict(lon=77.4001,lat=23.1999,elevation_m=100),dict(lon=77.5,lat=23.2,elevation_m=100)])
                f2,b=line("b.kml",[[77.4,23.2001],[77.401,23.2001]])
                f3,same=line("same.kml",coords)
                with MemoryFile() as mem:
                    with mem.open(driver="GTiff",width=2,height=2,count=1,dtype="float32",crs="EPSG:4326",transform=from_origin(77.4,23.201,0.001,0.001),nodata=-9999) as ds:
                        ds.write(np.array([[100,100],[-9999,100]],dtype="float32"),1)
                    data=mem.read()
                dem=register("ground.tif",data,dict(vertical_datum="synthetic datum",elevation_unit="m",surface_type="existing_ground"),"processed")
                gis=GISValidation(db)
                self.assertEqual(gis.alignment(r,a,same,tolerance_m=1)[0]["result_status"],"match")
                self.assertEqual(gis.alignment(r,a,b,tolerance_m=2)[0]["result_status"],"difference")
                grades=gis.profile(r,a,gradient_tolerance_pct=0.1)
                self.assertEqual([x["result_status"] for x in grades],["match","difference"])
                self.assertAlmostEqual(grades[1]["delta"],-4)
                terrain=gis.terrain(r,a,dem,tolerance_m=1)
                self.assertEqual([x["result_status"] for x in terrain],["match","difference","not_evaluated","not_evaluated"])
                req=dict(file_ids=[f,f2,f3,dem],ocr=False,semantic=False,gis_checks=[
                    dict(kind="alignment",record_id=a,other_record_id=b,tolerance=2),
                    dict(kind="gradient",record_id=a,tolerance=0.1),
                    dict(kind="terrain",record_id=a,dem_file_id=dem,tolerance=1)])
                result=c.post(prefix+"/pipeline/start",headers=h,json=req)
                self.assertEqual(result.status_code,200,result.text);out=result.json()
                self.assertEqual(out["status"],"completed_with_warnings",out)
                self.assertEqual(out["counts"]["gis_checks_executed"],3)
                self.assertEqual(out["counts"]["gis_comparisons"],7)
                self.assertEqual(out["findings"]["created"],3)
                repeat=c.post(prefix+"/pipeline/start",headers=h,json=req).json()
                self.assertEqual(repeat["findings"]["created"],0);self.assertEqual(repeat["findings"]["reused"],3)
                # Fail closed on unrelated source or unverified profile.
                other=db.create_run("Other")
                with self.assertRaises(ValueError):gis.profile(other,a,gradient_tolerance_pct=0.1)
                bad=c.post(prefix+"/pipeline/start",headers=h,json={**req,"file_ids":[f]})
                self.assertEqual(bad.status_code,400)
                # Alter DEM bytes: the original comparison cannot be silently re-evaluated.
                (db.op.run_root(r)/"uploads/ground.tif").write_bytes(b"changed")
                with self.assertRaises(ValueError):gis.terrain(r,a,dem,tolerance_m=1)
