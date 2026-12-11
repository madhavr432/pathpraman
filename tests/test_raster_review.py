"""Synthetic authenticated GeoTIFF intake and reviewer attestation."""
import importlib.util, tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token

@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("rasterio","numpy")),"optional raster packages missing")
class RasterReviewTests(unittest.TestCase):
    def test_upload_inspect_review(self):
        import numpy as np
        from rasterio.io import MemoryFile
        from rasterio.transform import from_origin
        with MemoryFile() as mem:
            with mem.open(driver="GTiff",width=2,height=2,count=1,dtype="float32",crs="EPSG:32643",transform=from_origin(500000,2500020,10,10),nodata=-9999) as ds:
                ds.write(np.array([[100,101],[102,103]],dtype="float32"),1)
            data=mem.read()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);auth=p/"auth.json"
            _,_,admin=provision_token(auth,principal_id="test-admin",role="admin",run_ids=["*"])
            _,_,writer=provision_token(auth,principal_id="test-writer",role="ingestion",run_ids=["*"])
            h={"Authorization":"Bearer "+admin};w={"Authorization":"Bearer "+writer}
            with TestClient(create_app(data_dir=p/"runtime",auth_file=auth),base_url="http://127.0.0.1") as c:
                db=c.app.state.db
                run=c.post("/api/runs",headers=h,json={"project_name":"Synthetic raster"}).json()["run_id"]
                other=c.post("/api/runs",headers=h,json={"project_name":"Another synthetic run"}).json()["run_id"]
                prefix=f"/api/runs/{run}"
                r=c.post(prefix+"/uploads",headers=w,files={"file":("terrain.tif",data,"image/tiff")})
                self.assertEqual(r.status_code,201,r.text);f=r.json();fid=f["file_id"]
                route=prefix+f"/files/{fid}"
                self.assertEqual(f["ingestion_status"],"queued")
                inspection=c.get(route+"/raster-inspection",headers=w)
                self.assertEqual(inspection.status_code,200,inspection.text)
                self.assertEqual(inspection.json()["epsg"],32643)
                self.assertEqual(c.get(route+"/raster-inspection").status_code,401)
                self.assertEqual(c.get(f"/api/runs/{other}/files/{fid}/raster-inspection",headers=h).status_code,404)
                self.assertEqual(c.patch(route+"/status",headers=w,json={"status":"processed"}).status_code,400)
                a=dict(sha256=f["sha256"],epsg=32643,alignment_id="fixture",revision="R1",chainage_basis="Design",coverage_id="fixture",vertical_datum="synthetic datum",elevation_unit="m",surface_type="existing_ground",source_locator="fixture survey metadata",review_note="Synthetic test")
                self.assertEqual(c.post(route+"/raster-review",headers=w,json=a).status_code,403)
                self.assertEqual(c.post(route+"/raster-review",headers=h,json={**a,"epsg":4326}).status_code,400)
                self.assertEqual(c.post(route+"/raster-review",headers=h,json={**a,"sha256":"0"*64}).status_code,400)
                self.assertEqual(c.post(route+"/raster-review",headers=h,json=a).status_code,200)
                self.assertEqual(db.op.file(run,fid)["ingestion_status"],"processed")
                self.assertEqual(c.post(route+"/raster-review",headers=h,json=a).status_code,200)
                self.assertEqual(c.post(route+"/raster-review",headers=h,json={**a,"vertical_datum":"different"}).status_code,400)
                import json
                metadata=json.loads(db.op.file(run,fid)["metadata_json"])
                self.assertEqual(metadata["raster_review"]["reviewed_by"],"test-admin")
                self.assertEqual(len(db.op.rows("SELECT * FROM pipeline_events WHERE run_id=? AND stage='raster_review'",(run,))),1)
                forged=dict(original_name="forged.tif",relative_path="uploads/forged.tif",extension="tif",size_bytes=len(data),sha256=f["sha256"],ingestion_status="processed",metadata={"vertical_datum":"fake"})
                self.assertEqual(c.post(prefix+"/files",headers=w,json={"files":[forged]}).status_code,400)
                bad=c.post(prefix+"/uploads",headers=w,files={"file":("fake.tif",b"not tiff","image/tiff")}).json()
                self.assertEqual(c.get(prefix+f"/files/{bad['file_id']}/raster-inspection",headers=h).status_code,400)
                (db.op.run_root(run)/f["relative_path"]).write_bytes(b"tampered")
                self.assertEqual(c.get(route+"/raster-inspection",headers=h).status_code,400)
