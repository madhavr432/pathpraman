# app_v2 Local Security & Deployment Guide

This guide covers local loopback HTTPS, optional OIDC/JWT SSO, OS ACL hardening, and volume encryption verification for `app_v2` without touching confidential NHAI data or modifying OS root trust stores.

## 1. Authentication & Rate Limiting
- **Default Fail-Closed:** `app_v2` starts with `demo_mode=False`. All endpoints except minimal `/health` fail closed (`503`) unless hashed tokens are provisioned (`data_v2/auth_tokens.json` or `DPR_V2_AUTH_FILE`) or a validated OIDC/JWT verifier is configured.
- **Rate Limiting:** `AuthRateLimiter` runs **before** `scrypt` or JWT verification with bounded client tracking (`max_clients=4096`), returning `429` + `Retry-After`. Forwarded headers (`X-Forwarded-For`) are ignored by default.
- **Provision Local Tokens (never commit or paste tokens into prompts/logs):**
  ```powershell
  python -m app_v2.provision_tokens --auth-file data_v2/auth_tokens.json --principal admin-local --role admin --run-id "*"
  python -m app_v2.provision_tokens --auth-file data_v2/auth_tokens.json --principal officer-1 --role reviewer --run-id "<RUN_ID>"
  ```

## 2. Local Loopback TLS Configuration
- Configure external cert/key paths (never install test root certs into the OS store; keep listener bound to `127.0.0.1`):
  ```powershell
  $env:DPR_V2_TLS_ENABLED="1"
  $env:DPR_V2_TLS_CERTFILE="C:\secure\certs\localhost.crt"
  $env:DPR_V2_TLS_KEYFILE="C:\secure\certs\localhost.key"
  python -m app_v2.main
  ```
- When `DPR_V2_TLS_ENABLED=1`, startup fails closed if the cert or key path is missing or invalid.
- For multi-user or network deployments, terminate TLS at an approved reverse proxy and configure organizational OIDC/SSO.

## 3. Optional OIDC / JWT SSO Integration Contract
- Configure `OIDCConfig` in `app_v2/sso.py` (disabled by default):
  - Required: exact `issuer`, exact `audience`, asymmetric `allowed_algorithms` (`RS256`/`ES256`/`EdDSA` only; `none` and symmetric `HS*` rejected), local `jwks_path` or `public_keys_pem`, explicit `role_mapping` to `{admin, reviewer, ingestion, service, read-only}`, and non-empty `run_ids` claim.
  - Unverified headers (`X-Reviewer-Id`, `X-Forwarded-User`) are never trusted.

## 4. Encryption at Rest & Windows NTFS ACL Policy
Application-level DB encryption of a single file does **not** protect DuckDB, SQLite, `semantic.sqlite`, `vector_store/`, uploaded PDFs, crops, exports, `auth_tokens.json`, and backups together. Protect the entire runtime volume and directory ACLs:
1. Place `data_v2/` on an approved BitLocker-encrypted volume (managed by IT/admin policy; never run ad-hoc encryption changes on `C:` without IT approval).
2. Restrict NTFS permissions on `data_v2/` and `auth_tokens.json` to the service account / local owner only (removing `Users`, `Authenticated Users`, `Everyone`):
   ```powershell
   icacls data_v2 /inheritance:r /grant:r "$($env:USERNAME):(OI)(CI)F" "SYSTEM:(OI)(CI)F"
   ```
3. Run the non-destructive local verification check (note: `manage-bde -status` requires an elevated terminal on Windows; when unprivileged, volume encryption is explicitly reported as `unverified_requires_elevation`):
   ```powershell
   python -m app_v2.verify_runtime --data-dir data_v2
   ```
4. Enable `DPR_V2_PRODUCTION_GUARD=1` in production to fail closed at startup unless `demo_mode=False`, auth is configured, TLS is valid, volume encryption is verified `encrypted`, and ACLs show no broad access.
