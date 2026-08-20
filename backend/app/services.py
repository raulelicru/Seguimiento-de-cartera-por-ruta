"""Casos de uso: cargar campanias, subir rutas, calcular reportes y cerrar ciclo."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Sequence

from . import db
from .domain import Advertencia, Cuenta, deduplicar
from .excel_in import ArchivoInvalido, leer_excel, validar_archivo_de_una_ruta
from .reports import Analisis, construir_analisis, construir_reporte

CAMPOS_REGISTRO = ("nodama", "ruta", "division", "zona", "periodo", "saldo", "morosidad", "pago", "fila")


class ErrorDeNegocio(Exception):
    """Situacion esperada que el usuario debe corregir (se traduce a HTTP 400/409)."""


# --- Consultas de estado ----------------------------------------------------


def campania_activa(con: sqlite3.Connection, rol: str) -> dict | None:
    fila = con.execute(
        "SELECT * FROM campania WHERE rol = ? AND activa = 1 ORDER BY id DESC LIMIT 1", (rol,)
    ).fetchone()
    return dict(fila) if fila else None


def _rutas_de_origen(con: sqlite3.Connection, campania_id: int) -> list[int]:
    return [
        int(r[0])
        for r in con.execute(
            "SELECT DISTINCT ruta FROM cuenta_registro WHERE campania_id = ? ORDER BY ruta", (campania_id,)
        )
    ]


def _rutas_cerradas(con: sqlite3.Connection, campania_id: int) -> list[dict]:
    return [
        dict(f)
        for f in con.execute(
            """SELECT rc.ruta, rc.cerrada_en, rc.usuario, c.archivo, c.filas
                 FROM ruta_cerrada rc JOIN carga c ON c.id = rc.carga_id
                WHERE rc.campania_id = ? ORDER BY rc.ruta""",
            (campania_id,),
        )
    ]


def progreso(con: sqlite3.Connection) -> dict:
    origen = campania_activa(con, "ORIGEN")
    actual = campania_activa(con, "ACTUAL")
    rutas_origen = _rutas_de_origen(con, origen["id"]) if origen else []
    cerradas = _rutas_cerradas(con, actual["id"]) if actual else []
    numeros_cerrados = [c["ruta"] for c in cerradas]
    faltantes = [r for r in rutas_origen if r not in numeros_cerrados]
    total = len(rutas_origen)
    return {
        "total_rutas": total,
        "rutas_esperadas": rutas_origen,
        "rutas_cerradas": numeros_cerrados,
        "rutas_faltantes": faltantes,
        "detalle_cerradas": cerradas,
        "cerradas": len(numeros_cerrados),
        "faltan": len(faltantes),
        "completo": bool(total) and not faltantes,
        "pct": round(len(numeros_cerrados) / total * 100, 2) if total else 0.0,
    }


def estado() -> dict:
    with db.conexion() as con:
        origen = campania_activa(con, "ORIGEN")
        actual = campania_activa(con, "ACTUAL")
        prog = progreso(con)
        cuentas_origen = (
            con.execute(
                "SELECT COUNT(DISTINCT nodama) FROM cuenta_registro WHERE campania_id = ?", (origen["id"],)
            ).fetchone()[0]
            if origen
            else 0
        )
        return {
            "campania_origen": (
                {
                    "id": origen["id"],
                    "nombre": origen["nombre"],
                    "cuentas": cuentas_origen,
                    "total_rutas": origen["total_rutas"],
                    "creada_en": origen["creada_en"],
                    "creada_por": origen["creada_por"],
                }
                if origen
                else None
            ),
            "campania_actual": (
                {"id": actual["id"], "nombre": actual["nombre"], "creada_en": actual["creada_en"]}
                if actual
                else None
            ),
            "progreso": prog,
            "estado_general": "CAMPAÑA CERRADA" if prog["completo"] else "RESULTADOS PARCIALES — en curso",
        }


# --- Carga de archivos ------------------------------------------------------


def _guardar_registros(
    con: sqlite3.Connection,
    campania_id: int,
    carga_id: int,
    registros: Sequence[dict],
) -> None:
    con.executemany(
        """INSERT INTO cuenta_registro
               (campania_id, carga_id, ruta, division, zona, nodama, periodo, saldo, morosidad, pago, fila)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        [
            (
                campania_id,
                carga_id,
                r["ruta"],
                r["division"],
                r["zona"],
                r["nodama"],
                r["periodo"],
                r["saldo"],
                r["morosidad"],
                r["pago"],
                r["fila"],
            )
            for r in registros
        ],
    )


def cargar_campania_origen(
    contenido: bytes, nombre_archivo: str, nombre_campania: str, usuario: str, reemplazar: bool = False
) -> dict:
    """Carga (una sola vez por ciclo) el archivo completo de la campania cerrada."""
    nombre_campania = nombre_campania.strip()
    if not nombre_campania:
        raise ErrorDeNegocio("Hay que indicar el nombre de la campania de origen (por ejemplo '2026,13').")

    leido = leer_excel(contenido, nombre_archivo)

    with db.transaccion() as con:
        actual = campania_activa(con, "ACTUAL")
        if actual and not reemplazar:
            cerradas = _rutas_cerradas(con, actual["id"])
            if cerradas:
                raise ErrorDeNegocio(
                    "Ya hay una campania actual en curso con "
                    f"{len(cerradas)} ruta(s) cerrada(s). Cambiar la campania de origen invalida "
                    "esas comparaciones: confirmar el reemplazo para borrarlas y empezar de nuevo."
                )
        # Un ciclo nuevo: se archiva la campania de origen anterior y se
        # descarta la campania actual en curso.
        con.execute("UPDATE campania SET activa = 0 WHERE rol = 'ORIGEN' AND activa = 1")
        if actual:
            con.execute("DELETE FROM campania WHERE id = ?", (actual["id"],))

        rutas = sorted({r["ruta"] for r in leido.registros})
        cur = con.execute(
            "INSERT INTO campania (nombre, rol, activa, total_rutas, creada_en, creada_por) VALUES (?,?,?,?,?,?)",
            (nombre_campania, "ORIGEN", 1, len(rutas), db.ahora(), usuario),
        )
        campania_id = int(cur.lastrowid)
        carga_id = _insertar_carga(con, campania_id, None, nombre_archivo, contenido, usuario, leido)
        _guardar_registros(con, campania_id, carga_id, leido.registros)
        db.auditar(
            con,
            usuario,
            "carga_campania_origen",
            f"campania='{nombre_campania}' archivo='{nombre_archivo}' filas={len(leido.registros)} rutas={rutas}",
        )

    return {
        "campania": nombre_campania,
        "registros": len(leido.registros),
        "cuentas": len({r["nodama"] for r in leido.registros}),
        "rutas": rutas,
        "total_rutas": len(rutas),
        "filas_ignoradas": leido.filas_ignoradas,
        "columnas_detectadas": leido.columnas_detectadas,
        "columnas_ignoradas": leido.columnas_ignoradas,
        "advertencias": [a.como_dict() for a in leido.advertencias],
    }


def _insertar_carga(
    con: sqlite3.Connection,
    campania_id: int,
    ruta: int | None,
    nombre_archivo: str,
    contenido: bytes,
    usuario: str,
    leido,
) -> int:
    cur = con.execute(
        """INSERT INTO carga (campania_id, ruta, archivo, hash_archivo, usuario, cargada_en,
                              filas, filas_ignoradas, advertencias)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            campania_id,
            ruta,
            nombre_archivo,
            hashlib.sha256(contenido).hexdigest(),
            usuario,
            db.ahora(),
            len(leido.registros),
            leido.filas_ignoradas,
            json.dumps([a.como_dict() for a in leido.advertencias], ensure_ascii=False),
        ),
    )
    return int(cur.lastrowid)


def definir_campania_actual(nombre: str, usuario: str) -> dict:
    nombre = nombre.strip()
    if not nombre:
        raise ErrorDeNegocio("Hay que indicar el nombre de la campania actual (por ejemplo '2026,14').")
    with db.transaccion() as con:
        if not campania_activa(con, "ORIGEN"):
            raise ErrorDeNegocio("Primero hay que cargar la campania de origen.")
        actual = campania_activa(con, "ACTUAL")
        if actual:
            con.execute("UPDATE campania SET nombre = ? WHERE id = ?", (nombre, actual["id"]))
            campania_id = actual["id"]
            accion = "campania_actual_renombrada"
        else:
            cur = con.execute(
                "INSERT INTO campania (nombre, rol, activa, total_rutas, creada_en, creada_por) VALUES (?,?,?,?,?,?)",
                (nombre, "ACTUAL", 1, 0, db.ahora(), usuario),
            )
            campania_id = int(cur.lastrowid)
            accion = "campania_actual_creada"
        db.auditar(con, usuario, accion, f"campania='{nombre}'")
    return {"id": campania_id, "nombre": nombre}


def subir_ruta(contenido: bytes, nombre_archivo: str, usuario: str) -> dict:
    """Sube el archivo de la ruta que cierra hoy (seccion 9.2)."""
    leido = leer_excel(contenido, nombre_archivo)
    ruta = validar_archivo_de_una_ruta(leido)

    with db.transaccion() as con:
        origen = campania_activa(con, "ORIGEN")
        if not origen:
            raise ErrorDeNegocio("Primero hay que cargar la campania de origen.")
        actual = campania_activa(con, "ACTUAL")
        if not actual:
            raise ErrorDeNegocio(
                "Todavia no se ha definido la campania actual. Configurarla antes de subir rutas."
            )

        rutas_origen = _rutas_de_origen(con, origen["id"])
        reemplazo = (
            con.execute(
                "SELECT 1 FROM ruta_cerrada WHERE campania_id = ? AND ruta = ?", (actual["id"], ruta)
            ).fetchone()
            is not None
        )
        # Volver a subir la misma ruta corrige la carga anterior.
        con.execute("DELETE FROM cuenta_registro WHERE campania_id = ? AND ruta = ?", (actual["id"], ruta))
        con.execute("DELETE FROM carga WHERE campania_id = ? AND ruta = ?", (actual["id"], ruta))

        carga_id = _insertar_carga(con, actual["id"], ruta, nombre_archivo, contenido, usuario, leido)
        _guardar_registros(con, actual["id"], carga_id, leido.registros)
        con.execute(
            """INSERT INTO ruta_cerrada (campania_id, ruta, carga_id, cerrada_en, usuario)
               VALUES (?,?,?,?,?)
               ON CONFLICT (campania_id, ruta)
               DO UPDATE SET carga_id = excluded.carga_id, cerrada_en = excluded.cerrada_en,
                             usuario = excluded.usuario""",
            (actual["id"], ruta, carga_id, db.ahora(), usuario),
        )
        db.auditar(
            con,
            usuario,
            "carga_ruta" if not reemplazo else "carga_ruta_reemplazo",
            f"ruta={ruta} archivo='{nombre_archivo}' filas={len(leido.registros)} campania='{actual['nombre']}'",
        )
        avisos = [a.como_dict() for a in leido.advertencias]
        if ruta not in rutas_origen:
            avisos.append(
                Advertencia(
                    tipo="ruta_fuera_de_origen",
                    mensaje=(
                        f"La ruta {ruta} no existe en la campania de origen '{origen['nombre']}'. "
                        "Todas sus cuentas apareceran como NUEVAS y la ruta no cuenta para desbloquear "
                        "el Reporte General."
                    ),
                    detalle={"ruta": ruta, "rutas_origen": rutas_origen},
                ).como_dict()
            )
        prog = progreso(con)

    return {
        "ruta": ruta,
        "reemplazo": reemplazo,
        "registros": len(leido.registros),
        "cuentas": len({r["nodama"] for r in leido.registros}),
        "filas_ignoradas": leido.filas_ignoradas,
        "columnas_detectadas": leido.columnas_detectadas,
        "columnas_ignoradas": leido.columnas_ignoradas,
        "advertencias": avisos,
        "progreso": prog,
    }


def eliminar_ruta(ruta: int, usuario: str) -> dict:
    """Deshace la carga de una ruta (para corregir un archivo subido por error)."""
    with db.transaccion() as con:
        actual = campania_activa(con, "ACTUAL")
        if not actual:
            raise ErrorDeNegocio("No hay campania actual en curso.")
        existe = con.execute(
            "SELECT 1 FROM ruta_cerrada WHERE campania_id = ? AND ruta = ?", (actual["id"], ruta)
        ).fetchone()
        if not existe:
            raise ErrorDeNegocio(f"La ruta {ruta} no esta cargada en la campania actual.")
        con.execute("DELETE FROM cuenta_registro WHERE campania_id = ? AND ruta = ?", (actual["id"], ruta))
        con.execute("DELETE FROM ruta_cerrada WHERE campania_id = ? AND ruta = ?", (actual["id"], ruta))
        con.execute("DELETE FROM carga WHERE campania_id = ? AND ruta = ?", (actual["id"], ruta))
        db.auditar(con, usuario, "ruta_eliminada", f"ruta={ruta} campania='{actual['nombre']}'")
        return {"ruta": ruta, "progreso": progreso(con)}


def cerrar_campania(usuario: str) -> dict:
    """Fusiona las rutas subidas y las vuelve la nueva campania de origen (9.3)."""
    with db.transaccion() as con:
        origen = campania_activa(con, "ORIGEN")
        actual = campania_activa(con, "ACTUAL")
        if not origen or not actual:
            raise ErrorDeNegocio("No hay una campania en curso que cerrar.")
        prog = progreso(con)
        if not prog["completo"]:
            raise ErrorDeNegocio(
                "Todavia no cierran todas las rutas: faltan "
                + ", ".join(str(r) for r in prog["rutas_faltantes"])
                + ". El Reporte General debe estar desbloqueado antes de cerrar la campania."
            )
        rutas = _rutas_de_origen(con, actual["id"])
        con.execute("UPDATE campania SET activa = 0 WHERE id = ?", (origen["id"],))
        con.execute(
            "UPDATE campania SET rol = 'ORIGEN', total_rutas = ? WHERE id = ?", (len(rutas), actual["id"])
        )
        con.execute("DELETE FROM ruta_cerrada WHERE campania_id = ?", (actual["id"],))
        db.auditar(
            con,
            usuario,
            "campania_cerrada",
            f"nueva_origen='{actual['nombre']}' anterior='{origen['nombre']}' rutas={rutas}",
        )
        return {
            "nueva_campania_origen": actual["nombre"],
            "campania_origen_anterior": origen["nombre"],
            "rutas": rutas,
        }


def purgar_campanias_inactivas(dias: int, usuario: str) -> dict:
    """Politica de retencion (seccion 12): borra campanias archivadas antiguas."""
    if dias < 1:
        raise ErrorDeNegocio("La retencion debe ser de al menos 1 dia.")
    with db.transaccion() as con:
        filas = con.execute(
            """SELECT id, nombre FROM campania
                WHERE activa = 0 AND julianday('now') - julianday(creada_en) > ?""",
            (dias,),
        ).fetchall()
        for f in filas:
            con.execute("DELETE FROM campania WHERE id = ?", (f["id"],))
        db.auditar(con, usuario, "retencion_purga", f"dias={dias} campanias={[f['nombre'] for f in filas]}")
        return {"eliminadas": [f["nombre"] for f in filas], "dias": dias}


# --- Calculo de reportes ----------------------------------------------------


def _cargar_cuentas(
    con: sqlite3.Connection, campania_id: int, ruta: int | None = None, etiqueta: str = ""
) -> tuple[dict[str, Cuenta], list[Advertencia]]:
    sql = f"SELECT {', '.join(CAMPOS_REGISTRO)} FROM cuenta_registro WHERE campania_id = ?"
    params: list = [campania_id]
    if ruta is not None:
        sql += " AND ruta = ?"
        params.append(ruta)
    filas = [dict(f) for f in con.execute(sql, params)]
    return deduplicar(filas, origen=etiqueta)


def _advertencias_de_cargas(con: sqlite3.Connection, campania_id: int, ruta: int | None = None) -> list[Advertencia]:
    sql = "SELECT ruta, archivo, advertencias FROM carga WHERE campania_id = ?"
    params: list = [campania_id]
    if ruta is not None:
        sql += " AND ruta = ?"
        params.append(ruta)
    salida: list[Advertencia] = []
    for fila in con.execute(sql, params):
        for a in json.loads(fila["advertencias"] or "[]"):
            detalle = dict(a.get("detalle") or {})
            detalle.setdefault("archivo", fila["archivo"])
            salida.append(Advertencia(tipo=a["tipo"], mensaje=a["mensaje"], detalle=detalle))
    return salida


def reporte_ruta(ruta: int) -> dict:
    """Reporte de una ruta: siempre resuelto, sin pendientes (seccion 7)."""
    with db.conexion() as con:
        origen = campania_activa(con, "ORIGEN")
        actual = campania_activa(con, "ACTUAL")
        if not origen:
            raise ErrorDeNegocio("Primero hay que cargar la campania de origen.")
        if not actual:
            raise ErrorDeNegocio("Todavia no se ha definido la campania actual.")
        cerrada = con.execute(
            "SELECT * FROM ruta_cerrada WHERE campania_id = ? AND ruta = ?", (actual["id"], ruta)
        ).fetchone()
        if not cerrada:
            raise ErrorDeNegocio(
                f"La ruta {ruta} todavia no ha cerrado: falta subir su archivo de la campania actual."
            )

        cuentas_origen, adv_origen = _cargar_cuentas(con, origen["id"], etiqueta=origen["nombre"])
        presentes, adv_actual = _cargar_cuentas(con, actual["id"], ruta=ruta, etiqueta=f"ruta {ruta}")
        universo = {k: c for k, c in cuentas_origen.items() if c.ruta == ruta}
        if not universo:
            raise ErrorDeNegocio(
                f"La campania de origen '{origen['nombre']}' no tiene cuentas en la ruta {ruta}."
            )

        analisis = construir_analisis(
            universo=universo,
            presentes=presentes,
            origen_todos=set(cuentas_origen),
            completo=True,  # ambos lados estan completos el mismo dia que cierra la ruta
            etiqueta_universo=f"ruta {ruta}",
        )
        advertencias = _acotar_advertencias(adv_origen, origen["nombre"]) + adv_actual
        advertencias += _advertencias_de_cargas(con, actual["id"], ruta)
        advertencias += _advertencias_de_cargas(con, origen["id"], None)
        return construir_reporte(
            tipo="RUTA",
            analisis=analisis,
            campania_origen=origen["nombre"],
            campania_actual=actual["nombre"],
            ruta=ruta,
            progreso=progreso(con),
            advertencias=advertencias,
        )


def _acotar_advertencias(advertencias: list[Advertencia], etiqueta: str) -> list[Advertencia]:
    """Evita inundar el reporte cuando el archivo de origen trae muchos duplicados."""
    if len(advertencias) <= 20:
        return advertencias
    resto = len(advertencias) - 20
    return advertencias[:20] + [
        Advertencia(
            tipo="duplicado_conflictivo",
            mensaje=f"...y {resto} advertencia(s) mas de calidad de datos en '{etiqueta}'.",
            detalle={"omitidas": resto},
        )
    ]


def reporte_general() -> dict:
    """Reporte de campana completa; se desbloquea al cerrar todas las rutas (8)."""
    with db.conexion() as con:
        origen = campania_activa(con, "ORIGEN")
        actual = campania_activa(con, "ACTUAL")
        if not origen:
            raise ErrorDeNegocio("Primero hay que cargar la campania de origen.")
        if not actual:
            raise ErrorDeNegocio("Todavia no se ha definido la campania actual.")

        prog = progreso(con)
        cuentas_origen, adv_origen = _cargar_cuentas(con, origen["id"], etiqueta=origen["nombre"])
        presentes, adv_actual = _cargar_cuentas(con, actual["id"], etiqueta=actual["nombre"])

        analisis = construir_analisis(
            universo=cuentas_origen,
            presentes=presentes,
            origen_todos=set(cuentas_origen),
            completo=prog["completo"],
        )
        advertencias = _acotar_advertencias(adv_origen + adv_actual, origen["nombre"])
        advertencias += _advertencias_de_cargas(con, actual["id"])
        advertencias += _advertencias_de_cargas(con, origen["id"])
        return construir_reporte(
            tipo="GENERAL",
            analisis=analisis,
            campania_origen=origen["nombre"],
            campania_actual=actual["nombre"],
            progreso=prog,
            advertencias=advertencias,
        )


def auditoria(limite: int = 200) -> list[dict]:
    with db.conexion() as con:
        return [
            dict(f)
            for f in con.execute(
                "SELECT ts, usuario, accion, detalle, ip FROM auditoria ORDER BY id DESC LIMIT ?",
                (max(1, min(limite, 2000)),),
            )
        ]


__all__ = [
    "ErrorDeNegocio",
    "ArchivoInvalido",
    "Analisis",
    "cargar_campania_origen",
    "definir_campania_actual",
    "subir_ruta",
    "eliminar_ruta",
    "cerrar_campania",
    "purgar_campanias_inactivas",
    "reporte_ruta",
    "reporte_general",
    "estado",
    "auditoria",
]
