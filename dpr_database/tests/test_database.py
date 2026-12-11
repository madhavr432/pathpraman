import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from src.core.database import DPRDatabase, chainage_metres

class DatabaseTests(unittest.TestCase):
    def exercise(self,engine):
        with tempfile.TemporaryDirectory() as directory:
            with DPRDatabase(directory,engine=engine) as db:
                run=db.create_run('Synthetic test','HAM')
                db.set_run_status(run,'running')
                db.set_task(run,'extract','schedule','completed')
                def make(name,basis,start,end,value):
                    doc=db.add_document(run,relative_path=name,sha256=hashlib.sha256(name.encode()).hexdigest(),size_bytes=42,format='pdf',page_count=3)
                    ev=db.add_evidence(run,doc,page=2,ref='Table 1',excerpt=value,extraction_status='verified')
                    db.add_record(run,domain='schedule',parameter='TCS',evidence_id=ev,normalized_value=value,unit='code',chainage_basis=basis,alignment_id='A',start_m=start,end_m=end,revision='R1')
                    return doc,ev
                a,ea=make('a.pdf','Design',100,200,'TCS-1')
                b,eb=make('b.pdf','Design',150,250,'TCS-2')
                c,ec=make('c.pdf','Existing',150,250,'TCS-3')
                self.assertEqual(len(db.overlap_pairs(run,'TCS')),1)
                self.assertEqual(chainage_metres('116+670'),116670)
                with self.assertRaises(ValueError): db.add_evidence(run,a,page=5)
                with self.assertRaises(ValueError): db.add_evidence(run,a,page=1,confidence_score=1.5)
                db.set_completeness(run,'schedule','Present',ea)
                fields=dict(domain='Schedule',severity='Major',status='Confirmed document difference',title='Synthetic TCS mismatch',rule_or_method='same-basis interval comparison',suggested_action='Review',source_a_id=ea,source_b_id=eb,value_a='TCS-1',value_b='TCS-2')
                f=db.add_finding(run,**fields)
                self.assertEqual(f,db.add_finding(run,**fields))
                with self.assertRaises(ValueError): db.add_finding(run,**{**fields,'source_b_id':None})
                with self.assertRaises(ValueError): db.add_finding(run,**{**fields,'tier':2})
                other=db.create_run('Other')
                with self.assertRaises(ValueError): db.add_finding(other,**fields)
                db.add_requirement(run,requirement_id='R1',standard_title='Synthetic requirement')
                with self.assertRaises(ValueError): db.add_finding(run,**{**fields,'status':'Fail','requirement_id':'R1'})
                db.review_finding(run,f,'test-officer','Clarification required','test note')
                db.review_finding(run,f,'test-officer','Confirmed','test note 2')
                self.assertEqual(db.list_findings(run)[0]['review_status'],'Confirmed')
                self.assertEqual(db.list_findings(run)[0]['source_a']['file'],'a.pdf')
                self.assertEqual(len(db.list_findings(other)),0)
                self.assertTrue(db.export_json(run,Path(directory)/'out.json').exists())
            with DPRDatabase(directory,engine=engine) as db:
                self.assertEqual(db.list_findings(run)[0]['review_status'],'Confirmed')
    def test_sqlite(self): self.exercise('sqlite')
    @unittest.skipUnless(importlib.util.find_spec('duckdb'),'duckdb not installed')
    def test_duckdb(self): self.exercise('duckdb')

if __name__=='__main__': unittest.main()
