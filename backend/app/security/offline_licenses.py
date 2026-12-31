"""Ed25519 offline download license signing & verification (Spec Section 3C)."""

from __future__ import annotations

import base64
import json
import secrets
from typing import Any, Dict, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + pad).encode("ascii"))


class OfflineLicenseSigner:
    """Signs and verifies offline download licenses using Ed25519."""

    def __init__(self, private_key_b64: str = "") -> None:
        if private_key_b64.strip():
            raw = _b64url_decode(private_key_b64.strip())
            self._private_key = Ed25519PrivateKey.from_private_bytes(raw)
        else:
            self._private_key = Ed25519PrivateKey.generate()
        self._public_key: Ed25519PublicKey = self._private_key.public_key()

    @property
    def public_key_b64(self) -> str:
        raw = self._public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        return _b64url_encode(raw)

    def sign_license(self, payload: Dict[str, Any]) -> Tuple[str, str]:
        """Return (canonical_payload_b64, ed25519_signature_b64)."""
        canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        sig = self._private_key.sign(canonical)
        return _b64url_encode(canonical), _b64url_encode(sig)

    @staticmethod
    def verify_license(public_key_b64: str, payload_b64: str, signature_b64: str) -> Dict[str, Any]:
        pub = Ed25519PublicKey.from_public_bytes(_b64url_decode(public_key_b64))
        canonical = _b64url_decode(payload_b64)
        sig = _b64url_decode(signature_b64)
        pub.verify(sig, canonical)
        return json.loads(canonical.decode("utf-8"))

    @staticmethod
    def generate_aes256_content_key_b64() -> str:
        return _b64url_encode(secrets.token_bytes(32))
