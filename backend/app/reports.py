"""Construccion de los reportes (secciones 5 a 8 de la especificacion).

Todo el calculo se hace al vuelo a partir de los registros guardados; no hay
cache. El Reporte por Ruta y el Reporte General comparten esta misma logica y
solo difieren en el alcance del universo y en si la comparacion ya es
'completa' (lo que decide si lo que no aparece se resuelve o queda PENDIENTE).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .domain import (
    CONTINUA,
    MORA_3,
    NUEVA,
    PAGO,
    PENDIENTE,
    SIN_PAGO,
    TEMPORALIDADES,
    Advertencia,
    Cuenta,
    dinero,
    pct,
    resolver_estatus,
)

ETIQUETA_PARCIAL = "RESULTADOS PARCIALES — en curso"
ETIQUETA_CERRADA = "CAMPAÑA CERRADA"
SIN_CATALOGO = "(sin catálogo)"


def _suma(cuentas: Iterable[Cuenta]) -> float:
    return dinero(sum(c.saldo for c in cuentas))


def _metrica(cuentas: Sequence[Cuenta], universo: int) -> dict:
    return {
        "cuentas": len(cuentas),
        "saldo": _suma(cuentas),
        "pct": pct(len(cuentas), universo),
    }


@dataclass
class Analisis:
    """Clasificacion de un universo de origen contra los datos actuales."""

    universo: dict[str, Cuenta]
    presentes: dict[str, Cuenta]
    completo: bool
    estatus: dict[str, str] = field(default_factory=dict)
    continuan: list[Cuenta] = field(default_factory=list)
    pagaron: list[Cuenta] = field(default_factory=list)
    retiradas: list[Cuenta] = field(default_factory=list)
    pendientes: list[Cuenta] = field(default_factory=list)
    nuevas: list[Cuenta] = field(default_factory=list)
    pago_parcial: list[Cuenta] = field(default_factory=list)
    advertencias: list[Advertencia] = field(default_factory=list)


def construir_analisis(
    universo: dict[str, Cuenta],
    presentes: dict[str, Cuenta],
    origen_todos: set[str],
    completo: bool,
    etiqueta_universo: str = "",
) -> Analisis:
    """Clasifica cada cuenta del universo y detecta las cuentas nuevas.

    `origen_todos` son TODOS los NoDama de la campania de origen (no solo los
    del universo): una cuenta es NUEVA solo si no existe en ningun registro de
    la campania de origen (seccion 5).
    """
    a = Analisis(universo=universo, presentes=presentes, completo=completo)

    for nodama, cuenta in universo.items():
        estatus = resolver_estatus(nodama, cuenta, presentes, completo)
        a.estatus[nodama] = estatus
        if estatus == CONTINUA:
            a.continuan.append(cuenta)
            # Pago parcial: abono en la campania de origen que no liquido el
            # saldo, por eso la cuenta sigue en cobranza.
            if cuenta.tiene_pago:
                a.pago_parcial.append(cuenta)
        elif estatus == PAGO:
            a.pagaron.append(cuenta)
        elif estatus == SIN_PAGO:
            a.retiradas.append(cuenta)
        else:
            a.pendientes.append(cuenta)

    ajenas: list[Cuenta] = []
    for nodama, cuenta in presentes.items():
        if nodama in universo:
            continue
        if nodama in origen_todos:
            # Existe en origen pero en otro tramo del universo (p. ej. la
            # cuenta cambio de ruta). No es NUEVA y no se puede contar aqui.
            ajenas.append(cuenta)
        else:
            a.nuevas.append(cuenta)

    if ajenas:
        a.advertencias.append(
            Advertencia(
                tipo="cuenta_de_otra_ruta",
                mensaje=(
                    f"{len(ajenas)} cuenta(s) del archivo actual{(' de ' + etiqueta_universo) if etiqueta_universo else ''} "
                    "ya existian en la campania de origen pero asignadas a otra ruta. No se cuentan como "
                    "NUEVAS ni dentro de este universo; se resolveran en el reporte de su ruta de origen."
                ),
                detalle={"cuentas": sorted(c.nodama for c in ajenas)[:100], "total": len(ajenas)},
            )
        )

    return a


# --- Secciones --------------------------------------------------------------


def _seccion_resumen(a: Analisis) -> dict:
    total = len(a.universo)
    saldo_total = _suma(a.universo.values())
    resumen = {
        "total": {"cuentas": total, "saldo": saldo_total, "pct": 100.0 if total else 0.0},
        "continuan": _metrica(a.continuan, total),
        "nuevas": {
            "cuentas": len(a.nuevas),
            "saldo": _suma(a.nuevas),
            "pct": pct(len(a.nuevas), total),
        },
        "pagaron": _metrica(a.pagaron, total) if a.completo else None,
        "retiradas_sin_pago": _metrica(a.retiradas, total) if a.completo else None,
        "pendientes": None if a.completo else _metrica(a.pendientes, total),
        "total_no_pasan": (
            _metrica(a.pagaron + a.retiradas, total) if a.completo else None
        ),
    }
    if a.completo:
        diferencia = total - (len(a.continuan) + len(a.pagaron) + len(a.retiradas))
        formula = "Total = Continúan + Pagaron + Retiradas sin pago"
    else:
        diferencia = total - (len(a.continuan) + len(a.pendientes))
        formula = "Total = Continúan + Pendientes (campaña en curso)"
    resumen["validacion"] = {"formula": formula, "diferencia": diferencia, "ok": diferencia == 0}
    return resumen


def _seccion_temporalidad(a: Analisis) -> list[dict] | None:
    """Retiradas sin pago por temporalidad (seccion 7)."""
    if not a.completo:
        return None
    total_retiradas = len(a.retiradas)
    catalogo = list(TEMPORALIDADES)
    extras = sorted(
        {c.morosidad for c in a.universo.values() if c.morosidad and c.morosidad not in TEMPORALIDADES}
    )
    filas: list[dict] = []
    for temporalidad in catalogo + ([SIN_CATALOGO] if extras else []):
        if temporalidad == SIN_CATALOGO:
            en_universo = [c for c in a.universo.values() if c.morosidad in extras or not c.morosidad]
            retiradas = [c for c in a.retiradas if c.morosidad in extras or not c.morosidad]
        else:
            en_universo = [c for c in a.universo.values() if c.morosidad == temporalidad]
            retiradas = [c for c in a.retiradas if c.morosidad == temporalidad]
        filas.append(
            {
                "temporalidad": temporalidad,
                "cuentas": len(retiradas),
                "saldo": _suma(retiradas),
                "pct_de_retiradas": pct(len(retiradas), total_retiradas),
                "total_temporalidad": len(en_universo),
                "saldo_temporalidad": _suma(en_universo),
                "pct_de_temporalidad": pct(len(retiradas), len(en_universo)),
            }
        )
    return filas


def _seccion_pago_parcial(a: Analisis) -> dict:
    cuentas = a.pago_parcial
    return {
        "cuentas": len(cuentas),
        "pct_de_continuan": pct(len(cuentas), len(a.continuan)),
        "saldo_origen": _suma(cuentas),
        "pago": dinero(sum(c.pago_total for c in cuentas)),
        "saldo_actual": dinero(sum(a.presentes[c.nodama].saldo for c in cuentas if c.nodama in a.presentes)),
    }


def _detalle_pago_parcial(a: Analisis) -> list[dict]:
    filas = []
    for c in sorted(a.pago_parcial, key=lambda c: -c.saldo):
        actual = a.presentes.get(c.nodama)
        filas.append(
            {
                "nodama": c.nodama,
                "division": c.division,
                "zona": c.zona,
                "morosidad_origen": c.morosidad,
                "saldo_origen": c.saldo,
                "pago": c.pago_total,
                "morosidad_actual": actual.morosidad if actual else "",
                "saldo_actual": actual.saldo if actual else 0.0,
            }
        )
    return filas


def _detalle_retiradas(a: Analisis) -> list[dict] | None:
    if not a.completo:
        return None
    return [
        {
            "nodama": c.nodama,
            "division": c.division,
            "zona": c.zona,
            "periodo": c.periodo,
            "saldo": c.saldo,
            "morosidad": c.morosidad,
            "es_mora3": c.es_mora3,
        }
        for c in sorted(a.retiradas, key=lambda c: -c.saldo)
    ]


def _seccion_mora3(a: Analisis) -> dict:
    """Tratamiento especial Mora 3 (seccion 6), reportado aparte."""
    universo = [c for c in a.universo.values() if c.es_mora3]
    continuan = [c for c in a.continuan if c.es_mora3]
    pagaron = [c for c in a.pagaron if c.es_mora3]
    retiradas = [c for c in a.retiradas if c.es_mora3]
    pendientes = [c for c in a.pendientes if c.es_mora3]
    nuevas = [c for c in a.nuevas if c.es_mora3]
    total = len(universo)

    bloque = {
        "total": {"cuentas": total, "saldo": _suma(universo), "pct": 100.0 if total else 0.0},
        "continuan": _metrica(continuan, total),
        "nuevas": {"cuentas": len(nuevas), "saldo": _suma(nuevas), "pct": pct(len(nuevas), total)},
        "retiradas_por_pago": _metrica(pagaron, total) if a.completo else None,
        "salida_de_asignacion": _metrica(retiradas, total) if a.completo else None,
        "pendientes": None if a.completo else _metrica(pendientes, total),
        "pct_recuperacion": pct(len(pagaron), total) if a.completo else None,
    }
    if a.completo:
        diferencia = total - (len(continuan) + len(pagaron) + len(retiradas))
        formula = "Total Mora 3 = Continúan + Retiradas por pago + Salida de asignación"
    else:
        diferencia = total - (len(continuan) + len(pendientes))
        formula = "Total Mora 3 = Continúan + Pendientes (campaña en curso)"
    bloque["validacion"] = {"formula": formula, "diferencia": diferencia, "ok": diferencia == 0}
    return bloque


def _seccion_monetaria(a: Analisis) -> list[dict]:
    def fila(concepto: str, cuentas: Sequence[Cuenta], base: str) -> dict:
        return {
            "concepto": concepto,
            "cuentas": len(cuentas),
            "saldo": _suma(cuentas),
            "base_saldo": base,
        }

    filas = [
        fila("Continúan", a.continuan, "origen"),
        fila("Nuevas", a.nuevas, "actual"),
    ]
    if a.completo:
        filas += [
            fila("Pagaron", a.pagaron, "origen"),
            fila("Retiradas sin pago", a.retiradas, "origen"),
            fila("Mora 3 retiradas por pago", [c for c in a.pagaron if c.es_mora3], "origen"),
            fila("Mora 3 salida de asignación", [c for c in a.retiradas if c.es_mora3], "origen"),
        ]
    else:
        filas.append(fila("Pendientes", a.pendientes, "origen"))
    filas.append(fila("Pago parcial (dentro de Continúan)", a.pago_parcial, "origen"))
    return filas


def _agrupar(a: Analisis, llave) -> list[dict]:
    """Desglose por zona o por ruta con las mismas columnas del resumen."""
    grupos: dict[object, dict[str, list[Cuenta]]] = {}

    def bucket(valor) -> dict[str, list[Cuenta]]:
        return grupos.setdefault(
            valor,
            {"universo": [], "continuan": [], "pagaron": [], "retiradas": [], "pendientes": [], "nuevas": []},
        )

    for c in a.universo.values():
        bucket(llave(c))["universo"].append(c)
    for nombre, lista in (
        ("continuan", a.continuan),
        ("pagaron", a.pagaron),
        ("retiradas", a.retiradas),
        ("pendientes", a.pendientes),
    ):
        for c in lista:
            bucket(llave(c))[nombre].append(c)
    for c in a.nuevas:
        bucket(llave(c))["nuevas"].append(c)

    filas = []
    for valor in sorted(grupos, key=lambda v: (v is None, v)):
        g = grupos[valor]
        total = len(g["universo"])
        m3 = {k: [c for c in v if c.es_mora3] for k, v in g.items()}
        filas.append(
            {
                "grupo": valor,
                "total": total,
                "saldo_total": _suma(g["universo"]),
                "continuan": len(g["continuan"]),
                "saldo_continuan": _suma(g["continuan"]),
                "nuevas": len(g["nuevas"]),
                "saldo_nuevas": _suma(g["nuevas"]),
                "pagaron": len(g["pagaron"]) if a.completo else None,
                "saldo_pagaron": _suma(g["pagaron"]) if a.completo else None,
                "retiradas": len(g["retiradas"]) if a.completo else None,
                "saldo_retiradas": _suma(g["retiradas"]) if a.completo else None,
                "pendientes": None if a.completo else len(g["pendientes"]),
                "pct_continuan": pct(len(g["continuan"]), total),
                "mora3_total": len(m3["universo"]),
                "mora3_continuan": len(m3["continuan"]),
                "mora3_nuevas": len(m3["nuevas"]),
                "mora3_pago": len(m3["pagaron"]) if a.completo else None,
                "mora3_salida": len(m3["retiradas"]) if a.completo else None,
                "validacion": (
                    total - (len(g["continuan"]) + len(g["pagaron"]) + len(g["retiradas"]))
                    if a.completo
                    else total - (len(g["continuan"]) + len(g["pendientes"]))
                ),
            }
        )
    return filas


def _top_con_empates(filas: list[dict], campo: str, etiqueta: str, limite: int = 10) -> list[dict]:
    """Top N incluyendo TODAS las posiciones empatadas en el corte."""
    ordenadas = sorted(filas, key=lambda f: (-(f[campo] or 0), (f["grupo"] is None, f["grupo"])))
    if len(ordenadas) > limite:
        corte = ordenadas[limite - 1][campo] or 0
        ordenadas = [f for f in ordenadas if (f[campo] or 0) >= corte]
    salida, posicion, anterior = [], 0, object()
    for i, f in enumerate(ordenadas):
        valor = f[campo] or 0
        if valor != anterior:
            posicion = i + 1
            anterior = valor
        salida.append(
            {
                "posicion": posicion,
                etiqueta: f["grupo"],
                "cuentas": valor,
                "saldo": f.get("saldo_" + campo) or 0.0,
                "total": f["total"],
                "pct": pct(valor, f["total"]),
            }
        )
    return salida


def construir_reporte(
    *,
    tipo: str,
    analisis: Analisis,
    campania_origen: str,
    campania_actual: str,
    ruta: int | None = None,
    progreso: dict | None = None,
    advertencias: Sequence[Advertencia] = (),
) -> dict:
    """Arma el diccionario completo del reporte (mismo shape para API, UI y Excel)."""
    a = analisis
    reporte: dict = {
        "tipo": tipo,
        "ruta": ruta,
        "campania_origen": campania_origen,
        "campania_actual": campania_actual,
        "completo": a.completo,
        "estado": ETIQUETA_CERRADA if a.completo else ETIQUETA_PARCIAL,
        "progreso": progreso,
        "resumen": _seccion_resumen(a),
        "retiradas_por_temporalidad": _seccion_temporalidad(a),
        "pago_parcial": _seccion_pago_parcial(a),
        "mora3": _seccion_mora3(a),
        "analisis_monetario": _seccion_monetaria(a),
        "por_zona": _agrupar(a, lambda c: c.zona),
        "detalle_retiradas": _detalle_retiradas(a),
        "detalle_pago_parcial": _detalle_pago_parcial(a),
        "advertencias": [w.como_dict() for w in list(advertencias) + a.advertencias],
    }

    if tipo == "GENERAL":
        por_ruta = _agrupar(a, lambda c: c.ruta)
        reporte["por_ruta"] = por_ruta
        reporte["rankings"] = (
            {
                "top_rutas_recuperacion": _top_con_empates(por_ruta, "pagaron", "ruta"),
                "top_zonas_salida_sin_pago": _top_con_empates(reporte["por_zona"], "retiradas", "zona"),
            }
            if a.completo
            else None
        )
    return reporte


__all__ = [
    "Analisis",
    "construir_analisis",
    "construir_reporte",
    "ETIQUETA_CERRADA",
    "ETIQUETA_PARCIAL",
    "CONTINUA",
    "PAGO",
    "SIN_PAGO",
    "PENDIENTE",
    "NUEVA",
    "MORA_3",
]
