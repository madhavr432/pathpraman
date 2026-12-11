"""Documented local TLS configuration for loopback-only HTTPS MVP hosting."""
from __future__ import annotations

import os
import ssl
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LocalTLSConfig:
    """External certificate/key configuration; never installs root certs or binds 0.0.0.0."""

    enabled: bool = False
    certfile: Path | None = None
    keyfile: Path | None = None
    host: str = "127.0.0.1"
    port: int = 8443

    @classmethod
    def from_env(cls) -> "LocalTLSConfig":
        enabled = os.environ.get("DPR_V2_TLS_ENABLED", "").strip().lower() in {"1", "true", "yes"}
        cert = os.environ.get("DPR_V2_TLS_CERTFILE", "").strip()
        key = os.environ.get("DPR_V2_TLS_KEYFILE", "").strip()
        port_raw = os.environ.get("DPR_V2_PORT", "8443" if enabled else "8000").strip()
        try:
            port = int(port_raw)
        except ValueError as exc:
            raise ValueError("Invalid DPR_V2_PORT value") from exc
        if not 1 <= port <= 65535:
            raise ValueError("DPR_V2_PORT must be 1..65535")
        return cls(
            enabled=enabled,
            certfile=Path(cert) if cert else None,
            keyfile=Path(key) if key else None,
            host="127.0.0.1",
            port=port,
        )

    def validate(self) -> ssl.SSLContext | None:
        """Fail closed when TLS is enabled with missing/invalid cert or non-loopback host."""
        if self.host not in {"127.0.0.1", "::1", "localhost"}:
            raise ValueError("Local TLS listener must bind to loopback only")
        if not self.enabled:
            return None
        if self.certfile is None or self.keyfile is None:
            raise ValueError("TLS enabled but DPR_V2_TLS_CERTFILE / DPR_V2_TLS_KEYFILE not set")
        if not self.certfile.is_file() or not self.keyfile.is_file():
            raise FileNotFoundError("Configured TLS certificate or private key file does not exist")

        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(certfile=str(self.certfile), keyfile=str(self.keyfile))
        return ctx
