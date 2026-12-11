"""Synthetic rule-source approval and full pipeline provenance; no real IRC thresholds."""
import tempfile,unittest,json
from pathlib import Path
import pymupdf
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token

class RuleRegistryTests(unittest.TestCase):
    def test_rule_registry_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);auth=p/"auth.json"
            def headers(role):
                _,_,tok=provision_token(auth,principal_id="fixture-"+role,role=role,run_ids=["*"])
                return {"Authorization":"Bearer "+tok}
            h=headers("admin");w=headers("ingestion");r=headers("reviewer")
            with TestClient(create_app(data_dir=p/"runtime",auth_file=auth),base_url="http://127.0.0.1") as c:
                db=c.app.state.db
                run=c.post("/api/runs",headers=h,json={"project_name":"Synthetic rule test"}).json()["run_id"]
                other=c.post("/api/runs",headers=h,json={"project_name":"Other fixture"}).json()["run_id"]
                prefix=f"/api/runs/{run}"
                def upload(name,content):
                    doc=pymupdf.open();doc.new_page().insert_text((30,50),content);data=doc.tobytes();doc.close()
                    x=c.post(prefix+"/uploads",headers=w,files={"file":(name,data,"application/pdf")})
                    self.assertEqual(x.status_code,201,x.text)
                    return x.json()
                std=upload("standard.pdf","Synthetic fixture only - invented minimum 80 m")
                road=upload("road.pdf","Synthetic fixture radius 60 m")
                sid=std["file_id"];fid=road["file_id"]
                cfg=dict(table="curve_rows",parameter="radius_m",operator="min",minimum=80,context={"curve_type":"horizontal"},standard_file_id=sid,standard_locator="page 1, synthetic clause A")
                req=dict(requirement_id="SYNTH-A",standard_title="Synthetic rule not IRC",edition_year=2020,clause_ref="Synthetic A",units="m",verification_status="verified",applicability="applicable",authoritative_source="Synthetic fixture",approval_note="Synthetic attestation",rule_logic=cfg)
                route=prefix+"/requirements"
                self.assertEqual(c.post(route,headers=w,json=req).status_code,403)
                self.assertEqual(c.post(route,headers=r,json=req).status_code,403)
                self.assertEqual(c.post(route,headers=h,json=req).status_code,400)
                db.update_file_status(run,sid,"processed")
                for patch in ({"parameter":"wrong"},{"minimum":-1},{"context":{}},{"context":{"curve_type":False}},{"standard_locator":"page 2"},{"_review":{}},{"operator":"range","maximum":10}):
                    self.assertEqual(c.post(route,headers=h,json={**req,"rule_logic":{**cfg,**patch}}).status_code,400,patch)
                self.assertEqual(c.post(route,headers=h,json={**req,"units":"km/h"}).status_code,400)
                self.assertEqual(c.post(route,headers=h,json={**req,"approval_note":None}).status_code,400)
                self.assertEqual(c.get(route,headers=r).json(),[])
                reg=c.post(route,headers=h,json=req);self.assertEqual(reg.status_code,201,reg.text)
                saved=c.get(route,headers=r).json();self.assertEqual(len(saved),1)
                review=json.loads(saved[0]["rule_logic_json"])["_review"]
                self.assertEqual(review["approved_by"],"fixture-admin")
                self.assertEqual(review["standard_sha256"],std["sha256"])
                self.assertEqual(c.get(f"/api/runs/{other}/requirements",headers=r).json(),[])
                db.analytical.save_rows(run,"curve_rows",[dict(file_id=fid,source_locator="page 1, synthetic radius",curve_type="horizontal",radius_m=60,units={"radius_m":"m"},extraction_status="verified")])
                rr=c.post(prefix+"/pipeline/start",headers=w,json={"file_ids":[sid,fid],"ocr":False,"semantic":False,"rule_targets":[{"requirement_id":"SYNTH-A","file_id":fid}]})
                self.assertEqual(rr.status_code,200,rr.text);self.assertEqual(rr.json()["status"],"completed_with_warnings",rr.text)
                comparisons=db.analytical.list_comparisons(run)
                rules=[x for x in comparisons if x["check_id"]=="rule_numeric_v1:SYNTH-A"]
                self.assertEqual(len(rules),1);self.assertEqual(rules[0]["result_status"],"difference")
                findings=db.op.rows("SELECT * FROM findings WHERE run_id=? AND requirement_id=?",(run,"SYNTH-A"))
                self.assertEqual(len(findings),1);self.assertEqual(findings[0]["code_clause_ref"],"Synthetic A")
                refs=db.op.rows("SELECT file_id FROM finding_sources WHERE finding_id=?",(findings[0]["finding_id"],))
                self.assertEqual({x["file_id"] for x in refs},{sid,fid})
                (db.op.run_root(run)/std["relative_path"]).write_bytes(b"modified")
                ev=c.post(prefix+"/engineering/evaluate-rule",headers=w,json={"requirement_id":"SYNTH-A","file_id":fid})
                self.assertEqual(ev.status_code,400,ev.text)
