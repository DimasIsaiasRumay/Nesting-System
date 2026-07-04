# main.py
"""
Punto de entrada del sistema de nesting.

Orquesta el pipeline completo:
  A. Ingesta    → scanner + CLI
  B. Geometría  → geometry
  C. Nesting    → nesting
  D. Entregable → visualizer + exporter

Uso:
    python main.py
"""

from __future__ import annotations

import sys
import traceback
from datetime import datetime
from pathlib import Path

from config import DIR_OUTPUT
from core.scanner import (
    verificar_biblioteca,
    listar_clientes,
    listar_proyectos,
    escanear,
)
from core.geometry import procesar_grupo
from core.nesting import anidar_grupo
from core.visualizer import generar_previews_grupo
from core.exporter import exportar_grupo, generar_reporte_txt
from models import Sheet
from utils.cli import (
    seleccionar_cliente,
    seleccionar_proyecto,
    confirmar_chapas,
    mostrar_resumen_escaneo,
    mostrar_progreso,
    mostrar_resumen_final,
    confirmar_continuar,
)
from utils.logger import get_logger

logger = get_logger(__name__)


def _carpeta_salida(cliente: str, proyecto: str) -> Path:
    """
    Crea y devuelve la carpeta de salida para esta corrida.
    Formato: data/output/<cliente>/<proyecto>/<timestamp>/
    """
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    carpeta = Path(DIR_OUTPUT) / cliente / proyecto / timestamp
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def main() -> None:
    print()
    print("  ╔══════════════════════════════════════════════════╗")
    print("  ║         SISTEMA DE NESTING — CÁLCULO DE CHAPAS  ║")
    print("  ╚══════════════════════════════════════════════════╝")
    print()

    # ══════════════════════════════════════════════════════════════════════
    # FASE A — Ingesta
    # ══════════════════════════════════════════════════════════════════════

    # 1. Verificar acceso a Google Drive
    try:
        verificar_biblioteca()
    except (FileNotFoundError, NotADirectoryError) as e:
        print(f"\n  ERROR: {e}\n")
        sys.exit(1)

    # 2. Seleccionar cliente y proyecto
    try:
        clientes  = listar_clientes()
        cliente   = seleccionar_cliente(clientes)
        proyectos = listar_proyectos(cliente)
        proyecto  = seleccionar_proyecto(proyectos)
    except ValueError as e:
        print(f"\n  ERROR: {e}\n")
        sys.exit(1)

    # 3. Escanear proyecto y agrupar por espesor
    try:
        mostrar_progreso("Escaneando archivos DXF...")
        grupos = escanear(proyecto)
    except (FileNotFoundError, ValueError) as e:
        print(f"\n  ERROR: {e}\n")
        sys.exit(1)

    mostrar_resumen_escaneo(grupos)

    # 4. Confirmar dimensiones de chapa por espesor
    chapas_config = confirmar_chapas(list(grupos.keys()))

    # Confirmación antes de procesar
    print()
    if not confirmar_continuar("¿Iniciamos el procesamiento?"):
        print("\n  Operación cancelada.\n")
        sys.exit(0)

    # ══════════════════════════════════════════════════════════════════════
    # FASE B — Geometría
    # ══════════════════════════════════════════════════════════════════════

    grupos_procesados: dict[float, list] = {}
    piezas_descartadas_total = 0

    for espesor, piezas in grupos.items():
        ancho, alto = chapas_config[espesor]
        sheet_ref   = Sheet(espesor=espesor, ancho=ancho, alto=alto)

        mostrar_progreso(f"Extrayendo geometría — {espesor}mm ({len(piezas)} instancias)...")

        validas, descartadas = procesar_grupo(piezas, sheet_ref)
        grupos_procesados[espesor] = validas
        piezas_descartadas_total  += len(descartadas)

        if descartadas:
            print(
                f"  ⚠  {len(descartadas)} pieza(s) descartadas en {espesor}mm "
                f"(ver log para detalle)"
            )

    if not any(grupos_procesados.values()):
        print("\n  ERROR: No hay piezas válidas para anidar.\n")
        sys.exit(1)

    # ══════════════════════════════════════════════════════════════════════
    # FASE C — Nesting
    # ══════════════════════════════════════════════════════════════════════

    todos_resultados: dict[float, list] = {}

    for espesor, piezas_validas in grupos_procesados.items():
        if not piezas_validas:
            logger.warning("Sin piezas válidas para espesor %.1fmm — saltando", espesor)
            continue

        ancho, alto = chapas_config[espesor]
        sheet_ref   = Sheet(espesor=espesor, ancho=ancho, alto=alto)
        n           = len(piezas_validas)

        mostrar_progreso(
            f"Calculando nesting — {espesor}mm ({n} piezas)... "
            f"[puede demorar hasta {max(30, int(n * 1.5))}s]"
        )

        resultados = anidar_grupo(piezas_validas, sheet_ref)
        todos_resultados[espesor] = resultados

    # ══════════════════════════════════════════════════════════════════════
    # FASE D — Entregables
    # ══════════════════════════════════════════════════════════════════════

    carpeta_out = _carpeta_salida(cliente.name, proyecto.name)
    mostrar_progreso(f"Generando archivos de salida en: {carpeta_out}")

    todos_flat = []   # lista plana de NestResult para el resumen

    for espesor, resultados in todos_resultados.items():
        todos_flat.extend(resultados)

        mostrar_progreso(f"Exportando DXF — {espesor}mm...")
        exportar_grupo(resultados, carpeta_out)

        mostrar_progreso(f"Generando previews PNG — {espesor}mm...")
        generar_previews_grupo(resultados, carpeta_out)

    # Reporte de texto
    generar_reporte_txt(
        todos_resultados = todos_resultados,
        ruta_salida      = carpeta_out / "reporte.txt",
        nombre_proyecto  = proyecto.name,
        nombre_cliente   = cliente.name,
    )

    # ══════════════════════════════════════════════════════════════════════
    # Resumen final
    # ══════════════════════════════════════════════════════════════════════

    mostrar_resumen_final(todos_flat)
    print(f"  Archivos guardados en:\n  {carpeta_out}\n")

    if piezas_descartadas_total:
        print(
            f"  ⚠  {piezas_descartadas_total} pieza(s) no pudieron procesarse. "
            f"Revisá el archivo de log.\n"
        )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n  Operación interrumpida por el usuario.\n")
        sys.exit(0)
    except Exception:
        logger.error("Error inesperado:\n%s", traceback.format_exc())
        print("\n  ERROR inesperado. Revisá el archivo de log para más detalle.\n")
        sys.exit(1)
