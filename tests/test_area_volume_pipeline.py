"""Synthetic end-to-end land coverage and cut/fill verification."""
import hashlib, tempfile, unittest, importlib.util
from pathlib import Path
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from dpr_database_v2.backend.app.db.gis_area_volume import AreaVolumeValidation

@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("pyproj","rasterio","shapely","numpy")),"optional GIS dependencies missing")
class AreaVolumeTests(unittest.TestCase):
    def test_area_volume(self):
        import numpy as np
        from rasterio.io import MemoryFile
        from rasterio.transform import from_origin
        from pyproj import Transformer
        tr=Transformer.from_crs(32643,4326,always_xy=True)
        def ring(x1,y1,x2,y2):
            return [list(tr.transform(x,y)) for x,y in [(x1,y1),(x2,y1),(x2,y2),(x1,y2),(x1,y1)]]
        x,y=500000,2500000
        ctx=dict(alignment_id="fixture",revision="R1",chainage_basis="Design",coverage_id="fixture-coverage")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);auth=root/"auth.json"
            _,_,tok=provision_token(auth,principal_id="gis-admin",role="admin",run_ids=["*"])
            h={"Authorization":"Bearer "+tok}
            with TestClient(create_app(data_dir=root/"runtime",auth_file=auth),base_url="http://127.0.0.1") as c:
                db=c.app.state.db
                run=c.post("/api/runs",headers=h,json={"project_name":"Synthetic area and volume"}).json()["run_id"];prefix=f"/api/runs/{run}"
                def register(name,data,metadata=None,status="queued"):
                    rel="uploads/"+name;(db.op.run_root(run)/rel).write_bytes(data)
                    return db.register_uploaded_files(run,[dict(original_name=name,relative_path=rel,extension=Path(name).suffix[1:],size_bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),metadata=metadata or {},ingestion_status=status)])[0]
                def polygon(name,coords,role,**extra):
                    kml='<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><Polygon><outerBoundaryIs><LinearRing><coordinates>'+" ".join(f"{lon},{lat}" for lon,lat in coords)+'</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark></kml>'
                    f=register(name,kml.encode());raw=dict(crs="EPSG:4326",coordinates=coords,geometry_role=role,has_holes=False,**ctx,**extra)
                    rid=db.analytical.save_rows(run,"kmz_features",[dict(file_id=f,feature_id="reviewed-polygon",geometry_type="Polygon",source_locator="reviewed placemark 1 polygon",raw=raw,extraction_status="verified")])[0]
                    return f,rid
                def raster(name,values,role,datum="fixture datum",shift=0):
                    with MemoryFile() as m:
                        with m.open(driver="GTiff",width=2,height=2,count=1,dtype="float32",crs="EPSG:32643",transform=from_origin(x+shift,y+20,10,10),nodata=-9999) as ds:
                            ds.write(np.array(values,dtype="float32"),1)
                        data=m.read()
                    return register(name,data,dict(surface_type=role,vertical_datum=datum,elevation_unit="m",**ctx),"processed")
                f,a=polygon("required.kml",ring(x,y,x+20,y+20),"required_land")
                f2,b=polygon("acquired.kml",ring(x,y,x+10,y+20),"documented_acquired_land")
                f3,full=polygon("full.kml",ring(x-1,y-1,x+21,y+21),"documented_acquired_land")
                f4,corr=polygon("corridor.kml",ring(x+0.1,y+0.1,x+19.9,y+19.9),"earthwork_corridor",vertical_datum="fixture datum",elevation_unit="m",volume_basis="unadjusted_in_situ_geometric",stated_cut_m3=300,stated_fill_m3=200)
                ground=raster("ground.tif",[[100,100],[100,100]],"existing_ground")
                design=raster("design.tif",[[98,101],[99,102]],"proposed_formation")
                incomplete=raster("missing.tif",[[98,-9999],[99,102]],"proposed_formation")
                bad_datum=raster("datum.tif",[[98,101],[99,102]],"proposed_formation","wrong")
                shifted=raster("shifted.tif",[[98,101],[99,102]],"proposed_formation",shift=1)
                gis=AreaVolumeValidation(db)
                land=gis.land_coverage(run,a,b,tolerance_m2=1)[0]
                self.assertEqual(land["result_status"],"difference");self.assertAlmostEqual(land["delta"],200,places=3)
                self.assertEqual(gis.land_coverage(run,a,full,tolerance_m2=1)[0]["result_status"],"match")
                vol=gis.earthwork(run,corr,ground,design,tolerance_m3=1)
                self.assertEqual([r["result_status"] for r in vol],["match","difference"]);self.assertAlmostEqual(vol[1]["delta"],100)
                self.assertEqual([r["result_status"] for r in gis.earthwork(run,corr,ground,incomplete,tolerance_m3=1)],["not_evaluated","not_evaluated"])
                for bad in (bad_datum,shifted):
                    with self.assertRaises(ValueError):gis.earthwork(run,corr,ground,bad,tolerance_m3=1)
                req=dict(file_ids=[f,f2,f3,f4,ground,design],ocr=False,semantic=False,gis_checks=[dict(kind="land_coverage",record_id=a,other_record_id=b,tolerance=1),dict(kind="earthwork",record_id=corr,dem_file_id=ground,design_file_id=design,tolerance=1)])
                resp=c.post(prefix+"/pipeline/start",headers=h,json=req)
                self.assertEqual(resp.status_code,200,resp.text);out=resp.json();self.assertEqual(out["status"],"completed_with_warnings",out)
                self.assertEqual(out["counts"]["gis_checks_executed"],2);self.assertEqual(out["counts"]["gis_comparisons"],3)
                self.assertEqual(out["findings"]["created"],2)
                repeat=c.post(prefix+"/pipeline/start",headers=h,json=req).json()
                self.assertEqual(repeat["findings"]["created"],0);self.assertEqual(repeat["findings"]["reused"],2)
                sources=db.op.rows("SELECT file_id FROM finding_sources WHERE run_id=?",(run,))
                self.assertTrue({ground,design,f4}<=set(s["file_id"] for s in sources))
                (db.op.run_root(run)/"uploads/design.tif").write_bytes(b"tampered")
                with self.assertRaises(ValueError):gis.earthwork(run,corr,ground,design,tolerance_m3=1)
