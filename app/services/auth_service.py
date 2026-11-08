import hashlib
import hmac
import secrets
import time
from typing import Dict, Optional, Tuple

PBKDF2_ITERATIONS = 600_000
SESSION_TTL_SECONDS = 12 * 3600  # 12 heures


def hash_vault_password(password: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
    """
    Hache un mot de passe ou code PIN avec PBKDF2-HMAC-SHA256 (600 000 itérations, NIST).
    Retourne (password_hash_hex, salt_hex).
    """
    if not salt_hex:
        salt_bytes = secrets.token_bytes(32)
        salt_hex = salt_bytes.hex()
    else:
        salt_bytes = bytes.fromhex(salt_hex)

    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        PBKDF2_ITERATIONS,
    )
    return derived.hex(), salt_hex


def verify_vault_password(password: str, expected_hash_hex: str, salt_hex: str) -> bool:
    """
    Vérifie un mot de passe en temps constant contre son hachage PBKDF2-HMAC-SHA256.
    """
    if not expected_hash_hex or not salt_hex:
        return False
    try:
        computed_hash, _ = hash_vault_password(password, salt_hex)
        return hmac.compare_digest(computed_hash, expected_hash_hex)
    except Exception:
        return False


class VaultSessionManager:
    """
    Gestionnaire de jetons de session en mémoire pour le coffre-fort local Aura Vault.
    """

    def __init__(self, ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        self.ttl_seconds = ttl_seconds
        self._sessions: Dict[str, float] = {}

    def create_session(self) -> str:
        self._cleanup_expired()
        token = secrets.token_hex(32)
        self._sessions[token] = time.time() + self.ttl_seconds
        return token

    def validate_token(self, token: Optional[str]) -> bool:
        if not token:
            return False
        self._cleanup_expired()
        expiry = self._sessions.get(token)
        if expiry is None:
            return False
        if time.time() > expiry:
            self._sessions.pop(token, None)
            return False
        return True

    def revoke_token(self, token: Optional[str]) -> None:
        if token:
            self._sessions.pop(token, None)

    def revoke_all(self) -> None:
        self._sessions.clear()

    def _cleanup_expired(self) -> None:
        now = time.time()
        expired = [tok for tok, exp in self._sessions.items() if now > exp]
        for tok in expired:
            self._sessions.pop(tok, None)


vault_sessions = VaultSessionManager()
