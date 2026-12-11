"""Optional fail-closed OIDC/JWT verifier using explicit keys, issuer, audience, and role mapping."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jwt
from jwt import InvalidTokenError

from app_v2.auth import Principal, VALID_ROLES

SAFE_ASYMMETRIC_ALGORITHMS = frozenset({"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "EdDSA"})


@dataclass(frozen=True)
class OIDCConfig:
    issuer: str
    audience: str
    allowed_algorithms: frozenset[str] = frozenset({"RS256", "ES256"})
    jwks_path: Path | None = None
    public_keys_pem: dict[str, str] = field(default_factory=dict)
    role_claim: str = "role"
    run_ids_claim: str = "run_ids"
    principal_claim: str = "sub"
    role_mapping: dict[str, str] = field(default_factory=dict)
    leeway_seconds: int = 30


class OIDCJWTVerifier:
    """Standards-based offline JWT verifier; never fetches remote JWKS or trusts unverified headers."""

    def __init__(self, config: OIDCConfig) -> None:
        if not config.issuer.strip() or not config.audience.strip():
            raise ValueError("OIDC issuer and audience are required")
        if not config.allowed_algorithms or not config.allowed_algorithms.issubset(SAFE_ASYMMETRIC_ALGORITHMS):
            raise ValueError("Only explicit asymmetric JWT algorithms are permitted")
        if not config.role_mapping or not set(config.role_mapping.values()).issubset(VALID_ROLES):
            raise ValueError("Explicit valid role_mapping is required")

        self._config = config
        self._keys: dict[str, Any] = {}
        self._load_keys()

    def _load_keys(self) -> None:
        keys: dict[str, Any] = dict(self._config.public_keys_pem)
        if self._config.jwks_path is not None:
            raw = json.loads(Path(self._config.jwks_path).read_text(encoding="utf-8"))
            jwk_list = raw.get("keys") if isinstance(raw, dict) else None
            if not isinstance(jwk_list, list) or not jwk_list:
                raise ValueError("JWKS file must contain a non-empty keys array")
            for item in jwk_list:
                kid = item.get("kid")
                if not isinstance(kid, str) or not kid.strip():
                    raise ValueError("Each JWK must include a non-empty kid")
                keys[kid] = jwt.PyJWK.from_dict(item).key
        if not keys:
            raise ValueError("At least one public verification key is required")
        self._keys = keys

    def verify_jwt(self, token: str) -> Principal | None:
        """Verify JWT signature, alg, iss, aud, exp, and mapped role/run claims."""
        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError:
            return None

        alg = header.get("alg")
        if not isinstance(alg, str) or alg not in self._config.allowed_algorithms:
            return None

        kid = header.get("kid")
        if kid is not None:
            key = self._keys.get(str(kid))
        elif len(self._keys) == 1:
            key = next(iter(self._keys.values()))
        else:
            key = None

        if key is None:
            return None

        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=list(self._config.allowed_algorithms),
                issuer=self._config.issuer,
                audience=self._config.audience,
                leeway=self._config.leeway_seconds,
                options={
                    "require": ["exp", "iss", "aud", self._config.principal_claim],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_nbf": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
        except InvalidTokenError:
            return None

        principal_raw = claims.get(self._config.principal_claim)
        if not isinstance(principal_raw, str) or not principal_raw.strip():
            return None

        raw_role = claims.get(self._config.role_claim)
        if not isinstance(raw_role, str) or raw_role not in self._config.role_mapping:
            return None
        mapped_role = self._config.role_mapping[raw_role]

        raw_runs = claims.get(self._config.run_ids_claim)
        if not isinstance(raw_runs, list) or not raw_runs:
            return None
        run_ids = frozenset(str(r).strip() for r in raw_runs if isinstance(r, str) and r.strip())
        if not run_ids:
            return None

        return Principal(
            principal_id=principal_raw.strip(),
            role=mapped_role,
            run_ids=run_ids,
            token_id=f"oidc:{kid or 'single'}",
            is_demo=False,
        )
