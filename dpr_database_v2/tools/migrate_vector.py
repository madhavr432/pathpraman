"""Explicit local offline migration; never print document contents or credentials."""
import argparse,json
from pathlib import Path
from backend.app.db import DPRDatabase
from backend.app.db.vector_migration import migrate
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--runtime",required=True,type=Path)
    p.add_argument("--target",required=True,choices=["sqlite_vec","lancedb"])
    p.add_argument("--offline-confirm",action="store_true",help="Confirm all backend processes are stopped and runtime is backed up")
    args=p.parse_args()
    if not args.offline_confirm: p.error("Stop all backend processes and back up the runtime first")
    root=args.runtime.resolve()
    if not (root/"app.sqlite").is_file(): p.error("Existing runtime required")
    with DPRDatabase(root) as db:
        print(json.dumps(migrate(db,args.target)))
if __name__=="__main__": main()
