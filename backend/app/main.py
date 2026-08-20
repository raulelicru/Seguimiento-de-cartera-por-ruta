"""API HTTP y servidor del tablero compartido."""
from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, db, export_xlsx, services
from .config import RAIZ, cargar_config
from .excel_in import ArchivoInvalido

log = logging.getLogger("cartera")

MAX_BYTES = 25 * 1024 * 1024  # 25 MB: muy por encima de una campania real
FRONTEND = RAIZ / "frontend"

# --- Arranque ---------------------------------------------------------------


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    config = cargar_config()
    app.state.config = config
    db.configurar(config.db_path)
    db.inicializar()

    if config.secret_key_efimera:
        log.warning(
            "APP_SECRET_KEY no esta configurada: se genero una clave temporal y las sesiones "
            "se cerraran al reiniciar el servicio."
        )
    if not config.cookie_segura:
        log.warning("APP_COOKIE_SEGURA=0: la cookie de sesion viajara sin exigir HTTPS. Solo para desarrollo.")

    if not auth.hay_usuarios():
        password = config.admin_password or secrets.token_urlsafe(12)
        auth.crear_usuario(config.admin_usuario, password, "ADMIN", "Administrador inicial")
        if not config.admin_password:
            log.warning(
                "Usuario administrador '%s' creado con contrasena temporal: %s (cambiarla al primer acceso)",
                config.admin_usuario,
                password,
            )
        else:
            log.info("Usuario administrador '%s' creado.", config.admin_usuario)

    yield


app = FastAPI(
    title="Seguimiento de cartera por ruta",
    version="1.0.0",
    description="Reportes de movimiento de cartera por ruta y de campaña completa.",
    lifespan=ciclo_de_vida,
)


# --- Manejo de errores ------------------------------------------------------


@app.exception_handler(ArchivoInvalido)
def _archivo_invalido(request: Request, exc: ArchivoInvalido) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"error": exc.mensaje, "detalle": exc.detalle, "tipo": "archivo_invalido"},
    )


@app.exception_handler(services.ErrorDeNegocio)
def _error_negocio(request: Request, exc: services.ErrorDeNegocio) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT, content={"error": str(exc), "tipo": "error_de_negocio"}
    )


# --- Modelos de entrada -----------------------------------------------------


class Credenciales(BaseModel):
    usuario: str
    password: str


class NombreCampania(BaseModel):
    nombre: str = Field(min_length=1, max_length=60)


class NuevoUsuario(BaseModel):
    usuario: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=10, max_length=200)
    rol: str
    nombre: str = ""


class CambioPassword(BaseModel):
    password_actual: str
    password_nueva: str = Field(min_length=10, max_length=200)


class Retencion(BaseModel):
    dias: int = Field(ge=1, le=3650)


async def _leer_archivo(archivo: UploadFile) -> bytes:
    contenido = await archivo.read()
    if not contenido:
        raise ArchivoInvalido("El archivo llego vacio.")
    if len(contenido) > MAX_BYTES:
        raise ArchivoInvalido(f"El archivo supera el limite de {MAX_BYTES // (1024 * 1024)} MB.")
    if not (archivo.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise ArchivoInvalido("Solo se aceptan archivos Excel .xlsx. Guardar el archivo en ese formato y reintentar.")
    return contenido


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


# --- Sesion -----------------------------------------------------------------


@app.post("/api/auth/login")
def login(datos: Credenciales, request: Request, respuesta: Response) -> dict:
    usuario = auth.autenticar(datos.usuario, datos.password)
    if not usuario:
        with db.conexion() as con:
            db.auditar(con, datos.usuario.strip().lower(), "login_fallido", ip=_ip(request))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o contrasena incorrectos.")
    config = request.app.state.config
    token = auth.security.firmar_sesion(
        {"usuario": usuario.usuario, "rol": usuario.rol}, config.secret_key, config.sesion_minutos
    )
    respuesta.set_cookie(
        auth.COOKIE,
        token,
        httponly=True,
        secure=config.cookie_segura,
        samesite="lax",
        max_age=config.sesion_minutos * 60,
        path="/",
    )
    with db.conexion() as con:
        db.auditar(con, usuario.usuario, "login", ip=_ip(request))
    return {"usuario": usuario.usuario, "nombre": usuario.nombre, "rol": usuario.rol}


@app.post("/api/auth/logout")
def logout(respuesta: Response, usuario: auth.Usuario = Depends(auth.usuario_actual)) -> dict:
    respuesta.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/yo")
def yo(usuario: auth.Usuario = Depends(auth.usuario_actual)) -> dict:
    return {"usuario": usuario.usuario, "nombre": usuario.nombre, "rol": usuario.rol}


@app.post("/api/auth/password")
def cambiar_password(
    datos: CambioPassword, request: Request, usuario: auth.Usuario = Depends(auth.usuario_actual)
) -> dict:
    if not auth.autenticar(usuario.usuario, datos.password_actual):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contrasena actual no es correcta.")
    with db.conexion() as con:
        con.execute(
            "UPDATE usuario SET hash_pwd = ? WHERE id = ?",
            (auth.security.hash_password(datos.password_nueva), usuario.id),
        )
        db.auditar(con, usuario.usuario, "password_cambiada", ip=_ip(request))
    return {"ok": True}


# --- Estado y configuracion -------------------------------------------------


@app.get("/api/salud")
def salud() -> dict:
    return {"ok": True}


@app.get("/api/estado")
def estado(usuario: auth.Usuario = Depends(auth.usuario_actual)) -> dict:
    return services.estado()


@app.post("/api/campania/origen")
async def cargar_origen(
    request: Request,
    archivo: UploadFile = File(...),
    nombre: str = Form(...),
    reemplazar: bool = Form(False),
    usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.SOLO_ADMIN)),
) -> dict:
    contenido = await _leer_archivo(archivo)
    return services.cargar_campania_origen(
        contenido, archivo.filename or "sin_nombre.xlsx", nombre, usuario.usuario, reemplazar
    )


@app.post("/api/campania/actual")
def definir_actual(
    datos: NombreCampania, usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.PUEDE_ESCRIBIR))
) -> dict:
    return services.definir_campania_actual(datos.nombre, usuario.usuario)


@app.post("/api/campania/cerrar")
def cerrar(usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.SOLO_ADMIN))) -> dict:
    return services.cerrar_campania(usuario.usuario)


@app.post("/api/campania/retencion")
def retencion(datos: Retencion, usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.SOLO_ADMIN))) -> dict:
    return services.purgar_campanias_inactivas(datos.dias, usuario.usuario)


# --- Rutas del dia ----------------------------------------------------------


@app.post("/api/rutas")
async def subir_ruta(
    archivo: UploadFile = File(...),
    usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.PUEDE_ESCRIBIR)),
) -> dict:
    contenido = await _leer_archivo(archivo)
    return services.subir_ruta(contenido, archivo.filename or "sin_nombre.xlsx", usuario.usuario)


@app.delete("/api/rutas/{ruta}")
def borrar_ruta(ruta: int, usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.SOLO_ADMIN))) -> dict:
    return services.eliminar_ruta(ruta, usuario.usuario)


# --- Reportes ---------------------------------------------------------------


@app.get("/api/reportes/ruta/{ruta}")
def api_reporte_ruta(ruta: int, usuario: auth.Usuario = Depends(auth.usuario_actual)) -> dict:
    return services.reporte_ruta(ruta)


@app.get("/api/reportes/general")
def api_reporte_general(usuario: auth.Usuario = Depends(auth.usuario_actual)) -> dict:
    return services.reporte_general()


def _respuesta_excel(reporte: dict) -> Response:
    contenido = export_xlsx.construir_libro(reporte)
    nombre = export_xlsx.nombre_archivo(reporte)
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nombre)}"},
    )


@app.get("/api/reportes/ruta/{ruta}/excel")
def excel_ruta(ruta: int, request: Request, usuario: auth.Usuario = Depends(auth.usuario_actual)) -> Response:
    reporte = services.reporte_ruta(ruta)
    with db.conexion() as con:
        db.auditar(con, usuario.usuario, "exporto_reporte_ruta", f"ruta={ruta}", ip=_ip(request))
    return _respuesta_excel(reporte)


@app.get("/api/reportes/general/excel")
def excel_general(request: Request, usuario: auth.Usuario = Depends(auth.usuario_actual)) -> Response:
    reporte = services.reporte_general()
    with db.conexion() as con:
        db.auditar(con, usuario.usuario, "exporto_reporte_general", ip=_ip(request))
    return _respuesta_excel(reporte)


# --- Administracion ---------------------------------------------------------


@app.get("/api/auditoria")
def api_auditoria(limite: int = 200, usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.SOLO_ADMIN))) -> list:
    return services.auditoria(limite)


@app.get("/api/usuarios")
def listar_usuarios(usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.SOLO_ADMIN))) -> list:
    with db.conexion() as con:
        return [
            dict(f)
            for f in con.execute(
                "SELECT usuario, nombre, rol, activo, creado_en, ultimo_acceso FROM usuario ORDER BY usuario"
            )
        ]


@app.post("/api/usuarios")
def alta_usuario(datos: NuevoUsuario, usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.SOLO_ADMIN))) -> dict:
    try:
        nuevo = auth.crear_usuario(datos.usuario, datos.password, datos.rol, datos.nombre)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except Exception as exc:  # usuario duplicado
        raise HTTPException(status.HTTP_409_CONFLICT, f"No se pudo crear el usuario: {exc}") from exc
    return {"usuario": nuevo.usuario, "rol": nuevo.rol}


@app.post("/api/usuarios/{nombre_usuario}/baja")
def baja_usuario(
    nombre_usuario: str, request: Request, usuario: auth.Usuario = Depends(auth.requiere_rol(*auth.SOLO_ADMIN))
) -> dict:
    if nombre_usuario.strip().lower() == usuario.usuario:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Un administrador no puede darse de baja a si mismo.")
    with db.conexion() as con:
        cur = con.execute("UPDATE usuario SET activo = 0 WHERE usuario = ?", (nombre_usuario.strip().lower(),))
        if not cur.rowcount:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado.")
        db.auditar(con, usuario.usuario, "usuario_baja", nombre_usuario, ip=_ip(request))
    return {"ok": True}


# --- Frontend ---------------------------------------------------------------

if FRONTEND.is_dir():

    @app.get("/")
    def inicio() -> FileResponse:
        return FileResponse(FRONTEND / "index.html")

    app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")
