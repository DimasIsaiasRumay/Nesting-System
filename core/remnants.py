# core/remnants.py
"""
Fase C bis — Paso 12b.

Responsabilidad:
  Convertir el sobrante de cada chapa en retazos con medidas conocidas.

El nesting deja una métrica de eficiencia: un porcentaje. Ese número no
sirve para comprar ni para recuperar material, porque no distingue entre
un recorte de 400×1200 que vuelve al rack y el mismo porcentaje repartido
en huecos de 20 mm entre piezas. Este módulo hace esa distinción.

Procedimiento:
  1. Región libre = chapa − (piezas colocadas + espaciado de corte).
     El resultado suele ser un MultiPolygon: varias islas de material libre.
  2. Cada isla se rasteriza a una grilla booleana. Una celda se marca libre
     solo si está ÍNTEGRAMENTE dentro de la isla, así el retazo informado
     nunca invade material ya cortado.
  3. Sobre esa grilla se busca el rectángulo máximo inscrito con el
     algoritmo de histograma (O(filas × columnas)), restringido a que
     ambos lados superen el mínimo útil.
  4. El rectángulo encontrado se borra de la grilla y se repite, hasta
     agotar los retazos válidos o llegar al máximo por chapa.

Por qué un rectángulo y no el polígono libre: en planta el retazo se
guarda en un rack y se vuelve a cortar. El dato accionable es "tengo un
recorte de 400×1200", no la forma exacta del sobrante.

Dependencias: shapely, numpy (ya instalados).
"""

from __future__ import annotations

from typing import Optional

import numpy as np
from shapely.geometry import Polygon, MultiPolygon, box
from shapely.ops import unary_union
from shapely.prepared import prep
from shapely.affinity import translate, rotate

from config import (
    ESPACIADO_PIEZAS_MM,
    RETAZO_LADO_MIN_MM,
    RETAZO_AREA_MIN_MM2,
    RETAZO_MARGEN_BORDE_MM,
    RETAZO_MAX_POR_CHAPA,
    RETAZO_PASO_MM,
)
from models import NestResult, PlacedPiece, Remnant, Sheet
from utils.logger import get_logger

logger = get_logger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# 1. Región libre de la chapa
# ══════════════════════════════════════════════════════════════════════════════

def _poligono_colocado(pp: PlacedPiece) -> Optional[Polygon]:
    """
    Reconstruye el polígono de una pieza en su posición final.

    Replica la transformación de exporter/visualizer: rotar sobre el
    centroide, normalizar al origen y trasladar a (dx, dy).
    """
    if not pp.piece.tiene_geometria:
        return None
    poly = Polygon(pp.piece.polygon_coords)
    if pp.angle != 0.0:
        poly = rotate(poly, pp.angle, origin="centroid", use_radians=False)
    min_x, min_y, _, _ = poly.bounds
    return translate(poly, -min_x + pp.dx, -min_y + pp.dy)


def calcular_region_libre(
    placed: list[PlacedPiece],
    sheet: Sheet,
    espaciado: float = ESPACIADO_PIEZAS_MM,
    margen_borde: float = RETAZO_MARGEN_BORDE_MM,
):
    """
    Calcula el material que queda libre en la chapa tras el corte.

    Las piezas se dilatan por `espaciado` porque el material pegado al
    borde de un corte no es recuperable: se lo lleva el kerf de la
    máquina y la separación mínima entre trazos.

    Parameters
    ----------
    placed : list[PlacedPiece]
        Piezas posicionadas en la chapa.
    sheet : Sheet
        Chapa sobre la que se cortó.
    espaciado : float
        Dilatación aplicada a cada pieza, en mm.
    margen_borde : float
        Banda perimetral de la chapa que se descarta (amarre, corte de
        escuadra), en mm.

    Returns
    -------
    Polygon | MultiPolygon
        Región libre. Puede ser un polígono vacío si no queda material.
    """
    chapa = box(
        margen_borde,
        margen_borde,
        sheet.ancho - margen_borde,
        sheet.alto  - margen_borde,
    )

    if chapa.is_empty or chapa.area <= 0:
        return Polygon()

    ocupado = []
    for pp in placed:
        poly = _poligono_colocado(pp)
        if poly is None or poly.is_empty:
            continue
        ocupado.append(poly.buffer(espaciado))

    if not ocupado:
        return chapa

    return chapa.difference(unary_union(ocupado))


# ══════════════════════════════════════════════════════════════════════════════
# 2. Rasterización de una región a grilla booleana
# ══════════════════════════════════════════════════════════════════════════════

def _rasterizar(region: Polygon, paso: float) -> tuple[np.ndarray, float, float]:
    """
    Convierte un polígono en una máscara booleana de celdas libres.

    Una celda vale True solo si el cuadrado completo está contenido en la
    región. Ese criterio es deliberadamente conservador: el rectángulo que
    salga de la máscara está garantizado dentro del material libre, sin
    necesidad de verificarlo después.

    Returns
    -------
    tuple[np.ndarray, float, float]
        (máscara[fila][columna], origen_x, origen_y) donde la celda
        (f, c) cubre el cuadrado que arranca en
        (origen_x + c·paso, origen_y + f·paso).
    """
    min_x, min_y, max_x, max_y = region.bounds
    n_cols = int((max_x - min_x) // paso)
    n_filas = int((max_y - min_y) // paso)

    if n_cols <= 0 or n_filas <= 0:
        return np.zeros((0, 0), dtype=bool), min_x, min_y

    # prep() acelera miles de consultas de contención sobre la misma geometría
    region_prep = prep(region)
    mascara = np.zeros((n_filas, n_cols), dtype=bool)

    for f in range(n_filas):
        y0 = min_y + f * paso
        y1 = y0 + paso
        for c in range(n_cols):
            x0 = min_x + c * paso
            if region_prep.contains(box(x0, y0, x0 + paso, y1)):
                mascara[f, c] = True

    return mascara, min_x, min_y


# ══════════════════════════════════════════════════════════════════════════════
# 3. Rectángulo máximo inscrito sobre la grilla
# ══════════════════════════════════════════════════════════════════════════════

def _mayor_rectangulo(
    mascara: np.ndarray,
    lado_min_celdas: int,
) -> Optional[tuple[int, int, int, int]]:
    """
    Encuentra el rectángulo de área máxima formado por celdas True.

    Algoritmo clásico de histograma: recorriendo fila por fila se mantiene,
    para cada columna, cuántas celdas libres consecutivas hay hacia arriba.
    Ese vector es un histograma y el mayor rectángulo dentro de él se
    resuelve con una pila en tiempo lineal. Total: O(filas × columnas).

    Solo se consideran candidatos cuyos DOS lados llegan a `lado_min_celdas`.
    Sin esa restricción gana siempre la tira larga y finita — mucha área,
    cero valor en planta.

    Parameters
    ----------
    mascara : np.ndarray
        Matriz booleana de celdas libres.
    lado_min_celdas : int
        Mínimo de celdas que debe medir cada lado.

    Returns
    -------
    tuple[int, int, int, int] | None
        (fila_inicial, columna_inicial, alto_celdas, ancho_celdas)
        o None si ningún rectángulo cumple el mínimo.
    """
    if mascara.size == 0:
        return None

    n_filas, n_cols = mascara.shape
    alturas = np.zeros(n_cols, dtype=int)

    mejor: Optional[tuple[int, int, int, int]] = None
    mejor_area = 0

    for f in range(n_filas):
        # Altura de la columna: celdas libres consecutivas terminando en esta fila
        alturas = np.where(mascara[f], alturas + 1, 0)

        # Mayor rectángulo en el histograma `alturas`
        pila: list[tuple[int, int]] = []   # (columna_inicio, altura)

        for c in range(n_cols + 1):
            altura_actual = int(alturas[c]) if c < n_cols else 0
            inicio = c

            while pila and pila[-1][1] > altura_actual:
                col_inicio, altura = pila.pop()
                ancho = c - col_inicio

                if altura >= lado_min_celdas and ancho >= lado_min_celdas:
                    area = altura * ancho
                    if area > mejor_area:
                        mejor_area = area
                        mejor = (f - altura + 1, col_inicio, altura, ancho)

                inicio = col_inicio

            pila.append((inicio, altura_actual))

    return mejor


def _extraer_rectangulos(
    mascara: np.ndarray,
    lado_min_celdas: int,
    maximo: int,
) -> list[tuple[int, int, int, int]]:
    """
    Extrae rectángulos sucesivos: el mayor, se borra de la máscara, y otra vez.

    Una chapa rara vez deja un único retazo aprovechable — típicamente
    queda una franja al costado y otra arriba. Extraer solo el mayor
    perdería la segunda.
    """
    rectangulos: list[tuple[int, int, int, int]] = []
    trabajo = mascara.copy()

    for _ in range(maximo):
        rect = _mayor_rectangulo(trabajo, lado_min_celdas)
        if rect is None:
            break
        rectangulos.append(rect)

        f0, c0, alto, ancho = rect
        trabajo[f0:f0 + alto, c0:c0 + ancho] = False

    return rectangulos


# ══════════════════════════════════════════════════════════════════════════════
# 4. Función principal del módulo
# ══════════════════════════════════════════════════════════════════════════════

def extraer_retazos(
    placed: list[PlacedPiece],
    sheet: Sheet,
    espaciado: float = ESPACIADO_PIEZAS_MM,
    margen_borde: float = RETAZO_MARGEN_BORDE_MM,
    lado_min: float = RETAZO_LADO_MIN_MM,
    area_min: float = RETAZO_AREA_MIN_MM2,
    paso: float = RETAZO_PASO_MM,
    maximo: int = RETAZO_MAX_POR_CHAPA,
) -> list[Remnant]:
    """
    Calcula los retazos recuperables de una chapa ya anidada.

    Este es el punto de entrada del módulo: encadena el cálculo de la
    región libre, la rasterización y la búsqueda de rectángulos, y
    devuelve el resultado como objetos listos para registrar en stock.

    Parameters
    ----------
    placed : list[PlacedPiece]
        Piezas posicionadas en la chapa.
    sheet : Sheet
        Chapa sobre la que se cortó.
    espaciado, margen_borde, lado_min, area_min, paso, maximo
        Ver config.py. Los defaults son los valores de planta.

    Returns
    -------
    list[Remnant]
        Retazos ordenados de mayor a menor área. Lista vacía si el
        sobrante no alcanza el tamaño útil.
    """
    region = calcular_region_libre(placed, sheet, espaciado, margen_borde)

    if region.is_empty:
        return []

    # Normalizar a lista de polígonos: la región libre casi siempre está
    # partida en islas por las piezas colocadas.
    if isinstance(region, MultiPolygon):
        islas = list(region.geoms)
    elif isinstance(region, Polygon):
        islas = [region]
    else:
        # GeometryCollection u otro: quedarse solo con las partes con área
        islas = [g for g in getattr(region, "geoms", []) if isinstance(g, Polygon)]

    lado_min_celdas = max(1, int(np.ceil(lado_min / paso)))
    candidatos: list[Remnant] = []

    for isla in islas:
        # Descarte barato antes de rasterizar: una isla que no llega al
        # área o al lado mínimo no puede contener un retazo válido.
        if isla.is_empty or isla.area < area_min:
            continue
        min_x, min_y, max_x, max_y = isla.bounds
        if (max_x - min_x) < lado_min or (max_y - min_y) < lado_min:
            continue

        mascara, origen_x, origen_y = _rasterizar(isla, paso)
        if mascara.size == 0:
            continue

        for f0, c0, alto_celdas, ancho_celdas in _extraer_rectangulos(
            mascara, lado_min_celdas, maximo
        ):
            retazo = Remnant(
                espesor      = sheet.espesor,
                ancho        = ancho_celdas * paso,
                alto         = alto_celdas * paso,
                x            = origen_x + c0 * paso,
                y            = origen_y + f0 * paso,
                chapa_numero = sheet.numero,
            )
            if retazo.area >= area_min:
                candidatos.append(retazo)

    # El máximo aplica a la chapa entera, no a cada isla
    candidatos.sort(key=lambda r: r.area, reverse=True)
    retazos = candidatos[:maximo]

    if retazos:
        logger.info(
            "  Chapa #%d: %d retazo(s) recuperable(s) → %s",
            sheet.numero,
            len(retazos),
            " | ".join(r.medida for r in retazos),
        )
    else:
        logger.debug(
            "  Chapa #%d: sin retazos sobre el mínimo "
            "(lado ≥ %.0f mm y área ≥ %.0f mm²) — el sobrante es scrap",
            sheet.numero, lado_min, area_min,
        )

    return retazos


def extraer_retazos_de_resultado(
    resultado: NestResult,
    **kwargs,
) -> list[Remnant]:
    """
    Atajo sobre extraer_retazos() para trabajar directo con un NestResult.
    """
    return extraer_retazos(resultado.placed, resultado.sheet, **kwargs)
