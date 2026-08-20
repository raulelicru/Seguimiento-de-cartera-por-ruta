"""Adaptador de FastAPI para la autenticación (solo lo usa la API HTTP).

Las reglas de usuarios y contraseñas están en `usuarios.py`, que no depende de
ningún framework; este módulo solo agrega la sesión por cookie y las
dependencias de FastAPI.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status

from . import security
from .usuarios import (  # noqa: F401  (se reexportan para la API)
    PUEDE_ESCRIBIR,
    ROLES,
    SOLO_ADMIN,
    Usuario,
    autenticar,
    buscar_usuario,
    crear_usuario,
    hay_usuarios,
)

COOKIE = "sesion_cartera"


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
