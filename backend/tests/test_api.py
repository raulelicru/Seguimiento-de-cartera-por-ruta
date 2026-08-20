"""Flujo completo por HTTP: carga, rutas, reportes, bloqueo y cierre."""
from __future__ import annotations

from io import BytesIO

import pytest
from openpyxl import load_workbook

from backend.tests.util_excel import construir_excel, cuenta

ORIGEN = [
    cuenta("A1", ruta=1, zona=10, saldo=1000),
    cuenta("A2", ruta=1, zona=10, saldo=500, pago=500),
    cuenta("A3", ruta=1, zona=20, saldo=3000, morosidad="Mora 3"),
    cuenta("B1", ruta=2, zona=30, saldo=700),
    cuenta("B2", ruta=2, zona=30, saldo=900, morosidad="Mora 3", pago=900),
    cuenta("B3", ruta=2, zona=40, saldo=400, morosidad="MNI"),
]
RUTA_1 = [
    cuenta("A1", ruta=1, zona=10, saldo=800, periodo="2026,14"),
    cuenta("N1", ruta=1, zona=10, saldo=1200, periodo="2026,14"),
]
RUTA_2 = [cuenta("B1", ruta=2, zona=30, saldo=650, periodo="2026,14")]


def _subir_origen(cliente, filas=ORIGEN, nombre="2026,13"):
    return cliente.post(
        "/api/campania/origen",
        files={"archivo": ("origen.xlsx", construir_excel(filas), "application/vnd.ms-excel")},
        data={"nombre": nombre},
    )


def _subir_ruta(cliente, filas, nombre="ruta.xlsx"):
    return cliente.post(
        "/api/rutas", files={"archivo": (nombre, construir_excel(filas), "application/vnd.ms-excel")}
    )


@pytest.fixture()
def campania(cliente):
    assert _subir_origen(cliente).status_code == 200
    assert cliente.post("/api/campania/actual", json={"nombre": "2026,14"}).status_code == 200
    return cliente


def test_carga_de_origen_detecta_rutas_y_cuentas(cliente):
    datos = _subir_origen(cliente).json()
    assert datos["total_rutas"] == 2
    assert datos["rutas"] == [1, 2]
    assert datos["cuentas"] == 6
    assert cliente.get("/api/estado").json()["campania_origen"]["nombre"] == "2026,13"


def test_no_se_puede_subir_ruta_sin_campania_actual(cliente):
    _subir_origen(cliente)
    respuesta = _subir_ruta(cliente, RUTA_1)
    assert respuesta.status_code == 409
    assert "campania actual" in respuesta.json()["error"].lower()


def test_reporte_por_ruta_sale_resuelto_el_mismo_dia(campania):
    _subir_ruta(campania, RUTA_1)
    reporte = campania.get("/api/reportes/ruta/1").json()

    assert reporte["completo"] is True
    assert reporte["resumen"]["total"]["cuentas"] == 3
    assert reporte["resumen"]["continuan"]["cuentas"] == 1
    assert reporte["resumen"]["pagaron"]["cuentas"] == 1        # A2 tenia pago
    assert reporte["resumen"]["retiradas_sin_pago"]["cuentas"] == 1  # A3
    assert reporte["resumen"]["nuevas"]["cuentas"] == 1
    assert reporte["resumen"]["validacion"]["diferencia"] == 0
    assert reporte["mora3"]["salida_de_asignacion"]["cuentas"] == 1
    assert reporte["progreso"]["faltan"] == 1


def test_reporte_de_ruta_no_cerrada_avisa(campania):
    _subir_ruta(campania, RUTA_1)
    respuesta = campania.get("/api/reportes/ruta/2")
    assert respuesta.status_code == 409
    assert "todavia no ha cerrado" in respuesta.json()["error"]


def test_general_bloqueado_no_expone_pago_ni_sin_pago(campania):
    _subir_ruta(campania, RUTA_1)
    general = campania.get("/api/reportes/general").json()

    assert general["completo"] is False
    assert general["estado"] == "RESULTADOS PARCIALES — en curso"
    assert general["resumen"]["pagaron"] is None
    assert general["resumen"]["retiradas_sin_pago"] is None
    assert general["retiradas_por_temporalidad"] is None
    assert general["detalle_retiradas"] is None
    assert general["rankings"] is None
    assert general["resumen"]["pendientes"]["cuentas"] == 5   # todo lo que no aparece sigue pendiente
    assert general["resumen"]["continuan"]["cuentas"] == 1
    assert general["progreso"]["rutas_faltantes"] == [2]
    assert general["resumen"]["validacion"]["diferencia"] == 0


def test_general_se_desbloquea_al_cerrar_todas_las_rutas(campania):
    _subir_ruta(campania, RUTA_1)
    _subir_ruta(campania, RUTA_2)
    general = campania.get("/api/reportes/general").json()

    assert general["completo"] is True
    assert general["estado"] == "CAMPAÑA CERRADA"
    assert general["resumen"]["total"]["cuentas"] == 6
    assert general["resumen"]["continuan"]["cuentas"] == 2      # A1, B1
    assert general["resumen"]["pagaron"]["cuentas"] == 2        # A2, B2
    assert general["resumen"]["retiradas_sin_pago"]["cuentas"] == 2  # A3, B3
    assert general["resumen"]["nuevas"]["cuentas"] == 1
    assert general["resumen"]["validacion"]["diferencia"] == 0
    assert general["mora3"]["total"]["cuentas"] == 2
    assert general["mora3"]["retiradas_por_pago"]["cuentas"] == 1
    assert general["mora3"]["salida_de_asignacion"]["cuentas"] == 1
    assert [f["grupo"] for f in general["por_ruta"]] == [1, 2]


def test_rankings_incluyen_todos_los_empates(campania):
    _subir_ruta(campania, RUTA_1)
    _subir_ruta(campania, RUTA_2)
    rankings = campania.get("/api/reportes/general").json()["rankings"]

    top_rutas = rankings["top_rutas_recuperacion"]
    assert [f["ruta"] for f in top_rutas] == [1, 2]
    assert {f["posicion"] for f in top_rutas} == {1}            # empate en la misma posicion
    top_zonas = rankings["top_zonas_salida_sin_pago"]
    assert top_zonas[0]["cuentas"] == 1


def test_volver_a_subir_una_ruta_reemplaza_sus_datos(campania):
    _subir_ruta(campania, RUTA_1)
    assert campania.get("/api/reportes/ruta/1").json()["resumen"]["continuan"]["cuentas"] == 1

    corregido = [cuenta("A1", ruta=1, zona=10, saldo=800, periodo="2026,14"),
                 cuenta("A3", ruta=1, zona=20, saldo=2900, morosidad="Mora 3", periodo="2026,14")]
    respuesta = _subir_ruta(campania, corregido, "ruta1_corregida.xlsx")
    assert respuesta.json()["reemplazo"] is True

    reporte = campania.get("/api/reportes/ruta/1").json()
    assert reporte["resumen"]["continuan"]["cuentas"] == 2
    assert reporte["resumen"]["nuevas"]["cuentas"] == 0
    assert reporte["mora3"]["continuan"]["cuentas"] == 1


def test_archivo_de_ruta_con_dos_rutas_se_rechaza(campania):
    respuesta = _subir_ruta(campania, ORIGEN)
    assert respuesta.status_code == 400
    assert respuesta.json()["detalle"]["rutas"] == [1, 2]


def test_exportacion_a_excel_por_ruta(campania):
    _subir_ruta(campania, RUTA_1)
    respuesta = campania.get("/api/reportes/ruta/1/excel")
    assert respuesta.status_code == 200
    assert "Reporte_Ruta1_2026-13_vs_2026-14.xlsx" in respuesta.headers["content-disposition"]

    libro = load_workbook(BytesIO(respuesta.content))
    assert "Resumen General" in libro.sheetnames
    assert "Detalle Retiradas" in libro.sheetnames
    assert "Por Zona" in libro.sheetnames
    assert "Por Ruta" not in libro.sheetnames          # solo aplica al general


def test_exportacion_general_incluye_rutas_y_rankings(campania):
    _subir_ruta(campania, RUTA_1)
    _subir_ruta(campania, RUTA_2)
    respuesta = campania.get("/api/reportes/general/excel")
    libro = load_workbook(BytesIO(respuesta.content))
    assert {"Por Ruta", "Rankings", "Advertencias"} <= set(libro.sheetnames)
    assert "PARCIAL" not in respuesta.headers["content-disposition"]


def test_exportacion_parcial_se_marca_en_el_nombre(campania):
    _subir_ruta(campania, RUTA_1)
    respuesta = campania.get("/api/reportes/general/excel")
    assert "PARCIAL" in respuesta.headers["content-disposition"]


def test_cierre_de_campania_convierte_lo_actual_en_nuevo_origen(campania):
    _subir_ruta(campania, RUTA_1)
    assert campania.post("/api/campania/cerrar").status_code == 409  # faltan rutas
    _subir_ruta(campania, RUTA_2)

    resultado = campania.post("/api/campania/cerrar").json()
    assert resultado["nueva_campania_origen"] == "2026,14"

    estado = campania.get("/api/estado").json()
    assert estado["campania_origen"]["nombre"] == "2026,14"
    assert estado["campania_actual"] is None
    assert estado["progreso"]["cerradas"] == 0
    assert estado["campania_origen"]["cuentas"] == 3    # A1, N1, B1


def test_auditoria_registra_quien_subio_que(campania):
    _subir_ruta(campania, RUTA_1, "cierre_ruta_1.xlsx")
    bitacora = campania.get("/api/auditoria").json()
    acciones = {(f["accion"], f["usuario"]) for f in bitacora}
    assert ("carga_ruta", "admin") in acciones
    assert ("carga_campania_origen", "admin") in acciones
    assert any("cierre_ruta_1.xlsx" in f["detalle"] for f in bitacora)


def test_control_de_acceso_por_rol(campania):
    campania.post(
        "/api/usuarios",
        json={"usuario": "consulta1", "password": "clave-de-consulta", "rol": "CONSULTA", "nombre": "Solo lectura"},
    )
    campania.post("/api/auth/logout")
    campania.post("/api/auth/login", json={"usuario": "consulta1", "password": "clave-de-consulta"})

    assert _subir_ruta(campania, RUTA_1).status_code == 403
    assert campania.post("/api/campania/cerrar").status_code == 403
    assert campania.get("/api/auditoria").status_code == 403
    assert campania.get("/api/reportes/general").status_code == 200   # leer si puede


def test_sin_sesion_no_hay_datos(cliente):
    cliente.post("/api/auth/logout")
    assert cliente.get("/api/estado").status_code == 401
    assert cliente.get("/api/reportes/general").status_code == 401


def test_cambiar_origen_con_rutas_en_curso_pide_confirmacion(campania):
    _subir_ruta(campania, RUTA_1)
    respuesta = _subir_origen(campania, ORIGEN, "2026,12")
    assert respuesta.status_code == 409
    assert "confirmar el reemplazo" in respuesta.json()["error"]

    forzado = campania.post(
        "/api/campania/origen",
        files={"archivo": ("origen.xlsx", construir_excel(ORIGEN), "application/vnd.ms-excel")},
        data={"nombre": "2026,12", "reemplazar": "true"},
    )
    assert forzado.status_code == 200
    assert campania.get("/api/estado").json()["progreso"]["cerradas"] == 0
