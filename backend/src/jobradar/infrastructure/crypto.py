"""Encryption at rest for stored secrets (SECURITY.md, TELEGRAM_SETUP.md §2).

AES-256-GCM with a random 96-bit nonce per write. The 32-byte data key lives outside
the database: ``JR_DATA_KEY`` (base64) or the file ``<data_dir>/secrets/data_key``
(mode 600, created by ``jobradar secrets init``). A database dump alone reveals nothing.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class DataKeyError(Exception):
    """The data key is missing, malformed or does not match the stored ciphertext."""


@dataclass(frozen=True, slots=True)
class Sealed:
    ciphertext: bytes
    nonce: bytes
    key_id: str


class DataKey:
    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise DataKeyError("the data key must be 32 bytes")
        self._key = key
        self.key_id = hashlib.sha256(b"jobradar-key-id" + key).hexdigest()[:8]

    def seal(self, plaintext: str, context: str) -> Sealed:
        nonce = secrets.token_bytes(12)
        data = AESGCM(self._key).encrypt(nonce, plaintext.encode(), context.encode())
        return Sealed(data, nonce, self.key_id)

    def open(self, sealed: Sealed, context: str) -> str:
        if sealed.key_id != self.key_id:
            raise DataKeyError("this secret was stored with a different data key")
        try:
            data = AESGCM(self._key).decrypt(sealed.nonce, sealed.ciphertext, context.encode())
        except InvalidTag as exc:
            raise DataKeyError("the stored secret could not be decrypted") from exc
        return data.decode()

    def seal_bytes(self, plaintext: bytes, context: str) -> Sealed:
        nonce = secrets.token_bytes(12)
        return Sealed(AESGCM(self._key).encrypt(nonce, plaintext, context.encode()), nonce,
                      self.key_id)  # fmt: skip

    def open_bytes(self, sealed: Sealed, context: str) -> bytes:
        if sealed.key_id != self.key_id:
            raise DataKeyError("this was encrypted with a different data key")
        try:
            return AESGCM(self._key).decrypt(sealed.nonce, sealed.ciphertext, context.encode())
        except InvalidTag as exc:
            raise DataKeyError("could not be decrypted (damaged, or a different key)") from exc

    def fingerprint(self, value: str) -> str:
        """First 8 hex chars of HMAC-SHA256: recognisable, reveals nothing."""
        return hmac.new(self._key, value.encode(), hashlib.sha256).hexdigest()[:8]


def key_file(data_dir: Path) -> Path:
    return data_dir / "secrets" / "data_key"


def load_data_key(data_dir: Path, env_value: str | None = None) -> DataKey:
    raw = env_value if env_value is not None else os.environ.get("JR_DATA_KEY")
    if raw:
        return DataKey(_decode(raw.strip()))
    path = key_file(data_dir)
    if not path.is_file():
        raise DataKeyError("no data key yet: run `jobradar secrets init` once on this machine")
    return DataKey(_decode(path.read_text().strip()))


def init_data_key(data_dir: Path) -> tuple[Path, bool]:
    """Create the key file if it does not exist. Returns (path, created)."""
    path = key_file(data_dir)
    if path.exists():
        return path, False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
    return path, True


def _decode(raw: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except ValueError as exc:
        raise DataKeyError("the data key is not valid base64") from exc
