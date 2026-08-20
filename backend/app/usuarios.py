"""Usuarios, contraseñas y roles.

Sin dependencias de framework: lo usan tanto el tablero Streamlit como la API
HTTP. El adaptador de FastAPI (sesión por cookie, dependencias) vive en
`auth.py`, que importa desde aquí.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import db, security

ROLES = ("ADMIN", "OPERADOR", "CONSULTA")
# Quién puede hacer qué. CONSULTA solo lee reportes.
PUEDE_ESCRIBIR = ("ADMIN", "OPERADOR")
SOLO_ADMIN = ("ADMIN",)


@dataclass(frozen=True)
class Usuario:
    id: int
    usuario: str
    nombre: str
    rol: str


def buscar_usuario(usuario: str) -> dict | None:
    with db.conexion() as con:
        fila = con.execute(
            "SELECT * FROM usuario WHERE usuario = ? AND activo = 1", (usuario.strip().lower(),)
        ).fetchone()
    return dict(fila) if fila else None


def autenticar(usuario: str, password: str) -> Usuario | None:
    fila = buscar_usuario(usuario)
    if not fila or not security.verificar_password(password, fila["hash_pwd"]):
        return None
    with db.conexion() as con:
        con.execute("UPDATE usuario SET ultimo_acceso = ? WHERE id = ?", (db.ahora(), fila["id"]))
    return Usuario(id=fila["id"], usuario=fila["usuario"], nombre=fila["nombre"], rol=fila["rol"])


def crear_usuario(usuario: str, password: str, rol: str, nombre: str = "") -> Usuario:
    usuario = usuario.strip().lower()
    if not usuario:
        raise ValueError("El nombre de usuario no puede estar vacio.")
    if rol not in ROLES:
        raise ValueError(f"Rol invalido: {rol}. Debe ser uno de {', '.join(ROLES)}.")
    if len(password) < 10:
        raise ValueError("La contrasena debe tener al menos 10 caracteres.")
    with db.conexion() as con:
        cur = con.execute(
            "INSERT INTO usuario (usuario, nombre, hash_pwd, rol, activo, creado_en) VALUES (?,?,?,?,1,?)",
            (usuario, nombre, security.hash_password(password), rol, db.ahora()),
        )
        db.auditar(con, usuario="sistema", accion="usuario_creado", detalle=f"{usuario} ({rol})")
    return Usuario(id=int(cur.lastrowid), usuario=usuario, nombre=nombre, rol=rol)


def cambiar_password(usuario: str, password_nueva: str) -> None:
    if len(password_nueva) < 10:
        raise ValueError("La contrasena debe tener al menos 10 caracteres.")
    with db.conexion() as con:
        con.execute(
            "UPDATE usuario SET hash_pwd = ? WHERE usuario = ?",
            (security.hash_password(password_nueva), usuario.strip().lower()),
        )
        db.auditar(con, usuario, "password_cambiada")


def listar_usuarios() -> list[dict]:
    with db.conexion() as con:
        return [
            dict(f)
            for f in con.execute(
                "SELECT usuario, nombre, rol, activo, creado_en, ultimo_acceso FROM usuario ORDER BY usuario"
            )
        ]


def hay_usuarios() -> bool:
    with db.conexion() as con:
        return con.execute("SELECT 1 FROM usuario LIMIT 1").fetchone() is not None
