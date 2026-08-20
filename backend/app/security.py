"""Hash de contrasenas y firma de la cookie de sesion (solo stdlib)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

ITERACIONES = 240_000
ALGORITMO = "pbkdf2_sha256"


def _b64e(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).decode("ascii").rstrip("=")


def _b64d(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def hash_password(password: str, salt: bytes | None = None, iteraciones: int = ITERACIONES) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iteraciones)
    return f"{ALGORITMO}${iteraciones}${_b64e(salt)}${_b64e(dk)}"


def verificar_password(password: str, almacenado: str) -> bool:
    try:
        algoritmo, iteraciones, salt, esperado = almacenado.split("$")
        if algoritmo != ALGORITMO:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), _b64d(salt), int(iteraciones))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(_b64e(dk), esperado)


def firmar_sesion(datos: dict, secret: str, minutos: int) -> str:
    payload = dict(datos, exp=int(time.time()) + minutos * 60)
    cuerpo = _b64e(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    firma = hmac.new(secret.encode("utf-8"), cuerpo.encode("ascii"), hashlib.sha256).digest()
    return f"{cuerpo}.{_b64e(firma)}"


def leer_sesion(token: str, secret: str) -> dict | None:
    """Devuelve el contenido de la cookie si la firma es valida y no expiro."""
    try:
        cuerpo, firma = token.split(".")
    except (ValueError, AttributeError):
        return None
    esperada = hmac.new(secret.encode("utf-8"), cuerpo.encode("ascii"), hashlib.sha256).digest()
    if not hmac.compare_digest(_b64e(esperada), firma):
        return None
    try:
        datos = json.loads(_b64d(cuerpo))
    except (ValueError, TypeError):
        return None
    if not isinstance(datos, dict) or datos.get("exp", 0) < time.time():
        return None
    return datos
