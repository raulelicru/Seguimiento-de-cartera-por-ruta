"""Regla de deduplicacion y de estatus (secciones 4 y 5)."""
from __future__ import annotations

from backend.app.domain import CONTINUA, PAGO, PENDIENTE, SIN_PAGO, deduplicar, resolver_estatus


def registro(nodama, periodo, saldo, morosidad="IM", pago=0.0, fila=1, ruta=1, zona=10):
    return {
        "nodama": nodama,
        "ruta": ruta,
        "division": "PAVORREAL",
        "zona": zona,
        "periodo": periodo,
        "saldo": saldo,
        "morosidad": morosidad,
        "pago": pago,
        "fila": fila,
    }


def test_toma_datos_del_periodo_mas_reciente():
    cuentas, _ = deduplicar(
        [
            registro("1", "2026,12", 900, "IM", fila=1),
            registro("1", "2026,14", 400, "Mora 2", fila=2),
            registro("1", "2026,13", 700, "Mora 1", fila=3),
        ]
    )
    cuenta = cuentas["1"]
    assert (cuenta.periodo, cuenta.saldo, cuenta.morosidad) == ("2026,14", 400.0, "Mora 2")
    assert cuenta.registros == 3


def test_evidencia_de_pago_revisa_todos_los_registros():
    cuentas, _ = deduplicar(
        [registro("1", "2026,12", 900, pago=300, fila=1), registro("1", "2026,14", 600, pago=0, fila=2)]
    )
    assert cuentas["1"].tiene_pago is True
    assert cuentas["1"].pago_total == 300


def test_duplicado_del_mismo_periodo_con_datos_distintos_genera_advertencia():
    cuentas, advertencias = deduplicar(
        [registro("1", "2026,14", 500, pago=100, fila=2), registro("1", "2026,14", 500, pago=250, fila=3)]
    )
    assert len(advertencias) == 1
    assert advertencias[0].tipo == "duplicado_conflictivo"
    assert advertencias[0].detalle["pagos"] == [100.0, 250.0]
    assert cuentas["1"].pago_total == 350  # se conserva toda la evidencia


def test_duplicado_identico_no_genera_advertencia():
    _, advertencias = deduplicar([registro("1", "2026,14", 500, fila=2), registro("1", "2026,14", 500, fila=3)])
    assert advertencias == []


def test_ignora_registros_sin_identificador():
    cuentas, _ = deduplicar([registro("", "2026,14", 100), registro("1", "2026,14", 100)])
    assert list(cuentas) == ["1"]


def test_resolucion_de_estatus():
    cuentas, _ = deduplicar([registro("1", "2026,13", 100, pago=50), registro("2", "2026,13", 100)])
    presentes = {}
    assert resolver_estatus("1", cuentas["1"], {"1": cuentas["1"]}, completo=True) == CONTINUA
    assert resolver_estatus("1", cuentas["1"], presentes, completo=True) == PAGO
    assert resolver_estatus("2", cuentas["2"], presentes, completo=True) == SIN_PAGO
    assert resolver_estatus("2", cuentas["2"], presentes, completo=False) == PENDIENTE
