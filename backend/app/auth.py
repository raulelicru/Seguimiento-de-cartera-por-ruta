"""Autenticacion y control de acceso por rol (seccion 12)."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status

from . import db, security

COOKIE = "sesion_cartera"

ROLES = ("ADMIN", "OPERADOR", "CONSULTA")
# Quien puede hacer que. CONSULTA solo lee reportes.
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


def hay_usuarios() -> bool:
    with db.conexion() as con:
        return con.execute("SELECT 1 FROM usuario LIMIT 1").fetchone() is not None


def usuario_actual(request: Request) -> Usuario:
    config = request.app.state.config
    datos = security.leer_sesion(request.cookies.get(COOKIE, ""), config.secret_key)
    if not datos:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesion no valida o expirada. Iniciar sesion de nuevo.")
    fila = buscar_usuario(datos.get("usuario", ""))
    if not fila:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "El usuario ya no esta activo.")
    return Usuario(id=fila["id"], usuario=fila["usuario"], nombre=fila["nombre"], rol=fila["rol"])


def requiere_rol(*roles: str):
    def dependencia(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
        if roles and usuario.rol not in roles:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Se requiere rol {' o '.join(roles)}; el usuario '{usuario.usuario}' es {usuario.rol}.",
            )
        return usuario

    return dependencia
