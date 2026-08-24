# core/nesting.py
"""
Fase C — Pasos 11 y 12.

Responsabilidades:
  11. Motor de nesting: posicionar piezas en chapas usando Bottom-Left Fill
      optimizado con algoritmo genético (DEAP) para el orden y rotación.
  12. Validar el layout resultante (sin solapamientos) y calcular eficiencia.

Estrategia de performance (crítico para lotes grandes):
  - El GA usa PASO_GRILLA_GA (grande, ej: 50mm) para evaluar miles de individuos
    rápidamente. La grilla gruesa es suficiente para comparar alternativas.
  - La solución ganadora se reconstruye con PASO_GRILLA_FINAL (fino, ej: 10mm)
    una sola vez, para el layout definitivo.
  - El timeout corta el GA y devuelve la mejor solución parcial encontrada.

Dependencias: shapely, deap, numpy (todos instalados).
"""

from __future__ import annotations

import math
import random
import time
from typing import Optional

import numpy as np
from shapely.geometry import Polygon, box
from shapely.affinity import translate, rotate

from config import (
    ESPACIADO_PIEZAS_MM,
    ROTACIONES_GA,
    TIMEOUT_BASE_SEG,
    TIMEOUT_POR_PIEZA_SEG,
    TIMEOUT_MAX_SEG,
    PASO_GRILLA_GA,
    PASO_GRILLA_FINAL,
    GA_POBLACION,
    GA_GENERACIONES,
)
from models import Piece, Sheet, PlacedPiece, NestResult
from core.remnants import extraer_retazos
from utils.logger import get_logger

logger = get_logger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Helpers geométricos
# ══════════════════════════════════════════════════════════════════════════════

def _angulos_disponibles(n_rotaciones: int) -> list[float]:
    """Devuelve los ángulos de rotación según la cantidad configurada."""
    if n_rotaciones <= 1:
        return [0.0]
    paso = 360.0 / n_rotaciones
    return [paso * i for i in range(n_rotaciones)]


def _construir_polygon(pieza: Piece, angulo: float = 0.0) -> Optional[Polygon]:
    """
    Construye el Polygon de shapely de una pieza, aplicando rotación.
    Traslada el origen al (0,0) después de rotar.
    """
    if not pieza.tiene_geometria:
        return None
    poly = Polygon(pieza.polygon_coords)
    if angulo != 0.0:
        poly = rotate(poly, angulo, origin="centroid", use_radians=False)
    min_x, min_y, _, _ = poly.bounds
    poly = translate(poly, -min_x, -min_y)
    return poly


def _posicionar_bottom_left(
    poly: Polygon,
    colocadas: list[tuple[Polygon, float, float]],
    sheet: Sheet,
    espaciado: float,
    paso: float = 50.0,
) -> Optional[tuple[float, float]]:
    """
    Algoritmo Bottom-Left: encuentra la posición más abajo y a la izquierda
    donde `poly` cabe en la chapa sin solaparse con las piezas ya colocadas.

    El parámetro `paso` controla la resolución de búsqueda:
      - paso grande (50mm): rápido, para el GA
      - paso pequeño (10mm): preciso, para el layout final
    """
    min_x, min_y, max_x, max_y = poly.bounds
    ancho_p = max_x - min_x
    alto_p  = max_y - min_y

    x_max = sheet.ancho - ancho_p - espaciado
    y_max = sheet.alto  - alto_p  - espaciado

    if x_max < espaciado or y_max < espaciado:
        return None

    # Construir buffer de colisión una sola vez fuera del loop
    buffers = [p.buffer(espaciado * 0.5) for p, _, _ in colocadas]

    ys = np.arange(espaciado, y_max + paso, paso)
    xs = np.arange(espaciado, x_max + paso, paso)

    for y in ys:
        for x in xs:
            candidato = translate(poly, x - min_x, y - min_y)

            if candidato.bounds[2] > sheet.ancho - espaciado:
                continue
            if candidato.bounds[3] > sheet.alto - espaciado:
                continue

            colisiona = any(candidato.intersects(buf) for buf in buffers)
            if not colisiona:
                return (x - min_x, y - min_y)

    return None


# ══════════════════════════════════════════════════════════════════════════════
# Colocación greedy para un orden dado
# ══════════════════════════════════════════════════════════════════════════════

def colocar_secuencia(
    piezas_con_angulo: list[tuple[Piece, float]],
    sheet: Sheet,
    espaciado: float = ESPACIADO_PIEZAS_MM,
    paso_grilla: float = PASO_GRILLA_GA,
) -> list[PlacedPiece]:
    """
    Aplica Bottom-Left Fill a una secuencia ordenada de (pieza, ángulo).
    """
    colocadas_geo: list[tuple[Polygon, float, float]] = []
    resultado: list[PlacedPiece] = []

    for pieza, angulo in piezas_con_angulo:
        poly = _construir_polygon(pieza, angulo)
        if poly is None or poly.is_empty:
            continue

        posicion = _posicionar_bottom_left(
            poly, colocadas_geo, sheet, espaciado, paso=paso_grilla
        )
        if posicion is None:
            continue

        dx, dy = posicion
        poly_colocado = translate(poly, dx, dy)
        colocadas_geo.append((poly_colocado, dx, dy))
        resultado.append(PlacedPiece(piece=pieza, dx=dx, dy=dy, angle=angulo))

    return resultado


# ══════════════════════════════════════════════════════════════════════════════
# Algoritmo Genético con DEAP
# ══════════════════════════════════════════════════════════════════════════════

def _calcular_eficiencia(placed: list[PlacedPiece], sheet: Sheet) -> float:
    """Calcula el porcentaje de eficiencia de material usando área real."""
    if not placed or sheet.area == 0:
        return 0.0
    area_piezas = sum(
        Polygon(pp.piece.polygon_coords).area
        for pp in placed
        if pp.piece.tiene_geometria
    )
    return min(100.0, (area_piezas / sheet.area) * 100.0)


def _fitness(
    individuo: list[int],
    piezas: list[Piece],
    angulos: list[float],
    sheet: Sheet,
    espaciado: float,
) -> tuple[float]:
    """
    Función de fitness del GA.
    Usa PASO_GRILLA_GA (grande) para ser rápida durante la evolución.
    """
    orden = individuo[:len(piezas)]
    secuencia = [
        (piezas[idx], angulos[i % len(angulos)])
        for i, idx in enumerate(orden)
    ]
    placed = colocar_secuencia(secuencia, sheet, espaciado,
                               paso_grilla=PASO_GRILLA_GA)
    eficiencia = _calcular_eficiencia(placed, sheet)
    return (len(placed) * 10.0 + eficiencia,)


def optimizar_con_ga(
    piezas: list[Piece],
    sheet: Sheet,
    espaciado: float = ESPACIADO_PIEZAS_MM,
    n_rotaciones: int = ROTACIONES_GA,
    timeout_seg: Optional[float] = None,
    n_generaciones: int = GA_GENERACIONES,
    tam_poblacion: int = GA_POBLACION,
    prob_cruce: float = 0.7,
    prob_mutacion: float = 0.2,
) -> tuple[list[PlacedPiece], bool]:
    """
    Optimiza el orden y rotación de piezas usando DEAP.
    El GA opera con grilla gruesa (rápido). La solución final
    se reconstruye con grilla fina (preciso).
    """
    from deap import base, creator, tools

    angulos = _angulos_disponibles(n_rotaciones)
    n = len(piezas)

    if n == 0:
        return [], False

    # Con 1 sola pieza cxOrdered revienta (necesita >=2). BLF directo.
    if n == 1:
        secuencia = [(piezas[0], angulos[0])]
        placed = colocar_secuencia(secuencia, sheet, espaciado,
                                   paso_grilla=PASO_GRILLA_FINAL)
        return placed, False

    # ── Configurar DEAP ───────────────────────────────────────────────────
    if not hasattr(creator, "FitnessMax"):
        creator.create("FitnessMax", base.Fitness, weights=(1.0,))
    if not hasattr(creator, "Individual"):
        creator.create("Individual", list, fitness=creator.FitnessMax)

    toolbox = base.Toolbox()
    toolbox.register("indices",    random.sample, range(n), n)
    toolbox.register("individual", tools.initIterate,
                     creator.Individual, toolbox.indices)
    toolbox.register("population", tools.initRepeat, list, toolbox.individual)
    toolbox.register("evaluate", _fitness,
                     piezas=piezas, angulos=angulos,
                     sheet=sheet, espaciado=espaciado)
    toolbox.register("mate",    tools.cxOrdered)
    toolbox.register("mutate",  tools.mutShuffleIndexes, indpb=0.05)
    toolbox.register("select",  tools.selTournament, tournsize=3)

    # ── Evolución ─────────────────────────────────────────────────────────
    poblacion     = toolbox.population(n=tam_poblacion)
    mejor_individuo = None
    mejor_fitness   = -1.0
    es_parcial      = False
    inicio          = time.time()

    for ind in poblacion:
        ind.fitness.values = toolbox.evaluate(ind)

    for gen in range(n_generaciones):
        if timeout_seg and (time.time() - inicio) > timeout_seg:
            logger.warning(
                "Timeout en gen %d/%d — usando mejor solución parcial",
                gen, n_generaciones,
            )
            es_parcial = True
            break

        offspring = list(map(toolbox.clone, toolbox.select(poblacion, len(poblacion))))

        for h1, h2 in zip(offspring[::2], offspring[1::2]):
            if random.random() < prob_cruce:
                toolbox.mate(h1, h2)
                del h1.fitness.values
                del h2.fitness.values

        for mutante in offspring:
            if random.random() < prob_mutacion:
                toolbox.mutate(mutante)
                del mutante.fitness.values

        for ind in [i for i in offspring if not i.fitness.valid]:
            ind.fitness.values = toolbox.evaluate(ind)

        poblacion[:] = offspring

        mejor_gen = tools.selBest(poblacion, 1)[0]
        if mejor_gen.fitness.values[0] > mejor_fitness:
            mejor_fitness   = mejor_gen.fitness.values[0]
            mejor_individuo = list(mejor_gen)

        if gen % 10 == 0:
            logger.debug(
                "  Gen %d/%d | fitness=%.1f",
                gen, n_generaciones, mejor_fitness,
            )

    # ── Reconstruir solución final con grilla fina ────────────────────────
    if mejor_individuo is None:
        mejor_individuo = list(tools.selBest(poblacion, 1)[0])

    secuencia_final = [
        (piezas[idx], angulos[i % len(angulos)])
        for i, idx in enumerate(mejor_individuo)
    ]
    placed = colocar_secuencia(
        secuencia_final, sheet, espaciado, paso_grilla=PASO_GRILLA_FINAL
    )

    if not placed:
        logger.warning("GA sin resultado — fallback a orden original")
        secuencia_fb = [(p, angulos[0]) for p in piezas]
        placed = colocar_secuencia(secuencia_fb, sheet, espaciado,
                                   paso_grilla=PASO_GRILLA_FINAL)
        es_parcial = True

    return placed, es_parcial


# ══════════════════════════════════════════════════════════════════════════════
# 12. Validación del layout
# ══════════════════════════════════════════════════════════════════════════════

def validar_layout(placed: list[PlacedPiece], sheet: Sheet) -> list[str]:
    """Verifica que el layout no tenga solapamientos ni piezas fuera de chapa."""
    errores: list[str] = []
    chapa_poly = box(0, 0, sheet.ancho, sheet.alto)
    polys: list[tuple[str, Polygon]] = []

    for pp in placed:
        poly = _construir_polygon(pp.piece, pp.angle)
        if poly is None:
            continue
        poly = translate(poly, pp.dx, pp.dy)
        polys.append((pp.piece.id_unico, poly))

    for nombre, poly in polys:
        if not chapa_poly.contains(poly):
            errores.append(f"{nombre}: fuera de los límites de la chapa")
        for otro_nombre, otro_poly in polys:
            if nombre >= otro_nombre:
                continue
            if poly.intersects(otro_poly) and poly.intersection(otro_poly).area > 0.1:
                errores.append(
                    f"Solapamiento entre {nombre} y {otro_nombre}: "
                    f"{poly.intersection(otro_poly).area:.2f} mm²"
                )
    return errores


# ══════════════════════════════════════════════════════════════════════════════
# Función principal del módulo
# ══════════════════════════════════════════════════════════════════════════════

def calcular_timeout(n_piezas: int) -> float:
    """Timeout dinámico según cantidad de piezas."""
    return min(
        TIMEOUT_MAX_SEG,
        max(TIMEOUT_BASE_SEG, n_piezas * TIMEOUT_POR_PIEZA_SEG),
    )


def anidar_grupo(
    piezas: list[Piece],
    sheet_template: Sheet,
    espaciado: float = ESPACIADO_PIEZAS_MM,
    n_rotaciones: int = ROTACIONES_GA,
) -> list[NestResult]:
    """
    Anida todas las piezas de un espesor, generando múltiples chapas
    si las piezas no caben en una sola.
    """
    piezas_restantes = list(piezas)
    resultados:   list[NestResult] = []
    numero_chapa = 1

    logger.info(
        "Iniciando nesting: %.1fmm | %d piezas | chapa %g×%g mm",
        sheet_template.espesor, len(piezas),
        sheet_template.ancho, sheet_template.alto,
    )

    while piezas_restantes:
        sheet = Sheet(
            espesor = sheet_template.espesor,
            ancho   = sheet_template.ancho,
            alto    = sheet_template.alto,
            numero  = numero_chapa,
        )

        timeout = calcular_timeout(len(piezas_restantes))
        logger.info(
            "  Chapa #%d | %d piezas restantes | timeout %.0fs",
            numero_chapa, len(piezas_restantes), timeout,
        )

        placed, es_parcial = optimizar_con_ga(
            piezas       = piezas_restantes,
            sheet        = sheet,
            espaciado    = espaciado,
            n_rotaciones = n_rotaciones,
            timeout_seg  = timeout,
        )

        if not placed:
            logger.error(
                "No se pudo colocar ninguna pieza en chapa #%d — abortando",
                numero_chapa,
            )
            break

        errores = validar_layout(placed, sheet)
        for e in errores:
            logger.warning("  Layout warning: %s", e)

        eficiencia = _calcular_eficiencia(placed, sheet)

        # El sobrante se mide sobre el layout definitivo, no sobre el que
        # evaluó el GA: solo la grilla fina da medidas útiles en planta.
        retazos = extraer_retazos(placed, sheet, espaciado)

        resultado  = NestResult(
            sheet      = sheet,
            placed     = placed,
            eficiencia = eficiencia,
            es_parcial = es_parcial,
            retazos    = retazos,
        )
        resultados.append(resultado)

        logger.info(
            "  Chapa #%d: %d piezas | %.1f%% eficiencia | "
            "%.1f%% retazo | %.1f%% scrap%s",
            numero_chapa, len(placed), eficiencia,
            resultado.porcentaje_retazo, resultado.porcentaje_scrap,
            " [parcial]" if es_parcial else "",
        )

        ids_colocados    = {id(pp.piece) for pp in placed}
        piezas_restantes = [p for p in piezas_restantes if id(p) not in ids_colocados]
        numero_chapa    += 1

    logger.info(
        "Nesting %.1fmm completado: %d chapas",
        sheet_template.espesor, len(resultados),
    )
    return resultados
