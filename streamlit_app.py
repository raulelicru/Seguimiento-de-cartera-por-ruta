"""Seguimiento de cartera por ruta — tablero en Streamlit.

Toda la lógica de negocio (lectura de Excel, deduplicación, estatus, reportes y
exportación) vive en `backend/app`: esta capa solo pinta. Así la versión
Streamlit y la API HTTP calculan exactamente lo mismo.

Arranque:  streamlit run streamlit_app.py
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="Cartera por ruta",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

from backend.app import auth, db, export_xlsx, services  # noqa: E402
from backend.app.config import cargar_config  # noqa: E402
from backend.app.excel_in import ArchivoInvalido  # noqa: E402
from streamlit_ui import graficas, tablas  # noqa: E402

EXTENSIONES = ["xlsx", "xlsm"]
MIME_EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# --------------------------------------------------------------------------
# Arranque
# --------------------------------------------------------------------------
@st.cache_resource
def inicializar():
    """Configura la base y crea el administrador inicial (una sola vez)."""
    # st.secrets permite guardar la configuración fuera del repositorio.
    try:
        secretos = dict(st.secrets)
    except Exception:  # no hay .streamlit/secrets.toml: se usa el entorno
        secretos = {}
    for clave in ("APP_SECRET_KEY", "APP_DB_PATH", "APP_ADMIN_USUARIO", "APP_ADMIN_PASSWORD"):
        if clave not in os.environ and clave in secretos:
            os.environ[clave] = str(secretos[clave])

    config = cargar_config()
    db.configurar(config.db_path)
    db.inicializar()
    avisos = []
    if not auth.hay_usuarios():
        import secrets as _secrets

        password = config.admin_password or _secrets.token_urlsafe(12)
        auth.crear_usuario(config.admin_usuario, password, "ADMIN", "Administrador inicial")
        if not config.admin_password:
            avisos.append(
                f"Se creó el usuario '{config.admin_usuario}' con la contraseña temporal "
                f"`{password}`. Cambiarla al primer acceso."
            )
    return config, avisos


CONFIG, AVISOS_ARRANQUE = inicializar()


# --------------------------------------------------------------------------
# Formatos
# --------------------------------------------------------------------------
def entero(valor) -> str:
    return "—" if valor is None else f"{valor:,.0f}".replace(",", " ")


def moneda(valor) -> str:
    return "—" if valor is None else f"${valor:,.2f}"


def porcentaje(valor) -> str:
    return "—" if valor is None else f"{valor:.2f}%"


def tabla(df, altura: int | None = None, indice: bool = False) -> None:
    st.dataframe(
        df,
        width="stretch",
        hide_index=not indice,
        height=altura or "auto",
        column_config=tablas.formato(df),
    )


def error_amigable(exc: Exception) -> None:
    st.error(str(getattr(exc, "mensaje", exc)))
    detalle = getattr(exc, "detalle", None)
    if detalle:
        st.caption(str(detalle))


# --------------------------------------------------------------------------
# Sesión
# --------------------------------------------------------------------------
def pantalla_login() -> None:
    izquierda, centro, derecha = st.columns([1, 1.2, 1])
    with centro:
        st.title("📊 Seguimiento de cartera por ruta")
        st.caption("Acceso restringido al personal de cobranza y operaciones.")
        for aviso in AVISOS_ARRANQUE:
            st.info(aviso)
        with st.form("login"):
            usuario = st.text_input("Usuario")
            password = st.text_input("Contraseña", type="password")
            if st.form_submit_button("Entrar", type="primary", width="stretch"):
                cuenta = auth.autenticar(usuario, password)
                with db.conexion() as con:
                    db.auditar(con, (usuario or "").strip().lower(), "login" if cuenta else "login_fallido")
                if cuenta:
                    st.session_state.usuario = {
                        "usuario": cuenta.usuario,
                        "nombre": cuenta.nombre,
                        "rol": cuenta.rol,
                    }
                    st.rerun()
                else:
                    st.error("Usuario o contraseña incorrectos.")


if "usuario" not in st.session_state:
    pantalla_login()
    st.stop()

USUARIO = st.session_state.usuario


def puede(*roles: str) -> bool:
    return USUARIO["rol"] in roles


ADMIN = ("ADMIN",)
ESCRITURA = ("ADMIN", "OPERADOR")


# --------------------------------------------------------------------------
# Estado y cálculo de reportes (con caché por versión de los datos)
# --------------------------------------------------------------------------
def firma_datos() -> tuple:
    """Cambia en cuanto se carga, reemplaza o borra cualquier dato."""
    with db.conexion() as con:
        return tuple(
            con.execute(
                """SELECT (SELECT COUNT(*) FROM cuenta_registro),
                          (SELECT COALESCE(MAX(id), 0) FROM carga),
                          (SELECT COUNT(*) FROM ruta_cerrada),
                          (SELECT COALESCE(MAX(id), 0) FROM campania)"""
            ).fetchone()
        )


@st.cache_data(show_spinner="Calculando el reporte…")
def reporte_general_cacheado(_firma: tuple) -> dict:
    return services.reporte_general()


@st.cache_data(show_spinner="Calculando el reporte…")
def reporte_ruta_cacheado(_firma: tuple, ruta: int) -> dict:
    return services.reporte_ruta(ruta)


@st.cache_data(show_spinner=False)
def excel_cacheado(_firma: tuple, reporte: dict) -> bytes:
    return export_xlsx.construir_libro(reporte)


ESTADO = services.estado()
FIRMA = firma_datos()


# --------------------------------------------------------------------------
# Barra lateral
# --------------------------------------------------------------------------
def barra_lateral() -> str:
    with st.sidebar:
        st.markdown("### 📊 Cartera por ruta")
        origen = ESTADO["campania_origen"]
        actual = ESTADO["campania_actual"]
        if origen:
            st.caption(
                f"**Origen:** {origen['nombre']} · {entero(origen['cuentas'])} cuentas · "
                f"{origen['total_rutas']} rutas\n\n**Actual:** {actual['nombre'] if actual else 'sin definir'}"
            )
        else:
            st.caption("Sin campaña de origen cargada.")

        progreso = ESTADO["progreso"]
        if progreso["completo"]:
            st.success(f"CAMPAÑA CERRADA · {progreso['cerradas']}/{progreso['total_rutas']} rutas")
        else:
            st.warning(
                f"RESULTADOS PARCIALES — en curso · {progreso['cerradas']}/{progreso['total_rutas']} rutas"
            )
        if progreso["total_rutas"]:
            st.progress(progreso["cerradas"] / progreso["total_rutas"])
            cerradas = " ".join(f"`{r}✓`" for r in progreso["rutas_cerradas"]) or "—"
            faltantes = " ".join(f"`{r}`" for r in progreso["rutas_faltantes"]) or "ninguna"
            st.caption(f"Cerradas: {cerradas}\n\nFaltan: {faltantes}")

        st.divider()
        opciones = ["Reporte General", "Reporte por Ruta", "Subir ruta del día", "Configuración"]
        if puede(*ADMIN):
            opciones.append("Auditoría")
        vista = st.radio("Ir a", opciones, label_visibility="collapsed")

        st.divider()
        st.caption(f"{USUARIO['usuario']} · {USUARIO['rol']}")
        if st.button("Salir", width="stretch"):
            del st.session_state.usuario
            st.rerun()
    return vista


# --------------------------------------------------------------------------
# Render del reporte
# --------------------------------------------------------------------------
def encabezado_reporte(reporte: dict) -> None:
    titulo = (
        f"Reporte de la Ruta {reporte['ruta']}" if reporte["tipo"] == "RUTA" else "Reporte General de campaña"
    )
    st.subheader(titulo)
    st.caption(
        f"Campaña de origen **{reporte['campania_origen']}** vs campaña actual "
        f"**{reporte['campania_actual']}**"
    )
    progreso = reporte.get("progreso") or {}
    if reporte["completo"]:
        st.success(f"✅ {reporte['estado']}")
    else:
        faltan = ", ".join(str(r) for r in progreso.get("rutas_faltantes", []))
        st.warning(
            f"🔒 {reporte['estado']} — {progreso.get('cerradas', 0)} de {progreso.get('total_rutas', 0)} rutas "
            f"cerradas (faltan {faltan}). Lo que todavía no aparece se marca como PENDIENTE, nunca como "
            "pagado ni como salida sin pago."
        )


def bloque_metricas(reporte: dict) -> None:
    res = reporte["resumen"]
    tarjetas = [
        ("Total en origen", res["total"]),
        ("Continúan", res["continuan"]),
        ("Nuevas", res["nuevas"]),
    ]
    tarjetas += (
        [("Pagaron", res["pagaron"]), ("Retiradas sin pago", res["retiradas_sin_pago"]),
         ("Total que no pasan", res["total_no_pasan"])]
        if reporte["completo"]
        else [("Pendientes", res["pendientes"])]
    )
    for columna, (etiqueta, bloque) in zip(st.columns(len(tarjetas)), tarjetas):
        with columna:
            st.metric(etiqueta, entero(bloque["cuentas"]))
            st.caption(f"{porcentaje(bloque['pct'])} · {moneda(bloque['saldo'])}")
    validacion(res["validacion"])


def validacion(bloque: dict) -> None:
    texto = f"{bloque['formula']} → diferencia = {bloque['diferencia']}"
    (st.success if bloque["ok"] else st.error)(("✔ " if bloque["ok"] else "✘ ") + texto)


def seccion_temporalidad(reporte: dict) -> None:
    st.markdown("#### Retiradas sin pago por temporalidad")
    df = tablas.temporalidad(reporte)
    if df is None:
        st.info("🔒 Se desbloquea cuando cierran todas las rutas.")
        return
    grafica = graficas.retiradas_por_temporalidad(reporte["retiradas_por_temporalidad"])
    if grafica is not None:
        st.altair_chart(grafica, width="content", theme=None)
    tabla(df)


def seccion_pago_parcial(reporte: dict) -> None:
    st.markdown("#### Pago parcial dentro de Continúan")
    pp = reporte["pago_parcial"]
    columnas = st.columns(4)
    columnas[0].metric("Cuentas con abono parcial", entero(pp["cuentas"]))
    columnas[0].caption(f"{porcentaje(pp['pct_de_continuan'])} de las que continúan")
    columnas[1].metric("Monto abonado", moneda(pp["pago"]))
    columnas[2].metric("Saldo en origen", moneda(pp["saldo_origen"]))
    columnas[3].metric("Saldo actual", moneda(pp["saldo_actual"]))
    if pp["cuentas"]:
        with st.expander(f"Detalle — pago parcial ({pp['cuentas']} cuentas)"):
            tabla(tablas.detalle_pago_parcial(reporte), altura=360)
    else:
        st.caption("Ninguna cuenta que continúa registró abono parcial en esta comparación.")


def seccion_mora3(reporte: dict) -> None:
    st.markdown("#### Resumen Mora 3 (se reporta aparte)")
    m3 = reporte["mora3"]
    columnas = st.columns(4 if not reporte["completo"] else 5)
    columnas[0].metric("Total Mora 3 en origen", entero(m3["total"]["cuentas"]))
    columnas[1].metric("MORA 3 – CONTINÚA", entero(m3["continuan"]["cuentas"]))
    columnas[2].metric("Nuevas en Mora 3", entero(m3["nuevas"]["cuentas"]))
    if reporte["completo"]:
        columnas[3].metric("MORA 3 – RETIRADA POR PAGO", entero(m3["retiradas_por_pago"]["cuentas"]))
        columnas[4].metric("MORA 3 – SALIDA DE ASIGNACIÓN", entero(m3["salida_de_asignacion"]["cuentas"]))
        st.caption(f"Recuperación por pago de Mora 3: **{porcentaje(m3['pct_recuperacion'])}**")
    else:
        columnas[3].metric("MORA 3 – PENDIENTE", entero(m3["pendientes"]["cuentas"]))
    tabla(tablas.mora3(reporte))
    validacion(m3["validacion"])


def seccion_rankings(reporte: dict) -> None:
    if reporte["tipo"] != "GENERAL":
        return
    st.markdown("#### Rankings")
    if reporte["rankings"] is None:
        st.info("🔒 Se desbloquean cuando cierran todas las rutas.")
        return
    top_rutas = reporte["rankings"]["top_rutas_recuperacion"]
    grafica = graficas.top_rutas_recuperacion(top_rutas)
    if grafica is not None:
        st.altair_chart(grafica, width="content", theme=None)
    st.caption("Top 10 rutas con mayor recuperación (los empates comparten posición)")
    tabla(tablas.ranking(top_rutas, "Ruta"))
    st.caption("Top 10 zonas con mayor salida sin pago")
    tabla(tablas.ranking(reporte["rankings"]["top_zonas_salida_sin_pago"], "Zona"))


def boton_excel(reporte: dict, clave: str) -> None:
    contenido = excel_cacheado(FIRMA, reporte)
    nombre = export_xlsx.nombre_archivo(reporte)
    if st.download_button(
        "⬇ Exportar a Excel",
        data=contenido,
        file_name=nombre,
        mime=MIME_EXCEL,
        type="primary",
        key=clave,
    ):
        with db.conexion() as con:
            db.auditar(
                con,
                USUARIO["usuario"],
                "exporto_reporte_ruta" if reporte["tipo"] == "RUTA" else "exporto_reporte_general",
                nombre,
            )


def render_reporte(reporte: dict, clave: str) -> None:
    superior_izquierda, superior_derecha = st.columns([4, 1])
    with superior_izquierda:
        encabezado_reporte(reporte)
    with superior_derecha:
        boton_excel(reporte, clave)

    st.markdown("#### Resumen General")
    bloque_metricas(reporte)
    tabla(tablas.resumen(reporte))

    st.divider()
    seccion_temporalidad(reporte)
    st.divider()
    seccion_pago_parcial(reporte)
    st.divider()
    seccion_mora3(reporte)

    st.divider()
    st.markdown("#### Análisis monetario")
    tabla(tablas.monetario(reporte))

    st.divider()
    st.markdown("#### Por Zona")
    tabla(tablas.agrupado(reporte, "por_zona", "Zona"), altura=320)
    if reporte["tipo"] == "GENERAL":
        st.markdown("#### Por Ruta")
        tabla(tablas.agrupado(reporte, "por_ruta", "Ruta"), altura=320)

    st.divider()
    seccion_rankings(reporte)

    st.divider()
    st.markdown("#### Detalle — Retiradas sin pago")
    detalle = tablas.detalle_retiradas(reporte)
    if detalle is None:
        st.info("🔒 Se desbloquea cuando cierran todas las rutas.")
    elif detalle.empty:
        st.caption("Sin retiradas sin pago en esta comparación (0 cuentas).")
    else:
        st.caption(
            f"{entero(len(detalle))} cuentas · {moneda(float(detalle['Saldo'].sum()))} "
            "(ordenado de mayor a menor saldo)"
        )
        tabla(detalle, altura=380)

    if reporte["advertencias"]:
        st.divider()
        with st.expander(f"⚠ Advertencias de calidad de datos ({len(reporte['advertencias'])})"):
            tabla(tablas.advertencias(reporte))


# --------------------------------------------------------------------------
# Vistas
# --------------------------------------------------------------------------
def vista_general() -> None:
    try:
        render_reporte(reporte_general_cacheado(FIRMA), "excel_general")
    except services.ErrorDeNegocio as exc:
        st.info(str(exc))


def vista_ruta() -> None:
    rutas = ESTADO["progreso"]["rutas_cerradas"]
    if not rutas:
        st.info("Todavía no ha cerrado ninguna ruta de la campaña actual.")
        return
    ruta = st.selectbox("Ruta", rutas, format_func=lambda r: f"Ruta {r}")
    try:
        render_reporte(reporte_ruta_cacheado(FIRMA, int(ruta)), f"excel_ruta_{ruta}")
    except services.ErrorDeNegocio as exc:
        st.info(str(exc))


def vista_subir() -> None:
    st.subheader("Subir la ruta que cierra hoy")
    st.caption(
        "Un archivo por ruta. Si la ruta ya se había subido, el archivo nuevo reemplaza al anterior "
        "y los reportes se recalculan."
    )
    if not puede(*ESCRITURA):
        st.warning("El rol CONSULTA solo puede ver reportes.")
        return

    archivo = st.file_uploader("Archivo de la ruta (.xlsx)", type=EXTENSIONES, key="archivo_ruta")
    if archivo is not None and st.button("Subir y generar reporte", type="primary"):
        try:
            resultado = services.subir_ruta(archivo.getvalue(), archivo.name, USUARIO["usuario"])
        except (services.ErrorDeNegocio, ArchivoInvalido) as exc:
            error_amigable(exc)
            return
        st.cache_data.clear()
        st.success(
            f"Ruta {resultado['ruta']} {'reemplazada' if resultado['reemplazo'] else 'cerrada'}: "
            f"{entero(resultado['registros'])} registros, {entero(resultado['cuentas'])} cuentas."
        )
        resumen_de_carga(resultado)
        st.info(
            f"Progreso: {resultado['progreso']['cerradas']} de {resultado['progreso']['total_rutas']} rutas. "
            "El Reporte por Ruta ya está disponible en su pestaña."
        )


def resumen_de_carga(resultado: dict) -> None:
    columnas = " · ".join(f"{campo} ← «{encabezado}»" for campo, encabezado in resultado["columnas_detectadas"].items())
    st.caption(f"Columnas identificadas: {columnas}")
    if resultado.get("columnas_ignoradas"):
        st.caption(f"Columnas ignoradas: {', '.join(resultado['columnas_ignoradas'])}")
    if resultado.get("filas_ignoradas"):
        st.caption(f"Filas vacías ignoradas: {resultado['filas_ignoradas']}")
    for advertencia in resultado.get("advertencias", []):
        st.warning(f"**{advertencia['tipo']}** — {advertencia['mensaje']}")


def vista_configuracion() -> None:
    st.subheader("Configuración")

    with st.container(border=True):
        st.markdown("##### 1. Campaña de origen")
        st.caption(
            "Archivo completo de la campaña ya cerrada. Se sube una sola vez por ciclo; de ahí sale el "
            "número total de rutas que deben cerrar."
        )
        if not puede(*ADMIN):
            st.caption("Solo un administrador puede cargar la campaña de origen.")
        else:
            nombre = st.text_input("Nombre de la campaña", placeholder="2026,13", key="nombre_origen")
            archivo = st.file_uploader("Archivo completo (.xlsx)", type=EXTENSIONES, key="archivo_origen")
            reemplazar = st.checkbox(
                "Reemplazar la campaña en curso (borra las rutas ya subidas)", key="reemplazar_origen"
            )
            if archivo is not None and st.button("Cargar campaña de origen", type="primary"):
                try:
                    resultado = services.cargar_campania_origen(
                        archivo.getvalue(), archivo.name, nombre, USUARIO["usuario"], reemplazar
                    )
                except (services.ErrorDeNegocio, ArchivoInvalido) as exc:
                    error_amigable(exc)
                else:
                    st.cache_data.clear()
                    st.success(
                        f"Campaña «{resultado['campania']}» cargada: {entero(resultado['cuentas'])} cuentas, "
                        f"{resultado['total_rutas']} rutas ({', '.join(map(str, resultado['rutas']))})."
                    )
                    resumen_de_carga(resultado)

    with st.container(border=True):
        st.markdown("##### 2. Campaña actual")
        if puede(*ESCRITURA):
            with st.form("campania_actual"):
                nombre_actual = st.text_input(
                    "Nombre",
                    value=(ESTADO["campania_actual"] or {}).get("nombre", ""),
                    placeholder="2026,14",
                )
                if st.form_submit_button("Guardar", type="primary"):
                    try:
                        services.definir_campania_actual(nombre_actual, USUARIO["usuario"])
                    except services.ErrorDeNegocio as exc:
                        error_amigable(exc)
                    else:
                        st.cache_data.clear()
                        st.success("Campaña actual guardada.")
                        st.rerun()
        else:
            st.caption("Solo ADMIN u OPERADOR pueden definirla.")

    with st.container(border=True):
        st.markdown("##### 3. Cerrar campaña")
        st.caption(
            "Fusiona las rutas subidas, las convierte en la nueva campaña de origen y deja la app lista "
            "para el siguiente ciclo."
        )
        progreso = ESTADO["progreso"]
        if not progreso["completo"]:
            st.info(
                f"Disponible cuando cierren todas las rutas. Faltan: "
                f"{', '.join(map(str, progreso['rutas_faltantes'])) or '—'}."
            )
        elif not puede(*ADMIN):
            st.caption("Solo un administrador puede cerrar la campaña.")
        else:
            confirmar = st.checkbox("Confirmo que ya revisé el Reporte General")
            if st.button("Cerrar campaña y usarla como nueva origen", disabled=not confirmar):
                try:
                    resultado = services.cerrar_campania(USUARIO["usuario"])
                except services.ErrorDeNegocio as exc:
                    error_amigable(exc)
                else:
                    st.cache_data.clear()
                    st.success(f"Campaña cerrada. Nueva campaña de origen: {resultado['nueva_campania_origen']}.")
                    st.rerun()

    if puede(*ADMIN):
        with st.container(border=True):
            st.markdown("##### Usuarios")
            with st.form("alta_usuario", clear_on_submit=True):
                columnas = st.columns(4)
                nuevo = columnas[0].text_input("Usuario")
                nombre_completo = columnas[1].text_input("Nombre")
                clave = columnas[2].text_input("Contraseña", type="password")
                rol = columnas[3].selectbox("Rol", ["CONSULTA", "OPERADOR", "ADMIN"])
                if st.form_submit_button("Dar de alta"):
                    try:
                        auth.crear_usuario(nuevo, clave, rol, nombre_completo)
                    except Exception as exc:  # usuario duplicado o validación
                        st.error(f"No se pudo crear el usuario: {exc}")
                    else:
                        st.success(f"Usuario «{nuevo}» dado de alta.")
            with db.conexion() as con:
                usuarios = [dict(f) for f in con.execute(
                    "SELECT usuario, nombre, rol, activo, ultimo_acceso FROM usuario ORDER BY usuario"
                )]
            st.dataframe(usuarios, width="stretch", hide_index=True)

        with st.container(border=True):
            st.markdown("##### Retención de campañas archivadas")
            st.caption("Elimina las campañas ya archivadas con más de N días de antigüedad.")
            dias = st.number_input("Días a conservar", min_value=1, max_value=3650, value=365, step=30)
            if st.button("Purgar campañas archivadas"):
                resultado = services.purgar_campanias_inactivas(int(dias), USUARIO["usuario"])
                st.success(f"Campañas eliminadas: {', '.join(resultado['eliminadas']) or 'ninguna'}.")

    with st.container(border=True):
        st.markdown("##### Mi contraseña")
        with st.form("cambio_password", clear_on_submit=True):
            columnas = st.columns(2)
            actual = columnas[0].text_input("Contraseña actual", type="password")
            nueva = columnas[1].text_input("Contraseña nueva", type="password")
            if st.form_submit_button("Cambiar"):
                if not auth.autenticar(USUARIO["usuario"], actual):
                    st.error("La contraseña actual no es correcta.")
                elif len(nueva) < 10:
                    st.error("La contraseña nueva debe tener al menos 10 caracteres.")
                else:
                    from backend.app import security

                    with db.conexion() as con:
                        con.execute(
                            "UPDATE usuario SET hash_pwd = ? WHERE usuario = ?",
                            (security.hash_password(nueva), USUARIO["usuario"]),
                        )
                        db.auditar(con, USUARIO["usuario"], "password_cambiada")
                    st.success("Contraseña actualizada.")


def vista_auditoria() -> None:
    st.subheader("Bitácora de auditoría")
    st.caption("Quién subió qué archivo, de qué ruta y cuándo (fechas en UTC).")
    registros = services.auditoria(500)
    st.dataframe(registros, width="stretch", hide_index=True, height=600)


VISTAS = {
    "Reporte General": vista_general,
    "Reporte por Ruta": vista_ruta,
    "Subir ruta del día": vista_subir,
    "Configuración": vista_configuracion,
    "Auditoría": vista_auditoria,
}

VISTAS[barra_lateral()]()
