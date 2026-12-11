import tempfile,unittest,os,re,importlib.util
from pathlib import Path
from backend.app.db import DPRDatabase
from backend.app.db.embedding_service import LocalEmbeddingService

class SyntheticEmbedding:
    dimension=384
    model_id="synthetic-fixture-only"
    def chunks(self,t): yield t,0,len(t)
    def encode(self,texts):
        out=[]
        for t in texts:
            v=[0.0]*384
            for w in re.findall(r"[a-z]+",t.lower()):
                if w in ("slope","gradient"): v[0]+=1
                elif w in ("cost","payment"): v[1]+=1
                else: v[2]+=.1
            out.append(v)
        return out

@unittest.skipUnless(importlib.util.find_spec("lancedb"),"optional LanceDB not installed")
class VectorTests(unittest.TestCase):
    def exercise(self,embedder):
        from backend.app.db.vector_store import VectorStore
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp,"duckdb") as db:
                r=db.create_run("Synthetic road"); other=db.create_run("Other")
                def register(run,name):
                    return db.register_uploaded_files(run,[dict(original_name=name,relative_path="uploads/"+name,extension="pdf",size_bytes=1,sha256="a"*64,page_count=2)])[0]
                a=register(r,"standard.pdf"); b=register(r,"cost.pdf"); c=register(other,"private.pdf")
                vs=VectorStore(db,embedder)
                self.assertEqual(vs.search(r,"road gradient"),[])
                text="The longitudinal gradient describes the slope of the road surface."
                ids=vs.index_passage(r,a,text,page=1,kind="standard",edition="Synthetic 2020",revision="R1")
                self.assertEqual(ids,vs.index_passage(r,a,text,page=1,kind="standard",edition="Synthetic 2020",revision="R1"))
                vs.index_passage(r,b,"Construction cost and payment schedule.",page=1)
                vs.index_passage(other,c,"Confidential fixture about road slope.",page=1)
                self.assertEqual(len(vs.search(r,"road gradient",top_k=10)),2)
                hits=vs.search(r,"road slope",top_k=1,kind="standard",edition="Synthetic 2020")
                self.assertEqual(hits[0]["file_id"],a)
                self.assertEqual(hits[0]["page"],1)
                self.assertTrue(hits[0]["review_required"])
                self.assertNotIn("vector",hits[0])
                self.assertEqual(vs.search(r,"road",edition="Wrong"),[])
                self.assertEqual(vs.search(r,"gradient",mode="keyword")[0]["file_id"],a)
                self.assertEqual(vs.search(r,"gradient",mode="vector",kind="standard")[0]["file_id"],a)
                with self.assertRaises(ValueError): vs.index_passage(r,c,text,page=1)
                with self.assertRaises(ValueError): vs.index_passage(r,a,text,page=3)
                with self.assertRaises(ValueError): vs.index_passage(r,a,text,page=1,kind="standard")
                del vs
            with DPRDatabase(tmp,"duckdb") as db:
                self.assertEqual(VectorStore(db,embedder).search(r,"gradient",kind="standard")[0]["chunk_id"],ids[0])
    def test_storage_and_isolation(self): self.exercise(SyntheticEmbedding())
    @unittest.skipUnless(os.environ.get("DPR_EMBED_MODEL"),"local model path not configured")
    def test_real_embedding(self): self.exercise(LocalEmbeddingService(Path(os.environ["DPR_EMBED_MODEL"])))
