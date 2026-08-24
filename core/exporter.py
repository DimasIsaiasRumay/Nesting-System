# core/exporter.py
"""
Fase D — Paso 14.

Responsabilidad:
  Generar el DXF de corte CNC final por cada NestResult.
  Incluye el contorno de la chapa y todas las piezas transformadas
  (rotación + traslación) en sus posiciones finales.

Estrategia de transformación:
  En lugar de cargar el DXF original y transformar entidad por entidad
  (que requiere manejar casos especiales por cada tipo de entidad),
  usamos las coordenadas del polígono sanitizado ya calculado.
  Esto garantiza consistencia total con lo que se usó en el nesting.
  El DXF de corte tiene LWPOLYLINE de los contornos — formato estándar
  para exportar a máquinas de corte laser/plasma.

Dependencias: ezdxf (ya instalado).
"""

from __future__ import annotations

from pathlib import Path

import ezdxf
from ezdxf.enums import TextEntityAlignment
from shapely.affinity import translate, rotate
from shapely.geometry import Polygon

from models import NestResult, PlacedPiece
from utils.logger import get_logger

logger = get_logger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _transformar_poligono(pp: PlacedPiece) -> Polygon:
    """Aplica rotación y traslación al polígono de la pieza."""
    poly = Polygon(pp.piece.polygon_coords)
    if pp.angle != 0.0:
        poly = rotate(poly, pp.angle, origin="centroid", use_radians=False)
    min_x, min_y, _, _ = poly.bounds
    poly = translate(poly, -min_x + pp.dx, -min_y + pp.dy)
    return poly


def _agregar_contorno_chapa(msp, ancho: float, alto: float) -> None:
    """
    Dibuja el contorno rectangular de la chapa como LWPOLYLINE cerrada
    en la capa 'CHAPA'.
    """
    puntos = [(0, 0), (ancho, 0), (ancho, alto), (0, alto)]
    msp.add_lwpolyline(
        puntos,
        close=True,
        dxfattribs={"layer": "CHAPA", "color": 7},  # color 7 = blanco/negro
    )


def _agregar_retazo(msp, retazo) -> None:
    """
    Dibuja un retazo en la capa 'RETAZOS' con su medida como etiqueta.

    Va en capa propia para que el operario pueda apagarla al cortar y
    encenderla al momento de separar el sobrante: el rectángulo marca
    exactamente dónde cortar el recorte que vuelve al rack.
    """
    x, y = retazo.x, retazo.y
    puntos = [
        (x, y),
        (x + retazo.ancho, y),
        (x + retazo.ancho, y + retazo.alto),
        (x, y + retazo.alto),
    ]
    msp.add_lwpolyline(
        puntos,
        close=True,
        dxfattribs={"layer": "RETAZOS", "color": 4},  # color 4 = cyan
    )

    try:
        msp.add_text(
            retazo.medida,
            dxfattribs={
                "layer":  "RETAZOS",
                "height": min(retazo.ancho, retazo.alto) * 0.10,
                "color":  4,
            },
        ).set_placement(
            (x + retazo.ancho / 2, y + retazo.alto / 2),
            align=TextEntityAlignment.MIDDLE_CENTER,
        )
    except Exception:
        # La etiqueta es opcional — el rectángulo ya lleva la información
        pass


def _agregar_pieza(
    msp,
    pp: PlacedPiece,
    poly: Polygon,
    numero_pieza: int,
) -> None:
    """
    Agrega una pieza al modelspace como LWPOLYLINE en la capa 'PIEZAS'.
    Agrega también una etiqueta de texto con el nombre en el centroide.
    """
    coords = list(poly.exterior.coords)
    puntos_2d = [(c[0], c[1]) for c in coords[:-1]]  # sin el punto de cierre

    # Contorno de la pieza
    msp.add_lwpolyline(
        puntos_2d,
        close=True,
        dxfattribs={"layer": "PIEZAS", "color": 1},  # color 1 = rojo
    )

    # Etiqueta en el centroide
    cx, cy = poly.centroid.x, poly.centroid.y
    label = f"{pp.piece.nombre}\n#{pp.piece.instancia_id}"

    try:
        msp.add_text(
            label,
            dxfattribs={
                "layer":  "ETIQUETAS",
                "height": min(pp.piece.ancho_bbox or 10, pp.piece.alto_bbox or 10) * 0.12,
                "color":  2,  # color 2 = amarillo
            },
        ).set_placement(
            (cx, cy),
            align=TextEntityAlignment.MIDDLE_CENTER,
        )
    except Exception:
        # El texto es opcional — si falla, continuar
        pass


# ══════════════════════════════════════════════════════════════════════════════
# Función principal de exportación
# ══════════════════════════════════════════════════════════════════════════════

def exportar_dxf(
    resultado: NestResult,
    ruta_salida: Path,
) -> Path:
    """
    Genera el DXF de corte CNC para una chapa.

    Estructura del DXF:
      - Capa CHAPA    : contorno rectangular del material
      - Capa PIEZAS   : contornos de todas las piezas posicionadas
      - Capa ETIQUETAS: texto con nombre e instancia de cada pieza

    Parameters
    ----------
    resultado : NestResult
        Resultado del nesting para una chapa.
    ruta_salida : Path
        Ruta completa donde guardar el DXF.

    Returns
    -------
    Path
        Ruta del archivo DXF generado.
    """
    sheet = resultado.sheet

    # ── Crear documento DXF ───────────────────────────────────────────────
    doc = ezdxf.new(dxfversion="R2010")
    doc.units = 4   # 4 = milímetros
    msp = doc.modelspace()

    # ── Definir capas ─────────────────────────────────────────────────────
    doc.layers.add("CHAPA",     color=7)
    doc.layers.add("PIEZAS",    color=1)
    doc.layers.add("ETIQUETAS", color=2)
    doc.layers.add("RETAZOS",   color=4)

    # ── Contorno de chapa ─────────────────────────────────────────────────
    _agregar_contorno_chapa(msp, sheet.ancho, sheet.alto)

    # ── Piezas posicionadas ───────────────────────────────────────────────
    piezas_ok  = 0
    piezas_err = 0

    for numero, pp in enumerate(resultado.placed, start=1):
        if not pp.piece.tiene_geometria:
            logger.warning(
                "Pieza '%s' sin geometría — omitida del DXF",
                pp.piece.id_unico,
            )
            piezas_err += 1
            continue
        try:
            poly = _transformar_poligono(pp)
            _agregar_pieza(msp, pp, poly, numero)
            piezas_ok += 1
        except Exception as e:
            logger.error(
                "Error exportando pieza '%s': %s",
                pp.piece.id_unico, e,
            )
            piezas_err += 1

    # ── Retazos recuperables ──────────────────────────────────────────────
    for retazo in resultado.retazos:
        try:
            _agregar_retazo(msp, retazo)
        except Exception as e:
            logger.error("Error exportando retazo %s: %s", retazo.medida, e)

    # ── Bloque de información en el DXF (comentario de cabecera) ──────────
    _agregar_bloque_info(msp, resultado)

    # ── Guardar ───────────────────────────────────────────────────────────
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(ruta_salida))

    logger.info(
        "DXF exportado: %s  (%d piezas%s)",
        ruta_salida.name,
        piezas_ok,
        f", {piezas_err} errores" if piezas_err else "",
    )
    return ruta_salida


def _agregar_bloque_info(msp, resultado: NestResult) -> None:
    """
    Agrega un bloque de texto informativo fuera de la chapa (esquina inferior izquierda)
    con los datos del resultado: espesor, chapa, piezas, eficiencia.
    """
    sheet = resultado.sheet
    info_lines = [
        f"Espesor: {sheet.espesor} mm",
        f"Chapa:   {sheet.ancho} x {sheet.alto} mm  (#{sheet.numero})",
        f"Piezas:  {resultado.cantidad_piezas}",
        f"Eficiencia: {resultado.eficiencia:.1f}%",
        f"Retazo recuperable: {resultado.porcentaje_retazo:.1f}%",
        f"Scrap: {resultado.porcentaje_scrap:.1f}%",
    ]
    for retazo in resultado.retazos:
        info_lines.append(f"  - retazo {retazo.medida}")
    if resultado.es_parcial:
        info_lines.append("ATENCION: solucion parcial (timeout)")

    y_base = -sheet.alto * 0.08
    altura_texto = sheet.alto * 0.025

    for i, linea in enumerate(info_lines):
        try:
            msp.add_text(
                linea,
                dxfattribs={
                    "layer":  "ETIQUETAS",
                    "height": altura_texto,
                    "color":  3,  # verde
                },
            ).set_placement(
                (0, y_base - i * altura_texto * 1.8),
                align=TextEntityAlignment.LEFT,
            )
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════════
# Exportación en lote
# ══════════════════════════════════════════════════════════════════════════════

def exportar_grupo(
    resultados: list[NestResult],
    carpeta_salida: Path,
) -> list[Path]:
    """
    Exporta un DXF por cada NestResult de un grupo de espesor.

    Parameters
    ----------
    resultados : list[NestResult]
        Lista de NestResult para un espesor (output de nesting.anidar_grupo).
    carpeta_salida : Path
        Carpeta donde guardar los DXF.

    Returns
    -------
    list[Path]
        Rutas a los DXF generados.
    """
    rutas: list[Path] = []
    for resultado in resultados:
        nombre_archivo = resultado.sheet.nombre_archivo + ".dxf"
        ruta = carpeta_salida / nombre_archivo
        try:
            exportar_dxf(resultado, ruta)
            rutas.append(ruta)
        except Exception as e:
            logger.error(
                "Error exportando DXF '%s': %s",
                nombre_archivo, e,
            )
    return rutas


def generar_reporte_txt(
    todos_resultados: dict[float, list[NestResult]],
    ruta_salida: Path,
    nombre_proyecto: str,
    nombre_cliente: str,
) -> Path:
    """
    Genera un archivo de texto con el resumen completo del nesting.

    Parameters
    ----------
    todos_resultados : dict[float, list[NestResult]]
        Resultados agrupados por espesor.
    ruta_salida : Path
        Ruta del archivo .txt a generar.
    nombre_proyecto : str
        Nombre del proyecto procesado.
    nombre_cliente : str
        Nombre del cliente.

    Returns
    -------
    Path
        Ruta del reporte generado.
    """
    from datetime import datetime

    lineas: list[str] = []
    sep = "=" * 58

    lineas.append(sep)
    lineas.append("  REPORTE DE NESTING")
    lineas.append(sep)
    lineas.append(f"  Cliente  : {nombre_cliente}")
    lineas.append(f"  Proyecto : {nombre_proyecto}")
    lineas.append(f"  Fecha    : {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lineas.append("")

    total_chapas    = 0
    total_piezas    = 0
    ef_acumulada    = 0.0
    chapas_contadas = 0
    todos_retazos: list = []

    for espesor in sorted(todos_resultados.keys()):
        resultados = todos_resultados[espesor]
        lineas.append(f"  ── Espesor {espesor} mm " + "─" * 30)

        for r in resultados:
            parcial = "  [PARCIAL - timeout]" if r.es_parcial else ""
            lineas.append(
                f"  Chapa #{r.sheet.numero:>2}  |  "
                f"{r.sheet.ancho:.0f}×{r.sheet.alto:.0f} mm  |  "
                f"{r.cantidad_piezas:>3} piezas  |  "
                f"{r.eficiencia:>5.1f}% efic.  |  "
                f"{r.porcentaje_retazo:>5.1f}% retazo  |  "
                f"{r.porcentaje_scrap:>5.1f}% scrap{parcial}"
            )
            for retazo in r.retazos:
                lineas.append(
                    f"        └─ retazo {retazo.medida:>18}  "
                    f"({retazo.area_m2:.3f} m²)  "
                    f"en X={retazo.x:.0f} Y={retazo.y:.0f}"
                )
            total_chapas    += 1
            total_piezas    += r.cantidad_piezas
            ef_acumulada    += r.eficiencia
            chapas_contadas += 1
            todos_retazos.extend(r.retazos)
        lineas.append("")

    lineas.append(sep)
    lineas.append("  TOTALES")
    lineas.append(sep)
    lineas.append(f"  Chapas utilizadas     : {total_chapas}")
    lineas.append(f"  Piezas colocadas      : {total_piezas}")
    if chapas_contadas > 0:
        lineas.append(
            f"  Eficiencia promedio   : {ef_acumulada / chapas_contadas:.1f}%"
        )
    lineas.append(sep)

    # ── Inventario de retazos ─────────────────────────────────────────────
    # Esta sección es la que convierte el sobrante en stock: cada línea es
    # material con medida conocida que puede volver a cortarse.
    if todos_retazos:
        area_total_m2 = sum(r.area_m2 for r in todos_retazos)
        lineas.append("")
        lineas.append(sep)
        lineas.append("  RETAZOS RECUPERABLES")
        lineas.append(sep)
        lineas.append(
            f"  {'Espesor':>8}  {'Medida':>18}  {'Área':>9}  {'Origen':>10}"
        )
        lineas.append("  " + "-" * 52)

        for r in sorted(todos_retazos,
                        key=lambda x: (x.espesor, -x.area)):
            lineas.append(
                f"  {r.espesor:>6} mm  {r.medida:>18}  "
                f"{r.area_m2:>6.3f} m²  {'chapa #' + str(r.chapa_numero):>10}"
            )

        lineas.append("  " + "-" * 52)
        lineas.append(
            f"  {len(todos_retazos)} retazo(s)  |  "
            f"{area_total_m2:.3f} m² recuperables"
        )
        lineas.append(sep)

    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    ruta_salida.write_text("\n".join(lineas), encoding="utf-8")
    logger.info("Reporte generado: %s", ruta_salida.name)
    return ruta_salida
