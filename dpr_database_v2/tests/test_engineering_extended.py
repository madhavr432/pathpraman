import tempfile,unittest
from decimal import Decimal
from backend.app.db import DPRDatabase
from backend.app.db.engineering_validation import EngineeringValidation
from backend.app.db.formula_recalc import FormulaRecalculator
from openpyxl import Workbook
class ExtendedTests(unittest.TestCase):
    def test_totals_geometry(self):
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp) as db:
                r=db.create_run("Synthetic"); f=db.register_uploaded_files(r,[dict(original_name="fixture.xlsx",relative_path="uploads/fixture.xlsx",extension="xlsx",size_bytes=1,sha256="a"*64)])[0]
                a=db.analytical; v=EngineeringValidation(db)
                def cost(ref,amount,kind,members=None):
                    return a.save_rows(r,"cost_rows",[dict(file_id=f,sheet_name="BOQ",row_ref=ref,source_locator=ref,amount=amount,formula_status="literal",extraction_status="verified",units={"amount":"INR"},raw={"record_kind":kind,"member_record_ids":members})])[0]
                x=cost("1",20,"line_item"); y=cost("2",30,"line_item")
                sub=cost("3",50,"subtotal",[x,y]); cost("4",51,"grand_total",[sub]); cost("5",70,"grand_total",[sub,x])
                checks=v.total_checks(r,f); self.assertEqual(sorted(c["result_status"] for c in checks),["difference","match","not_evaluated"])
                a.save_rows(r,"curve_rows",[dict(file_id=f,source_locator="arc",radius_m=100,curve_type="horizontal",units={"radius_m":"m"},raw={"geometry_model":"simple_circular","angle_unit":"deg","arc_length_unit":"m","deflection_angle":90,"arc_length":157.0796327},extraction_status="verified")])
                a.save_rows(r,"kmz_features",[dict(file_id=f,feature_id="line",source_locator="line",geometry_type="LineString",length_m=111.31949,units={"length_m":"m"},raw={"crs":"EPSG:4326","length_basis":"horizontal_geodesic","coordinates":[[0,0],[0.001,0]]},extraction_status="verified")])
                self.assertEqual([x["result_status"] for x in v.geometry_checks(r,f)],["match","match"])
    def test_formula_subset(self):
        w=Workbook(); s=w.active; s["A1"]=2;s["A2"]=3;s["B1"]="=A1*A2";s["B2"]="=SUM(A1:A2,B1)";s["B3"]="=1/0";s["B4"]="=VLOOKUP(A1,A1:A2,1)";s["B5"]="=B5";s["B6"]="=SUM(A1:A3)";s["B7"]="=[other.xlsx]Sheet1!A1"
        e=FormulaRecalculator(w)
        self.assertEqual(Decimal(e.evaluate(s.title,"B2")["value"]),11)
        self.assertEqual(Decimal(e.evaluate(s.title,"B6")["value"]),5)
        for ref in ("B3","B4","B5","B7"): self.assertEqual(e.evaluate(s.title,ref)["status"],"not_evaluated")
