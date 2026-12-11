import tempfile,unittest,os,importlib.util
from pathlib import Path
from backend.app.db import DPRDatabase
from backend.app.db.sqlite_vector_store import SQLiteVectorStore
from backend.app.db.embedding_service import LocalEmbeddingService
from test_vector_store import SyntheticEmbedding

@unittest.skipUnless(importlib.util.find_spec("lancedb"),"optional LanceDB not installed")
class SQLiteVectorTests(unittest.TestCase):
    def exercise(self,embedder):
        from backend.app.db.vector_store import VectorStore
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp) as db:
                r=db.create_run("Synthetic A"); other=db.create_run("Synthetic B")
                def register(run,name):
                    return db.register_uploaded_files(run,[dict(original_name=name,relative_path="uploads/"+name,extension="pdf",size_bytes=1,sha256="a"*64,page_count=2)])[0]
                a=register(r,"standard.pdf"); b=register(r,"cost.pdf"); c=register(other,"private.pdf")
                stores=[SQLiteVectorStore(db,embedder),VectorStore(db,embedder)]
                for s in stores:
                    self.assertEqual(s.search(r,"gradient"),[])
                    for run,f,t,k,e in [(r,a,"The longitudinal gradient describes the slope of the road surface.","standard","Synthetic 2020"),(r,b,"Construction cost and payment schedule.","dpr",""),(other,c,"Confidential fixture about road slope.","dpr","")]:
                        s.index_passage(run,f,t,page=1,kind=k,edition=e,revision="R1")
                    self.assertEqual(s.search(r,"road gradient",top_k=1,mode="vector")[0]["file_id"],a)
                    self.assertEqual(len(s.search(r,"road gradient",top_k=10)),2)
                    self.assertEqual(s.search(r,"gradient",mode="keyword")[0]["file_id"],a)
                    self.assertEqual(s.search(r,"road",edition="Wrong"),[])
                    with self.assertRaises(ValueError): s.index_passage(r,c,"cross-run",page=1)
                    with self.assertRaises(ValueError): s.index_passage(r,a,"wrong page",page=3)
                    with self.assertRaises(ValueError): s.index_passage(r,a,"missing edition",page=1,kind="standard")
                s=stores[0]
                t="Updated camber and gradient text."
                ids=s.index_passage(r,a,t,page=1,kind="standard",edition="Synthetic 2020",revision="R1")
                self.assertEqual(ids,s.index_passage(r,a,t,page=1,kind="standard",edition="Synthetic 2020",revision="R1"))
                self.assertEqual(s.search(r,"longitudinal",mode="keyword"),[])
                self.assertEqual(s.search(r,"camber",mode="keyword")[0]["file_id"],a)
                self.assertTrue(Path(tmp,"semantic.sqlite").exists())
                self.assertTrue(Path(tmp,"vector_store").is_dir())
                self.assertTrue(s.search(r,"camber",mode="keyword")[0]["review_required"])
                self.assertNotIn("vector",s.search(r,"camber",mode="keyword")[0])
                del s,stores
            with DPRDatabase(tmp) as db:
                self.assertEqual(SQLiteVectorStore(db,embedder).search(r,"camber",mode="keyword")[0]["chunk_id"],ids[0])
    def test_coexistence(self): self.exercise(SyntheticEmbedding())
    @unittest.skipUnless(os.environ.get("DPR_EMBED_MODEL"),"local model not configured")
    def test_actual_embeddings(self): self.exercise(LocalEmbeddingService(os.environ["DPR_EMBED_MODEL"]))
