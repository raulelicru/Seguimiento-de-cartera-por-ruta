"""Variaciones reales de los archivos de entrada (seccion 3)."""
from __future__ import annotations

import pytest

from backend.app.excel_in import ArchivoInvalido, leer_excel, validar_archivo_de_una_ruta
from backend.tests.util_excel import ENCABEZADOS_ESTANDAR, construir_excel, cuenta


def test_acepta_alias_dama_y_columna_campania_extra():
    encabezados = ["Campaña", "Dama", "Zona", "RUTA", "Pago", "SaldoDama", "Morosidad", "DIVISION", "AnioCampaniaSaldo"]
    contenido = construir_excel([cuenta("100", pago=50)], encabezados=encabezados)
    leido = leer_excel(contenido, "ruta1.xlsx")

    assert len(leido.registros) == 1
    assert leido.registros[0]["nodama"] == "100"
    assert leido.registros[0]["pago"] == 50
    assert "Campaña" in leido.columnas_ignoradas


def test_ignora_fila_final_vacia_y_filas_sin_cuenta():
    contenido = construir_excel(
        [cuenta("100"), cuenta("101")],
        filas_extra=[[None] * 8, ["", "", "", "", "", "", "", ""]],
    )
    leido = leer_excel(contenido)
    assert len(leido.registros) == 2
    assert leido.filas_ignoradas == 2


def test_rechaza_archivo_sin_columna_pago():
    encabezados = [h for h in ENCABEZADOS_ESTANDAR if h != "Pago"]
    contenido = construir_excel([cuenta("100")], encabezados=encabezados)
    with pytest.raises(ArchivoInvalido) as error:
        leer_excel(contenido, "malo.xlsx")
    assert "Pago" in error.value.mensaje
    assert error.value.detalle["faltantes"] == ["Pago"]


def test_rechaza_encabezados_irreconocibles():
    contenido = construir_excel([], encabezados=["col1", "col2", "col3"])
    with pytest.raises(ArchivoInvalido):
        leer_excel(contenido)


def test_rechaza_archivo_de_ruta_con_mas_de_una_ruta():
    contenido = construir_excel([cuenta("100", ruta=1), cuenta("200", ruta=2)])
    leido = leer_excel(contenido)
    with pytest.raises(ArchivoInvalido) as error:
        validar_archivo_de_una_ruta(leido)
    assert error.value.detalle["rutas"] == [1, 2]


def test_encuentra_encabezado_debajo_de_una_fila_de_titulo():
    contenido = construir_excel([cuenta("100")], titulo="CARTERA RUTA 1 - CIERRE")
    leido = leer_excel(contenido)
    assert len(leido.registros) == 1
    assert leido.registros[0]["fila"] == 3


def test_tolera_saldos_y_pagos_con_formato_de_texto():
    filas = [cuenta("100", saldo="$1,234.50", pago="-"), cuenta("101", saldo="(500)", pago="250.75")]
    leido = leer_excel(construir_excel(filas))
    assert leido.registros[0]["saldo"] == 1234.50
    assert leido.registros[0]["pago"] == 0
    assert leido.registros[1]["saldo"] == -500
    assert leido.registros[1]["pago"] == 250.75


def test_advierte_morosidad_fuera_de_catalogo():
    leido = leer_excel(construir_excel([cuenta("100", morosidad="Castigo")]))
    assert any(a.tipo == "morosidad_desconocida" for a in leido.advertencias)


def test_normaliza_variantes_de_morosidad():
    leido = leer_excel(construir_excel([cuenta("100", morosidad="MORA3"), cuenta("101", morosidad=" mora 1 ")]))
    assert [r["morosidad"] for r in leido.registros] == ["Mora 3", "Mora 1"]
