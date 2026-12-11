import importlib.util,tempfile,unittest
from pathlib import Path
from backend.app.db import DPRDatabase
from backend.app.db.vector_repository import VectorRepository,active_backend
from backend.app.db.vector_migration import migrate
from test_vector_store import SyntheticEmbedding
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
    @unittest.skipUnless(importlib.util.find_spec("lancedb"),"optional LanceDB missing")
    def test_migration_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp) as db:
                r,a,other,b=self.fixture(db); e=CountingEmbedding(); s=VectorRepository(db,e)
                ids=s.index_passage(r,a,"road gradient",page=1)
                s.index_passage(other,b,"other cost",page=2)
                del s; n=e.calls
                result=migrate(db,"lancedb"); self.assertEqual(result["chunks"],2); self.assertEqual(e.calls,n)
                s=VectorRepository(db,e,"lancedb"); self.assertEqual(s.search(r,"gradient")[0]["chunk_id"],ids[0])
                s.index_passage(r,a,"new road slope",page=1)
                self.assertEqual(s.search(r,"gradient",mode="keyword"),[])
                self.assertEqual(len(s.search(r,"slope",mode="vector")),1)
                del s
                with self.assertRaises(ValueError): migrate(db,"sqlite_vec")
                Path(tmp,"semantic.sqlite").rename(Path(tmp,"archived.sqlite"))
                self.assertEqual(migrate(db,"sqlite_vec")["chunks"],2)
                s=VectorRepository(db,e); self.assertEqual(s.search(r,"slope",mode="keyword")[0]["text"],"new road slope")
                self.assertEqual(s.search(r,"gradient",mode="keyword"),[])
