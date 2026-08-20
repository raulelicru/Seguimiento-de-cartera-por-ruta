"""Convierte el diccionario del reporte en tablas listas para mostrar.

Son funciones puras (reporte -> DataFrame + configuración de columnas), sin
llamadas a Streamlit, para poder probarlas sin levantar la aplicación.
"""
from __future__ import annotations

import pandas as pd

# Formatos de columna de Streamlit: "dollar" agrega separador de miles.
MONEDA = "dollar"
PORCENTAJE = "%.2f%%"


def _fila_metrica(concepto: str, bloque: dict | None) -> dict:
    return {
        "Concepto": concepto,
        "Cuentas": None if bloque is None else bloque["cuentas"],
        "% del total": None if bloque is None else bloque["pct"],
        "Saldo": None if bloque is None else bloque["saldo"],
    }


def resumen(reporte: dict) -> pd.DataFrame:
    res = reporte["resumen"]
    filas = [
        _fila_metrica("Total campaña de origen", res["total"]),
        _fila_metrica("Continúan", res["continuan"]),
        _fila_metrica("Nuevas (no estaban en origen)", res["nuevas"]),
    ]
    if reporte["completo"]:
        filas += [
            _fila_metrica("Pagaron", res["pagaron"]),
            _fila_metrica("Retiradas sin pago", res["retiradas_sin_pago"]),
            _fila_metrica("Total que no pasan", res["total_no_pasan"]),
        ]
    else:
        filas.append(_fila_metrica("Pendientes (faltan rutas por cerrar)", res["pendientes"]))
    return pd.DataFrame(filas)


def mora3(reporte: dict) -> pd.DataFrame:
    m3 = reporte["mora3"]
    filas = [
        _fila_metrica("Total Mora 3 en origen", m3["total"]),
        _fila_metrica("MORA 3 – CONTINÚA", m3["continuan"]),
        _fila_metrica("Nuevas que entran en Mora 3", m3["nuevas"]),
    ]
    if reporte["completo"]:
        filas += [
            _fila_metrica("MORA 3 – RETIRADA POR PAGO", m3["retiradas_por_pago"]),
            _fila_metrica("MORA 3 – SALIDA DE ASIGNACIÓN", m3["salida_de_asignacion"]),
        ]
    else:
        filas.append(_fila_metrica("MORA 3 – PENDIENTE", m3["pendientes"]))
    return pd.DataFrame(filas)


def temporalidad(reporte: dict) -> pd.DataFrame | None:
    filas = reporte["retiradas_por_temporalidad"]
    if filas is None:
        return None
    return pd.DataFrame(
        [
            {
                "Temporalidad": f["temporalidad"],
                "Retiradas": f["cuentas"],
                "% de retiradas": f["pct_de_retiradas"],
                "Saldo": f["saldo"],
                "Total en origen": f["total_temporalidad"],
                "% de esa temporalidad": f["pct_de_temporalidad"],
            }
            for f in filas
        ]
    )


def monetario(reporte: dict) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Concepto": f["concepto"],
                "Cuentas": f["cuentas"],
                "Saldo": f["saldo"],
                "Saldo tomado de": f"Campaña {f['base_saldo']}",
            }
            for f in reporte["analisis_monetario"]
        ]
    )


def agrupado(reporte: dict, clave: str, etiqueta: str) -> pd.DataFrame | None:
    filas = reporte.get(clave)
    if filas is None:
        return None
    completo = reporte["completo"]
    return pd.DataFrame(
        [
            {
                etiqueta: "(sin dato)" if f["grupo"] is None else f["grupo"],
                "Total": f["total"],
                "Saldo total": f["saldo_total"],
                "Continúan": f["continuan"],
                "% cont.": f["pct_continuan"],
                "Nuevas": f["nuevas"],
                ("Pagaron" if completo else "Pendientes"): f["pagaron"] if completo else f["pendientes"],
                "Retiradas s/pago": f["retiradas"],
                "Saldo retiradas": f["saldo_retiradas"],
                "Mora 3": f["mora3_total"],
                "M3 continúan": f["mora3_continuan"],
                "M3 pago": f["mora3_pago"],
                "M3 salida": f["mora3_salida"],
                "Dif.": f["validacion"],
            }
            for f in filas
        ]
    )


def ranking(filas: list[dict], etiqueta: str) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "#": f["posicion"],
                etiqueta: "(sin dato)" if f[etiqueta.lower()] is None else f[etiqueta.lower()],
                "Cuentas": f["cuentas"],
                "Saldo": f["saldo"],
                "Total": f["total"],
                "%": f["pct"],
            }
            for f in filas
        ]
    )


def detalle_retiradas(reporte: dict) -> pd.DataFrame | None:
    filas = reporte["detalle_retiradas"]
    if filas is None:
        return None
    return pd.DataFrame(
        [
            {
                "NoDama": f["nodama"],
                "División": f["division"],
                "Zona": f["zona"],
                "Periodo": f["periodo"],
                "Saldo": f["saldo"],
                "Morosidad": f["morosidad"],
                "¿Mora 3?": "Sí" if f["es_mora3"] else "No",
            }
            for f in filas
        ]
    )


def detalle_pago_parcial(reporte: dict) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "NoDama": f["nodama"],
                "División": f["division"],
                "Zona": f["zona"],
                "Morosidad origen": f["morosidad_origen"],
                "Saldo origen": f["saldo_origen"],
                "Pago": f["pago"],
                "Morosidad actual": f["morosidad_actual"],
                "Saldo actual": f["saldo_actual"],
            }
            for f in reporte["detalle_pago_parcial"]
        ]
    )


def advertencias(reporte: dict) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"Tipo": a["tipo"], "Mensaje": a["mensaje"], "Detalle": str(a.get("detalle") or "")}
            for a in reporte["advertencias"]
        ]
    )


def formato(df: pd.DataFrame) -> dict:
    """Configuración de columnas para st.dataframe: moneda y porcentaje."""
    import streamlit as st

    config: dict = {}
    for columna in df.columns:
        nombre = str(columna)
        if nombre.startswith("%") or nombre.startswith("% "):
            config[columna] = st.column_config.NumberColumn(nombre, format=PORCENTAJE)
        elif nombre.startswith("Saldo") or nombre in {"Pago", "Monto abonado"}:
            config[columna] = st.column_config.NumberColumn(nombre, format=MONEDA)
    return config
