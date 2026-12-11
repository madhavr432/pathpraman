"""Synthetic KML/KMZ candidate extraction and review to land coverage."""
import tempfile,unittest,io,zipfile,importlib.util,json
from pathlib import Path
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token

@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("shapely","pyproj")),"optional GIS packages unavailable")
class PolygonReviewTests(unittest.TestCase):
    def test_extract_and_review(self):
        from pyproj import Transformer
        tr=Transformer.from_crs(32643,4326,always_xy=True)
        def ring(x1,y1,x2,y2):
            return " ".join(f"{lon},{lat}" for lon,lat in [tr.transform(x,y) for x,y in [(x1,y1),(x2,y1),(x2,y2),(x1,y2),(x1,y1)]])
        x,y=500000,2500000
        def kml(coords,holes=False):
            r=f"<outerBoundaryIs><LinearRing><coordinates>{coords}</coordinates></LinearRing></outerBoundaryIs>"
            if holes:r+=f"<innerBoundaryIs><LinearRing><coordinates>{ring(x+1,y+1,x+2,y+2)}</coordinates></LinearRing></innerBoundaryIs>"
            return f'<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><Polygon>{r}</Polygon></Placemark></kml>'.encode()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);auth=p/"auth.json"
            def h(role):
                _,_,tok=provision_token(auth,principal_id="fixture-"+role,role=role,run_ids=["*"]);return {"Authorization":"Bearer "+tok}
            admin=h("admin");writer=h("ingestion");reviewer=h("reviewer")
            with TestClient(create_app(data_dir=p/"runtime",auth_file=auth),base_url="http://127.0.0.1") as c:
                db=c.app.state.db
                run=c.post("/api/runs",headers=admin,json={"project_name":"Synthetic polygons"}).json()["run_id"]
                prefix=f"/api/runs/{run}"
                def ingest(name,data):
                    u=c.post(prefix+"/uploads",headers=writer,files={"file":(name,data,"application/octet-stream")})
                    self.assertEqual(u.status_code,201,u.text);f=u.json();fid=f["file_id"]
                    rr=c.post(prefix+f"/files/{fid}/extract",headers=writer);self.assertEqual(rr.status_code,200,rr.text)
                    self.assertEqual(rr.json()["summary"]["polygon_candidates"],1)
                    rows=[r for r in db.analytical.list_rows(run,"kmz_features") if r["file_id"]==fid]
                    self.assertEqual(len(rows),1);self.assertEqual(rows[0]["extraction_status"],"unverified")
                    return f,rows[0]
                a,ar=ingest("required.kml",kml(ring(x,y,x+20,y+20)))
                buf=io.BytesIO()
                with zipfile.ZipFile(buf,"w") as z:z.writestr("doc.kml",kml(ring(x,y,x+10,y+20)))
                b,br=ingest("acquired.kmz",buf.getvalue())
                hole,hr=ingest("hole.kml",kml(ring(x,y,x+20,y+20),True))
                def body(f,role):
                    return dict(sha256=f["sha256"],geometry_role=role,alignment_id="fixture",revision="R1",chainage_basis="Design",coverage_id="fixture",review_note="Synthetic review")
                def route(r):return prefix+"/polygons/"+r["record_id"]+"/review"
                self.assertEqual(c.post(route(ar),headers=writer,json=body(a,"required_land")).status_code,403)
                self.assertEqual(c.post(route(ar),headers=reviewer,json={**body(a,"required_land"),"sha256":"0"*64}).status_code,400)
                self.assertEqual(c.post(route(hr),headers=reviewer,json=body(hole,"required_land")).status_code,400)
                forged=dict(file_id=a["file_id"],geometry_type="Polygon",source_locator="forged",raw={"polygon_review_version":1})
                self.assertEqual(c.post(prefix+"/analytical/kmz_features",headers=writer,json={"rows":[forged]}).status_code,400)
                rev=c.post(route(ar),headers=reviewer,json=body(a,"required_land"))
                self.assertEqual(rev.status_code,201,rev.text);ra=rev.json()["record_id"]
                replay=c.post(route(ar),headers=reviewer,json=body(a,"required_land"))
                self.assertEqual(replay.json()["record_id"],ra);self.assertTrue(replay.json()["reused"])
                self.assertEqual(c.post(route(ar),headers=reviewer,json={**body(a,"required_land"),"revision":"R2"}).status_code,400)
                revb=c.post(route(br),headers=reviewer,json=body(b,"documented_acquired_land"));self.assertEqual(revb.status_code,201,revb.text);rb=revb.json()["record_id"]
                req=dict(file_ids=[a["file_id"],b["file_id"]],ocr=False,semantic=False,gis_checks=[dict(kind="land_coverage",record_id=ra,other_record_id=rb,tolerance=1)])
                out=c.post(prefix+"/pipeline/start",headers=writer,json=req)
                self.assertEqual(out.status_code,200,out.text);self.assertEqual(out.json()["counts"]["gis_checks_executed"],1)
                land=[r for r in db.analytical.list_comparisons(run) if r["check_id"]=="geometry_land_coverage_v1"]
                self.assertEqual(len(land),1);self.assertAlmostEqual(land[0]["delta"],200,places=3)
                self.assertEqual(out.json()["findings"]["created"],1)
                again=c.post(prefix+"/pipeline/start",headers=writer,json=req).json();self.assertEqual(again["findings"]["created"],0)
                (db.op.run_root(run)/a["relative_path"]).write_bytes(b"modified")
                self.assertEqual(c.post(route(ar),headers=reviewer,json=body(a,"required_land")).status_code,400)
