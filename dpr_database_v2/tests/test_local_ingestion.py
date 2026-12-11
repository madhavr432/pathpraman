import hashlib,io,tempfile,unittest
from pathlib import Path
from backend.app.db import DPRDatabase
from backend.app.db.local_ingestion import LocalIngestion
from backend.app.db.finding_generation import FindingsGenerator
from backend.app.db.engineering_validation import EngineeringValidation
from openpyxl import Workbook

class IngestionTests(unittest.TestCase):
    def test_workbook_finding_and_hash_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp) as db:
                run=db.create_run("Synthetic");other=db.create_run("Other")
                w=Workbook();s=w.active;s.title="BOQ";s.append(["Quantity","Rate","Amount"]);s.append([2,3,6]);s["D2"]="#REF!"
                b=io.BytesIO();w.save(b);w.close()
                data=b.getvalue();rel="uploads/fixture.xlsx";p=db.op.run_root(run)/rel;p.write_bytes(data)
                fid=db.register_uploaded_files(run,[dict(original_name="fixture.xlsx",relative_path=rel,extension="xlsx",size_bytes=len(data),sha256=hashlib.sha256(data).hexdigest())])[0]
                x=LocalIngestion(db).extract(run,fid)
                self.assertEqual(x["summary"]["boq_candidates"],1);self.assertEqual(x["summary"]["cached_errors"],1)
                self.assertEqual(x["status"],"uncertain")
                self.assertEqual(LocalIngestion(db).extract(run,fid),x)
                self.assertEqual(len(db.analytical.list_rows(run,"cost_rows")),1)
                rows=EngineeringValidation(db).cost_checks(run,fid)
                self.assertEqual(rows[0]["result_status"],"difference")
                g=FindingsGenerator(db);out=g.generate(run)
                self.assertEqual(out["created"],1);self.assertEqual(g.generate(run)["reused"],1)
                f=db.list_findings(run)[0];self.assertEqual(f["review_status"],"pending")
                self.assertEqual(f["sources"][0]["cell_ref"],"D2")
                with self.assertRaises(ValueError):g.generate(other,[rows[0]["comparison_id"]])
                p.write_bytes(data+b"x")
                with self.assertRaises(ValueError):LocalIngestion(db).extract(run,fid)
                self.assertEqual(db.op.file(run,fid)["ingestion_status"],"failed")
    def test_kml_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp) as db:
                r=db.create_run("Synthetic");data=b'<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><LineString><coordinates>0,0 0.001,0</coordinates></LineString></Placemark></kml>'
                rel="uploads/fixture.kml";(db.op.run_root(r)/rel).write_bytes(data)
                f=db.register_uploaded_files(r,[dict(original_name="fixture.kml",relative_path=rel,extension="kml",size_bytes=len(data),sha256=hashlib.sha256(data).hexdigest())])[0]
                self.assertEqual(LocalIngestion(db).extract(r,f)["summary"]["line_candidates"],1)
                row=db.analytical.list_rows(r,"kmz_features")[0];self.assertAlmostEqual(row["length_m"],111.31949,places=4);self.assertEqual(row["extraction_status"],"unverified")
