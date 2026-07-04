# core/geometry.py
"""
Fase B — Pasos 6, 7, 8 y 9.

Responsabilidades:
  6. Extraer entidades geométricas del DXF.
  7. Sanitizar: unir líneas conectadas, cerrar contornos abiertos.
  8. Filtrar por bounding box: descartar piezas que no caben en la chapa.
  9. Construir objetos Polygon de shapely y actualizar las instancias Piece.

Entidades soportadas:
  Directas : LINE, LWPOLYLINE, POLYLINE, ARC, CIRCLE, SPLINE, ELLIPSE
  Indirectas: INSERT (bloques CAD) → se expanden con virtual_entities()

La expansión de INSERT es crítica para archivos CAD industriales donde los
diseñadores definen geometría dentro de BLOCKS y la referencian con INSERT.
Sin esto, el modelspace parece vacío y la pieza no puede extraerse.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import ezdxf
import numpy as np
from shapely.geometry import Polygon, MultiPolygon, LinearRing
from shapely.ops import linemerge, unary_union
from shapely.validation import make_valid

from config import (
    TOLERANCIA_CIERRE_MM,
    SEGMENTOS_POR_ARCO,
    ESPACIADO_PIEZAS_MM,
)
from models import Piece, Sheet
from utils.logger import get_logger

logger = get_logger(__name__)

# Entidades que se procesan directamente
_ENTIDADES_DIRECTAS = frozenset(
    ("LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "SPLINE", "ELLIPSE")
)


# ══════════════════════════════════════════════════════════════════════════════
# 6. Conversión de entidades a puntos
# ══════════════════════════════════════════════════════════════════════════════

def _arco_a_puntos(
    centro: tuple[float, float],
    radio: float,
    angulo_inicio: float,
    angulo_fin: float,
    segmentos: int = SEGMENTOS_POR_ARCO,
) -> list[tuple[float, float]]:
    cx, cy = centro
    inicio = math.radians(angulo_inicio)
    fin    = math.radians(angulo_fin)
    if fin <= inicio:
        fin += 2 * math.pi
    angulos = np.linspace(inicio, fin, segmentos + 1)
    return [(cx + radio * math.cos(a), cy + radio * math.sin(a)) for a in angulos]


def _circulo_a_puntos(
    centro: tuple[float, float],
    radio: float,
    segmentos: int = SEGMENTOS_POR_ARCO,
) -> list[tuple[float, float]]:
    cx, cy = centro
    angulos = np.linspace(0, 2 * math.pi, segmentos, endpoint=False)
    return [(cx + radio * math.cos(a), cy + radio * math.sin(a)) for a in angulos]


def _spline_a_puntos(
    entidad,
    segmentos: int = SEGMENTOS_POR_ARCO,
) -> list[tuple[float, float]]:
    try:
        bspline = entidad.construction_tool()
        return [(p.x, p.y) for p in bspline.approximate(segments=segmentos)]
    except Exception as e:
        logger.debug("SPLINE no discretizable: %s", e)
        return []


def _ellipse_a_puntos(
    entidad,
    segmentos: int = SEGMENTOS_POR_ARCO,
) -> list[tuple[float, float]]:
    """Discretiza una ELLIPSE de ezdxf en puntos (x, y)."""
    try:
        centro = entidad.dxf.center
        eje_mayor = entidad.dxf.major_axis
        ratio = entidad.dxf.ratio          # semi_minor / semi_major
        inicio = entidad.dxf.start_param   # en radianes
        fin    = entidad.dxf.end_param

        if fin <= inicio:
            fin += 2 * math.pi

        a = math.sqrt(eje_mayor.x**2 + eje_mayor.y**2)  # semi-eje mayor
        b = a * ratio                                      # semi-eje menor
        angulo_rot = math.atan2(eje_mayor.y, eje_mayor.x)

        params = np.linspace(inicio, fin, segmentos + 1)
        puntos = []
        for t in params:
            x_local = a * math.cos(t)
            y_local = b * math.sin(t)
            x = centro.x + x_local * math.cos(angulo_rot) - y_local * math.sin(angulo_rot)
            y = centro.y + x_local * math.sin(angulo_rot) + y_local * math.cos(angulo_rot)
            puntos.append((x, y))
        return puntos
    except Exception as e:
        logger.debug("ELLIPSE no discretizable: %s", e)
        return []


def _entidad_a_segmentos(entidad) -> list[list[tuple[float, float]]]:
    """
    Convierte una entidad DXF a una lista de segmentos (x, y).
    Retorna lista vacía si el tipo no está soportado o falla la conversión.
    """
    tipo = entidad.dxftype()
    segs: list[list[tuple[float, float]]] = []

    try:
        if tipo == "LINE":
            p1 = entidad.dxf.start
            p2 = entidad.dxf.end
            segs.append([(p1.x, p1.y), (p2.x, p2.y)])

        elif tipo == "LWPOLYLINE":
            puntos = [(v[0], v[1]) for v in entidad.get_points()]
            if len(puntos) >= 2:
                if entidad.closed and puntos[0] != puntos[-1]:
                    puntos.append(puntos[0])
                segs.append(puntos)

        elif tipo == "POLYLINE":
            # Formato DXF antiguo (pre-R2000). Vértices como entidades separadas.
            try:
                puntos = [(v.dxf.location.x, v.dxf.location.y)
                          for v in entidad.vertices]
                if len(puntos) >= 2:
                    if entidad.is_closed and puntos[0] != puntos[-1]:
                        puntos.append(puntos[0])
                    segs.append(puntos)
            except Exception:
                pass

        elif tipo == "ARC":
            pts = _arco_a_puntos(
                centro        = (entidad.dxf.center.x, entidad.dxf.center.y),
                radio         = entidad.dxf.radius,
                angulo_inicio = entidad.dxf.start_angle,
                angulo_fin    = entidad.dxf.end_angle,
            )
            if pts:
                segs.append(pts)

        elif tipo == "CIRCLE":
            pts = _circulo_a_puntos(
                centro = (entidad.dxf.center.x, entidad.dxf.center.y),
                radio  = entidad.dxf.radius,
            )
            if pts:
                segs.append(pts + [pts[0]])

        elif tipo == "SPLINE":
            pts = _spline_a_puntos(entidad)
            if pts:
                segs.append(pts)

        elif tipo == "ELLIPSE":
            pts = _ellipse_a_puntos(entidad)
            if pts:
                segs.append(pts)

    except Exception as e:
        logger.debug("Error procesando entidad %s: %s", tipo, e)

    return segs


# ══════════════════════════════════════════════════════════════════════════════
# Extracción principal — con soporte a INSERT/BLOCK
# ══════════════════════════════════════════════════════════════════════════════

def extraer_segmentos_dxf(ruta_dxf: Path) -> list[list[tuple[float, float]]]:
    """
    Abre un DXF y extrae todos los segmentos geométricos del modelspace.

    Maneja dos fuentes de geometría:
      1. Entidades directas (LINE, LWPOLYLINE, POLYLINE, ARC, CIRCLE, SPLINE, ELLIPSE)
      2. Entidades INSERT → se expanden con virtual_entities() para obtener
         la geometría real definida en el BLOCK referenciado, con su
         transformación (posición, rotación, escala) ya aplicada.

    Parameters
    ----------
    ruta_dxf : Path
        Ruta al archivo DXF.

    Returns
    -------
    list[list[tuple[float, float]]]
        Lista de segmentos. Cada segmento es una lista de (x, y).

    Raises
    ------
    IOError
        Si el archivo DXF no puede ser leído.
    """
    try:
        doc = ezdxf.readfile(str(ruta_dxf))
    except Exception as e:
        raise IOError(f"No se pudo leer el DXF '{ruta_dxf.name}': {e}") from e

    msp      = doc.modelspace()
    segmentos: list[list[tuple[float, float]]] = []

    # Para diagnóstico: registrar qué tipos se encontraron
    tipos_directos:  set[str] = set()
    tipos_en_blocks: set[str] = set()
    inserts_expandidos = 0

    for entidad in msp:
        tipo = entidad.dxftype()

        if tipo == "INSERT":
            # ── Expandir bloque referenciado ──────────────────────────────
            # virtual_entities() devuelve copias de las entidades del BLOCK
            # con la transformación del INSERT ya aplicada (dx, dy, rotación, escala).
            try:
                for virtual in entidad.virtual_entities():
                    tipo_v = virtual.dxftype()
                    tipos_en_blocks.add(tipo_v)
                    if tipo_v in _ENTIDADES_DIRECTAS:
                        segmentos.extend(_entidad_a_segmentos(virtual))
                inserts_expandidos += 1
            except Exception as e:
                logger.debug("INSERT no expandible en '%s': %s", ruta_dxf.name, e)

        elif tipo in _ENTIDADES_DIRECTAS:
            tipos_directos.add(tipo)
            segmentos.extend(_entidad_a_segmentos(entidad))

        else:
            tipos_directos.add(tipo)  # registrar aunque no lo procesemos

    # ── Log diagnóstico ───────────────────────────────────────────────────
    if inserts_expandidos:
        logger.debug(
            "'%s': %d INSERT expandidos → tipos en bloques: %s",
            ruta_dxf.name, inserts_expandidos, tipos_en_blocks,
        )
    logger.debug(
        "'%s': %d segmentos | directos=%s | blocks=%s",
        ruta_dxf.name, len(segmentos), tipos_directos, tipos_en_blocks,
    )

    return segmentos


# ══════════════════════════════════════════════════════════════════════════════
# 7. Sanitización: unir segmentos y cerrar contornos
# ══════════════════════════════════════════════════════════════════════════════

def _segmentos_a_linestrings(segmentos: list[list[tuple[float, float]]]):
    from shapely.geometry import LineString
    result = []
    for seg in segmentos:
        if len(seg) >= 2:
            try:
                ls = LineString(seg)
                if not ls.is_empty and ls.length > 0:
                    result.append(ls)
            except Exception:
                pass
    return result


def sanitizar_geometria(
    segmentos: list[list[tuple[float, float]]],
    tolerancia_mm: float = TOLERANCIA_CIERRE_MM,
) -> Optional[Polygon]:
    """
    Convierte segmentos crudos del DXF en un Polygon de shapely válido.

    Intenta cerrar contornos con tolerancias progresivas (1mm → 5mm → 10mm)
    para ser más robusto con archivos CAD que tienen pequeñas imprecisiones.

    Parameters
    ----------
    segmentos : list[list[tuple[float, float]]]
        Salida de extraer_segmentos_dxf().
    tolerancia_mm : float
        Tolerancia base. Se incrementa progresivamente si falla.

    Returns
    -------
    Polygon | None
        Polígono válido del contorno exterior, o None si no se pudo construir.
    """
    if not segmentos:
        return None

    linestrings = _segmentos_a_linestrings(segmentos)
    if not linestrings:
        return None

    # Intentar con tolerancias progresivas
    tolerancias = sorted({tolerancia_mm, 5.0, 10.0, 20.0})

    for tolerancia in tolerancias:
        poly = _intentar_construir_polygon(linestrings, tolerancia)
        if poly is not None:
            if tolerancia > tolerancia_mm:
                logger.debug(
                    "Polígono construido con tolerancia %.1fmm (base: %.1fmm)",
                    tolerancia, tolerancia_mm,
                )
            return poly

    return None


def _intentar_construir_polygon(
    linestrings: list,
    tolerancia: float,
) -> Optional[Polygon]:
    """Intenta construir un Polygon con una tolerancia dada."""
    from shapely.geometry import LineString, MultiLineString

    merged = linemerge(linestrings)
    candidatas = (
        [merged] if isinstance(merged, LineString) else
        list(merged.geoms) if isinstance(merged, MultiLineString) else
        []
    )

    poligonos: list[Polygon] = []

    for linea in candidatas:
        coords = list(linea.coords)
        if len(coords) < 3:
            continue

        inicio = coords[0]
        fin    = coords[-1]
        dist   = math.dist(inicio, fin)

        if dist <= tolerancia and dist >= 0:
            coords.append(inicio)

        if coords[0] != coords[-1]:
            continue

        try:
            ring = LinearRing(coords)
            if ring.is_valid and not ring.is_empty:
                poly = Polygon(ring)
                if poly.area > 0:
                    poligonos.append(poly)
        except Exception:
            pass

    if not poligonos:
        return None

    poligono_principal = max(poligonos, key=lambda p: p.area)

    if not poligono_principal.is_valid:
        poligono_principal = make_valid(poligono_principal)

    if isinstance(poligono_principal, MultiPolygon):
        poligono_principal = max(poligono_principal.geoms, key=lambda p: p.area)

    if not isinstance(poligono_principal, Polygon) or poligono_principal.is_empty:
        return None

    return poligono_principal


# ══════════════════════════════════════════════════════════════════════════════
# 8. Filtro por bounding box
# ══════════════════════════════════════════════════════════════════════════════

def pasa_filtro_bbox(
    polygon: Polygon,
    sheet: Sheet,
    espaciado_mm: float = ESPACIADO_PIEZAS_MM,
) -> bool:
    min_x, min_y, max_x, max_y = polygon.bounds
    ancho_pieza = max_x - min_x
    alto_pieza  = max_y - min_y
    margen = espaciado_mm * 2
    return (
        ancho_pieza <= (sheet.ancho - margen) and
        alto_pieza  <= (sheet.alto  - margen)
    )


# ══════════════════════════════════════════════════════════════════════════════
# 9. Procesamiento de grupo
# ══════════════════════════════════════════════════════════════════════════════

def procesar_grupo(
    piezas: list[Piece],
    sheet: Sheet,
) -> tuple[list[Piece], list[Piece]]:
    """
    Ejecuta los pasos 6-7-8-9 para todas las piezas de un espesor.

    Cachea la geometría por archivo (una lectura de DXF por archivo único,
    independientemente de cuántas instancias haya).

    Returns
    -------
    tuple[list[Piece], list[Piece]]
        (piezas_validas, piezas_descartadas)
    """
    logger.info(
        "Procesando geometría: %.1fmm | %d instancias | chapa %g×%g mm",
        sheet.espesor, len(piezas), sheet.ancho, sheet.alto,
    )

    cache_geo: dict[Path, Optional[Polygon]] = {}
    validas:     list[Piece] = []
    descartadas: list[Piece] = []

    for pieza in piezas:
        ruta = pieza.origen_dxf

        if ruta not in cache_geo:
            cache_geo[ruta] = _extraer_y_sanitizar(ruta)

        polygon = cache_geo[ruta]

        if polygon is None:
            logger.error(
                "Sin geometría válida: '%s' — se descarta", ruta.name,
            )
            descartadas.append(pieza)
            continue

        if not pasa_filtro_bbox(polygon, sheet):
            min_x, min_y, max_x, max_y = polygon.bounds
            logger.error(
                "Pieza más grande que la chapa: '%s' (%.1f×%.1fmm > %.0f×%.0fmm) — descartada",
                ruta.name, max_x - min_x, max_y - min_y, sheet.ancho, sheet.alto,
            )
            descartadas.append(pieza)
            continue

        pieza.polygon_coords = list(polygon.exterior.coords)
        pieza.bbox           = polygon.bounds
        validas.append(pieza)

    logger.info(
        "  Resultado: %d válidas | %d descartadas",
        len(validas), len(descartadas),
    )
    return validas, descartadas


def _extraer_y_sanitizar(ruta: Path) -> Optional[Polygon]:
    """Extrae y sanitiza la geometría de un DXF. Maneja todas las excepciones."""
    try:
        segmentos = extraer_segmentos_dxf(ruta)
        if not segmentos:
            logger.warning(
                "Sin segmentos extraídos de '%s' — puede ser un archivo con "
                "geometría en entidades no soportadas (HATCH, DIMENSION, etc.)",
                ruta.name,
            )
            return None
        return sanitizar_geometria(segmentos)
    except IOError as e:
        logger.error("%s", e)
        return None
    except Exception as e:
        logger.error("Error inesperado en '%s': %s", ruta.name, e)
        return None
