from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


class TokenCipher:
    """Symmetric encryption for integration credentials stored in the DB."""

    def __init__(self) -> None:
        self._fernet = Fernet(settings.encryption_key_bytes())

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        if not ciphertext:
            return ""
        try:
            return self._fernet.decrypt(ciphertext.encode()).decode()
        except InvalidToken as exc:
            raise ValueError("Unable to decrypt credential: encryption key mismatch") from exc


token_cipher = TokenCipher()
