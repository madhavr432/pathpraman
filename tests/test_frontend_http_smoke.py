"""Local HTTP contract smoke test; synthetic data only, ephemeral loopback server."""
import io,socket,tempfile,threading,time,unittest
from pathlib import Path
import httpx,uvicorn
from openpyxl import Workbook
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from test_app_v2_semantic import _SyntheticEmbedding

class FrontendHTTPTests(unittest.TestCase):
    def test_frontend_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);auth=p/"auth.json"
            _,_,token=provision_token(auth,principal_id="fixture-admin",role="admin",run_ids=["*"])
            app=create_app(data_dir=p/"runtime",auth_file=auth,embedder=_SyntheticEmbedding())
            sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
            sock.bind(("127.0.0.1",0));sock.listen(32);port=sock.getsockname()[1]
            server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_level="error",access_log=False))
            thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}",timeout=10,trust_env=False) as client:
                    deadline=time.monotonic()+15
                    while not server.started and thread.is_alive() and time.monotonic()<deadline:time.sleep(.05)
                    self.assertTrue(server.started,"Loopback API failed to start")
                    self.assertEqual(client.get("/health").status_code,200)
                    self.assertEqual(client.get("/api/runs").status_code,401)
                    client.headers["Authorization"]="Bearer "+token
                    def req(method,path,code=200,**kwargs):
                        r=client.request(method,path,**kwargs);self.assertEqual(r.status_code,code,r.text[:500]);return r
                    run=req("POST","/api/runs",201,json={"project_name":"Synthetic frontend demo","package_mode":"Unknown"}).json()["run_id"]
                    prefix=f"/api/runs/{run}"
                    w=Workbook();s=w.active;s.append(["Quantity","Rate","Amount"]);s.append([2,3,6]);s["D2"]="#REF!"
                    buf=io.BytesIO();w.save(buf);w.close()
                    file=req("POST",prefix+"/uploads",201,files={"file":("fixture.xlsx",buf.getvalue(),"application/octet-stream")}).json()
                    fid=file["file_id"];self.assertEqual(len(req("GET",prefix+"/files").json()),1)
                    job=req("POST",prefix+"/jobs/pipeline",202,json={"file_ids":[fid],"ocr":False,"max_passages":25}).json()
                    deadline=time.monotonic()+30
                    while True:
                        state=req("GET",prefix+"/jobs/"+job["job_id"]).json()
                        if state["status"] not in ("queued","running"):break
                        self.assertLess(time.monotonic(),deadline,"Job polling timed out");time.sleep(.4)
                    self.assertEqual(state["status"],"completed_with_warnings")
                    report=req("GET",prefix+"/pipeline/status").json()
                    self.assertEqual(report["findings"]["created"],1)
                    findings=req("GET",prefix+"/findings").json();self.assertEqual(len(findings),1)
                    self.assertEqual(findings[0]["review_status"],"pending")
                    req("PATCH","/api/findings/"+findings[0]["finding_id"]+"/decision",json={"run_id":run,"decision":"needs_info","comment":"Synthetic reviewer action"})
                    self.assertEqual(req("GET",prefix+"/findings").json()[0]["review_status"],"needs_info")
                    self.assertTrue(req("POST",prefix+"/semantic/search",json={"query":"quantity rate amount","top_k":2}).json())
                    self.assertEqual(len(req("GET",prefix+"/export").json()["findings"]),1)
                    pdf=req("GET",prefix+"/export/pdf");self.assertTrue(pdf.content.startswith(b"%PDF"))
            finally:
                server.should_exit=True;thread.join(15);sock.close()
                self.assertFalse(thread.is_alive(),"Local smoke server failed to shut down")
