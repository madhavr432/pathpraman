import tempfile
import unittest
from src.core.database import DPRDatabase
from src.core.prd_adapter import save_decision, export_payload

class WorkflowTests(unittest.TestCase):
    def exercise(self, engine):
        with tempfile.TemporaryDirectory() as directory:
            with DPRDatabase(directory, engine=engine) as db:
                run=db.create_run('Synthetic','HAM')
                other=db.create_run('Other')
                self.assertEqual(db.get_run(run)['status'],'pending')
                self.assertEqual(len(db.list_runs()),2)
                self.assertIsNone(db.get_status(run)['telemetry'])
                db.set_telemetry(run,stage='extract',completed_units=2,total_units=4,ram_mb=100)
                self.assertEqual(db.get_status(run)['telemetry']['completed_units'],2)
                with self.assertRaises(ValueError):
                    db.set_telemetry(run,stage='extract',completed_units=5,total_units=4)
                db.set_completeness(run,'GAD','Likely missing')
                db.review_completeness(run,'GAD','officer','stage_exempt','Test exemption')
                self.assertEqual(db.completeness_review(run)[0]['officer_decision']['decision'],'stage_exempt')
                with self.assertRaises(ValueError):
                    db.review_completeness(other,'GAD','officer','stage_exempt')
                db.add_judgement_item(run,'J1','Hydrology review')
                db.review_judgement(run,'J1','officer','needs_info')
                self.assertEqual(db.list_judgement(run)[0]['officer_decision']['decision'],'needs_info')
                self.assertEqual(db.list_judgement(other),[])
                def finding(title):
                    return db.add_finding(run,domain='Visual',severity='Advisory',status='Needs review',
                                          title=title,rule_or_method='Manual check',suggested_action='Inspect',tier=2)
                first=finding('Original')
                save_decision(db,run,first,'officer','edit_digit',corrected_value='12')
                q=db.list_revalidation(run,'pending')[0]
                self.assertEqual(q['corrected_value'],'12')
                self.assertEqual(db.list_revalidation(other),[])
                with self.assertRaises(ValueError):
                    save_decision(db,run,first,'officer','confirm')
                with self.assertRaises(ValueError):
                    db.set_revalidation_status(other,q['event_id'],'running')
                db.set_revalidation_status(run,q['event_id'],'running')
                with self.assertRaises(ValueError):
                    db.set_revalidation_status(run,q['event_id'],'completed',result_finding_id=first)
                second=finding('Revalidated')
                db.set_revalidation_status(run,q['event_id'],'completed',result_finding_id=second)
                revised=db.create_run('Synthetic','HAM')
                revised_finding=db.add_finding(revised,domain='Visual',severity='Advisory',status='Needs review',title='Revision 2',rule_or_method='Manual check',suggested_action='Inspect',tier=2)
                db.link_prior_finding(revised,revised_finding,run,first,'officer','Same issue checked across revisions')
                self.assertEqual(db.list_revision_links(revised)[0]['prior_finding_id'],first)
                self.assertEqual(db.list_findings(revised)[0]['review_status'],'Pending Officer Review')
                with self.assertRaises(ValueError):
                    db.link_prior_finding(revised,revised_finding,other,first,'officer','Wrong project')
                payload=export_payload(db,run)
                self.assertEqual(payload['findings'][0]['tier'],'Tier-2')
                self.assertEqual(payload['revalidation_queue'][0]['status'],'completed')
            with DPRDatabase(directory,engine=engine) as db:
                self.assertEqual(db.list_revalidation(run)[0]['result_finding_id'],second)
                self.assertEqual(db.list_judgement(run)[0]['officer_decision']['decision'],'needs_info')
                self.assertEqual(db.completeness_review(run)[0]['officer_decision']['decision'],'stage_exempt')
    def test_workflow_duckdb(self): self.exercise('duckdb')
    def test_workflow_sqlite(self): self.exercise('sqlite')
