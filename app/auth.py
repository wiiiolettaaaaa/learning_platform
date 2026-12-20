"""Паролі та JWT (HS256) на стандартній бібліотеці Python."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

PBKDF2_ROUNDS = 200_000


class AuthError(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), PBKDF2_ROUNDS)
        return hmac.compare_digest(digest.hex(), digest_hex)
    except ValueError:
        return False


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(signing_input: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest())


def create_token(username: str, role: str, secret: str, ttl_seconds: int, now: float = None) -> str:
    now = time.time() if now is None else now
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64(json.dumps({"sub": username, "role": role, "iat": int(now), "exp": int(now + ttl_seconds)},
                              separators=(",", ":")).encode())
    signing_input = f"{header}.{payload}"
    return f"{signing_input}.{_sign(signing_input, secret)}"


def decode_token(token: str, secret: str, now: float = None) -> dict:
    now = time.time() if now is None else now
    try:
        header_b64, payload_b64, signature = token.split(".")
        if not hmac.compare_digest(_sign(f"{header_b64}.{payload_b64}", secret), signature):
            raise AuthError("Невірний підпис токена")
        if json.loads(_unb64(header_b64)).get("alg") != "HS256":
            raise AuthError("Непідтримуваний алгоритм")
        payload = json.loads(_unb64(payload_b64))
    except AuthError:
        raise
    except Exception as exc:  # некоректний формат
        raise AuthError("Некоректний токен") from exc
    if payload.get("exp", 0) < now:
        raise AuthError("Токен прострочений")
    return payload


def get_secret(path: Path) -> str:
    """Секрет підпису: змінна SECRET_KEY або файл (створюється при першому запуску)."""
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = Path(path)
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    secret = secrets.token_hex(32)
    path.write_text(secret, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return secret
