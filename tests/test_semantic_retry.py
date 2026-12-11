"""Synthetic acceptance for bounded progressive semantic retries, both vector stores."""
import importlib.util,tempfile,unittest
from pathlib import Path
import pymupdf
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from test_app_v2_semantic import _SyntheticEmbedding

class SemanticRetryTests(unittest.TestCase):
    def exercise(self,backend):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);auth=p/"auth.json"
            _,_,token=provision_token(auth,principal_id="fixture",role="admin",run_ids=["*"])
            h={"Authorization":"Bearer "+token}
            with TestClient(create_app(data_dir=p/"runtime",auth_file=auth,embedder=_SyntheticEmbedding(),vector_backend=backend),base_url="http://127.0.0.1") as c:
                run=c.post("/api/runs",headers=h,json={"project_name":"Synthetic retry"}).json()["run_id"];prefix=f"/api/runs/{run}"
                doc=pymupdf.open()
                for i in range(3):doc.new_page().insert_text((30,50),"Synthetic road gradient page "+str(i+1))
                data=doc.tobytes();doc.close()
                r=c.post(prefix+"/uploads",headers=h,files={"file":("fixture.pdf",data,"application/pdf")});self.assertEqual(r.status_code,201,r.text)
                fid=r.json()["file_id"]
                for i in range(3):
                    r=c.post(prefix+"/pipeline/start",headers=h,json={"ocr":False,"max_passages":1})
                    self.assertEqual(r.status_code,200,r.text);counts=r.json()["counts"]
                    self.assertEqual(counts.get("semantic_passages_attempted",0),1)
                    self.assertEqual(counts.get("semantic_passages_indexed",0),1)
                    self.assertEqual(counts.get("semantic_passages_reused",0),i)
                    self.assertEqual(counts.get("semantic_passages_deferred",0),2-i)
                    self.assertEqual(r.json()["retry_required"],i<2)
                r=c.post(prefix+"/pipeline/start",headers=h,json={"ocr":False,"max_passages":0})
                self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["counts"]["semantic_passages_reused"],3)
                self.assertFalse(r.json()["retry_required"])
                service=c.app.state.semantic
                context=dict(page=1,locator="page 1",section="native_candidate",kind="dpr",edition="")
                service.index_passage(run,fid,"Altered synthetic passage",**context)
                r=c.post(prefix+"/pipeline/start",headers=h,json={"ocr":False,"max_passages":1})
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.json()["counts"]["semantic_passages_indexed"],1)
                self.assertEqual(r.json()["counts"]["semantic_passages_reused"],2)
    def test_sqlite_retry(self):self.exercise("sqlite_vec")
    @unittest.skipUnless(importlib.util.find_spec("lancedb"),"optional LanceDB absent")
    def test_lance_retry(self):self.exercise("lancedb")
