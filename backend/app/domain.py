"""Reglas de negocio puras: normalizacion, deduplicacion y estatus.

Este modulo no sabe nada de Excel, HTTP ni base de datos: recibe registros
(dicts) y devuelve estructuras de dominio. Es el corazon que comparten el
Reporte por Ruta y el Reporte General.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Sequence

# --- Temporalidades (seccion 3 de la especificacion) ------------------------
TEMPORALIDADES: tuple[str, ...] = ("IM", "MNI", "Mora 1", "Mora 2", "Mora 3")
MORA_3 = "Mora 3"

# --- Estatus (seccion 5) ----------------------------------------------------
CONTINUA = "CONTINÚA"
PAGO = "PAGÓ"
SIN_PAGO = "SIN PAGO"
PENDIENTE = "PENDIENTE"
NUEVA = "NUEVA"


def sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def clave_texto(texto: object) -> str:
    """Normaliza un texto para comparar: sin acentos, sin espacios, minusculas."""
    return sin_acentos(str(texto or "")).lower().replace(" ", "").replace("_", "").replace(".", "").strip()


def normalizar_morosidad(valor: object) -> str:
    """Devuelve la temporalidad canonica; si no se reconoce, el texto limpio."""
    crudo = " ".join(str(valor or "").split())
    if not crudo:
        return ""
    clave = clave_texto(crudo)
    for canonica in TEMPORALIDADES:
        if clave == clave_texto(canonica):
            return canonica
    # 'mora3', 'MORA 3', 'Mora3' -> 'Mora 3'
    if clave.startswith("mora") and clave[4:].strip() in {"1", "2", "3"}:
        return f"Mora {clave[4:].strip()}"
    return crudo


def es_temporalidad_conocida(valor: str) -> bool:
    return valor in TEMPORALIDADES


def normalizar_nodama(valor: object) -> str:
    """El identificador de cuenta se guarda como texto para no perder ceros.

    Excel entrega los codigos numericos como float ('123.0'); se normalizan a
    entero cuando no tienen parte decimal.
    """
    if valor is None or isinstance(valor, bool):
        return ""
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        return str(int(valor)) if valor.is_integer() else str(valor)
    texto = str(valor).strip()
    if texto.endswith(".0") and texto[:-2].lstrip("-").isdigit():
        texto = texto[:-2]
    return texto


def pct(parte: float, total: float) -> float:
    """Porcentaje redondeado a 2 decimales; 0 cuando no hay universo."""
    if not total:
        return 0.0
    return round(parte / total * 100, 2)


def dinero(valor: float) -> float:
    return round(float(valor or 0), 2)


@dataclass
class Registro:
    """Un renglon del archivo, ya tipado."""

    nodama: str
    ruta: int
    division: str
    zona: int | None
    periodo: str
    saldo: float
    morosidad: str
    pago: float
    fila: int = 0

    @classmethod
    def desde_dict(cls, d: dict) -> "Registro":
        return cls(
            nodama=d["nodama"],
            ruta=int(d["ruta"]),
            division=d.get("division") or "",
            zona=d.get("zona"),
            periodo=d.get("periodo") or "",
            saldo=float(d.get("saldo") or 0),
            morosidad=d.get("morosidad") or "",
            pago=float(d.get("pago") or 0),
            fila=int(d.get("fila") or 0),
        )


@dataclass
class Cuenta:
    """Una cuenta deduplicada: la unidad de analisis (seccion 4)."""

    nodama: str
    ruta: int
    division: str
    zona: int | None
    periodo: str
    saldo: float
    morosidad: str
    pago_total: float
    tiene_pago: bool
    registros: int = 1

    @property
    def es_mora3(self) -> bool:
        return self.morosidad == MORA_3


@dataclass
class Advertencia:
    tipo: str
    mensaje: str
    detalle: dict = field(default_factory=dict)

    def como_dict(self) -> dict:
        return {"tipo": self.tipo, "mensaje": self.mensaje, "detalle": self.detalle}


def _campos_comparables(r: Registro) -> tuple:
    return (r.ruta, r.division, r.zona, dinero(r.saldo), r.morosidad, dinero(r.pago))


def deduplicar(registros: Iterable[Registro | dict], origen: str = "") -> tuple[dict[str, Cuenta], list[Advertencia]]:
    """Aplica la regla de deduplicacion de la seccion 4.

    - Datos descriptivos (ruta, division, zona, saldo, morosidad): del registro
      con el AnioCampaniaSaldo mas reciente (orden alfabetico de 'AAAA,NN').
    - Evidencia de pago: se revisan TODOS los registros de la cuenta.
    - Dos registros del mismo periodo con datos distintos: advertencia de
      calidad de datos, nunca se decide en silencio.
    """
    por_cuenta: dict[str, list[Registro]] = {}
    for r in registros:
        reg = r if isinstance(r, Registro) else Registro.desde_dict(r)
        if not reg.nodama:
            continue
        por_cuenta.setdefault(reg.nodama, []).append(reg)

    cuentas: dict[str, Cuenta] = {}
    advertencias: list[Advertencia] = []

    for nodama, lista in por_cuenta.items():
        # Mas reciente por periodo; ante empate, el ultimo renglon del archivo.
        vigente = max(lista, key=lambda r: (r.periodo, r.fila))
        cuentas[nodama] = Cuenta(
            nodama=nodama,
            ruta=vigente.ruta,
            division=vigente.division,
            zona=vigente.zona,
            periodo=vigente.periodo,
            saldo=dinero(vigente.saldo),
            morosidad=vigente.morosidad,
            pago_total=dinero(sum(r.pago for r in lista)),
            tiene_pago=any(r.pago > 0 for r in lista),
            registros=len(lista),
        )

        if len(lista) > 1:
            por_periodo: dict[str, list[Registro]] = {}
            for r in lista:
                por_periodo.setdefault(r.periodo, []).append(r)
            for periodo, iguales in por_periodo.items():
                if len({_campos_comparables(r) for r in iguales}) > 1:
                    advertencias.append(
                        Advertencia(
                            tipo="duplicado_conflictivo",
                            mensaje=(
                                f"La cuenta {nodama} tiene {len(iguales)} registros del mismo periodo "
                                f"{periodo} con datos distintos. No hay regla automatica para elegir: "
                                "revisar el archivo de origen."
                            ),
                            detalle={
                                "nodama": nodama,
                                "periodo": periodo,
                                "archivo": origen,
                                "filas": sorted(r.fila for r in iguales),
                                "pagos": sorted({dinero(r.pago) for r in iguales}),
                                "saldos": sorted({dinero(r.saldo) for r in iguales}),
                            },
                        )
                    )

    return cuentas, advertencias


def resolver_estatus(nodama: str, cuenta: Cuenta, presentes: dict[str, Cuenta], completo: bool) -> str:
    """Regla de resolucion de estatus (seccion 5) para una cuenta del universo."""
    if nodama in presentes:
        return CONTINUA
    if not completo:
        return PENDIENTE
    return PAGO if cuenta.tiene_pago else SIN_PAGO


def indice_por_zona(cuentas: Sequence[Cuenta]) -> dict[int | None, list[Cuenta]]:
    idx: dict[int | None, list[Cuenta]] = {}
    for c in cuentas:
        idx.setdefault(c.zona, []).append(c)
    return idx
