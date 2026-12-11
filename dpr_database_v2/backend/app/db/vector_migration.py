"""Offline, verified vector transfer. Never deletes source; no embedding inference."""
import hashlib,json,math,os,re,sqlite3,struct,tempfile
from pathlib import Path
from .vector_repository import BACKENDS,active_backend,mark_backend

FIELDS=("chunk_id","run_id","file_id","source_sha256","source_path","page","locator",
        "section","kind","edition","revision","start_char","end_char","text","model_id")
def packed(v):
    b=bytes(v) if isinstance(v,(bytes,bytearray,memoryview)) else struct.pack("<384f",*v)
    if len(b)!=1536: raise ValueError("Bad vector dimensions")
    x=struct.unpack("<384f",b)
    if not all(math.isfinite(a) for a in x) or not any(x): raise ValueError("Bad vector")
    return b
def digest(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode()).hexdigest()
def logical(r):
    return digest(*(r[k] for k in ("run_id","file_id","source_sha256","page","locator","section","kind","edition","revision","model_id")))
def rows(root,backend):
    path=Path(root)/BACKENDS[backend]
    if backend=="sqlite_vec":
        c=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True); c.row_factory=sqlite3.Row
        try:
            for r in c.execute("SELECT "+",".join(FIELDS)+",vector FROM chunks"): yield dict(r)
        finally: c.close()
    else:
        import lancedb
        db=lancedb.connect(str(path))
        names=list(db.table_names(limit=100001))
        if len(names)>100000: raise ValueError("Too many tables for migration tool")
        for name in names:
            if not re.fullmatch(r"chunks_[0-9a-f]{64}",name): raise ValueError("Unexpected Lance table")
            t=db.open_table(name)
            expected_count=t.count_rows(); count=0
            if expected_count>500000: raise ValueError("Migration table size limit exceeded")
            for batch in t.search().limit(500001).to_batches(batch_size=256):
                for r in batch.to_pylist():
                    if name!="chunks_"+digest(r["run_id"],r["model_id"]): raise ValueError("Table scope mismatch")
                    count+=1; yield r
            if count!=expected_count: raise ValueError("Incomplete source table scan")
def normalized(db,r):
    f=db.op.file(r["run_id"],r["file_id"])
    if f["sha256"]!=r["source_sha256"] or f["relative_path"]!=r["source_path"]: raise ValueError("Source manifest mismatch")
    if f["ingestion_status"] in ("failed","protected"): raise ValueError("Unavailable source; rebuild index")
    if r["page"] is not None and (r["page"]<1 or (f["page_count"] is not None and r["page"]>f["page_count"])): raise ValueError("Invalid source page")
    if not r["locator"] and r["page"] is None: raise ValueError("Missing source locator")
    if r["kind"] not in ("dpr","contract","standard") or (r["kind"]=="standard" and not r["edition"]): raise ValueError("Invalid source metadata")
    if not r["text"] or r["start_char"]<0 or r["end_char"]<=r["start_char"]: raise ValueError("Invalid chunk")
    return {**{k:r[k] for k in FIELDS},"vector":packed(r["vector"])}
def fingerprint(r):
    return hashlib.sha256(json.dumps([r[k] for k in FIELDS],ensure_ascii=False).encode()+packed(r["vector"])).hexdigest()
def migrate(db,target):
    """Caller must stop every application instance and use an exclusive runtime."""
    if target not in BACKENDS: raise ValueError("Unknown target")
    root=Path(db.root).resolve()
    with db.lock:
        source=active_backend(root)
        if source is None or source==target: raise ValueError("No different active source index")
        dest=root/BACKENDS[target]
        if dest.exists(): raise ValueError("Target exists; archive inactive target offline before migration")
        stage=Path(tempfile.mkdtemp(prefix=".vector-migration-",dir=root))
        expected={}; seen=set()
        try:
            if target=="sqlite_vec":
                from .sqlite_vector_store import SCHEMA
                c=sqlite3.connect(stage/BACKENDS[target]); c.executescript(SCHEMA)
                def insert(batch):
                    with c:
                        c.executemany("INSERT INTO chunks("+",".join(FIELDS)+",passage_id,vector) VALUES("+",".join(["?"]*(len(FIELDS)+2))+")",[tuple(r[k] for k in FIELDS)+(logical(r),r["vector"]) for r in batch])
            else:
                import lancedb
                from .vector_store import SCHEMA
                destdb=lancedb.connect(str(stage/BACKENDS[target])); tables={}
                def insert(batch):
                    groups={}
                    for r in batch:
                        key="chunks_"+digest(r["run_id"],r["model_id"])
                        groups.setdefault(key,[]).append({**r,"vector":list(struct.unpack("<384f",r["vector"]))})
                    for key,rs in groups.items():
                        if key not in tables: tables[key]=destdb.create_table(key,schema=SCHEMA)
                        tables[key].add(rs)
            try:
                batch=[]
                for raw in rows(root,source):
                    r=normalized(db,raw); k=r["chunk_id"]; scope=(logical(r),r["start_char"])
                    if k in expected or scope in seen: raise ValueError("Duplicate or ambiguous legacy chunks; rebuild source before migration")
                    if len(expected)>=500000: raise ValueError("Migration size limit exceeded")
                    expected[k]=fingerprint(r); seen.add(scope); batch.append(r)
                    if len(batch)>=256: insert(batch); batch=[]
                if batch: insert(batch)
            finally:
                if target=="sqlite_vec": c.close()
                else: tables.clear(); del destdb
            actual={}
            for raw in rows(stage,target):
                r=normalized(db,raw); k=r["chunk_id"]
                if k in actual: raise ValueError("Duplicate target chunk")
                actual[k]=fingerprint(r)
            if actual!=expected: raise ValueError("Migration verification failed")
            if dest.exists(): raise ValueError("Target appeared during migration")
            os.replace(stage/BACKENDS[target],dest)
            mark_backend(root,target)
            return dict(source=source,target=target,chunks=len(actual),verified=True,source_retained=True)
        finally:
            import shutil
            shutil.rmtree(stage,ignore_errors=True)
