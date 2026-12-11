import importlib.util,tempfile,unittest,sqlite3
from pathlib import Path
from backend.app.db import DPRDatabase
class TestDB(unittest.TestCase):
 def exercise(self,engine):
  with tempfile.TemporaryDirectory() as tmp:
   with DPRDatabase(tmp,engine) as db:
    r=db.create_run('Synthetic','HAM'); other=db.create_run('Other','HAM')
    def register(name): return db.register_uploaded_files(r,[dict(original_name=name,relative_path='uploads/'+name,extension='pdf',size_bytes=10,sha256='a'*64,page_count=3)])[0]
    a,b=register('a.pdf'),register('b.pdf'); self.assertEqual(a,register('a.pdf'))
    with self.assertRaises(ValueError): db.register_uploaded_files(r,[dict(original_name='x',relative_path='uploads/../x',extension='pdf',size_bytes=1,sha256='a'*64)])
    db.update_run_stage(r,'extract','processing'); db.update_file_status(r,a,'uncertain','parser error'); self.assertEqual(db.get_run_summary(r)['file_count'],2)
    iid=db.save_completeness_items(r,[dict(category='GAD',required_document='Drawing',status='missing')])[0]; db.review_completeness(r,iid,'officer','stage_exempt'); self.assertEqual(db.list_completeness(r)[0]['effective_status'],'stage_exempt')
    db.save_extracted_records(r,[dict(file_id=a,extractor_name='synthetic',record_type='table',source_locator='page 2',status='uncertain')])
    f=dict(run_id=r,domain='Schedule',severity='major',title='Synthetic difference',rule_or_method='manual test',status='confirmed_document_difference')
    sources=[dict(file_id=a,source_label='a',page_number=2,extracted_value='A',extraction_status='verified'),dict(file_id=b,source_label='b',page_number=2,extracted_value='B',extraction_status='verified')]
    with self.assertRaises(ValueError): db.save_finding(f,[sources[0],{**sources[1],'page_number':8}])
    self.assertEqual(db.list_findings(r),[])
    with self.assertRaises(ValueError): db.save_finding({**f,'run_id':other},sources)
    with self.assertRaises(ValueError): db.save_finding(f,[{**sources[0],'evidence_relative_path':'evidence/missing.png'},sources[1]])
    crop=Path(tmp)/'runs'/r/'evidence'/'proof.png'; crop.write_bytes(b'synthetic test bytes'); sources[0]['evidence_relative_path']='evidence/proof.png'
    fid=db.save_finding(f,sources); self.assertEqual(fid,db.save_finding(f,sources)); self.assertEqual(db.list_findings(r)[0]['evidence_crop_path'],'evidence/proof.png'); crop.unlink(); self.assertIsNone(db.list_findings(r)[0]['evidence_crop_path'])
    db.save_officer_decision(r,fid,dict(decision='edit_digit',decided_by='officer',edited_value='C')); self.assertEqual(len(db.list_revalidation(r)),1)
    with self.assertRaises(ValueError): db.save_officer_decision(r,fid,dict(decision='confirm',decided_by='officer'))
    db.add_judgement_item(r,'hydro','Hydrology'); db.review_judgement(r,'hydro','officer','needs_info')
    rows=[]
    for file,code,basis,start in [(a,'A','Design',100),(b,'B','Design',100),(b,'X','Existing',100),(b,None,'Design',300)]: rows.append(dict(file_id=file,schedule_name='TCS',row_key=f'{start}-{basis}',chainage_start=start,chainage_end=start+100,length_m=100,item_code=code,source_locator='page 2',raw={'code':code},units={'chainage_start':'m','chainage_end':'m','length_m':'m'},chainage_basis=basis,alignment_id='X',revision='R1',extraction_status='verified'))
    db.analytical.save_rows(r,'schedule_rows',rows); db.analytical.save_rows(r,'schedule_rows',rows); self.assertEqual(len(db.analytical.list_rows(r,'schedule_rows')),4)
    results=db.analytical.compare_schedules(r,a,b); self.assertEqual(sorted(x['result_status'] for x in results),['difference','not_evaluated','not_evaluated']); self.assertEqual(len(db.analytical.list_comparisons(r)),3)
    db.analytical.compare_schedules(r,a,b); self.assertEqual(len(db.analytical.list_comparisons(r)),3)
    self.assertEqual(db.export_findings_json(r)['findings'][0]['tier'],'tier_1')
    self.assertEqual(db.state.execute('PRAGMA foreign_key_check').fetchall(),[])
   with DPRDatabase(tmp,engine) as db:
    self.assertEqual(db.list_findings(r)[0]['review_status'],'edited'); self.assertEqual(len(db.list_decisions(r)),1); self.assertEqual(len(db.analytical.list_comparisons(r)),3)
 def test_sqlite_test(self): self.exercise('sqlite_test')
 @unittest.skipUnless(importlib.util.find_spec('duckdb'),'DuckDB unavailable')
 def test_duckdb(self): self.exercise('duckdb')
