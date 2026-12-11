"""Synthetic workbook review, cached formula discrepancy and total evidence tests."""
import io, tempfile, unittest, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from openpyxl import Workbook
from fastapi.testclient import TestClient
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token

def workbook_bytes():
    w=Workbook();s=w.active;s.title="Fixture"
    s.append(["Quantity","Rate","Amount"]);s.append([2,3,"=A2*B2"]);s.append([1,4,4]);s.append([None,None,"=SUM(C2:C3)"]);s.append([None,None,100]);s.append([1,2,"=ROUND(A6*B6,2)"])
    b=io.BytesIO();w.save(b);w.close()
    src=io.BytesIO(b.getvalue());out=io.BytesIO()
    ns="{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(src) as zin,zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as zout:
        for name in zin.namelist():
            data=zin.read(name)
            if name=="xl/worksheets/sheet1.xml":
                root=ET.fromstring(data)
                for cell in root.iter(ns+"c"):
                    ref=cell.attrib["r"]
                    if ref in {"C2","C4","C6"}:cell.find(ns+"v").text={"C2":"99","C4":"100","C6":"2"}[ref]
                data=ET.tostring(root,encoding="utf-8")
            zout.writestr(name,data)
    return out.getvalue()

class BOQReviewTests(unittest.TestCase):
    def test_review_mapping_and_formula(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);auth=root/"auth.json"
            def token(role):
                _,_,t=provision_token(auth,principal_id="fixture-"+role,role=role,run_ids=["*"]);return {"Authorization":"Bearer "+t}
            a=token("admin");r=token("reviewer");w=token("ingestion");reader=token("read-only")
            with TestClient(create_app(data_dir=root/"data",auth_file=auth),base_url="http://127.0.0.1") as c:
                db=c.app.state.db
                run=c.post("/api/runs",headers=a,json={"project_name":"Synthetic BOQ review"}).json()["run_id"]
                other=c.post("/api/runs",headers=a,json={"project_name":"Other synthetic project"}).json()["run_id"]
                prefix=f"/api/runs/{run}"
                resp=c.post(prefix+"/uploads",headers=w,files={"file":("fixture.xlsx",workbook_bytes(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
                self.assertEqual(resp.status_code,201,resp.text);f=resp.json();fid=f["file_id"]
                def line(row):
                    return dict(sheet_name="Fixture",record_kind="line_item",amount_cell=f"C{row}",quantity_cell=f"A{row}",rate_cell=f"B{row}",quantity_unit="m3",currency="INR",review_note="Synthetic mapping")
                def total(row,kind,ids):
                    return dict(sheet_name="Fixture",record_kind=kind,amount_cell=f"C{row}",currency="INR",member_record_ids=ids,review_note="Synthetic total membership")
                def body(m):return dict(file_id=fid,sha256=f["sha256"],mappings=m)
                path=prefix+"/boq/mappings"
                for h in (w,reader):self.assertEqual(c.post(path,headers=h,json=body([line(2)])).status_code,403)
                self.assertEqual(c.post(f"/api/runs/{other}/boq/mappings",headers=r,json=body([line(2)])).status_code,404)
                self.assertEqual(c.post(path,headers=r,json={**body([line(2)]),"sha256":"0"*64}).status_code,400)
                self.assertEqual(c.post(path,headers=r,json=body([line(2),line(2)])).status_code,400)
                self.assertEqual(c.post(path,headers=r,json=body([{**line(2),"quantity_cell":"A3"}])).status_code,400)
                self.assertEqual(len(db.analytical.list_rows(run,"cost_rows")),0)
                res=c.post(path,headers=r,json=body([line(2),line(3),line(6)]));self.assertEqual(res.status_code,201,res.text)
                ids=res.json()["record_ids"];self.assertEqual(res.json()["created"],3)
                replay=c.post(path,headers=r,json=body([line(2),line(3),line(6)]));self.assertEqual(replay.json()["record_ids"],ids);self.assertEqual(replay.json()["reused"],3)
                self.assertEqual(c.post(path,headers=r,json=body([{**line(2),"quantity_unit":"kg"}])).status_code,400)
                subtotal=c.post(path,headers=r,json=body([total(4,"subtotal",ids[:2])]))
                self.assertEqual(subtotal.status_code,201,subtotal.text);sub=subtotal.json()["record_ids"][0]
                self.assertEqual(c.post(path,headers=r,json=body([total(5,"grand_total",[sub,ids[0]])])).status_code,400)
                grand=c.post(path,headers=r,json=body([total(5,"grand_total",[sub])]))
                self.assertEqual(grand.status_code,201,grand.text)
                forged=dict(file_id=fid,sheet_name="Fixture",row_ref="C7",source_locator="Fixture!C7",raw={"boq_review_version":1})
                self.assertEqual(c.post(prefix+"/analytical/cost_rows",headers=w,json={"rows":[forged]}).status_code,400)
                rows=db.analytical.list_rows(run,"cost_rows");self.assertEqual(len(rows),5)
                import json
                row=next(x for x in rows if x["row_ref"]=="C2")
                raw=json.loads(row["raw_json"]);self.assertEqual(raw["reviewed_by"],"fixture-reviewer");self.assertEqual(raw["recalculation"]["value"],"6")
                result=c.post(prefix+"/pipeline/start",headers=w,json={"file_ids":[fid],"ocr":False,"semantic":False})
                self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json()["status"],"completed_with_warnings",result.text)
                comparisons=db.analytical.list_comparisons(run)
                cache=[x for x in comparisons if x["check_id"]=="cost_formula_cache_v1"]
                self.assertEqual(sorted(x["result_status"] for x in cache),["difference","difference","not_evaluated"])
                self.assertTrue(any(x["delta"]==93 for x in cache))
                totals=[x for x in comparisons if x["check_id"]=="cost_total_reconciliation_v1"]
                self.assertEqual(sorted(x["result_status"] for x in totals),["difference","match"])
                evidence=db.op.rows("SELECT cell_ref,sheet_name FROM finding_sources WHERE run_id=?",(run,))
                self.assertTrue({"C2","C4"}<=set(x["cell_ref"] for x in evidence))
                repeat=c.post(prefix+"/pipeline/start",headers=w,json={"file_ids":[fid],"ocr":False,"semantic":False}).json()
                self.assertEqual(repeat["findings"]["created"],0)
                (db.op.run_root(run)/f["relative_path"]).write_bytes(b"tampered")
                self.assertEqual(c.post(prefix+"/engineering/cost-checks",headers=w,json={"file_id":fid}).status_code,400)
                self.assertEqual(c.post(prefix+"/engineering/total-checks",headers=w,json={"file_id":fid}).status_code,400)
