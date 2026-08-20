"""Gráficas del tablero (Altair).

Dos gráficas, ambas de una sola serie, porque las dos responden a la misma
pregunta: magnitud comparada entre categorías. Al ser serie única no hay
leyenda (el título nombra la serie) y el color no carga significado por sí
solo: cada barra lleva su valor como etiqueta directa y la tabla equivalente
está justo debajo en la misma pestaña.

Colores validados contra la superficie clara del tema (.streamlit/config.toml):
rojo de estado crítico para lo que se pierde, azul para lo que se recupera;
ambos con contraste >= 3:1.
"""
from __future__ import annotations

import altair as alt
import pandas as pd

ROJO_CRITICO = "#d03b3b"   # salidas sin pago
AZUL = "#2a78d6"           # recuperación
TINTA_SECUNDARIA = "#52514e"
REJILLA = "#e8e8e6"

ORDEN_TEMPORALIDAD = ["IM", "MNI", "Mora 1", "Mora 2", "Mora 3"]


def _eje_x(titulo: str) -> alt.X:
    return alt.X(
        "valor:Q",
        title=titulo,
        axis=alt.Axis(
            grid=True, gridColor=REJILLA, domain=False, tickSize=0, tickCount=6,
            labelColor=TINTA_SECUNDARIA, titleColor=TINTA_SECUNDARIA, titleFontWeight="normal",
        ),
    )


def _barras(df: pd.DataFrame, orden, titulo_x: str, color: str, tooltip) -> alt.LayerChart:
    base = alt.Chart(df).encode(
        y=alt.Y(
            "categoria:N",
            sort=orden,
            title=None,
            axis=alt.Axis(domain=False, tickSize=0, labelFontSize=13, labelColor="#1c2333"),
        ),
        x=_eje_x(titulo_x),
        tooltip=tooltip,
    )
    barras = base.mark_bar(color=color, cornerRadiusEnd=4, height=18)
    etiquetas = base.mark_text(align="left", dx=6, fontSize=12, color=TINTA_SECUNDARIA).encode(text="etiqueta:N")
    return (
        (barras + etiquetas)
        .properties(height=max(120, 30 * len(df)), width=560)
        .configure_view(strokeWidth=0)
    )


def retiradas_por_temporalidad(filas: list[dict]) -> alt.LayerChart | None:
    """Cuentas retiradas sin pago en cada temporalidad (orden del catálogo)."""
    datos = [f for f in filas if f["temporalidad"] in ORDEN_TEMPORALIDAD]
    if not datos or not any(f["cuentas"] for f in datos):
        return None
    df = pd.DataFrame(
        [
            {
                "categoria": f["temporalidad"],
                "valor": f["cuentas"],
                "etiqueta": f"{f['cuentas']}",
                "Saldo": f["saldo"],
                "% de esa temporalidad": f["pct_de_temporalidad"],
            }
            for f in datos
        ]
    )
    return _barras(
        df,
        ORDEN_TEMPORALIDAD,
        "Cuentas retiradas sin pago",
        ROJO_CRITICO,
        [
            alt.Tooltip("categoria:N", title="Temporalidad"),
            alt.Tooltip("valor:Q", title="Retiradas", format=","),
            alt.Tooltip("Saldo:Q", title="Saldo", format="$,.2f"),
            alt.Tooltip("% de esa temporalidad:Q", title="% de esa temporalidad", format=".2f"),
        ],
    )


def top_rutas_recuperacion(filas: list[dict]) -> alt.LayerChart | None:
    """Rutas ordenadas por cuentas que pagaron (incluye los empates del corte)."""
    if not filas:
        return None
    df = pd.DataFrame(
        [
            {
                "categoria": f"Ruta {f['ruta']}",
                "valor": f["cuentas"],
                "etiqueta": f"{f['cuentas']} ({f['pct']:.1f}%)",
                "Saldo": f["saldo"],
                "Total de la ruta": f["total"],
            }
            for f in filas
        ]
    )
    orden = df.sort_values("valor", ascending=False)["categoria"].tolist()
    return _barras(
        df,
        orden,
        "Cuentas que pagaron",
        AZUL,
        [
            alt.Tooltip("categoria:N", title="Ruta"),
            alt.Tooltip("valor:Q", title="Cuentas que pagaron", format=","),
            alt.Tooltip("Saldo:Q", title="Saldo recuperado", format="$,.2f"),
            alt.Tooltip("Total de la ruta:Q", title="Total de la ruta", format=","),
        ],
    )
