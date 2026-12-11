"""Local semantic index; source of truth remains SQLite and DuckDB."""
import hashlib
import math
import re
from pathlib import Path
import lancedb
import pyarrow as pa

SCHEMA=pa.schema([
    ("chunk_id",pa.string()),("run_id",pa.string()),("file_id",pa.string()),
    ("source_sha256",pa.string()),("source_path",pa.string()),
    ("page",pa.int32()),("locator",pa.string()),("section",pa.string()),
    ("kind",pa.string()),("edition",pa.string()),("revision",pa.string()),
    ("start_char",pa.int32()),("end_char",pa.int32()),("text",pa.string()),
    ("model_id",pa.string()),("vector",pa.list_(pa.float32(),384)),
])
def digest(*parts):
    import json
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode()).hexdigest()
def tokens(text):
    return set(re.findall(r"[a-z0-9]+",text.casefold()))
def literal(value):
    return "'" + value.replace("'","''") + "'"

class VectorStore:
    """Use one owner with DPRDatabase's lock. Derived index; rebuild if model changes."""
    def __init__(self,db,embedder):
        self.db=db
        self.embedder=embedder
        if embedder.dimension!=384: raise ValueError("Expected 384 dimensions")
        path=(Path(db.root)/"vector_store").resolve()
        if not path.is_relative_to(Path(db.root).resolve()):
            raise ValueError("Index path outside runtime directory")
        self.store=lancedb.connect(str(path))
    def _table(self,run_id):
        self.db.get_run(run_id)
        name="chunks_"+digest(run_id,self.embedder.model_id)
        return self.store.create_table(name,schema=SCHEMA,exist_ok=True)
    def _file(self,run_id,file_id):
        file=next((f for f in self.db.list_files(run_id) if f["file_id"]==file_id),None)
        if file is None: raise ValueError("File not registered for this run")
        return file
    def _vectors(self,texts):
        vectors=self.embedder.encode(texts)
        if len(vectors)!=len(texts): raise ValueError("Embedding count mismatch")
        for v in vectors:
            if len(v)!=384 or not all(math.isfinite(x) for x in v) or not any(v):
                raise ValueError("Invalid embedding")
        return vectors
    def existing_passage(self,run_id,file_id,text,*,page=None,locator=None,section="",kind="dpr",edition="",revision=""):
        with self.db.lock:
            f=self._file(run_id,file_id)
            if f["ingestion_status"] in ("failed","protected"):raise ValueError("Source unavailable")
            pid=digest(run_id,file_id,f["sha256"],page,locator or "",section,kind,edition,revision,self.embedder.model_id)
            expected=[(digest(pid,a,b,t),a,b,t) for t,a,b in self.embedder.chunks(text)]
            if not expected:return None
            scope={"run_id":run_id,"file_id":file_id,"source_sha256":f["sha256"],"source_path":f["relative_path"],"locator":locator or "","section":section,"kind":kind,"edition":edition,"revision":revision,"model_id":self.embedder.model_id}
            cond=" AND ".join(k+" = "+literal(v) for k,v in scope.items())
            cond+=" AND page IS NULL" if page is None else " AND page = "+str(page)
            rows=self._table(run_id).search().where(cond).select(["chunk_id","start_char","end_char","text"]).limit(len(expected)+1).to_list()
            if len(rows)!=len(expected) or sorted((r["chunk_id"],r["start_char"],r["end_char"],r["text"]) for r in rows)!=sorted(expected):return None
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
                (f["page_count"] is not None and page>f["page_count"])):
                raise ValueError("Page outside registered file")
            if f["ingestion_status"] in ("failed","protected"):
                raise ValueError("Source unavailable")
            chunks=list(self.embedder.chunks(text))
            if not chunks: raise ValueError("No usable chunks")
            t=self._table(run_id)
            rows=[]
            for start in range(0,len(chunks),32):
                batch=chunks[start:start+32]
                for (chunk,a,b),v in zip(batch,self._vectors([c[0] for c in batch])):
                    pid=digest(run_id,file_id,f["sha256"],page,locator or "",section,kind,edition,revision,self.embedder.model_id)
                    cid=digest(pid,a,b,chunk)
                    rows.append(dict(chunk_id=cid,run_id=run_id,file_id=file_id,
                        source_sha256=f["sha256"],source_path=f["relative_path"],
                        page=page,locator=locator or "",section=section,kind=kind,
                        edition=edition,revision=revision,start_char=a,end_char=b,
                        text=chunk,model_id=self.embedder.model_id,vector=v))
            scope={"file_id":file_id,"source_sha256":f["sha256"],"locator":locator or "","section":section,"kind":kind,"edition":edition,"revision":revision}
            condition=" AND ".join(k+" = "+literal(v) for k,v in scope.items())
            condition+=" AND page IS NULL" if page is None else " AND page = "+str(page)
            t.merge_insert("chunk_id").when_not_matched_insert_all().when_not_matched_by_source_delete(condition).execute(rows)
            return [r["chunk_id"] for r in rows]
    def search(self,run_id,query,*,top_k=5,kind=None,edition=None,revision=None,file_id=None,mode="hybrid"):
        if not isinstance(query,str) or not query.strip(): raise ValueError("Empty query")
        if type(top_k) is not int or not 1<=top_k<=50: raise ValueError("top_k must be 1..50")
        if mode not in ("hybrid","vector","keyword"): raise ValueError("Unknown search mode")
        if kind is not None and kind not in ("dpr","standard","contract"): raise ValueError("Unknown kind")
        with self.db.lock:
            t=self._table(run_id)
            if file_id is not None: self._file(run_id,file_id)
            filters={"kind":kind,"edition":edition,"revision":revision,"file_id":file_id}
            expr=" AND ".join(k+" = "+literal(v) for k,v in filters.items() if v is not None)
            limit=max(20,top_k*4)
            rankings=[]
            if mode in ("hybrid","vector"):
                q=t.search(self._vectors([query])[0]).metric("cosine")
                if expr: q=q.where(expr,prefilter=True)
                rankings.append(q.limit(limit).to_list())
            if mode in ("hybrid","keyword"):
                # Small-corpus lexical retrieval; native FTS indexing is a later optimization.
                q=t.search()
                if expr: q=q.where(expr)
                words=tokens(query)
                fields=[f.name for f in SCHEMA if f.name!="vector"]
                candidates=q.select(fields).limit(100001).to_list()
                if len(candidates)>100000: raise RuntimeError("Lexical scan limit exceeded; use vector mode")
                ranked=[]
                for row in candidates:
                    terms=tokens(row["text"]+" "+row["section"]+" "+row["locator"])
                    score=len(words & terms)/max(1,len(words))
                    if score: ranked.append((score,row))
                ranked.sort(key=lambda x:(-x[0],x[1]["chunk_id"]))
                rankings.append([r for _,r in ranked[:limit]])
            scores={}; records={}
            manifest={f["file_id"]:f["sha256"] for f in self.db.list_files(run_id) if f["ingestion_status"] not in ("failed","protected")}
            for ranking in rankings:
                for i,r in enumerate(ranking,1):
                    if r["run_id"]!=run_id or manifest.get(r["file_id"])!=r["source_sha256"]: continue
                    cid=r["chunk_id"]
                    scores[cid]=scores.get(cid,0)+1/(60+i)
                    records[cid]={k:v for k,v in r.items() if k not in ("vector","_distance")}
            result=[]
            for cid in sorted(scores,key=lambda x:(-scores[x],x))[:top_k]:
                result.append(dict(records[cid],retrieval_score=scores[cid],review_required=True))
            return result
