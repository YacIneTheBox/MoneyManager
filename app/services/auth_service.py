import hashlib
import hmac
import math
import secrets
import time
from typing import Dict, List, Optional, Tuple

PBKDF2_ITERATIONS = 600_000
SESSION_TTL_SECONDS = 12 * 3600  # 12 heures
MAX_FAILED_ATTEMPTS = 5
ATTEMPT_WINDOW_SECONDS = 15 * 60  # fenêtre d'observation de 15 minutes
BASE_LOCKOUT_SECONDS = 30
MAX_LOCKOUT_SECONDS = 15 * 60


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


class VaultBruteForceGuard:
    """
    Protection anti-bruteforce en mémoire pour les tentatives de déverrouillage du coffre-fort.
    Après MAX_FAILED_ATTEMPTS échecs dans la fenêtre d'observation, applique un délai de
    verrouillage exponentiel (30 s, 60 s, 120 s… jusqu'à 15 min).
    """

    def __init__(
        self,
        max_attempts: int = MAX_FAILED_ATTEMPTS,
        window_seconds: int = ATTEMPT_WINDOW_SECONDS,
        base_lockout_seconds: int = BASE_LOCKOUT_SECONDS,
        max_lockout_seconds: int = MAX_LOCKOUT_SECONDS,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.base_lockout_seconds = base_lockout_seconds
        self.max_lockout_seconds = max_lockout_seconds
        self._failures: Dict[str, List[float]] = {}
        self._locked_until: Dict[str, float] = {}

    def check_lockout(self, key: str = "local") -> Optional[int]:
        """Retourne le nombre de secondes restantes de blocage, ou None si autorisé."""
        now = time.time()
        until = self._locked_until.get(key)
        if until is not None:
            if now < until:
                return max(1, int(math.ceil(until - now)))
            self._locked_until.pop(key, None)
        return None

    def record_failure(self, key: str = "local") -> Optional[int]:
        """Enregistre un échec et retourne la durée de blocage (s) si le seuil est atteint."""
        now = time.time()
        cutoff = now - self.window_seconds
        recent = [ts for ts in self._failures.get(key, []) if ts >= cutoff]
        recent.append(now)
        self._failures[key] = recent

        if len(recent) >= self.max_attempts:
            over = len(recent) - self.max_attempts
            duration = min(self.max_lockout_seconds, self.base_lockout_seconds * (2 ** over))
            self._locked_until[key] = now + duration
            return int(duration)
        return None

    def record_success(self, key: str = "local") -> None:
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)

    def reset(self) -> None:
        self._failures.clear()
        self._locked_until.clear()


class VaultSessionManager:
    """
    Gestionnaire de jetons de session en mémoire pour le coffre-fort local Aura Vault.
    """

    def __init__(self, ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        self.ttl_seconds = ttl_seconds
        self._sessions: Dict[str, Tuple[float, str]] = {}

    def create_session(self, profile_id: str = "default") -> str:
        self._cleanup_expired()
        token = secrets.token_hex(32)
        self._sessions[token] = (time.time() + self.ttl_seconds, profile_id)
        return token

    def validate_token(self, token: Optional[str], profile_id: Optional[str] = None) -> bool:
        if not token:
            return False
        self._cleanup_expired()
        entry = self._sessions.get(token)
        if entry is None:
            return False
        expiry, stored_pid = entry
        if time.time() > expiry:
            self._sessions.pop(token, None)
            return False
        if profile_id is not None and stored_pid != profile_id:
            return False
        return True

    def revoke_token(self, token: Optional[str]) -> None:
        if token:
            self._sessions.pop(token, None)

    def revoke_profile(self, profile_id: str) -> None:
        stale = [tok for tok, (_, pid) in self._sessions.items() if pid == profile_id]
        for tok in stale:
            self._sessions.pop(tok, None)

    def revoke_all(self) -> None:
        self._sessions.clear()

    def _cleanup_expired(self) -> None:
        now = time.time()
        expired = [tok for tok, (exp, _) in self._sessions.items() if now > exp]
        for tok in expired:
            self._sessions.pop(tok, None)


vault_sessions = VaultSessionManager()
vault_rate_limiter = VaultBruteForceGuard()
