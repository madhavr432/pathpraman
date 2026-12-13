"""Synthetic security tests for app_v2 (CG-007)."""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app_v2.main import MAX_BODY_BYTES, MAX_QUERY_LENGTH, create_app
from app_v2.provision_tokens import provision_token


class _SyntheticEmbedding:
    dimension = 384
    model_id = "synthetic-security-fixture"

    def chunks(self, text: str):
        yield text, 0, len(text)

    def encode(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * 384
            for word in re.findall(r"[a-z]+", text.lower()):
                vec[0 if word == "gradient" else 1] += 1.0
            out.append(vec)
        return out


class AppV2SecurityTests(unittest.TestCase):
    def test_fail_closed_by_default_without_auth_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(data_dir=Path(tmp) / "data_v2", engine="duckdb")
            with TestClient(app, base_url="http://127.0.0.1") as client:
                health = client.get("/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(
                    health.json(),
                    {
                        "status": "ok",
                        "api_version": "v2",
                        "auth_configured": False,
                        "demo_mode": False,
                    },
                )
                self.assertEqual(client.get("/api/runs").status_code, 503)
                self.assertEqual(client.get("/api/semantic/status").status_code, 503)
                self.assertEqual(
                    client.get("/api/runs", headers={"Authorization": "Bearer fake.token"}).status_code,
                    503,
                )

    def test_token_storage_has_no_plaintext_and_rejects_bad_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, record, token = provision_token(
                auth_file, principal_id="reader-1", role="read-only", run_ids=["*"]
            )
            raw_text = auth_file.read_text(encoding="utf-8")
            self.assertNotIn(token, raw_text)
            self.assertIn(record["hash_b64"], raw_text)

            app = create_app(data_dir=tmp_path / "data_v2", engine="duckdb", auth_file=auth_file)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                self.assertEqual(client.get("/api/runs").status_code, 401)
                self.assertEqual(
                    client.get("/api/runs", headers={"Authorization": "Bearer malformed"}).status_code,
                    401,
                )
                self.assertEqual(
                    client.get(
                        "/api/runs",
                        headers={"Authorization": f"Bearer {record['token_id']}.wrong_secret"},
                    ).status_code,
                    401,
                )
                self.assertEqual(
                    client.get(
                        "/api/runs",
                        headers={"Authorization": f"Bearer {token}"},
                    ).status_code,
                    200,
                )

                # Disable token while another active token remains -> 401 for disabled token.
                provision_token(
                    auth_file, principal_id="reader-2", role="read-only", run_ids=["*"]
                )
                stored = json.loads(auth_file.read_text(encoding="utf-8"))
                stored["tokens"][0]["disabled"] = True
                auth_file.write_text(json.dumps(stored), encoding="utf-8")
                app.state.auth_store.reload()
                self.assertEqual(
                    client.get(
                        "/api/runs",
                        headers={"Authorization": f"Bearer {token}"},
                    ).status_code,
                    401,
                )

                # Disable all remaining tokens -> fail closed (503).
                stored["tokens"][1]["disabled"] = True
                auth_file.write_text(json.dumps(stored), encoding="utf-8")
                app.state.auth_store.reload()
                self.assertEqual(
                    client.get(
                        "/api/runs",
                        headers={"Authorization": f"Bearer {token}"},
                    ).status_code,
                    503,
                )

    def test_roles_cross_run_isolation_and_spoofed_reviewer_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, _, admin_tok = provision_token(
                auth_file, principal_id="admin-1", role="admin", run_ids=["*"]
            )
            _, _, ingest_tok = provision_token(
                auth_file, principal_id="ingest-svc", role="ingestion", run_ids=["*"]
            )

            admin_h = {"Authorization": f"Bearer {admin_tok}"}
            ingest_h = {"Authorization": f"Bearer {ingest_tok}"}

            app = create_app(
                data_dir=tmp_path / "data_v2",
                engine="duckdb",
                auth_file=auth_file,
                embedder=_SyntheticEmbedding(),
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                run_a = client.post(
                    "/api/runs",
                    headers=ingest_h,
                    json={"project_name": "Run A", "package_mode": "HAM"},
                ).json()["run_id"]
                run_b = client.post(
                    "/api/runs",
                    headers=admin_h,
                    json={"project_name": "Run B", "package_mode": "HAM"},
                ).json()["run_id"]

                # Provision run-A-only reviewer and read-only tokens.
                _, _, rev_a_tok = provision_token(
                    auth_file, principal_id="officer-a", role="reviewer", run_ids=[run_a]
                )
                _, _, ro_a_tok = provision_token(
                    auth_file, principal_id="reader-a", role="read-only", run_ids=[run_a]
                )
                app.state.auth_store.reload()
                rev_a_h = {"Authorization": f"Bearer {rev_a_tok}"}
                ro_a_h = {"Authorization": f"Bearer {ro_a_tok}"}

                # Register synthetic files & findings in both runs.
                fid_a = client.post(
                    f"/api/runs/{run_a}/files",
                    headers=ingest_h,
                    json={
                        "files": [
                            {
                                "original_name": "a.pdf",
                                "relative_path": "uploads/a.pdf",
                                "extension": "pdf",
                                "size_bytes": 10,
                                "sha256": hashlib.sha256(b"a").hexdigest(),
                                "page_count": 2,
                            }
                        ]
                    },
                ).json()["file_ids"][0]
                fid_b = client.post(
                    f"/api/runs/{run_b}/files",
                    headers=admin_h,
                    json={
                        "files": [
                            {
                                "original_name": "b.pdf",
                                "relative_path": "uploads/b.pdf",
                                "extension": "pdf",
                                "size_bytes": 10,
                                "sha256": hashlib.sha256(b"b").hexdigest(),
                                "page_count": 2,
                            }
                        ]
                    },
                ).json()["file_ids"][0]

                find_a = client.post(
                    f"/api/runs/{run_a}/findings",
                    headers=ingest_h,
                    json={
                        "finding": {
                            "domain": "schedule",
                            "severity": "major",
                            "tier": "tier_1",
                            "status": "potential_discrepancy",
                            "title": "Run A finding",
                            "rule_or_method": "synthetic",
                        },
                        "sources": [
                            {
                                "file_id": fid_a,
                                "source_label": "a",
                                "page_number": 1,
                                "extracted_value": "1",
                                "extraction_status": "verified",
                            }
                        ],
                    },
                ).json()["finding_id"]
                find_b = client.post(
                    f"/api/runs/{run_b}/findings",
                    headers=admin_h,
                    json={
                        "finding": {
                            "domain": "schedule",
                            "severity": "major",
                            "tier": "tier_1",
                            "status": "potential_discrepancy",
                            "title": "Run B finding",
                            "rule_or_method": "synthetic",
                        },
                        "sources": [
                            {
                                "file_id": fid_b,
                                "source_label": "b",
                                "page_number": 1,
                                "extracted_value": "2",
                                "extraction_status": "verified",
                            }
                        ],
                    },
                ).json()["finding_id"]

                # Unprivileged rule registration rejected for ingestion and reviewer.
                req_payload = {
                    "requirement_id": "IRC-TEST-1",
                    "standard_title": "Synthetic Standard",
                    "edition_year": 2020,
                    "clause_ref": "1.1",
                    "units": "m",
                    "verification_status": "unverified",
                    "applicability": "unknown",
                    "authoritative_source": "synthetic",
                }
                self.assertEqual(
                    client.post(f"/api/runs/{run_a}/requirements", headers=ingest_h, json=req_payload).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(f"/api/runs/{run_a}/requirements", headers=rev_a_h, json=req_payload).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(f"/api/runs/{run_a}/requirements", headers=admin_h, json=req_payload).status_code,
                    201,
                )

                # Ingestion cannot submit officer decisions; read-only cannot write or decide.
                self.assertEqual(
                    client.patch(
                        f"/api/findings/{find_a}/decision",
                        headers=ingest_h,
                        json={"run_id": run_a, "decision": "needs_info"},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.patch(
                        f"/api/findings/{find_a}/decision",
                        headers=ro_a_h,
                        json={"run_id": run_a, "decision": "needs_info"},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_a}/semantic/index",
                        headers=ro_a_h,
                        json={"file_id": fid_a, "text": "gradient", "page": 1},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_a}/semantic/index",
                        headers=rev_a_h,
                        json={"file_id": fid_a, "text": "gradient", "page": 1},
                    ).status_code,
                    403,
                )

                # Reviewer identity must come from verified principal, ignoring spoofed X-Reviewer-Id.
                dec = client.patch(
                    f"/api/findings/{find_a}/decision",
                    headers={**rev_a_h, "X-Reviewer-Id": "spoofed-admin"},
                    json={"run_id": run_a, "decision": "confirm"},
                )
                self.assertEqual(dec.status_code, 200)
                decisions = client.get(f"/api/runs/{run_a}/decisions", headers=ro_a_h).json()
                self.assertEqual(decisions[0]["decided_by"], "officer-a")

                # Cross-run isolation: run-A principal cannot read, export, search, or link run-B.
                visible_runs = [r["run_id"] for r in client.get("/api/runs", headers=ro_a_h).json()]
                self.assertEqual(visible_runs, [run_a])
                for forbidden_req in (
                    client.get(f"/api/runs/{run_b}", headers=ro_a_h),
                    client.get(f"/api/runs/{run_b}/export", headers=ro_a_h),
                    client.get(f"/api/runs/{run_b}/findings", headers=rev_a_h),
                    client.post(
                        f"/api/runs/{run_b}/semantic/search",
                        headers=ro_a_h,
                        json={"query": "gradient"},
                    ),
                    client.patch(
                        f"/api/findings/{find_b}/decision",
                        headers=rev_a_h,
                        json={"run_id": run_b, "decision": "needs_info"},
                    ),
                    client.post(
                        f"/api/runs/{run_a}/revision-links",
                        headers=rev_a_h,
                        json={
                            "finding_id": find_a,
                            "prior_run_id": run_b,
                            "prior_finding_id": find_b,
                            "note": "cross-run leak attempt",
                        },
                    ),
                ):
                    self.assertEqual(forbidden_req.status_code, 403)

    def test_host_cors_size_caps_and_demo_mode_isolation(self) -> None:
        from app_v2.db import WORKSPACE_ROOT

        with self.assertRaises(ValueError):
            create_app(data_dir=WORKSPACE_ROOT / "data_v2", demo_mode=True)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            app = create_app(data_dir=tmp_path / "demo_runtime", engine="duckdb", demo_mode=True)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                self.assertTrue(client.get("/health").json()["demo_mode"])
                # Non-loopback Host and cross-origin rejected.
                self.assertEqual(
                    client.get("/health", headers={"Host": "evil.example"}).status_code, 403
                )
                self.assertEqual(
                    client.get("/health", headers={"Origin": "https://evil.example"}).status_code,
                    403,
                )
                # Query size cap and body size cap enforced.
                long_q = "x=" + ("a" * (MAX_QUERY_LENGTH + 10))
                self.assertEqual(client.get(f"/health?{long_q}").status_code, 414)
                oversized = b'{"project_name":"' + (b"a" * MAX_BODY_BYTES) + b'"}'
                self.assertEqual(
                    client.post(
                        "/api/runs",
                        content=oversized,
                        headers={"Content-Type": "application/json"},
                    ).status_code,
                    413,
                )
                # Security headers present on responses.
                resp = client.get("/health")
                self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
                self.assertEqual(resp.headers.get("x-frame-options"), "DENY")

    def test_unexpected_errors_are_sanitized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, _, admin_tok = provision_token(
                auth_file, principal_id="admin-1", role="admin", run_ids=["*"]
            )
            app = create_app(data_dir=tmp_path / "data_v2", engine="duckdb", auth_file=auth_file)

            @app.get("/_test_boom")
            def boom() -> None:
                raise RuntimeError("secret-internal-path-should-not-leak")

            with TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False) as client:
                resp = client.get("/_test_boom", headers={"Authorization": f"Bearer {admin_tok}"})
                self.assertEqual(resp.status_code, 500)
                self.assertEqual(resp.json(), {"detail": "Internal server error"})
                self.assertNotIn("secret-internal-path", resp.text)

    def test_auth_rate_limiter_runs_before_scrypt_and_bounds_memory(self) -> None:
        from unittest.mock import patch
        from app_v2.rate_limit import AuthRateLimiter

        now = [100.0]
        limiter = AuthRateLimiter(
            per_client_limit=2,
            global_limit=4,
            window_seconds=30.0,
            max_clients=3,
            clock=lambda: now[0],
        )
        for i in range(10):
            limiter.check(f"client-{i}")
        self.assertLessEqual(limiter.tracked_client_count(), 3)
        limiter.reset()

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, record, _ = provision_token(
                auth_file, principal_id="reader-1", role="read-only", run_ids=["*"]
            )
            app = create_app(
                data_dir=tmp_path / "data_v2",
                engine="duckdb",
                auth_file=auth_file,
                auth_rate_limiter=limiter,
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                with patch("app_v2.auth._hash_secret", return_value=b"\x00" * 32) as mocked_scrypt:
                    # 2 allowed attempts hit scrypt; 3rd hits 429 BEFORE scrypt even with spoofed XFF.
                    r1 = client.get(
                        "/api/runs",
                        headers={
                            "Authorization": f"Bearer {record['token_id']}.bad",
                            "X-Forwarded-For": "10.0.0.1",
                        },
                    )
                    r2 = client.get(
                        "/api/runs",
                        headers={
                            "Authorization": f"Bearer {record['token_id']}.bad",
                            "X-Forwarded-For": "10.0.0.2",
                        },
                    )
                    r3 = client.get(
                        "/api/runs",
                        headers={
                            "Authorization": f"Bearer {record['token_id']}.bad",
                            "X-Forwarded-For": "10.0.0.3",
                        },
                    )
                    self.assertEqual(r1.status_code, 401)
                    self.assertEqual(r2.status_code, 401)
                    self.assertEqual(r3.status_code, 429)
                    self.assertGreaterEqual(int(r3.headers["Retry-After"]), 1)
                    self.assertEqual(mocked_scrypt.call_count, 2)

                # Advancing clock past window resets per-client bucket.
                now[0] += 31.0
                r4 = client.get("/api/runs", headers={"Authorization": "Bearer malformed"})
                self.assertEqual(r4.status_code, 401)

                # Global limit across distinct client keys hits 429.
                limiter.reset()
                self.assertTrue(limiter.check("127.0.0.2")[0])
                self.assertTrue(limiter.check("127.0.0.3")[0])
                self.assertTrue(limiter.check("127.0.0.4")[0])
                self.assertTrue(limiter.check("127.0.0.5")[0])
                allowed, retry = limiter.check("127.0.0.6")
                self.assertFalse(allowed)
                self.assertGreaterEqual(retry, 1)

    def test_local_tls_config_and_oidc_jwt_verifier(self) -> None:
        from datetime import datetime, timedelta, timezone
        import jwt as pyjwt
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
        from app_v2.sso import OIDCConfig, OIDCJWTVerifier
        from app_v2.tls import LocalTLSConfig

        # Fail-closed when TLS enabled without cert/key or non-loopback host.
        with self.assertRaises(ValueError):
            LocalTLSConfig(enabled=True).validate()
        with self.assertRaises(ValueError):
            LocalTLSConfig(enabled=False, host="0.0.0.0").validate()

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
            now_dt = datetime.now(timezone.utc)
            cert = (
                x509.CertificateBuilder()
                .subject_name(subject)
                .issuer_name(issuer)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now_dt - timedelta(minutes=1))
                .not_valid_after(now_dt + timedelta(hours=1))
                .sign(key, hashes.SHA256())
            )
            cert_path = tmp_path / "localhost.crt"
            key_path = tmp_path / "localhost.key"
            cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            key_path.write_bytes(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            ctx = LocalTLSConfig(enabled=True, certfile=cert_path, keyfile=key_path).validate()
            self.assertIsNotNone(ctx)

            pub_pem = key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ).decode("ascii")
            priv_pem = key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode("ascii")

            verifier = OIDCJWTVerifier(
                OIDCConfig(
                    issuer="https://idp.synthetic.local",
                    audience="nhai-dpr-v2",
                    allowed_algorithms=frozenset({"RS256"}),
                    public_keys_pem={"k1": pub_pem},
                    role_mapping={"nhai_reviewer": "reviewer"},
                )
            )

            app = create_app(
                data_dir=tmp_path / "data_v2",
                engine="duckdb",
                sso_verifier=verifier,
                tls_config=LocalTLSConfig(enabled=True, certfile=cert_path, keyfile=key_path),
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                run_allowed = app.state.db.create_run("Allowed Run", "HAM")
                run_denied = app.state.db.create_run("Denied Run", "HAM")

                def make_jwt(claims: dict, *, alg: str = "RS256", kid: str = "k1", secret=priv_pem) -> str:
                    return pyjwt.encode(claims, secret, algorithm=alg, headers={"kid": kid})

                valid_tok = make_jwt(
                    {
                        "iss": "https://idp.synthetic.local",
                        "aud": "nhai-dpr-v2",
                        "sub": "sso-officer-1",
                        "exp": now_dt + timedelta(minutes=10),
                        "role": "nhai_reviewer",
                        "run_ids": [run_allowed],
                    }
                )
                self.assertEqual(
                    client.get(f"/api/runs/{run_allowed}", headers={"Authorization": f"Bearer {valid_tok}"}).status_code,
                    200,
                )
                self.assertEqual(
                    client.get(f"/api/runs/{run_denied}", headers={"Authorization": f"Bearer {valid_tok}"}).status_code,
                    403,
                )

                # Reject wrong issuer, wrong audience, expired, unmapped role, HS256 confusion, unknown kid.
                for bad_tok in (
                    make_jwt(
                        {
                            "iss": "https://wrong.local",
                            "aud": "nhai-dpr-v2",
                            "sub": "u",
                            "exp": now_dt + timedelta(minutes=10),
                            "role": "nhai_reviewer",
                            "run_ids": [run_allowed],
                        }
                    ),
                    make_jwt(
                        {
                            "iss": "https://idp.synthetic.local",
                            "aud": "wrong-aud",
                            "sub": "u",
                            "exp": now_dt + timedelta(minutes=10),
                            "role": "nhai_reviewer",
                            "run_ids": [run_allowed],
                        }
                    ),
                    make_jwt(
                        {
                            "iss": "https://idp.synthetic.local",
                            "aud": "nhai-dpr-v2",
                            "sub": "u",
                            "exp": now_dt - timedelta(minutes=5),
                            "role": "nhai_reviewer",
                            "run_ids": [run_allowed],
                        }
                    ),
                    make_jwt(
                        {
                            "iss": "https://idp.synthetic.local",
                            "aud": "nhai-dpr-v2",
                            "sub": "u",
                            "exp": now_dt + timedelta(minutes=10),
                            "role": "unmapped_admin",
                            "run_ids": ["*"],
                        }
                    ),
                    make_jwt(
                        {
                            "iss": "https://idp.synthetic.local",
                            "aud": "nhai-dpr-v2",
                            "sub": "u",
                            "exp": now_dt + timedelta(minutes=10),
                            "role": "nhai_reviewer",
                            "run_ids": [run_allowed],
                        },
                        alg="HS256",
                        secret="weak-synthetic-hmac-secret-32-bytes",
                    ),
                    make_jwt(
                        {
                            "iss": "https://idp.synthetic.local",
                            "aud": "nhai-dpr-v2",
                            "sub": "u",
                            "exp": now_dt + timedelta(minutes=10),
                            "role": "nhai_reviewer",
                            "run_ids": [run_allowed],
                        },
                        kid="unknown-kid",
                    ),
                ):
                    self.assertEqual(
                        client.get(f"/api/runs/{run_allowed}", headers={"Authorization": f"Bearer {bad_tok}"}).status_code,
                        401,
                    )

    def test_storage_inspection_and_fail_closed_production_guard(self) -> None:
        from unittest.mock import patch
        from app_v2.storage_security import VolumeEncryptionReport, ACLReport, inspect_runtime_security

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data_v2"
            data_dir.mkdir(parents=True, exist_ok=True)
            auth_file = tmp_path / "auth_tokens.json"
            provision_token(auth_file, principal_id="admin-1", role="admin", run_ids=["*"])

            # Non-destructive check runs cleanly and never fabricates encrypted status.
            report = inspect_runtime_security(data_dir, auth_file=auth_file)
            self.assertIn(
                report["volume_encryption"]["status"],
                ("encrypted", "not_encrypted", "unverified_requires_elevation", "unsupported_os"),
            )

            # Production guard fails closed when TLS is disabled.
            app_no_tls = create_app(
                data_dir=data_dir,
                engine="duckdb",
                auth_file=auth_file,
                production_guard=True,
            )
            with self.assertRaises(RuntimeError):
                with TestClient(app_no_tls, base_url="http://127.0.0.1"):
                    pass

            # Production guard fails closed when volume encryption is unverified.
            from app_v2.tls import LocalTLSConfig
            with patch("app_v2.storage_security.LocalTLSConfig.validate", return_value=None), patch(
                "app_v2.storage_security.check_volume_encryption",
                return_value=VolumeEncryptionReport("C:", "unverified_requires_elevation", "requires admin"),
            ), patch(
                "app_v2.storage_security.check_path_acls",
                return_value=ACLReport(str(data_dir), "restricted"),
            ):
                app_unverified = create_app(
                    data_dir=data_dir,
                    engine="duckdb",
                    auth_file=auth_file,
                    tls_config=LocalTLSConfig(enabled=True),
                    production_guard=True,
                )
                with self.assertRaises(RuntimeError):
                    with TestClient(app_unverified, base_url="http://127.0.0.1"):
                        pass

            # Production guard succeeds only when TLS, auth, verified encryption, and restricted ACLs all pass.
            with patch("app_v2.storage_security.LocalTLSConfig.validate", return_value=None), patch(
                "app_v2.storage_security.check_volume_encryption",
                return_value=VolumeEncryptionReport("C:", "encrypted", "BitLocker Protection On"),
            ), patch(
                "app_v2.storage_security.check_path_acls",
                return_value=ACLReport(str(data_dir), "restricted"),
            ):
                app_ok = create_app(
                    data_dir=data_dir,
                    engine="duckdb",
                    auth_file=auth_file,
                    tls_config=LocalTLSConfig(enabled=True),
                    production_guard=True,
                )
                with TestClient(app_ok, base_url="http://127.0.0.1") as client:
                    self.assertEqual(client.get("/health").status_code, 200)

    def test_auth_signup_and_login_work_in_demo_and_secured_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            demo_app = create_app(
                data_dir=tmp_path / "demo_runtime",
                engine="sqlite_test",
                demo_mode=True,
            )
            with TestClient(demo_app, base_url="http://127.0.0.1") as client:
                signup = client.post(
                    "/api/auth/signup",
                    json={"email": "officer@nhai.org", "password": "strong-password-1", "full_name": "Officer One"},
                )
                self.assertEqual(signup.status_code, 201, signup.text)
                self.assertTrue(signup.json()["access_token"])
                login = client.post(
                    "/api/auth/login",
                    json={"email": "officer@nhai.org", "password": "strong-password-1"},
                )
                self.assertEqual(login.status_code, 200, login.text)
                self.assertTrue(login.json()["access_token"])
                self.assertEqual(
                    client.post(
                        "/api/auth/login",
                        json={"email": "officer@nhai.org", "password": "wrong-password"},
                    ).status_code,
                    401,
                )

            sec_app = create_app(
                data_dir=tmp_path / "sec_runtime",
                engine="sqlite_test",
                auth_file=tmp_path / "sec_runtime" / "auth_tokens.json",
                demo_mode=False,
            )
            with TestClient(sec_app, base_url="http://127.0.0.1") as client:
                signup = client.post(
                    "/api/auth/signup",
                    json={"email": "admin@nhai.org", "password": "strong-password-2", "full_name": "Admin Two"},
                )
                self.assertEqual(signup.status_code, 201, signup.text)
                tok = signup.json()["access_token"]
                self.assertEqual(
                    client.get("/api/runs", headers={"Authorization": f"Bearer {tok}"}).status_code,
                    200,
                )
                login = client.post(
                    "/api/auth/login",
                    json={"email": "admin@nhai.org", "password": "strong-password-2"},
                )
                self.assertEqual(login.status_code, 200, login.text)
                tok2 = login.json()["access_token"]
                self.assertEqual(
                    client.get("/api/runs", headers={"Authorization": f"Bearer {tok2}"}).status_code,
                    200,
                )


if __name__ == "__main__":
    unittest.main()
