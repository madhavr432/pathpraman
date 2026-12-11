"""Synthetic API orchestration tests, no external services."""
import io,json,tempfile,unittest
from pathlib import Path
import pymupdf
from openpyxl import Workbook
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from test_app_v2_semantic import _SyntheticEmbedding

class MasterPipelineTests(unittest.TestCase):
    def test_pipeline_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);auth=root/"auth.json"
            _,_,admin=provision_token(auth,principal_id="admin-pipeline",role="admin",run_ids=["*"])
            h={"Authorization":"Bearer "+admin}
            app=create_app(data_dir=root/"runtime",auth_file=auth,embedder=_SyntheticEmbedding())
            with TestClient(app,base_url="http://127.0.0.1") as c:
                def call(method,path,body=None):
                    r=c.request(method,path,headers=h,json=body);self.assertLess(r.status_code,300,r.text);return r.json()
                run=call("POST","/api/runs",{"project_name":"Synthetic pipeline"})["run_id"]
                other=call("POST","/api/runs",{"project_name":"Other"})["run_id"];p=f"/api/runs/{run}"
                _,_,readonly=provision_token(auth,principal_id="readonly",role="read-only",run_ids=[run])
                _,_,scoped=provision_token(auth,principal_id="writer",role="ingestion",run_ids=[other]);app.state.auth_store.reload()
                self.assertEqual(c.post(p+"/pipeline/start").status_code,401)
                self.assertEqual(c.post(p+"/pipeline/start",headers={"Authorization":"Bearer "+readonly}).status_code,403)
                self.assertEqual(c.post(p+"/pipeline/start",headers={"Authorization":"Bearer "+scoped}).status_code,403)
                self.assertEqual(c.get(p+"/pipeline/status",headers=h).status_code,404)
                w=Workbook();s=w.active;s.append(["Quantity","Rate","Amount"]);s.append([2,3,6]);s["D2"]="#REF!";s["D3"]="#N/A";b=io.BytesIO();w.save(b);w.close()
                def upload(name,data):
                    r=c.post(p+"/uploads",headers=h,files={"file":(name,data,"application/octet-stream")});self.assertEqual(r.status_code,201,r.text);return r.json()["file_id"]
                x=upload("cost.xlsx",b.getvalue())
                doc=pymupdf.open();page=doc.new_page();page.insert_text((50,50),"Road gradient and camber");raw=doc.tobytes();doc.close()
                a=upload("schedule-a.pdf",raw);b=upload("schedule-b.pdf",raw)
                # Explicitly verified synthetic schedule rows, same basis/revision/alignment.
                for fid,code in ((a,"TCS-1"),(b,"TCS-2")):
                    call("POST",p+"/analytical/schedule_rows",{"rows":[dict(file_id=fid,schedule_name="TCS",row_key="1",chainage_start=0,chainage_end=10,length_m=10,item_code=code,chainage_basis="Design",alignment_id="fixture",revision="R1",source_locator="page 1 row 1",units={"chainage_start":"m","chainage_end":"m","length_m":"m"},raw={"station_equations":False},extraction_status="verified")]})
                req={"ocr":False,"max_passages":20,"max_findings":1}
                first=call("POST",p+"/pipeline/start",req)
                self.assertEqual(first["status"],"completed_with_warnings");self.assertEqual(first["files_done"],3)
                self.assertEqual(first["comparisons"]["difference"],3);self.assertEqual(first["findings"]["created"],1);self.assertEqual(first["findings"]["deferred"],2)
                self.assertGreater(first["counts"]["semantic_chunks_indexed"],0);self.assertTrue(first["review_required"])
                second=call("POST",p+"/pipeline/start",{"ocr":False,"max_passages":20,"max_findings":2})
                self.assertEqual(second["findings"]["created"],2);self.assertEqual(second["findings"]["reused"],1)
                third=call("POST",p+"/pipeline/start",req)
                self.assertEqual(third["findings"]["created"],0);self.assertEqual(third["findings"]["reused"],3)
                self.assertEqual(call("GET",p+"/pipeline/status")["attempt_id"],third["attempt_id"])
                self.assertEqual(len(call("GET",p+"/findings")),3)
                self.assertTrue(call("POST",p+"/semantic/search",{"query":"road gradient","top_k":2}))
                pdf=c.get(p+"/export/pdf",headers=h);self.assertEqual(pdf.status_code,200);self.assertTrue(pdf.content.startswith(b"%PDF"))
                # Interrupted checkpoint is reported, never called completed.
                journal=app.state.pipeline._journal(run);value=json.loads(journal.read_text());value["status"]="processing";journal.write_text(json.dumps(value))
                self.assertEqual(call("GET",p+"/pipeline/status")["status"],"interrupted")
                app.state.pipeline._gate.acquire()
                try:self.assertEqual(c.post(p+"/pipeline/start",headers=h,json=req).status_code,409)
                finally:app.state.pipeline._gate.release()
                # A tampered registered source fails and cannot become new findings.
                f=app.state.db.op.file(run,x);path=app.state.db.op.run_root(run)/f["relative_path"];path.write_bytes(b"tampered")
                failed=call("POST",p+"/pipeline/start",{"file_ids":[x],"semantic":False,"ocr":False})
                self.assertEqual(failed["status"],"failed");self.assertEqual(failed["findings"]["created"],0)
                self.assertTrue(failed["retry_required"])
