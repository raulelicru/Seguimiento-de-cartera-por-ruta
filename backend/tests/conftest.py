from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    """Cliente HTTP contra una instancia limpia de la app (base temporal)."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "prueba.sqlite3"))
    monkeypatch.setenv("APP_SECRET_KEY", "clave-de-prueba-suficientemente-larga")
    monkeypatch.setenv("APP_ADMIN_PASSWORD", "administrador-2026")
    monkeypatch.setenv("APP_ADMIN_USUARIO", "admin")
    monkeypatch.setenv("APP_COOKIE_SEGURA", "0")

    for modulo in [m for m in list(sys.modules) if m.startswith("backend.app")]:
        del sys.modules[modulo]
    from backend.app.main import app

    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"usuario": "admin", "password": "administrador-2026"})
        assert r.status_code == 200, r.text
        yield c


@pytest.fixture()
def base(tmp_path, monkeypatch):
    """Base de datos aislada para probar servicios sin pasar por HTTP."""
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "servicios.sqlite3"))
    for modulo in [m for m in list(sys.modules) if m.startswith("backend.app")]:
        del sys.modules[modulo]
    from backend.app import db

    db.configurar(tmp_path / "servicios.sqlite3")
    db.inicializar()
    return db
