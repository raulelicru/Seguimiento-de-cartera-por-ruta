"""Capa de presentación de Streamlit: tablas y gráficas."""
from __future__ import annotations

import pytest

from backend.app.domain import deduplicar
from backend.app.reports import construir_analisis, construir_reporte
from streamlit_ui import graficas, tablas


def reg(nodama, saldo=1000.0, morosidad="IM", pago=0.0, zona=10, ruta=1, periodo="2026,13"):
    return {
        "nodama": nodama, "ruta": ruta, "division": "PAVORREAL", "zona": zona, "periodo": periodo,
        "saldo": saldo, "morosidad": morosidad, "pago": pago, "fila": 1,
    }


def construir(completo: bool, tipo: str = "GENERAL") -> dict:
    origen = [
        reg("A1"), reg("A2", pago=500), reg("A3", morosidad="Mora 1", zona=20),
        reg("A4", morosidad="Mora 3"), reg("B1", ruta=2, zona=30),
    ]
    actual = [reg("A1", periodo="2026,14"), reg("N1", periodo="2026,14")]
    universo, _ = deduplicar(origen)
    presentes, _ = deduplicar(actual)
    analisis = construir_analisis(universo, presentes, set(universo), completo=completo)
    return construir_reporte(
        tipo=tipo,
        analisis=analisis,
        campania_origen="2026,13",
        campania_actual="2026,14",
        ruta=1 if tipo == "RUTA" else None,
        progreso={"total_rutas": 2, "cerradas": 2 if completo else 1, "rutas_faltantes": [] if completo else [2],
                  "rutas_cerradas": [1, 2] if completo else [1]},
    )


def test_resumen_muestra_pagaron_solo_cuando_esta_completo():
    conceptos = list(tablas.resumen(construir(True))["Concepto"])
    assert "Pagaron" in conceptos and "Retiradas sin pago" in conceptos
    assert not any("Pendientes" in c for c in conceptos)

    conceptos_parcial = list(tablas.resumen(construir(False))["Concepto"])
    assert "Pagaron" not in conceptos_parcial
    assert any("Pendientes" in c for c in conceptos_parcial)


def test_temporalidad_bloqueada_devuelve_none():
    assert tablas.temporalidad(construir(False)) is None
    df = tablas.temporalidad(construir(True))
    assert list(df["Temporalidad"]) == ["IM", "MNI", "Mora 1", "Mora 2", "Mora 3"]


def test_mora3_usa_las_etiquetas_de_la_especificacion():
    conceptos = list(tablas.mora3(construir(True))["Concepto"])
    assert "MORA 3 – RETIRADA POR PAGO" in conceptos
    assert "MORA 3 – SALIDA DE ASIGNACIÓN" in conceptos
    assert "MORA 3 – PENDIENTE" in list(tablas.mora3(construir(False))["Concepto"])


def test_por_ruta_solo_existe_en_el_reporte_general():
    assert tablas.agrupado(construir(True, "RUTA"), "por_ruta", "Ruta") is None
    assert tablas.agrupado(construir(True), "por_ruta", "Ruta") is not None


def test_ranking_traduce_las_columnas():
    reporte = construir(True)
    df = tablas.ranking(reporte["rankings"]["top_rutas_recuperacion"], "Ruta")
    assert list(df.columns) == ["#", "Ruta", "Cuentas", "Saldo", "Total", "%"]


def test_detalle_retiradas_bloqueado_devuelve_none():
    assert tablas.detalle_retiradas(construir(False)) is None
    assert not tablas.detalle_retiradas(construir(True)).empty


def test_grafica_de_temporalidad_conserva_el_orden_del_catalogo():
    filas = [
        {"temporalidad": t, "cuentas": c, "saldo": 100.0 * c, "pct_de_temporalidad": 10.0}
        for t, c in zip(graficas.ORDEN_TEMPORALIDAD, [5, 3, 1, 2, 4])
    ]
    grafica = graficas.retiradas_por_temporalidad(filas)
    datos = grafica.to_dict()["datasets"]
    valores = next(iter(datos.values()))
    assert [f["categoria"] for f in valores] == list(graficas.ORDEN_TEMPORALIDAD)


def test_graficas_devuelven_none_cuando_no_hay_nada_que_mostrar():
    vacias = [
        {"temporalidad": t, "cuentas": 0, "saldo": 0.0, "pct_de_temporalidad": 0.0}
        for t in graficas.ORDEN_TEMPORALIDAD
    ]
    assert graficas.retiradas_por_temporalidad(vacias) is None
    assert graficas.top_rutas_recuperacion([]) is None


def test_formato_marca_moneda_y_porcentaje():
    df = tablas.resumen(construir(True))
    config = tablas.formato(df)
    assert "Saldo" in config and "% del total" in config
    assert "Cuentas" not in config
