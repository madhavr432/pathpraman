"""Non-destructive runtime storage verification and fail-closed production startup guard."""
from __future__ import annotations

import os
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app_v2.auth import TokenAuthStore
from app_v2.sso import OIDCJWTVerifier
from app_v2.tls import LocalTLSConfig

BROAD_WINDOWS_PRINCIPALS = (
    "everyone",
    "builtin\\users",
    "nt authority\\authenticated users",
    "authenticated users",
)


@dataclass(frozen=True)
class VolumeEncryptionReport:
    drive: str
    status: str  # "encrypted" | "not_encrypted" | "unverified_requires_elevation" | "unsupported_os"
    detail: str


@dataclass(frozen=True)
class ACLReport:
    path: str
    status: str  # "restricted" | "broad_acl_detected" | "missing" | "unverified"
    findings: tuple[str, ...] = ()


def check_volume_encryption(path: str | Path) -> VolumeEncryptionReport:
    """Read-only check of Windows BitLocker status; never claims encrypted if unverified."""
    resolved = Path(path).resolve()
    if os.name != "nt":
        return VolumeEncryptionReport(
            drive=str(resolved.anchor or "/"),
            status="unsupported_os",
            detail="Non-Windows OS; verify dm-crypt/LUKS or FileVault externally",
        )

    drive = resolved.drive or "C:"
    try:
        proc = subprocess.run(
            ["manage-bde", "-status", drive],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return VolumeEncryptionReport(
            drive=drive,
            status="unverified_requires_elevation",
            detail="Could not execute manage-bde; run from an elevated local shell to verify",
        )

    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode != 0:
        return VolumeEncryptionReport(
            drive=drive,
            status="unverified_requires_elevation",
            detail="BitLocker status check requires elevated administrator access",
        )

    fully_encrypted = bool(re.search(r"Conversion Status:\s*Fully Encrypted", output, re.I))
    protection_on = bool(re.search(r"Protection Status:\s*Protection On", output, re.I))
    if fully_encrypted and protection_on:
        return VolumeEncryptionReport(
            drive=drive,
            status="encrypted",
            detail="BitLocker reports Fully Encrypted with Protection On",
        )
    if re.search(r"(Fully Decrypted|Protection Off)", output, re.I):
        return VolumeEncryptionReport(
            drive=drive,
            status="not_encrypted",
            detail="BitLocker does not report active full encryption on this volume",
        )
    return VolumeEncryptionReport(
        drive=drive,
        status="unverified_requires_elevation",
        detail="Volume encryption status could not be confirmed conclusively",
    )


def check_path_acls(path: str | Path) -> ACLReport:
    """Non-destructive ACL inspection for runtime directories and token files."""
    target = Path(path).resolve()
    if not target.exists():
        return ACLReport(path=str(target), status="missing", findings=("Path does not exist yet",))

    if os.name != "nt":
        mode = stat.S_IMODE(target.stat().st_mode)
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            return ACLReport(
                path=str(target),
                status="broad_acl_detected",
                findings=(f"Group/other bits set: {oct(mode)}",),
            )
        return ACLReport(path=str(target), status="restricted")

    try:
        proc = subprocess.run(
            ["icacls", str(target)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ACLReport(path=str(target), status="unverified", findings=("icacls execution failed",))

    if proc.returncode != 0:
        return ACLReport(path=str(target), status="unverified", findings=("icacls returned non-zero status",))

    broad_hits: list[str] = []
    for line in proc.stdout.splitlines():
        lowered = line.strip().lower()
        for principal in BROAD_WINDOWS_PRINCIPALS:
            if principal in lowered and "(n)" not in lowered and "deny" not in lowered:
                broad_hits.append(line.strip())
                break

    if broad_hits:
        return ACLReport(
            path=str(target),
            status="broad_acl_detected",
            findings=tuple(broad_hits),
        )
    return ACLReport(path=str(target), status="restricted")


def inspect_runtime_security(
    data_dir: str | Path,
    *,
    auth_file: str | Path | None = None,
    tls_config: LocalTLSConfig | None = None,
) -> dict[str, Any]:
    """Inspect runtime directories, encryption status, ACLs, and TLS configuration."""
    root = Path(data_dir).resolve()
    paths_to_check = [root]
    for sub in ("app.sqlite", "analytics.duckdb", "semantic.sqlite", "vector_store", "runs"):
        candidate = root / sub
        if candidate.exists():
            paths_to_check.append(candidate)
    if auth_file is not None:
        paths_to_check.append(Path(auth_file).resolve())

    vol = check_volume_encryption(root)
    acls = [check_path_acls(p) for p in paths_to_check]

    tls_status = "disabled"
    if tls_config is not None and tls_config.enabled:
        try:
            tls_config.validate()
            tls_status = "valid"
        except Exception as exc:
            tls_status = f"invalid: {exc}"

    return {
        "runtime_root": str(root),
        "volume_encryption": {"drive": vol.drive, "status": vol.status, "detail": vol.detail},
        "acl_checks": [
            {"path": a.path, "status": a.status, "findings": list(a.findings)} for a in acls
        ],
        "tls_status": tls_status,
        "verifiable_locally": [
            "TLS certificate/key existence and SSLContext loading",
            "Auth store presence and hashed token records",
            "OS ACLs via icacls/stat (when accessible)",
            "BitLocker status only when run with elevated privileges",
        ],
        "requires_external_verification": [
            "Approved organizational CA/TLS certificates and reverse proxy configuration",
            "Organizational OIDC/IdP issuer, audience, signing keys, and role claims",
            "Hardware/BitLocker key escrow and backup media encryption",
        ],
    }


def verify_production_startup(
    data_dir: str | Path,
    *,
    demo_mode: bool,
    auth_store: TokenAuthStore,
    sso_verifier: OIDCJWTVerifier | None,
    tls_config: LocalTLSConfig,
    auth_file: str | Path | None = None,
) -> dict[str, Any]:
    """Fail-closed startup guard for production mode; refuses unverified environments."""
    failures: list[str] = []
    if demo_mode:
        failures.append("demo_mode must be disabled in production")
    if not auth_store.is_configured and sso_verifier is None:
        failures.append("No provisioned auth tokens or OIDC verifier configured")
    if not tls_config.enabled:
        failures.append("Local TLS must be enabled in production guard mode")
    else:
        try:
            tls_config.validate()
        except Exception as exc:
            failures.append(f"TLS configuration invalid: {exc}")

    report = inspect_runtime_security(data_dir, auth_file=auth_file, tls_config=tls_config)
    if report["volume_encryption"]["status"] != "encrypted":
        failures.append(
            f"Volume encryption not verified ({report['volume_encryption']['status']})"
        )
    for acl in report["acl_checks"]:
        if acl["status"] not in ("restricted", "missing"):
            failures.append(f"Unsafe or unverified ACL on {acl['path']} ({acl['status']})")

    if failures:
        raise RuntimeError("Production security guard failed closed: " + "; ".join(failures))
    return report
