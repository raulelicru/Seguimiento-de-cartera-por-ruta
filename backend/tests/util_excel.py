"""Generador de archivos Excel de prueba con el formato real de entrada."""
from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook

ENCABEZADOS_ESTANDAR = [
    "RUTA",
    "DIVISION",
    "Zona",
    "NoDama",
    "AnioCampaniaSaldo",
    "SaldoDama",
    "Morosidad",
    "Pago",
]

CLAVES = {
    "RUTA": "ruta",
    "DIVISION": "division",
    "Zona": "zona",
    "NoDama": "nodama",
    "Dama": "nodama",
    "AnioCampaniaSaldo": "periodo",
    "SaldoDama": "saldo",
    "Morosidad": "morosidad",
    "Pago": "pago",
    "Campaña": "campania",
}


def cuenta(
    nodama, ruta=1, zona=10, division="PAVORREAL", periodo="2026,13", saldo=1000.0, morosidad="IM", pago=None
) -> dict:
    return {
        "ruta": ruta,
        "division": division,
        "zona": zona,
        "nodama": nodama,
        "periodo": periodo,
        "saldo": saldo,
        "morosidad": morosidad,
        "pago": pago,
        "campania": int(periodo.split(",")[1]) if "," in periodo else 13,
    }


def construir_excel(filas, encabezados=None, filas_extra=(), titulo=None) -> bytes:
    """Arma un .xlsx en memoria. `encabezados` permite probar alias y orden."""
    encabezados = list(encabezados or ENCABEZADOS_ESTANDAR)
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Hoja1"
    if titulo:
        hoja.append([titulo])
    hoja.append(encabezados)
    for fila in filas:
        hoja.append([fila.get(CLAVES[h], None) for h in encabezados])
    for extra in filas_extra:
        hoja.append(extra)
    buffer = BytesIO()
    libro.save(buffer)
    return buffer.getvalue()
