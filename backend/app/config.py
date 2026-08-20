"""Configuracion de la aplicacion, tomada del entorno."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def _bool(valor: str | None, defecto: bool) -> bool:
    if valor is None or valor == "":
        return defecto
    return valor.strip().lower() in {"1", "true", "si", "sí", "yes", "on"}


@dataclass(frozen=True)
class Config:
    secret_key: str
    db_path: Path
    admin_usuario: str
    admin_password: str | None
    sesion_minutos: int
    cookie_segura: bool
    secret_key_efimera: bool


def cargar_config() -> Config:
    secret = os.environ.get("APP_SECRET_KEY", "").strip()
    efimera = not secret
    if efimera:
        # Sin clave configurada la app sigue funcionando, pero las sesiones
        # mueren en cada reinicio. main.py deja constancia en el log.
        secret = secrets.token_urlsafe(48)

    db_path = Path(os.environ.get("APP_DB_PATH") or (RAIZ / "datos" / "cartera.sqlite3"))
    if not db_path.is_absolute():
        db_path = RAIZ / db_path

    return Config(
        secret_key=secret,
        db_path=db_path,
        admin_usuario=os.environ.get("APP_ADMIN_USUARIO", "admin").strip() or "admin",
        admin_password=os.environ.get("APP_ADMIN_PASSWORD") or None,
        sesion_minutos=int(os.environ.get("APP_SESION_MINUTOS", "480")),
        cookie_segura=_bool(os.environ.get("APP_COOKIE_SEGURA"), True),
        secret_key_efimera=efimera,
    )
