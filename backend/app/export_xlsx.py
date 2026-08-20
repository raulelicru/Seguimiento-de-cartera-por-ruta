"""Exportacion de los reportes a Excel (seccion 10), una hoja por seccion."""
from __future__ import annotations

import re
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FMT_DINERO = '"$"#,##0.00'
FMT_PCT = '0.00"%"'
FMT_ENTERO = "#,##0"

AZUL = "1F3864"
AZUL_CLARO = "D9E2F3"
GRIS = "F2F2F2"
AMBAR = "FFF2CC"

_borde = Side(style="thin", color="BFBFBF")
BORDE = Border(left=_borde, right=_borde, top=_borde, bottom=_borde)


def _titulo(hoja, fila: int, texto: str, ancho: int = 6) -> int:
    celda = hoja.cell(row=fila, column=1, value=texto)
    celda.font = Font(bold=True, size=12, color="FFFFFF")
    celda.fill = PatternFill("solid", fgColor=AZUL)
    for col in range(2, ancho + 1):
        hoja.cell(row=fila, column=col).fill = PatternFill("solid", fgColor=AZUL)
    return fila + 1


def _encabezados(hoja, fila: int, cabeceras: list[str]) -> int:
    for i, texto in enumerate(cabeceras, start=1):
        celda = hoja.cell(row=fila, column=i, value=texto)
        celda.font = Font(bold=True, color=AZUL)
        celda.fill = PatternFill("solid", fgColor=AZUL_CLARO)
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        celda.border = BORDE
    return fila + 1


def _fila(hoja, fila: int, valores: list, formatos: list[str | None] | None = None, negrita: bool = False) -> int:
    for i, valor in enumerate(valores, start=1):
        celda = hoja.cell(row=fila, column=i, value=valor if valor is not None else "—")
        celda.border = BORDE
        if negrita:
            celda.font = Font(bold=True)
        if formatos and i <= len(formatos) and formatos[i - 1] and isinstance(valor, (int, float)):
            celda.number_format = formatos[i - 1]
    return fila + 1


def _anchos(hoja, anchos: list[int]) -> None:
    for i, ancho in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = ancho


def _m(bloque: dict | None, campo: str = "cuentas"):
    """Lee una metrica que puede venir en None cuando el reporte esta parcial."""
    if not bloque:
        return None
    return bloque.get(campo)


def _hoja_resumen(libro: Workbook, r: dict) -> None:
    hoja = libro.active
    hoja.title = "Resumen General"
    _anchos(hoja, [38, 14, 18, 12, 14, 14])
    fila = 1
    encabezado = f"REPORTE POR RUTA {r['ruta']}" if r["tipo"] == "RUTA" else "REPORTE GENERAL DE CAMPAÑA"
    fila = _titulo(hoja, fila, encabezado)
    for etiqueta, valor in (
        ("Campaña de origen", r["campania_origen"]),
        ("Campaña actual", r["campania_actual"]),
        ("Estado", r["estado"]),
        (
            "Progreso de rutas",
            f"{r['progreso']['cerradas']} de {r['progreso']['total_rutas']} cerradas"
            + (f" — faltan: {', '.join(str(x) for x in r['progreso']['rutas_faltantes'])}"
               if r["progreso"]["rutas_faltantes"] else "")
            if r.get("progreso")
            else "—",
        ),
    ):
        hoja.cell(row=fila, column=1, value=etiqueta).font = Font(bold=True)
        hoja.cell(row=fila, column=2, value=valor)
        fila += 1
    fila += 1

    res = r["resumen"]
    fila = _titulo(hoja, fila, "RESUMEN GENERAL")
    fila = _encabezados(hoja, fila, ["Concepto", "Cuentas", "% del total", "Saldo"])
    conceptos = [
        ("Total campaña de origen", res["total"]),
        ("Continúan", res["continuan"]),
        ("Nuevas (no estaban en origen)", res["nuevas"]),
    ]
    if r["completo"]:
        conceptos += [
            ("Pagaron", res["pagaron"]),
            ("Retiradas sin pago", res["retiradas_sin_pago"]),
            ("Total que no pasan", res["total_no_pasan"]),
        ]
    else:
        conceptos.append(("Pendientes (rutas por cerrar)", res["pendientes"]))
    for etiqueta, bloque in conceptos:
        fila = _fila(
            hoja,
            fila,
            [etiqueta, _m(bloque), _m(bloque, "pct"), _m(bloque, "saldo")],
            [None, FMT_ENTERO, FMT_PCT, FMT_DINERO],
            negrita=etiqueta.startswith("Total"),
        )
    val = res["validacion"]
    celda = hoja.cell(row=fila, column=1, value=f"Validación: {val['formula']} → diferencia = {val['diferencia']}")
    celda.font = Font(bold=True, color="1F7A1F" if val["ok"] else "C00000")
    fila += 2

    fila = _titulo(hoja, fila, "PAGO PARCIAL DENTRO DE CONTINÚAN")
    pp = r["pago_parcial"]
    fila = _encabezados(hoja, fila, ["Cuentas", "% sobre Continúan", "Saldo origen", "Monto pagado", "Saldo actual"])
    fila = _fila(
        hoja,
        fila,
        [pp["cuentas"], pp["pct_de_continuan"], pp["saldo_origen"], pp["pago"], pp["saldo_actual"]],
        [FMT_ENTERO, FMT_PCT, FMT_DINERO, FMT_DINERO, FMT_DINERO],
    )
    fila += 1

    fila = _titulo(hoja, fila, "RESUMEN MORA 3 (reportado aparte)")
    m3 = r["mora3"]
    fila = _encabezados(hoja, fila, ["Concepto", "Cuentas", "% del total Mora 3", "Saldo"])
    conceptos_m3 = [
        ("Total Mora 3 en origen", m3["total"]),
        ("MORA 3 – CONTINÚA", m3["continuan"]),
        ("Nuevas que entran en Mora 3", m3["nuevas"]),
    ]
    if r["completo"]:
        conceptos_m3 += [
            ("MORA 3 – RETIRADA POR PAGO", m3["retiradas_por_pago"]),
            ("MORA 3 – SALIDA DE ASIGNACIÓN", m3["salida_de_asignacion"]),
        ]
    else:
        conceptos_m3.append(("MORA 3 – PENDIENTE", m3["pendientes"]))
    for etiqueta, bloque in conceptos_m3:
        fila = _fila(
            hoja,
            fila,
            [etiqueta, _m(bloque), _m(bloque, "pct"), _m(bloque, "saldo")],
            [None, FMT_ENTERO, FMT_PCT, FMT_DINERO],
            negrita=etiqueta.startswith("Total"),
        )
    val3 = m3["validacion"]
    celda = hoja.cell(row=fila, column=1, value=f"Validación: {val3['formula']} → diferencia = {val3['diferencia']}")
    celda.font = Font(bold=True, color="1F7A1F" if val3["ok"] else "C00000")


def _hoja_temporalidad(libro: Workbook, r: dict) -> None:
    hoja = libro.create_sheet("Retiradas x temporalidad")
    _anchos(hoja, [18, 12, 18, 16, 18, 20, 18])
    fila = _titulo(hoja, 1, "RETIRADAS SIN PAGO POR TEMPORALIDAD", 7)
    fila = _encabezados(
        hoja,
        fila,
        ["Temporalidad", "Retiradas", "% de retiradas", "Saldo retiradas", "Total en origen",
         "% de esa temporalidad", "Saldo temporalidad"],
    )
    filas = r["retiradas_por_temporalidad"]
    if filas is None:
        hoja.cell(row=fila, column=1, value="Bloqueado: la campaña sigue en curso (resultados parciales).").font = Font(
            bold=True, color="C00000"
        )
        return
    for f in filas:
        fila = _fila(
            hoja,
            fila,
            [f["temporalidad"], f["cuentas"], f["pct_de_retiradas"], f["saldo"], f["total_temporalidad"],
             f["pct_de_temporalidad"], f["saldo_temporalidad"]],
            [None, FMT_ENTERO, FMT_PCT, FMT_DINERO, FMT_ENTERO, FMT_PCT, FMT_DINERO],
        )
    fila = _fila(
        hoja,
        fila,
        ["TOTAL", sum(f["cuentas"] for f in filas), 100.0 if filas else 0.0,
         round(sum(f["saldo"] for f in filas), 2), sum(f["total_temporalidad"] for f in filas), None,
         round(sum(f["saldo_temporalidad"] for f in filas), 2)],
        [None, FMT_ENTERO, FMT_PCT, FMT_DINERO, FMT_ENTERO, FMT_PCT, FMT_DINERO],
        negrita=True,
    )


def _hoja_monetaria(libro: Workbook, r: dict) -> None:
    hoja = libro.create_sheet("Analisis Monetario")
    _anchos(hoja, [40, 14, 18, 16])
    fila = _titulo(hoja, 1, "ANÁLISIS MONETARIO", 4)
    fila = _encabezados(hoja, fila, ["Concepto", "Cuentas", "Saldo", "Saldo tomado de"])
    for f in r["analisis_monetario"]:
        fila = _fila(
            hoja, fila,
            [f["concepto"], f["cuentas"], f["saldo"], "Campaña " + f["base_saldo"]],
            [None, FMT_ENTERO, FMT_DINERO, None],
        )


def _hoja_agrupada(libro: Workbook, r: dict, clave: str, titulo: str, etiqueta: str) -> None:
    filas = r.get(clave)
    if filas is None:
        return
    hoja = libro.create_sheet(titulo[:31])
    _anchos(hoja, [10, 12, 16, 12, 16, 10, 12, 16, 12, 16, 14, 12, 14, 12, 12, 12])
    completo = r["completo"]
    fila = _titulo(hoja, 1, titulo.upper(), 16)
    fila = _encabezados(
        hoja,
        fila,
        [etiqueta, "Total", "Saldo total", "Continúan", "Saldo continúan", "% cont.", "Nuevas",
         "Saldo nuevas", "Pagaron" if completo else "Pendientes",
         "Saldo pagaron" if completo else "Saldo pendientes", "Retiradas s/pago", "Saldo retiradas",
         "Mora 3 total", "M3 continúan", "M3 pago", "M3 salida"],
    )
    for f in filas:
        pendientes_saldo = None
        if not completo:
            pendientes_saldo = round(f["saldo_total"] - f["saldo_continuan"], 2)
        fila = _fila(
            hoja,
            fila,
            [
                f["grupo"], f["total"], f["saldo_total"], f["continuan"], f["saldo_continuan"],
                f["pct_continuan"], f["nuevas"], f["saldo_nuevas"],
                f["pagaron"] if completo else f["pendientes"],
                f["saldo_pagaron"] if completo else pendientes_saldo,
                f["retiradas"], f["saldo_retiradas"], f["mora3_total"], f["mora3_continuan"],
                f["mora3_pago"], f["mora3_salida"],
            ],
            [None, FMT_ENTERO, FMT_DINERO, FMT_ENTERO, FMT_DINERO, FMT_PCT, FMT_ENTERO, FMT_DINERO,
             FMT_ENTERO, FMT_DINERO, FMT_ENTERO, FMT_DINERO, FMT_ENTERO, FMT_ENTERO, FMT_ENTERO, FMT_ENTERO],
        )
    hoja.freeze_panes = "B3"


def _hoja_rankings(libro: Workbook, r: dict) -> None:
    if r.get("rankings") is None:
        return
    hoja = libro.create_sheet("Rankings")
    _anchos(hoja, [12, 14, 16, 18, 14, 12])
    fila = _titulo(hoja, 1, "TOP 10 RUTAS CON MAYOR RECUPERACIÓN (cuentas que pagaron)", 6)
    fila = _encabezados(hoja, fila, ["Posición", "Ruta", "Cuentas que pagaron", "Saldo recuperado", "Total ruta", "%"])
    for f in r["rankings"]["top_rutas_recuperacion"]:
        fila = _fila(
            hoja, fila,
            [f["posicion"], f["ruta"], f["cuentas"], f["saldo"], f["total"], f["pct"]],
            [FMT_ENTERO, None, FMT_ENTERO, FMT_DINERO, FMT_ENTERO, FMT_PCT],
        )
    fila += 1
    fila = _titulo(hoja, fila, "TOP 10 ZONAS CON MAYOR SALIDA SIN PAGO", 6)
    fila = _encabezados(hoja, fila, ["Posición", "Zona", "Retiradas sin pago", "Saldo perdido", "Total zona", "%"])
    for f in r["rankings"]["top_zonas_salida_sin_pago"]:
        fila = _fila(
            hoja, fila,
            [f["posicion"], f["zona"], f["cuentas"], f["saldo"], f["total"], f["pct"]],
            [FMT_ENTERO, None, FMT_ENTERO, FMT_DINERO, FMT_ENTERO, FMT_PCT],
        )


def _hoja_detalle_retiradas(libro: Workbook, r: dict) -> None:
    hoja = libro.create_sheet("Detalle Retiradas")
    _anchos(hoja, [16, 18, 10, 16, 18, 14, 12])
    fila = _titulo(hoja, 1, "DETALLE — RETIRADAS SIN PAGO (mayor a menor saldo)", 7)
    filas = r["detalle_retiradas"]
    if filas is None:
        hoja.cell(row=fila, column=1, value="Bloqueado: la campaña sigue en curso (resultados parciales).").font = Font(
            bold=True, color="C00000"
        )
        return
    fila = _encabezados(hoja, fila, ["NoDama", "División", "Zona", "Periodo", "Saldo", "Morosidad", "¿Mora 3?"])
    for f in filas:
        fila = _fila(
            hoja, fila,
            [f["nodama"], f["division"], f["zona"], f["periodo"], f["saldo"], f["morosidad"],
             "Sí" if f["es_mora3"] else "No"],
            [None, None, FMT_ENTERO, None, FMT_DINERO, None, None],
        )
    fila = _fila(
        hoja, fila,
        [f"TOTAL: {len(filas)} cuentas", None, None, None, round(sum(f["saldo"] for f in filas), 2), None, None],
        [None, None, None, None, FMT_DINERO, None, None],
        negrita=True,
    )
    hoja.freeze_panes = "A3"


def _hoja_detalle_pago_parcial(libro: Workbook, r: dict) -> None:
    hoja = libro.create_sheet("Detalle Pago Parcial")
    _anchos(hoja, [16, 18, 10, 18, 16, 16, 18, 16])
    fila = _titulo(hoja, 1, "DETALLE — PAGO PARCIAL DENTRO DE CONTINÚAN", 8)
    filas = r["detalle_pago_parcial"]
    fila = _encabezados(
        hoja, fila,
        ["NoDama", "División", "Zona", "Morosidad origen", "Saldo origen", "Pago", "Morosidad actual", "Saldo actual"],
    )
    for f in filas:
        fila = _fila(
            hoja, fila,
            [f["nodama"], f["division"], f["zona"], f["morosidad_origen"], f["saldo_origen"], f["pago"],
             f["morosidad_actual"], f["saldo_actual"]],
            [None, None, FMT_ENTERO, None, FMT_DINERO, FMT_DINERO, None, FMT_DINERO],
        )
    fila = _fila(
        hoja, fila,
        [f"TOTAL: {len(filas)} cuentas", None, None, None, round(sum(f["saldo_origen"] for f in filas), 2),
         round(sum(f["pago"] for f in filas), 2), None, round(sum(f["saldo_actual"] for f in filas), 2)],
        [None, None, None, None, FMT_DINERO, FMT_DINERO, None, FMT_DINERO],
        negrita=True,
    )
    hoja.freeze_panes = "A3"


def _hoja_advertencias(libro: Workbook, r: dict) -> None:
    hoja = libro.create_sheet("Advertencias")
    _anchos(hoja, [26, 90, 60])
    fila = _titulo(hoja, 1, "ADVERTENCIAS DE CALIDAD DE DATOS", 3)
    fila = _encabezados(hoja, fila, ["Tipo", "Mensaje", "Detalle"])
    if not r["advertencias"]:
        _fila(hoja, fila, ["—", "Sin advertencias: los archivos se procesaron sin incidencias.", "—"])
        return
    for a in r["advertencias"]:
        celda_fila = fila
        fila = _fila(hoja, fila, [a["tipo"], a["mensaje"], str(a.get("detalle") or "")])
        for col in range(1, 4):
            hoja.cell(row=celda_fila, column=col).fill = PatternFill("solid", fgColor=AMBAR)
            hoja.cell(row=celda_fila, column=col).alignment = Alignment(wrap_text=True, vertical="top")


def construir_libro(reporte: dict) -> bytes:
    libro = Workbook()
    _hoja_resumen(libro, reporte)
    _hoja_temporalidad(libro, reporte)
    _hoja_monetaria(libro, reporte)
    _hoja_agrupada(libro, reporte, "por_zona", "Por Zona", "Zona")
    _hoja_agrupada(libro, reporte, "por_ruta", "Por Ruta", "Ruta")
    _hoja_rankings(libro, reporte)
    _hoja_detalle_retiradas(libro, reporte)
    _hoja_detalle_pago_parcial(libro, reporte)
    _hoja_advertencias(libro, reporte)
    buffer = BytesIO()
    libro.save(buffer)
    return buffer.getvalue()


def _limpiar(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(texto or "").strip()).strip("-") or "sin-nombre"


def nombre_archivo(reporte: dict) -> str:
    """Nombre con la ruta (si aplica) y las dos campanias (seccion 10)."""
    partes = ["Reporte"]
    partes.append(f"Ruta{reporte['ruta']}" if reporte["tipo"] == "RUTA" else "General")
    partes.append(_limpiar(reporte["campania_origen"]))
    partes.append("vs")
    partes.append(_limpiar(reporte["campania_actual"]))
    if not reporte["completo"]:
        partes.append("PARCIAL")
    return "_".join(partes) + ".xlsx"
