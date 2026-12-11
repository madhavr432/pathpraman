"""Local CLI to provision scrypt-hashed bearer tokens for app_v2.

Usage (local operator terminal only; never paste generated tokens into logs or prompts):
    python -m app_v2.provision_tokens --auth-file data_v2/auth_tokens.json \\
        --principal officer-1 --role reviewer --run-id <run_id>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app_v2.auth import VALID_ROLES, create_token_record


def provision_token(
    auth_file: str | Path,
    *,
    principal_id: str,
    role: str,
    run_ids: list[str],
) -> tuple[Path, dict, str]:
    """Append a hashed token record to auth_file and return (path, record, plaintext_token)."""
    target = Path(auth_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        payload = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("tokens"), list):
            raise ValueError("Existing auth file has invalid format")
    else:
        payload = {"version": 1, "tokens": []}

    record, plaintext = create_token_record(
        principal_id=principal_id,
        role=role,
        run_ids=run_ids,
    )
    payload["tokens"].append(record)
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target, record, plaintext


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision a local app_v2 bearer token.")
    parser.add_argument("--auth-file", default="data_v2/auth_tokens.json")
    parser.add_argument("--principal", required=True, help="Verified principal identifier")
    parser.add_argument("--role", required=True, choices=sorted(VALID_ROLES))
    parser.add_argument(
        "--run-id",
        action="append",
        required=True,
        dest="run_ids",
        help="Assigned run_id (repeat flag for multiple runs, or '*' for wildcard)",
    )
    args = parser.parse_args()

    path, record, token = provision_token(
        args.auth_file,
        principal_id=args.principal,
        role=args.role,
        run_ids=args.run_ids,
    )
    print(f"Provisioned token_id={record['token_id']} role={record['role']} in {path}")
    print("Store this bearer token securely; it will not be shown again:")
    print(token)


if __name__ == "__main__":
    main()
