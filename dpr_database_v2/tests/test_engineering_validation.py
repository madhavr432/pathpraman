import unittest,tempfile,hashlib
from collections import Counter
from backend.app.db import DPRDatabase
from backend.app.db.engineering_validation import EngineeringValidation
class EngineeringTests(unittest.TestCase):
 def exercise(self,engine):
  with tempfile.TemporaryDirectory() as tmp:
   with DPRDatabase(tmp,engine) as db:
    run=db.create_run("Synthetic"); other=db.create_run("Other")
    def reg(name,ext="pdf"):
     data=b"synthetic fixture";(db.op.run_root(run)/"uploads"/name).write_bytes(data)
     return db.register_uploaded_files(run,[dict(original_name=name,relative_path="uploads/"+name,extension=ext,size_bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),ingestion_status="processed")])[0]
    f=reg("cost.xlsx","xlsx"); geometry=reg("geometry.pdf"); std=reg("synthetic_standard.pdf")
    v=EngineeringValidation(db)
    rows=[]
    for i,q,rate,amt,flag,verified in [(1,2,3,6,"ok",True),(2,2,3,8,"cached_ok",True),(3,None,3,0,"ok",True),(4,2,3,6,"ok",False),(5,None,None,None,"#REF!",True),(6,2,3,6,"ok",True)]:
     rows.append(dict(file_id=f,sheet_name="BOQ",row_ref=str(i),source_locator=f"row {i}",quantity=q,rate=rate,amount=amt,formula_status=flag,extraction_status="verified" if verified else "uncertain",raw={"record_kind":"cached_error" if i==5 else "line_item"},units={"quantity":"m","rate":"INR/km" if i==6 else "INR/m","amount":"INR"}))
    db.analytical.save_rows(run,"cost_rows",rows)
    checks=v.cost_checks(run,f)
    self.assertEqual(Counter(x["result_status"] for x in checks),{"match":1,"difference":2,"not_evaluated":3})
    v.cost_checks(run,f); self.assertEqual(len(db.analytical.list_comparisons(run)),6)
    with self.assertRaises(ValueError): v.cost_checks(other,f)
    for i,radius,status,curve in [(1,100,"verified","horizontal"),(2,60,"verified","horizontal"),(3,100,"uncertain","horizontal"),(4,100,"verified","vertical")]:
     db.analytical.save_rows(run,"curve_rows",[dict(file_id=geometry,source_locator=f"row {i}",radius_m=radius,curve_type=curve,units={"radius_m":"m"},extraction_status=status)])
    cfg=dict(table="curve_rows",parameter="radius_m",operator="min",minimum=80,context={"curve_type":"horizontal"},standard_file_id=std,standard_locator="Synthetic clause 1")
    def rule(id,**kw):
     base=dict(edition_year=2020,clause_ref="Synthetic clause 1",authoritative_source="Synthetic fixture only",verification_status="verified",applicability="applicable",units="m",rule_logic=cfg); base.update(kw); db.add_requirement(run,id,"Synthetic standard NOT IRC",**base)
    rule("fixture")
    self.assertEqual(Counter(x["result_status"] for x in v.evaluate_rule(run,"fixture",geometry)["results"]),{"match":1,"difference":1,"not_evaluated":2})
    rule("unverified",verification_status="unverified")
    self.assertEqual(v.evaluate_rule(run,"unverified",geometry)["status"],"not_evaluated")
    rule("exception",exception_source="Unresolved exception")
    self.assertEqual(v.evaluate_rule(run,"exception",geometry)["status"],"not_evaluated")
    rule("no-context",rule_logic={**cfg,"context":{}})
    with self.assertRaises(ValueError): v.evaluate_rule(run,"no-context",geometry)
    self.assertEqual(len(db.analytical.list_comparisons(run)),10)
 def test_duckdb(self): self.exercise("duckdb")
 def test_sqlite(self): self.exercise("sqlite_test")
