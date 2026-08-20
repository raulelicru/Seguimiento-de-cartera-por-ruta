"""Acceso a SQLite. Una sola base compartida = una sola fuente de verdad."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

_RUTA_DB: Path | None = None


def ahora() -> str:
    """Marca de tiempo UTC en ISO-8601 (segundos)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def configurar(ruta: Path) -> None:
    global _RUTA_DB
    _RUTA_DB = Path(ruta)
    _RUTA_DB.parent.mkdir(parents=True, exist_ok=True)


def ruta_db() -> Path:
    if _RUTA_DB is None:
        raise RuntimeError("La base de datos no ha sido configurada (db.configurar).")
    return _RUTA_DB


def conectar() -> sqlite3.Connection:
    con = sqlite3.connect(ruta_db(), timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 30000")
    return con


@contextmanager
def conexion() -> Iterator[sqlite3.Connection]:
    con = conectar()
    try:
        yield con
    finally:
        con.close()


@contextmanager
def transaccion() -> Iterator[sqlite3.Connection]:
    con = conectar()
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def inicializar() -> None:
    esquema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with conexion() as con:
        con.executescript(esquema)


def auditar(con: sqlite3.Connection, usuario: str, accion: str, detalle: str = "", ip: str = "") -> None:
    con.execute(
        "INSERT INTO auditoria (ts, usuario, accion, detalle, ip) VALUES (?, ?, ?, ?, ?)",
        (ahora(), usuario, accion, detalle, ip),
    )
