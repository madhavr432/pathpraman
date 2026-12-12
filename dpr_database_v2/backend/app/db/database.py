from pathlib import Path
from threading import RLock
from .sqlite import connect as connect_operational
from .duckdb_store import connect as connect_analytical
from .repositories.operational import OperationalRepository
from .repositories.analytical import AnalyticalRepository

class DPRDatabase:
    """Single process owner. Operational and analytical transactions are separate."""
    def __init__(self,directory='data',engine='duckdb'):
        self.root=Path(directory).resolve(); self.root.mkdir(parents=True,exist_ok=True); self.lock=RLock()
        self.state=connect_operational(self.root/'app.sqlite')
        try: self.analytics=connect_analytical(self.root,engine)
        except Exception: self.state.close(); raise
        self.op=OperationalRepository(self.state,self.root,self.lock); self.analytical=AnalyticalRepository(self.analytics,self.op,self.lock,engine)
    def __enter__(self): return self
    def __exit__(self,*args): self.close()
    def close(self):
        with self.lock: self.analytics.close(); self.state.close()
    def __getattr__(self,name):
        # Convenience façade for documented operational methods only; use .analytical for SQL operations.
        if name in {'create_run','get_run','list_runs','register_uploaded_files','list_files','update_file_status','update_run_stage','log_event','save_completeness_items','review_completeness','list_completeness','save_extracted_records','add_requirement','save_finding','list_findings','save_officer_decision','list_decisions','get_run_summary','export_findings_json','list_revalidation','set_revalidation_status','add_judgement_item','review_judgement','list_judgement','link_prior_finding','create_chat_session','get_chat_session','list_chat_sessions','add_chat_message','list_chat_messages','index_standard_document','search_standard_documents'}: return getattr(self.op,name)
        raise AttributeError(name)
