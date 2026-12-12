import tempfile,unittest
from pathlib import Path
from backend.app.db import DPRDatabase
from backend.app.db.vector_repository import VectorRepository,active_backend
from test_sqlite_vector_store import SyntheticEmbedding
class CountingEmbedding(SyntheticEmbedding):
    def __init__(self): self.calls=0
    def encode(self,texts): self.calls+=len(texts); return super().encode(texts)

class RepositoryTests(unittest.TestCase):
    def fixture(self,db):
        r=db.create_run("Synthetic"); other=db.create_run("Other")
        def reg(run):
            return db.register_uploaded_files(run,[dict(original_name="doc.pdf",relative_path="uploads/doc.pdf",extension="pdf",size_bytes=1,sha256="a"*64,page_count=3)])[0]
        return r,reg(r),other,reg(other)
    def test_cache_and_switch_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp) as db:
                r,a,other,b=self.fixture(db); e=CountingEmbedding(); s=VectorRepository(db,e,cache_entries=2)
                text="road slope and gradient"
                ids=s.index_passage(r,a,text,page=1); n=e.calls
                self.assertEqual(ids,s.index_passage(r,a,text,page=1)); self.assertEqual(e.calls,n)
                s.search(r,text); self.assertEqual(e.calls,n)
                s.index_passage(other,b,text,page=1); self.assertEqual(e.calls,n+1)
                self.assertEqual(active_backend(tmp),"sqlite_vec"); self.assertFalse(Path(tmp,"vector_store").exists())
                with self.assertRaises(ValueError): VectorRepository(db,e,"lancedb")
