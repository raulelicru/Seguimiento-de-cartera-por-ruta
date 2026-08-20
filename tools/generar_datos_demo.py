#!/usr/bin/env python3
"""Genera archivos Excel de ejemplo con el formato real de entrada.

Sirve para probar la aplicacion de punta a punta sin usar datos reales:

    python3 tools/generar_datos_demo.py --salida datos_demo

Produce 'campania_origen.xlsx' (10 rutas) y un archivo por ruta de la campania
actual, incluyendo a proposito las variaciones observadas en produccion:
alias 'Dama', columna extra 'Campaña', fila final vacia y cuentas duplicadas.
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

from openpyxl import Workbook

DIVISIONES = ["PAVORREAL", "COLIBRI", "CARDENAL", "CONDOR"]
MOROSIDADES = ["IM", "MNI", "Mora 1", "Mora 2", "Mora 3"]
PESOS = [0.42, 0.22, 0.16, 0.12, 0.08]

ENCABEZADO_ORIGEN = ["RUTA", "DIVISION", "Zona", "NoDama", "AnioCampaniaSaldo", "SaldoDama", "Morosidad", "Pago"]
# El archivo diario usa el alias 'Dama' y trae la columna extra 'Campaña'.
ENCABEZADO_RUTA = ["RUTA", "DIVISION", "Zona", "Dama", "AnioCampaniaSaldo", "Campaña", "SaldoDama", "Morosidad", "Pago"]


def generar(salida: Path, rutas: int, cuentas_por_ruta: int, semilla: int) -> None:
    azar = random.Random(semilla)
    salida.mkdir(parents=True, exist_ok=True)
    origen, actual = Workbook(), {}
    hoja = origen.active
    hoja.title = "Cartera"
    hoja.append(ENCABEZADO_ORIGEN)

    codigo = 100000
    for ruta in range(1, rutas + 1):
        libro_ruta = Workbook()
        hoja_ruta = libro_ruta.active
        hoja_ruta.title = f"Ruta{ruta}"
        hoja_ruta.append(ENCABEZADO_RUTA)
        actual[ruta] = libro_ruta

        for _ in range(cuentas_por_ruta):
            codigo += 1
            division = azar.choice(DIVISIONES)
            zona = ruta * 10 + azar.randint(1, 3)
            morosidad = azar.choices(MOROSIDADES, weights=PESOS)[0]
            saldo = round(azar.uniform(300, 12000), 2)
            pago = round(saldo * azar.uniform(0.1, 1.0), 2) if azar.random() < 0.35 else None
            hoja.append([ruta, division, zona, codigo, "2026,13", saldo, morosidad, pago])
            # Algunas cuentas traen dos registros en el mismo archivo.
            if azar.random() < 0.05:
                hoja.append([ruta, division, zona, codigo, "2026,12", round(saldo * 1.2, 2), morosidad, None])

            continua = azar.random() < (0.35 if morosidad == "Mora 3" else 0.62)
            if continua:
                nuevo_saldo = round(saldo - (pago or 0) + azar.uniform(0, 800), 2)
                hoja_ruta.append(
                    [ruta, division, zona, codigo, "2026,14", 14, max(nuevo_saldo, 50), morosidad, None]
                )

        # Cuentas nuevas de la campania actual.
        for _ in range(max(1, cuentas_por_ruta // 12)):
            codigo += 1
            hoja_ruta.append(
                [
                    ruta,
                    azar.choice(DIVISIONES),
                    ruta * 10 + azar.randint(1, 3),
                    codigo,
                    "2026,14",
                    14,
                    round(azar.uniform(300, 9000), 2),
                    azar.choices(MOROSIDADES, weights=PESOS)[0],
                    None,
                ]
            )
        hoja_ruta.append([None] * len(ENCABEZADO_RUTA))  # fila de cierre vacia
        libro_ruta.save(salida / f"ruta_{ruta}.xlsx")

    hoja.append([None] * len(ENCABEZADO_ORIGEN))
    origen.save(salida / "campania_origen.xlsx")
    print(f"Archivos generados en {salida.resolve()}:")
    print("  campania_origen.xlsx  (campaña 2026,13)")
    print(f"  ruta_1.xlsx … ruta_{rutas}.xlsx  (campaña 2026,14)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salida", type=Path, default=Path("datos_demo"))
    parser.add_argument("--rutas", type=int, default=10)
    parser.add_argument("--cuentas", type=int, default=120, help="cuentas por ruta")
    parser.add_argument("--semilla", type=int, default=2026)
    args = parser.parse_args()
    generar(args.salida, args.rutas, args.cuentas, args.semilla)


if __name__ == "__main__":
    main()
