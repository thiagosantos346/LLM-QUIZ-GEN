# SPDX-License-Identifier: AGPL-3.0-only
"""At-rest Fernet encryption for stored LLM provider API keys."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

_ENC_PREFIX = "enc:v1:"
_ENV_KEY_VAR = "LLM_QUIZ_SECRET_KEY"


def _derive_fernet_key(raw: str) -> bytes:
    candidate = raw.strip().encode("utf-8")
    try:
        # Accept a valid pre-generated Fernet key directly
        Fernet(candidate)
        return candidate
    except Exception:
        digest = hashlib.sha256(candidate).digest()
        return base64.urlsafe_b64encode(digest)


class SecretBox:
    """Encrypts and decrypts secret strings at rest using Fernet (AES-128-CBC + HMAC-SHA256)."""

    def __init__(self, key_file: Path) -> None:
        self._key_file = key_file
        self._fernet = Fernet(self._load_or_create_key())

    def _load_or_create_key(self) -> bytes:
        env_secret = os.getenv(_ENV_KEY_VAR, "").strip()
        if env_secret:
            return _derive_fernet_key(env_secret)

        self._key_file.parent.mkdir(parents=True, exist_ok=True)
        if self._key_file.exists():
            raw = self._key_file.read_text(encoding="utf-8").strip()
            if raw:
                return _derive_fernet_key(raw)

        generated = Fernet.generate_key()
        self._key_file.write_text(generated.decode("ascii"), encoding="utf-8")
        with contextlib.suppress(OSError):
            os.chmod(self._key_file, 0o600)
        return generated

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        if plaintext.startswith(_ENC_PREFIX):
            return plaintext
        token = self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
        return f"{_ENC_PREFIX}{token}"

    def decrypt(self, stored: str) -> str:
        if not stored:
            return ""
        if not stored.startswith(_ENC_PREFIX):
            # Backwards-compatible read of legacy plaintext rows
            return stored
        token = stored[len(_ENC_PREFIX) :].encode("ascii")
        try:
            return self._fernet.decrypt(token).decode("utf-8")
        except InvalidToken:
            logger.warning("Failed to decrypt stored API key with current secret key.")
            return ""
