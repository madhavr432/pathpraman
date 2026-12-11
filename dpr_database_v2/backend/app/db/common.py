from pathlib import Path, PurePosixPath
from datetime import datetime,timezone
import hashlib, json, uuid

def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return str(uuid.uuid4())
def js(value): return json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False)
def sid(prefix,*values): return prefix+'-'+hashlib.sha256(js(values).encode()).hexdigest()[:32]
def safe_relative(value):
    if not isinstance(value,str) or not value or '\x00' in value or '\\' in value or ':' in value: raise ValueError('invalid relative path')
    p=PurePosixPath(value)
    if p.is_absolute() or any(x in ('','.','..') for x in value.split('/')): raise ValueError('invalid relative path')
    return p.as_posix()
def path_in(root,relative, *, exists=False):
    root=Path(root).resolve(); rel=safe_relative(relative); p=(root/rel).resolve()
    if not p.is_relative_to(root): raise ValueError('path escapes run directory')
    if exists and not p.is_file(): raise ValueError('artifact does not exist')
    return p
