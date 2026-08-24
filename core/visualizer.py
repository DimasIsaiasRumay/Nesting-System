# core/visualizer.py
"""
Fase D — Paso 13.

Responsabilidad:
  Generar un archivo PNG de preview por cada NestResult, mostrando
  las piezas posicionadas sobre la chapa con colores distintos,
  etiquetas de nombre y métricas de eficiencia.

Dependencias: matplotlib, shapely (ya instalados).
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
from matplotlib.patches import Polygon as MplPolygon
from matplotlib.collections import PatchCollection
from shapely.affinity import translate, rotate

from models import NestResult, PlacedPiece
from utils.logger import get_logger

logger = get_logger(__name__)

# Paleta de colores para las piezas — cíclica si hay más piezas que colores
_PALETA = [
    "#4E79A7", "#F28E2B", "#E15759", "#76B7B2", "#59A14F",
    "#EDC948", "#B07AA1", "#FF9DA7", "#9C755F", "#BAB0AC",
    "#499894", "#86BCB6", "#D37295", "#FABFD2", "#8CD17D",
]


def _poligono_posicionado(pp: PlacedPiece):
    """Aplica la transformación (rotación + traslación) al polígono de la pieza."""
    from shapely.geometry import Polygon
    poly = Polygon(pp.piece.polygon_coords)
    if pp.angle != 0.0:
        poly = rotate(poly, pp.angle, origin="centroid", use_radians=False)
    # Normalizar al origen antes de trasladar
    min_x, min_y, _, _ = poly.bounds
    poly = translate(poly, -min_x + pp.dx, -min_y + pp.dy)
    return poly


def generar_preview(
    resultado: NestResult,
    ruta_salida: Path,
    dpi: int = 150,
) -> Path:
    """
    Genera un PNG con el layout de una chapa.

    Muestra:
      - Contorno de la chapa en gris
      - Cada pieza con un color distinto y su nombre como etiqueta
      - Título con espesor, número de chapa y eficiencia
      - Advertencia si la solución es parcial (timeout)

    Parameters
    ----------
    resultado : NestResult
        Resultado del nesting para una chapa.
    ruta_salida : Path
        Ruta completa donde guardar el PNG.
    dpi : int
        Resolución del PNG. 150 es buena relación calidad/tamaño.

    Returns
    -------
    Path
        Ruta del archivo PNG generado.
    """
    sheet = resultado.sheet

    # ── Calcular tamaño de figura proporcional a la chapa ─────────────────
    ratio      = sheet.alto / sheet.ancho
    fig_ancho  = 12.0
    fig_alto   = fig_ancho * ratio + 2.0   # +2 para título y leyenda
    fig_alto   = max(fig_alto, 6.0)

    fig, ax = plt.subplots(figsize=(fig_ancho, fig_alto))

    # ── Fondo y contorno de la chapa ──────────────────────────────────────
    chapa_rect = plt.Rectangle(
        (0, 0), sheet.ancho, sheet.alto,
        linewidth=1.5, edgecolor="#333333",
        facecolor="#F5F5F0", zorder=0,
    )
    ax.add_patch(chapa_rect)

    # ── Dibujar cada pieza ────────────────────────────────────────────────
    leyenda_items: list[mpatches.Patch] = []
    colores_usados: dict[str, str] = {}

    for i, pp in enumerate(resultado.placed):
        try:
            poly = _poligono_posicionado(pp)
        except Exception as e:
            logger.warning("No se pudo dibujar pieza '%s': %s", pp.piece.nombre, e)
            continue

        # Asignar color por nombre de pieza (misma pieza = mismo color)
        nombre = pp.piece.nombre
        if nombre not in colores_usados:
            idx = len(colores_usados) % len(_PALETA)
            colores_usados[nombre] = _PALETA[idx]
        color = colores_usados[nombre]

        # Coordenadas del polígono exterior
        coords = list(poly.exterior.coords)
        xs = [c[0] for c in coords]
        ys = [c[1] for c in coords]

        # Parche relleno
        patch = plt.Polygon(
            list(zip(xs, ys)),
            closed=True,
            facecolor=color,
            edgecolor="#333333",
            linewidth=0.6,
            alpha=0.80,
            zorder=2,
        )
        ax.add_patch(patch)

        # Etiqueta en el centroide de la pieza
        cx, cy = poly.centroid.x, poly.centroid.y
        label = pp.piece.nombre
        if len(label) > 14:
            label = label[:13] + "…"
        ax.text(
            cx, cy, label,
            fontsize=5.5, ha="center", va="center",
            color="white", fontweight="bold",
            zorder=3,
            bbox=dict(
                boxstyle="round,pad=0.15",
                facecolor=color,
                edgecolor="none",
                alpha=0.6,
            ),
        )

    # ── Dibujar retazos recuperables ──────────────────────────────────────
    # Hachurado sobre el fondo, por debajo de las piezas: sirve para
    # verificar de un vistazo que el rectángulo no pisa material cortado.
    for retazo in resultado.retazos:
        ax.add_patch(plt.Rectangle(
            (retazo.x, retazo.y), retazo.ancho, retazo.alto,
            facecolor="#76B7B2", edgecolor="#2C6E6A",
            linewidth=1.2, linestyle="--",
            alpha=0.35, hatch="//", zorder=1,
        ))
        ax.text(
            retazo.x + retazo.ancho / 2,
            retazo.y + retazo.alto / 2,
            retazo.medida,
            fontsize=6, ha="center", va="center",
            color="#1F4E4B", fontweight="bold", zorder=1.5,
        )

    if resultado.retazos:
        leyenda_items.append(mpatches.Patch(
            facecolor="#76B7B2", edgecolor="#2C6E6A",
            alpha=0.35, hatch="//", label="Retazo recuperable",
        ))

    # ── Leyenda: un item por nombre único de pieza ─────────────────────────
    for nombre, color in colores_usados.items():
        label_corto = nombre if len(nombre) <= 20 else nombre[:19] + "…"
        leyenda_items.append(
            mpatches.Patch(facecolor=color, edgecolor="#555", label=label_corto)
        )

    if leyenda_items:
        ax.legend(
            handles=leyenda_items,
            loc="upper left",
            bbox_to_anchor=(1.01, 1.0),
            borderaxespad=0,
            fontsize=7,
            title="Piezas",
            title_fontsize=8,
            framealpha=0.9,
        )

    # ── Configurar ejes ───────────────────────────────────────────────────
    ax.set_xlim(-sheet.ancho * 0.02, sheet.ancho * 1.02)
    ax.set_ylim(-sheet.alto * 0.02, sheet.alto * 1.08)
    ax.set_aspect("equal")
    ax.set_xlabel("X (mm)", fontsize=9)
    ax.set_ylabel("Y (mm)", fontsize=9)
    ax.tick_params(labelsize=8)
    ax.grid(True, linestyle="--", alpha=0.3, zorder=1)

    # ── Título ────────────────────────────────────────────────────────────
    parcial_txt = "  ⚠ solución parcial (timeout)" if resultado.es_parcial else ""
    titulo = (
        f"Espesor {sheet.espesor} mm  |  Chapa #{sheet.numero}  |  "
        f"{resultado.cantidad_piezas} piezas  |  "
        f"Eficiencia: {resultado.eficiencia:.1f}%  |  "
        f"Retazo: {resultado.porcentaje_retazo:.1f}%  |  "
        f"Scrap: {resultado.porcentaje_scrap:.1f}%"
        f"{parcial_txt}"
    )
    ax.set_title(titulo, fontsize=10, pad=10)

    # ── Guardar ───────────────────────────────────────────────────────────
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(str(ruta_salida), dpi=dpi, bbox_inches="tight")
    plt.close(fig)

    logger.info("Preview generado: %s", ruta_salida.name)
    return ruta_salida


def generar_previews_grupo(
    resultados: list[NestResult],
    carpeta_salida: Path,
) -> list[Path]:
    """
    Genera un PNG por cada NestResult de un grupo de espesor.

    Parameters
    ----------
    resultados : list[NestResult]
        Lista de NestResult para un espesor (output de nesting.anidar_grupo).
    carpeta_salida : Path
        Carpeta donde guardar los PNG.

    Returns
    -------
    list[Path]
        Rutas a los PNG generados.
    """
    rutas: list[Path] = []
    for resultado in resultados:
        nombre_archivo = resultado.sheet.nombre_archivo + "_preview.png"
        ruta = carpeta_salida / nombre_archivo
        try:
            generar_preview(resultado, ruta)
            rutas.append(ruta)
        except Exception as e:
            logger.error(
                "Error generando preview '%s': %s",
                nombre_archivo, e,
            )
    return rutas
