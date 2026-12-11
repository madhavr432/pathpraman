"""Authenticated end-to-end synthetic visual/queued pipeline integration."""
import tempfile, unittest, time
from pathlib import Path
import pymupdf
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from app_v2.docling_adapter import LocalDoclingTableAdapter

class SyntheticConverter:
    def convert(self, *, data, filename, page_range):
        return {"tables":[{"page":page_range[0],"bbox":[20,20,220,120],"rows":[["Item","Value"],["Synthetic","100"]]}]}

class IntegratedVisualJobsTests(unittest.TestCase):
    def run_case(self, available):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);auth=root/"auth.json"
            _,_,token=provision_token(auth,principal_id="fixture-admin",role="admin",run_ids=["*"])
            _,_,reader=provision_token(auth,principal_id="fixture-reader",role="read-only",run_ids=["*"])
            h={"Authorization":"Bearer "+token};rh={"Authorization":"Bearer "+reader}
            def factory(db):
                return LocalDoclingTableAdapter(db,artifacts_path=root/"missing-models",converter_factory=SyntheticConverter if available else None)
            app=create_app(data_dir=root/"runtime",auth_file=auth,docling_factory=factory)
            with TestClient(app,base_url="http://127.0.0.1") as c:
                doc=pymupdf.open();page=doc.new_page(width=400,height=300);page.insert_text((30,50),"Synthetic table");data=doc.tobytes();doc.close()
                run=c.post("/api/runs",headers=h,json={"project_name":"Synthetic integration"}).json()["run_id"]
                other=c.post("/api/runs",headers=h,json={"project_name":"Synthetic isolation"}).json()["run_id"]
                prefix=f"/api/runs/{run}"
                f=c.post(prefix+"/uploads",headers=h,files={"file":("fixture.pdf",data,"application/pdf")});self.assertEqual(f.status_code,201,f.text)
                fid=f.json()["file_id"];crop=prefix+f"/files/{fid}/evidence-crop"
                bbox={"page":1,"bbox":[20,20,220,120]}
                self.assertEqual(c.post(crop,headers=rh,json=bbox).status_code,403)
                self.assertEqual(c.post(crop,headers=h,json={**bbox,"bbox":[0,0,1000,1000]}).status_code,400)
                rr=c.post(crop,headers=h,json=bbox);self.assertEqual(rr.status_code,200,rr.text);patch=rr.json()["source_patch"]
                self.assertTrue((app.state.db.op.run_root(run)/patch["evidence_relative_path"]).is_file())
                ds=c.get("/api/docling/status",headers=rh).json()
                self.assertEqual(ds["available"],available);self.assertNotIn("artifacts_path",ds)
                target={"file_id":fid,"start_page":1,"end_page":1,"crop_tables":True}
                self.assertEqual(c.post(prefix+"/visual-tables",headers=rh,json=target).status_code,403)
                v=c.post(prefix+"/visual-tables",headers=h,json=target);self.assertEqual(v.status_code,200,v.text)
                self.assertEqual(v.json()["available"],available)
                body={"file_ids":[fid],"ocr":False,"semantic":False,"visual_tables":[target]}
                self.assertEqual(c.post(prefix+"/jobs/pipeline",headers=rh,json=body).status_code,403)
                job=c.post(prefix+"/jobs/pipeline",headers=h,json=body);self.assertEqual(job.status_code,202,job.text)
                jid=job.json()["job_id"];status=prefix+f"/jobs/{jid}"
                self.assertEqual(c.get(f"/api/runs/{other}/jobs/{jid}",headers=rh).status_code,404)
                # Wait locally, then exercise actual authenticated status endpoint.
                app.state.jobs.wait(jid,timeout=20)
                result=c.get(status,headers=rh).json()
                self.assertEqual(result["status"],"completed_with_warnings",result)
                self.assertEqual(result["retry_required"],not available)
                self.assertEqual(result["result"]["counts"].get("visual_table_candidates",0),int(available))
                self.assertEqual(result["result"]["counts"].get("visual_targets_deferred",0),int(not available))
                self.assertEqual(c.get(prefix+"/pipeline/status",headers=rh).json()["status"],result["status"])
                self.assertEqual(app.state.db.get_run(run)["status"],result["status"])
                self.assertEqual(app.state.db.get_run(run)["current_stage"],"master_pipeline")
                # Returned failed pipeline report must stay failed in job journal.
                (app.state.db.op.run_root(run)/f.json()["relative_path"]).write_bytes(b"tampered")
                failed=c.post(prefix+"/jobs/pipeline",headers=h,json=body);self.assertEqual(failed.status_code,202,failed.text)
                failed_id=failed.json()["job_id"];app.state.jobs.wait(failed_id,timeout=20)
                state=c.get(prefix+f"/jobs/{failed_id}",headers=rh).json()
                self.assertEqual(state["status"],"failed");self.assertTrue(state["retry_required"])
    def test_synthetic_docling_and_background(self):
        self.run_case(True)
    def test_offline_unavailable_and_background(self):
        self.run_case(False)
