"""Single active vector backend, lazy imports and bounded, run-scoped RAM embedding cache."""
import hashlib,json,math,os,struct
from collections import OrderedDict
from pathlib import Path
from threading import RLock

BACKENDS={"sqlite_vec":"semantic.sqlite","lancedb":"vector_store"}
def active_backend(root):
    root=Path(root).resolve(); marker=root/"vector_backend.json"
    if marker.exists():
        value=json.loads(marker.read_text(encoding="utf-8"))["backend"]
        if value not in BACKENDS: raise ValueError("Invalid vector backend marker")
        if not (root/BACKENDS[value]).exists(): raise ValueError("Active vector index missing; restore or migrate offline")
        return value
    existing=[key for key,path in BACKENDS.items() if (root/path).exists()]
    if len(existing)>1: raise ValueError("Two legacy indexes found; select authoritative source using offline migration procedure")
    return existing[0] if existing else None
def mark_backend(root,backend):
    if backend not in BACKENDS: raise ValueError("Unknown vector backend")
    root=Path(root); p=root/"vector_backend.json"; tmp=root/"vector_backend.json.tmp"
    tmp.write_text(json.dumps({"backend":backend,"version":1})+"\n",encoding="utf-8")
    os.replace(tmp,p)
class EmbeddingCache:
    """No persistent duplicate vector store; scope prevents cross-run cache reuse."""
    def __init__(self,embedder,max_entries=2048):
        if type(max_entries) is not int or not 0<=max_entries<=10000: raise ValueError("Invalid cache size")
        self.base=embedder; self.dimension=embedder.dimension; self.model_id=embedder.model_id
        self.max_entries=max_entries; self.scope=None; self.cache=OrderedDict()
        self.hits=0; self.misses=0; self.lock=RLock()
    def chunks(self,*args,**kwargs): return self.base.chunks(*args,**kwargs)
    def set_scope(self,run):
        if self.scope!=run: self.cache.clear(); self.scope=run
    def encode(self,texts):
        with self.lock:
            keys=[hashlib.sha256((self.model_id+"\0"+t).encode()).digest() for t in texts]
            found={}; pending={}
            for k,t in zip(keys,texts):
                if k in self.cache:
                    self.hits+=1; self.cache.move_to_end(k); found[k]=self.cache[k]
                elif k in pending: self.hits+=1
                else: pending[k]=t; self.misses+=1
            if pending:
                vs=self.base.encode(list(pending.values()))
                if len(vs)!=len(pending): raise ValueError("Embedding count mismatch")
                for k,v in zip(pending,vs):
                    if len(v)!=self.dimension or not all(math.isfinite(x) for x in v) or not any(v): raise ValueError("Invalid embedding")
                    b=struct.pack("<"+"f"*self.dimension,*v); found[k]=b
                    if self.max_entries: self.cache[k]=b
                while len(self.cache)>self.max_entries: self.cache.popitem(last=False)
            return [list(struct.unpack("<"+"f"*self.dimension,found[k])) for k in keys]

class VectorRepository:
    """Only selected adapter imported; migration must occur offline."""
    def __init__(self,db,embedder,backend="sqlite_vec",cache_entries=2048):
        if backend not in BACKENDS: raise ValueError("Unknown vector backend")
        self.db=db; self.backend=backend; self.embedder=EmbeddingCache(embedder,cache_entries)
        with db.lock:
            current=active_backend(db.root)
            if current is not None and current!=backend:
                raise ValueError("Runtime uses "+current+"; migrate offline before changing backend")
            if backend=="sqlite_vec":
                from .sqlite_vector_store import SQLiteVectorStore
                self.store=SQLiteVectorStore(db,self.embedder)
            else:
                # pyrefly: ignore[missing-import]
                from .vector_store import VectorStore
                self.store=VectorStore(db,self.embedder)
            mark_backend(db.root,backend)
    def existing_passage(self,run_id,*args,**kwargs):
        with self.db.lock,self.embedder.lock:
            self.db.get_run(run_id);self.embedder.set_scope(run_id)
            return self.store.existing_passage(run_id,*args,**kwargs)
    def index_passage(self,run_id,*args,**kwargs):
        with self.db.lock,self.embedder.lock:
            self.db.get_run(run_id); self.embedder.set_scope(run_id)
            return self.store.index_passage(run_id,*args,**kwargs)
    def search(self,run_id,*args,**kwargs):
        with self.db.lock,self.embedder.lock:
            self.db.get_run(run_id); self.embedder.set_scope(run_id)
            return self.store.search(run_id,*args,**kwargs)
    def cache_info(self):
        with self.embedder.lock:
            return dict(entries=len(self.embedder.cache),hits=self.embedder.hits,misses=self.embedder.misses,max_entries=self.embedder.max_entries)
