"""El tablero Streamlit no debe depender de FastAPI.

`requirements.txt` (el que instala Streamlit Community Cloud) no trae FastAPI:
si algún módulo de la cadena de importación del tablero lo arrastra, el deploy
truena con ModuleNotFoundError. Esta prueba lo reproduce bloqueando el módulo.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]

GUION = """
import sys

class BloqueaFastapi:
    def find_module(self, nombre, ruta=None):
        return self if nombre.split('.')[0] in {'fastapi', 'starlette', 'pydantic', 'uvicorn'} else None

    def find_spec(self, nombre, ruta=None, destino=None):
        if nombre.split('.')[0] in {'fastapi', 'starlette', 'pydantic', 'uvicorn'}:
            raise ImportError(f"{nombre} no esta instalado (simulado)")
        return None

sys.meta_path.insert(0, BloqueaFastapi())

# Esta es exactamente la cadena que importa streamlit_app.py
from backend.app import db, export_xlsx, services, usuarios
from backend.app.config import cargar_config
from backend.app.excel_in import ArchivoInvalido
from streamlit_ui import graficas, tablas

print("OK")
"""


def test_el_tablero_no_importa_fastapi():
    resultado = subprocess.run(
        [sys.executable, "-c", GUION], cwd=RAIZ, capture_output=True, text=True, timeout=180
    )
    assert "OK" in resultado.stdout, (
        "La cadena de importación del tablero Streamlit necesita FastAPI, que no está en "
        f"requirements.txt:\n{resultado.stderr[-2000:]}"
    )


def test_la_api_sigue_usando_el_mismo_modulo_de_usuarios():
    from backend.app import auth, usuarios

    assert auth.autenticar is usuarios.autenticar
    assert auth.crear_usuario is usuarios.crear_usuario
    assert auth.Usuario is usuarios.Usuario
