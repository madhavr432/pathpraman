"""Non-destructive local verification CLI for app_v2 runtime security."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app_v2.storage_security import inspect_runtime_security
from app_v2.tls import LocalTLSConfig


def main() -> None:
    parser = argparse.ArgumentParser(description="Non-destructive runtime storage & TLS check")
    parser.add_argument("--data-dir", default="data_v2")
    parser.add_argument("--auth-file", default=None)
    args = parser.parse_args()

    auth_path = Path(args.auth_file) if args.auth_file else Path(args.data_dir) / "auth_tokens.json"
    tls_cfg = LocalTLSConfig.from_env()
    report = inspect_runtime_security(args.data_dir, auth_file=auth_path, tls_config=tls_cfg)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
