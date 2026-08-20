"""Estructura y aritmetica del Reporte por Ruta (secciones 6 y 7)."""
from __future__ import annotations

import pytest

from backend.app.domain import deduplicar
from backend.app.reports import construir_analisis, construir_reporte


def reg(nodama, saldo=1000.0, morosidad="IM", pago=0.0, zona=10, ruta=1, periodo="2026,13"):
    return {
        "nodama": nodama,
        "ruta": ruta,
        "division": "PAVORREAL",
        "zona": zona,
        "periodo": periodo,
        "saldo": saldo,
        "morosidad": morosidad,
        "pago": pago,
        "fila": 1,
    }


ORIGEN = [
    reg("A1", saldo=1000),                               # continúa
    reg("A2", saldo=2000, pago=2000),                    # pagó
    reg("A3", saldo=3000, morosidad="Mora 1"),           # retirada sin pago
    reg("A4", saldo=4000, morosidad="Mora 3"),           # Mora 3 continúa
    reg("A5", saldo=5000, morosidad="Mora 3", pago=5000),  # Mora 3 retirada por pago
    reg("A6", saldo=6000, morosidad="Mora 3", zona=20),  # Mora 3 salida de asignación
    reg("A7", saldo=7000, pago=1500),                    # continúa con pago parcial
    reg("A8", saldo=800, morosidad="MNI", zona=20),      # retirada sin pago
]

ACTUAL = [
    reg("A1", saldo=900, periodo="2026,14"),
    reg("A4", saldo=3800, morosidad="Mora 3", periodo="2026,14"),
    reg("A7", saldo=5500, morosidad="Mora 1", periodo="2026,14"),
    reg("N1", saldo=1200, periodo="2026,14", zona=20),                      # nueva
    reg("N2", saldo=2500, morosidad="Mora 3", periodo="2026,14"),           # nueva en Mora 3
]


@pytest.fixture()
def reporte():
    universo, _ = deduplicar(ORIGEN)
    presentes, _ = deduplicar(ACTUAL)
    analisis = construir_analisis(universo, presentes, set(universo), completo=True, etiqueta_universo="ruta 1")
    return construir_reporte(
        tipo="RUTA",
        analisis=analisis,
        campania_origen="2026,13",
        campania_actual="2026,14",
        ruta=1,
        progreso={"total_rutas": 1, "cerradas": 1, "rutas_faltantes": [], "rutas_cerradas": [1]},
    )


def test_resumen_general_y_validacion_en_cero(reporte):
    res = reporte["resumen"]
    assert res["total"]["cuentas"] == 8
    assert res["continuan"]["cuentas"] == 3          # A1, A4, A7
    assert res["pagaron"]["cuentas"] == 2            # A2, A5
    assert res["retiradas_sin_pago"]["cuentas"] == 3  # A3, A6, A8
    assert res["nuevas"]["cuentas"] == 2             # N1, N2
    assert res["total_no_pasan"]["cuentas"] == 5
    assert res["validacion"]["diferencia"] == 0
    assert res["validacion"]["ok"] is True
    assert reporte["completo"] is True
    assert reporte["estado"] == "CAMPAÑA CERRADA"


def test_el_reporte_por_ruta_nunca_tiene_pendientes(reporte):
    assert reporte["resumen"]["pendientes"] is None
    assert reporte["mora3"]["pendientes"] is None


def test_retiradas_por_temporalidad(reporte):
    filas = {f["temporalidad"]: f for f in reporte["retiradas_por_temporalidad"]}
    assert set(filas) == {"IM", "MNI", "Mora 1", "Mora 2", "Mora 3"}
    assert filas["Mora 1"]["cuentas"] == 1
    assert filas["Mora 1"]["pct_de_retiradas"] == pytest.approx(33.33, abs=0.01)
    assert filas["Mora 1"]["total_temporalidad"] == 1
    assert filas["Mora 1"]["pct_de_temporalidad"] == 100.0
    assert filas["Mora 2"]["cuentas"] == 0            # las secciones vacias se muestran igual
    assert filas["MNI"]["saldo"] == 800
    assert filas["Mora 3"]["cuentas"] == 1            # A6


def test_pago_parcial_dentro_de_continuan(reporte):
    pp = reporte["pago_parcial"]
    assert pp["cuentas"] == 1                         # A7: abono que no liquido
    assert pp["pct_de_continuan"] == pytest.approx(33.33, abs=0.01)
    assert pp["pago"] == 1500
    assert pp["saldo_origen"] == 7000
    assert pp["saldo_actual"] == 5500
    detalle = reporte["detalle_pago_parcial"]
    assert detalle[0]["nodama"] == "A7"
    assert detalle[0]["morosidad_origen"] == "IM"
    assert detalle[0]["morosidad_actual"] == "Mora 1"


def test_resumen_mora3_se_reporta_aparte_y_cuadra(reporte):
    m3 = reporte["mora3"]
    assert m3["total"]["cuentas"] == 3                # A4, A5, A6
    assert m3["continuan"]["cuentas"] == 1
    assert m3["retiradas_por_pago"]["cuentas"] == 1
    assert m3["salida_de_asignacion"]["cuentas"] == 1
    assert m3["nuevas"]["cuentas"] == 1               # N2 entra ya en Mora 3
    assert m3["validacion"]["diferencia"] == 0
    assert m3["pct_recuperacion"] == pytest.approx(33.33, abs=0.01)


def test_analisis_monetario(reporte):
    montos = {f["concepto"]: f for f in reporte["analisis_monetario"]}
    assert montos["Continúan"]["saldo"] == 12000      # 1000 + 4000 + 7000 (saldo de origen)
    assert montos["Nuevas"]["saldo"] == 3700          # saldo de la campaña actual
    assert montos["Pagaron"]["saldo"] == 7000
    assert montos["Retiradas sin pago"]["saldo"] == 9800
    assert montos["Mora 3 retiradas por pago"]["saldo"] == 5000
    assert montos["Mora 3 salida de asignación"]["saldo"] == 6000


def test_desglose_por_zona(reporte):
    zonas = {f["grupo"]: f for f in reporte["por_zona"]}
    assert set(zonas) == {10, 20}
    assert zonas[10]["total"] == 6                    # A1..A5 y A7
    assert zonas[10]["continuan"] == 3
    assert zonas[20]["total"] == 2                    # A6 y A8
    assert zonas[20]["retiradas"] == 2                # A6, A8
    assert zonas[20]["nuevas"] == 1                   # N1
    assert all(f["validacion"] == 0 for f in reporte["por_zona"])


def test_detalle_retiradas_ordenado_de_mayor_a_menor_saldo(reporte):
    detalle = reporte["detalle_retiradas"]
    assert [d["nodama"] for d in detalle] == ["A6", "A3", "A8"]
    assert detalle[0]["es_mora3"] is True
    assert sum(d["saldo"] for d in detalle) == 9800


def test_cuenta_de_otra_ruta_no_se_cuenta_como_nueva():
    universo, _ = deduplicar([reg("A1", ruta=1), reg("B1", ruta=2)])
    presentes, _ = deduplicar([reg("B1", ruta=1, periodo="2026,14")])
    analisis = construir_analisis(
        {k: c for k, c in universo.items() if c.ruta == 1}, presentes, set(universo), completo=True
    )
    reporte = construir_reporte(
        tipo="RUTA", analisis=analisis, campania_origen="o", campania_actual="a", ruta=1
    )
    assert reporte["resumen"]["nuevas"]["cuentas"] == 0
    assert any(a["tipo"] == "cuenta_de_otra_ruta" for a in reporte["advertencias"])


def test_secciones_vacias_se_muestran_en_cero():
    universo, _ = deduplicar([reg("A1")])
    presentes, _ = deduplicar([reg("A1", periodo="2026,14")])
    analisis = construir_analisis(universo, presentes, set(universo), completo=True)
    reporte = construir_reporte(tipo="RUTA", analisis=analisis, campania_origen="o", campania_actual="a", ruta=1)
    assert reporte["pago_parcial"]["cuentas"] == 0
    assert reporte["detalle_retiradas"] == []
    assert reporte["mora3"]["total"]["cuentas"] == 0
    assert len(reporte["retiradas_por_temporalidad"]) == 5
