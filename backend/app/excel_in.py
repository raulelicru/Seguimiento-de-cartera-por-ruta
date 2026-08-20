"""Lectura y validacion de los archivos Excel de entrada (seccion 3).

Las columnas se identifican por nombre de encabezado, nunca por posicion, y
se aceptan los alias observados en archivos reales ('Dama' por 'NoDama', etc.).
Si falta una columna obligatoria el archivo se rechaza con un mensaje que
indica exactamente cual: nunca se continua con datos incompletos.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from openpyxl import load_workbook

from .domain import (
    Advertencia,
    clave_texto,
    es_temporalidad_conocida,
    normalizar_morosidad,
    normalizar_nodama,
)

# Alias aceptados por campo (normalizados con clave_texto: sin acentos,
# sin espacios, minusculas).
ALIAS: dict[str, tuple[str, ...]] = {
    "ruta": ("ruta", "noruta", "numeroruta"),
    "division": ("division", "divisiones", "nombredivision"),
    "zona": ("zona", "nozona", "numerozona"),
    "nodama": ("nodama", "dama", "numerodama", "codigodama", "iddama"),
    "periodo": ("aniocampaniasaldo", "aniocampanasaldo", "anocampanasaldo", "periodo", "periodocampania"),
    "saldo": ("saldodama", "saldo", "saldocobro"),
    "morosidad": ("morosidad", "temporalidad"),
    "pago": ("pago", "pagos", "montopago", "importepago"),
}

# Columna extra vista en archivos de ruta diaria: se ignora a proposito.
ALIAS_IGNORADOS: dict[str, tuple[str, ...]] = {
    "campania": ("campania", "campana", "nocampania", "numerocampania"),
}

CAMPOS_OBLIGATORIOS: tuple[str, ...] = ("ruta", "division", "zona", "nodama", "periodo", "saldo", "morosidad", "pago")

# Nombre "de negocio" de cada campo, para los mensajes de error.
NOMBRE_PUBLICO: dict[str, str] = {
    "ruta": "RUTA",
    "division": "DIVISION",
    "zona": "Zona",
    "nodama": "NoDama (o Dama)",
    "periodo": "AnioCampaniaSaldo",
    "saldo": "SaldoDama",
    "morosidad": "Morosidad",
    "pago": "Pago",
}

MAX_FILAS_BUSQUEDA_ENCABEZADO = 10


class ArchivoInvalido(Exception):
    """El archivo no puede procesarse; el mensaje es para el usuario final."""

    def __init__(self, mensaje: str, detalle: dict | None = None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.detalle = detalle or {}


@dataclass
class ArchivoLeido:
    registros: list[dict]
    advertencias: list[Advertencia] = field(default_factory=list)
    filas_ignoradas: int = 0
    columnas_detectadas: dict[str, str] = field(default_factory=dict)
    columnas_ignoradas: list[str] = field(default_factory=list)
    hoja: str = ""

    @property
    def rutas(self) -> list[int]:
        return sorted({r["ruta"] for r in self.registros})


def _a_numero(valor: Any) -> float | None:
    """Convierte a numero tolerando formatos de Excel ('$1,234.50', '-', '')."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip()
    if texto in {"", "-", "--", "N/A", "n/a", "NA", "null", "None"}:
        return None
    texto = texto.replace("$", "").replace(" ", "").replace(",", "")
    if texto.startswith("(") and texto.endswith(")"):  # (1234.5) = negativo
        texto = "-" + texto[1:-1]
    try:
        return float(texto)
    except ValueError:
        return None


def _a_entero(valor: Any) -> int | None:
    numero = _a_numero(valor)
    if numero is None:
        return None
    return int(round(numero))


def _mapear_encabezado(fila: tuple) -> tuple[dict[str, int], list[str]]:
    """Devuelve {campo: indice} y la lista de encabezados ignorados."""
    mapa: dict[str, int] = {}
    ignorados: list[str] = []
    for i, celda in enumerate(fila):
        clave = clave_texto(celda)
        if not clave:
            continue
        destino = None
        for campo, alias in ALIAS.items():
            if clave in alias:
                destino = campo
                break
        if destino is None:
            for campo, alias in ALIAS_IGNORADOS.items():
                if clave in alias:
                    ignorados.append(str(celda))
                    destino = "__ignorar__"
                    break
        if destino is None:
            ignorados.append(str(celda))
        elif destino != "__ignorar__" and destino not in mapa:
            mapa[destino] = i
    return mapa, ignorados


def leer_excel(contenido: bytes, nombre_archivo: str = "") -> ArchivoLeido:
    """Lee el Excel y devuelve registros normalizados o lanza ArchivoInvalido."""
    try:
        libro = load_workbook(BytesIO(contenido), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl lanza varios tipos segun el dano
        raise ArchivoInvalido(
            "No se pudo abrir el archivo. Debe ser un Excel (.xlsx) valido con una sola hoja de datos."
        ) from exc

    try:
        hoja = libro[libro.sheetnames[0]]
        filas = [tuple(f) for f in hoja.iter_rows(values_only=True)]
        nombre_hoja = hoja.title
    finally:
        libro.close()

    if not filas:
        raise ArchivoInvalido("El archivo esta vacio: no tiene ninguna fila.")

    # Buscar el encabezado entre las primeras filas (algunos archivos traen
    # un titulo arriba de la tabla).
    mejor_idx, mejor_mapa, mejor_ignorados = -1, {}, []
    for i, fila in enumerate(filas[:MAX_FILAS_BUSQUEDA_ENCABEZADO]):
        mapa, ignorados = _mapear_encabezado(fila)
        if len(mapa) > len(mejor_mapa):
            mejor_idx, mejor_mapa, mejor_ignorados = i, mapa, ignorados

    if len(mejor_mapa) < 3:
        raise ArchivoInvalido(
            "No se encontro el renglon de encabezados. Se esperaban columnas con los nombres: "
            + ", ".join(NOMBRE_PUBLICO[c] for c in CAMPOS_OBLIGATORIOS)
            + "."
        )

    faltantes = [c for c in CAMPOS_OBLIGATORIOS if c not in mejor_mapa]
    if faltantes:
        raise ArchivoInvalido(
            "El archivo no puede procesarse porque le faltan columnas obligatorias: "
            + ", ".join(NOMBRE_PUBLICO[c] for c in faltantes)
            + ". Revisar el encabezado del Excel y volver a subirlo.",
            detalle={
                "faltantes": [NOMBRE_PUBLICO[c] for c in faltantes],
                "columnas_encontradas": [str(c) for c in filas[mejor_idx] if c not in (None, "")],
            },
        )

    registros: list[dict] = []
    advertencias: list[Advertencia] = []
    filas_ignoradas = 0
    morosidades_raras: dict[str, int] = {}
    sin_ruta: list[int] = []
    saldos_no_numericos: list[int] = []

    for desplazamiento, fila in enumerate(filas[mejor_idx + 1 :]):
        numero_fila = mejor_idx + 2 + desplazamiento  # 1-based, como lo ve el usuario

        def celda(campo: str) -> Any:
            i = mejor_mapa[campo]
            return fila[i] if i < len(fila) else None

        nodama = normalizar_nodama(celda("nodama"))
        if not nodama:
            # Fila de cierre de archivo o renglon en blanco: se ignora.
            filas_ignoradas += 1
            continue

        ruta = _a_entero(celda("ruta"))
        if ruta is None:
            sin_ruta.append(numero_fila)
            filas_ignoradas += 1
            continue

        saldo = _a_numero(celda("saldo"))
        if saldo is None and str(celda("saldo") or "").strip() not in {"", "-"}:
            saldos_no_numericos.append(numero_fila)

        morosidad = normalizar_morosidad(celda("morosidad"))
        if morosidad and not es_temporalidad_conocida(morosidad):
            morosidades_raras[morosidad] = morosidades_raras.get(morosidad, 0) + 1

        registros.append(
            {
                "nodama": nodama,
                "ruta": ruta,
                "division": " ".join(str(celda("division") or "").split()),
                "zona": _a_entero(celda("zona")),
                "periodo": " ".join(str(celda("periodo") or "").split()),
                "saldo": saldo or 0.0,
                "morosidad": morosidad,
                "pago": _a_numero(celda("pago")) or 0.0,
                "fila": numero_fila,
            }
        )

    if not registros:
        raise ArchivoInvalido(
            "El archivo no tiene ningun renglon con identificador de cuenta (NoDama/Dama). "
            "No se guardo nada."
        )

    if morosidades_raras:
        advertencias.append(
            Advertencia(
                tipo="morosidad_desconocida",
                mensaje=(
                    "Se encontraron valores de Morosidad fuera del catalogo (IM, MNI, Mora 1, Mora 2, "
                    "Mora 3): " + ", ".join(f"'{v}' ({n})" for v, n in sorted(morosidades_raras.items()))
                    + ". Esas cuentas se cuentan en los totales pero no en el desglose por temporalidad."
                ),
                detalle={"valores": morosidades_raras, "archivo": nombre_archivo},
            )
        )
    if sin_ruta:
        advertencias.append(
            Advertencia(
                tipo="fila_sin_ruta",
                mensaje=f"Se ignoraron {len(sin_ruta)} filas con identificador de cuenta pero sin numero de RUTA valido.",
                detalle={"filas": sin_ruta[:50], "archivo": nombre_archivo},
            )
        )
    if saldos_no_numericos:
        advertencias.append(
            Advertencia(
                tipo="saldo_no_numerico",
                mensaje=(
                    f"{len(saldos_no_numericos)} filas traen un SaldoDama que no es numerico; "
                    "se tomaron como 0."
                ),
                detalle={"filas": saldos_no_numericos[:50], "archivo": nombre_archivo},
            )
        )

    return ArchivoLeido(
        registros=registros,
        advertencias=advertencias,
        filas_ignoradas=filas_ignoradas,
        columnas_detectadas={
            NOMBRE_PUBLICO[c]: str(filas[mejor_idx][i]) for c, i in sorted(mejor_mapa.items())
        },
        columnas_ignoradas=mejor_ignorados,
        hoja=nombre_hoja,
    )


def validar_archivo_de_una_ruta(leido: ArchivoLeido) -> int:
    """El archivo diario debe traer una sola ruta (seccion 9.2)."""
    rutas = leido.rutas
    if len(rutas) != 1:
        raise ArchivoInvalido(
            "El archivo de ruta diaria debe contener una sola ruta y trae "
            + str(len(rutas))
            + ": "
            + ", ".join(str(r) for r in rutas)
            + ". Separar el archivo por ruta y volver a subirlo.",
            detalle={"rutas": rutas},
        )
    return rutas[0]
