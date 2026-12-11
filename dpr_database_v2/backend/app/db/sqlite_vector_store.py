"""Local SQLite + sqlite-vec semantic backend; no LanceDB required by this module."""
import hashlib,json,math,re,sqlite3
from contextlib import contextmanager
from pathlib import Path
import sqlite_vec

def digest(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode()).hexdigest()

SCHEMA="""
CREATE TABLE IF NOT EXISTS chunks(
 id INTEGER PRIMARY KEY, chunk_id TEXT NOT NULL UNIQUE, passage_id TEXT NOT NULL,
 run_id TEXT NOT NULL,file_id TEXT NOT NULL,source_sha256 TEXT NOT NULL,
 source_path TEXT NOT NULL,page INTEGER,locator TEXT NOT NULL,section TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('dpr','standard','contract')),
 edition TEXT NOT NULL,revision TEXT NOT NULL,start_char INTEGER NOT NULL,
 end_char INTEGER NOT NULL,text TEXT NOT NULL,model_id TEXT NOT NULL,
 vector BLOB NOT NULL CHECK(length(vector)=1536));
CREATE INDEX IF NOT EXISTS chunks_scope ON chunks(run_id,model_id,kind,edition,revision,file_id);
CREATE INDEX IF NOT EXISTS chunks_passage ON chunks(passage_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text,section,locator,content='chunks',content_rowid='id');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
 INSERT INTO chunks_fts(rowid,text,section,locator) VALUES(new.id,new.text,new.section,new.locator);
END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
 INSERT INTO chunks_fts(chunks_fts,rowid,text,section,locator) VALUES('delete',old.id,old.text,old.section,old.locator);
END;
"""
FIELDS="chunk_id,run_id,file_id,source_sha256,source_path,page,locator,section,kind,edition,revision,start_char,end_char,text,model_id"

class SQLiteVectorStore:
    backend="sqlite_vec"
    def __init__(self,db,embedder):
        self.db,self.embedder=db,embedder
        if embedder.dimension!=384: raise ValueError("Expected 384 dimensions")
        self.path=(Path(db.root)/"semantic.sqlite").resolve()
        if not self.path.is_relative_to(Path(db.root).resolve()): raise ValueError("Index outside runtime directory")
        with self.db.lock,self._connect() as c:
            c.executescript(SCHEMA)
    @contextmanager
    def _connect(self):
        c=sqlite3.connect(self.path,timeout=10)
        c.row_factory=sqlite3.Row
        try:
            c.enable_load_extension(True)
            try: sqlite_vec.load(c)
            finally: c.enable_load_extension(False)
            with c: yield c
        finally: c.close()
    def _file(self,run_id,file_id):
        return self.db.op.file(run_id,file_id)
    def _vectors(self,texts):
        vs=self.embedder.encode(texts)
        if len(vs)!=len(texts): raise ValueError("Embedding count mismatch")
        for v in vs:
            if len(v)!=384 or not all(math.isfinite(x) for x in v) or not any(v):
                raise ValueError("Invalid embedding")
        return [sqlite_vec.serialize_float32(v) for v in vs]
    def existing_passage(self,run_id,file_id,text,*,page=None,locator=None,section="",kind="dpr",edition="",revision=""):
        """Return chunk IDs only when the persisted passage exactly matches current content and model."""
        with self.db.lock:
            f=self._file(run_id,file_id)
            if f["ingestion_status"] in ("failed","protected"):raise ValueError("Source unavailable")
            pid=digest(run_id,file_id,f["sha256"],page,locator or "",section,kind,edition,revision,self.embedder.model_id)
            expected=[(digest(pid,a,b,t),a,b,t) for t,a,b in self.embedder.chunks(text)]
            if not expected:return None
            with self._connect() as c:
                rows=c.execute("SELECT chunk_id,start_char,end_char,text,run_id,file_id,source_sha256,source_path,model_id FROM chunks WHERE passage_id=? LIMIT ?",(pid,len(expected)+1)).fetchall()
            if len(rows)!=len(expected) or any((r["run_id"],r["file_id"],r["source_sha256"],r["source_path"],r["model_id"])!=(run_id,file_id,f["sha256"],f["relative_path"],self.embedder.model_id) for r in rows):return None
            if sorted((r["chunk_id"],r["start_char"],r["end_char"],r["text"]) for r in rows)!=sorted(expected):return None
            return [r[0] for r in expected]
    def index_passage(self,run_id,file_id,text,*,page=None,locator=None,
                      section="",kind="dpr",edition="",revision=""):
        if kind not in ("dpr","standard","contract"): raise ValueError("Invalid source type")
        if not isinstance(text,str) or not text.strip(): raise ValueError("Empty passage")
        if kind=="standard" and not edition.strip(): raise ValueError("Standard edition required")
        if page is None and not locator: raise ValueError("Source locator required")
        with self.db.lock:
            f=self._file(run_id,file_id)
            if page is not None and (type(page) is not int or page<1 or
                (f["page_count"] is not None and page>f["page_count"])): raise ValueError("Page outside registered file")
            if f["ingestion_status"] in ("failed","protected"): raise ValueError("Source unavailable")
            chunks=list(self.embedder.chunks(text))
            if not chunks: raise ValueError("No usable chunks")
            pid=digest(run_id,file_id,f["sha256"],page,locator or "",section,kind,edition,revision,self.embedder.model_id)
            rows=[]
            for offset in range(0,len(chunks),32):
                batch=chunks[offset:offset+32]
                for (chunk,a,b),v in zip(batch,self._vectors([x[0] for x in batch])):
                    cid=digest(pid,a,b,chunk)
                    rows.append((cid,pid,run_id,file_id,f["sha256"],f["relative_path"],page,locator or "",
                        section,kind,edition,revision,a,b,chunk,self.embedder.model_id,v))
            with self._connect() as c:
                # Replace the same logical passage atomically; other revisions remain separate.
                c.execute("DELETE FROM chunks WHERE passage_id=?",(pid,))
                c.executemany("INSERT INTO chunks(chunk_id,passage_id,run_id,file_id,source_sha256,source_path,page,locator,section,kind,edition,revision,start_char,end_char,text,model_id,vector) VALUES("+",".join(["?"]*17)+")",rows)
            return [r[0] for r in rows]
    def search(self,run_id,query,*,top_k=5,kind=None,edition=None,revision=None,file_id=None,mode="hybrid"):
        if not isinstance(query,str) or not query.strip(): raise ValueError("Empty query")
        if type(top_k) is not int or not 1<=top_k<=50: raise ValueError("top_k must be 1..50")
        if mode not in ("hybrid","vector","keyword"): raise ValueError("Unknown search mode")
        if kind is not None and kind not in ("dpr","standard","contract"): raise ValueError("Unknown kind")
        with self.db.lock:
            self.db.get_run(run_id)
            if file_id is not None: self._file(run_id,file_id)
            filters={"run_id":run_id,"model_id":self.embedder.model_id,"kind":kind,"edition":edition,"revision":revision,"file_id":file_id}
            pred=" AND ".join("c."+k+"=?" for k,v in filters.items() if v is not None)
            args=[v for v in filters.values() if v is not None]
            fields=",".join("c."+f for f in FIELDS.split(","))
            limit=max(20,top_k*4); rankings=[]
            with self._connect() as c:
                if mode in ("hybrid","vector"):
                    vector=self._vectors([query])[0]
                    rankings.append(c.execute(f"SELECT {fields},vec_distance_cosine(c.vector,?) AS distance FROM chunks c WHERE {pred} ORDER BY distance,c.chunk_id LIMIT ?",[vector,*args,limit]).fetchall())
                if mode in ("hybrid","keyword"):
                    words=list(dict.fromkeys(re.findall(r"[^\W_]+",query.casefold())))[:64]
                    if words:
                        match=" OR ".join('"'+w+'"' for w in words)
                        rankings.append(c.execute(f"SELECT {fields},bm25(chunks_fts) AS distance FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid WHERE chunks_fts MATCH ? AND {pred} ORDER BY distance,c.chunk_id LIMIT ?",[match,*args,limit]).fetchall())
            manifest={f["file_id"]:f["sha256"] for f in self.db.list_files(run_id) if f["ingestion_status"] not in ("failed","protected")}
            scores={}; records={}
            for ranking in rankings:
                for i,r in enumerate(ranking,1):
                    if r["run_id"]!=run_id or manifest.get(r["file_id"])!=r["source_sha256"]: continue
                    cid=r["chunk_id"]; scores[cid]=scores.get(cid,0)+1/(60+i)
                    records[cid]={k:r[k] for k in r.keys() if k!="distance"}
            return [dict(records[cid],retrieval_score=scores[cid],review_required=True)
                    for cid in sorted(scores,key=lambda x:(-scores[x],x))[:top_k]]
