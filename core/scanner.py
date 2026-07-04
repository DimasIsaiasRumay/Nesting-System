# core/scanner.py
"""
Fase A — Pasos 1, 2 y 3.

Responsabilidades:
  1. Verificar que la ruta base de Google Drive es accesible.
  2. Listar clientes y proyectos disponibles para que el CLI los muestre.
  3. Escanear recursivamente un proyecto y encontrar todos los .dxf.
  4. Parsear el nombre de cada archivo para extraer espesor, cantidad y nombre.
  5. Agrupar los archivos por espesor y expandir por cantidad (instancias).

Dependencias: solo librería estándar + models. Sin ezdxf todavía.
"""

from __future__ import annotations

import re
from pathlib import Path
from collections import defaultdict

from config import BIBLIOTECA_BASE, REGEX_NOMBRE_ARCHIVO
from models import Piece
from utils.logger import get_logger

logger = get_logger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# 1. Verificación y navegación de la biblioteca
# ══════════════════════════════════════════════════════════════════════════════

def verificar_biblioteca() -> Path:
    """
    Verifica que la carpeta base de Google Drive exista y sea accesible.

    Returns
    -------
    Path
        Ruta verificada a la biblioteca.

    Raises
    ------
    FileNotFoundError
        Si la carpeta no existe o no está montada (Drive no sincronizado).
    """
    ruta = Path(BIBLIOTECA_BASE)
    if not ruta.exists():
        raise FileNotFoundError(
            f"No se puede acceder a la biblioteca en: {ruta}\n"
            "Verificá que Google Drive esté abierto y sincronizado."
        )
    if not ruta.is_dir():
        raise NotADirectoryError(f"La ruta no es una carpeta: {ruta}")

    logger.debug("Biblioteca accesible: %s", ruta)
    return ruta


def listar_clientes() -> list[Path]:
    """
    Lista las carpetas de clientes dentro de la biblioteca.

    Returns
    -------
    list[Path]
        Carpetas de primer nivel, ordenadas alfabéticamente.
        Excluye archivos sueltos y carpetas ocultas (nombre con punto).
    """
    base = verificar_biblioteca()
    clientes = sorted(
        p for p in base.iterdir()
        if p.is_dir() and not p.name.startswith(".")
    )
    logger.debug("%d clientes encontrados", len(clientes))
    return clientes


def listar_proyectos(carpeta_cliente: Path) -> list[Path]:
    """
    Lista las carpetas de proyectos dentro de la carpeta de un cliente.

    Parameters
    ----------
    carpeta_cliente : Path
        Carpeta raíz del cliente.

    Returns
    -------
    list[Path]
        Carpetas de proyectos ordenadas alfabéticamente.
    """
    if not carpeta_cliente.is_dir():
        raise NotADirectoryError(f"La ruta del cliente no existe: {carpeta_cliente}")

    proyectos = sorted(
        p for p in carpeta_cliente.iterdir()
        if p.is_dir() and not p.name.startswith(".")
    )
    logger.debug(
        "Cliente '%s': %d proyectos encontrados",
        carpeta_cliente.name,
        len(proyectos),
    )
    return proyectos


# ══════════════════════════════════════════════════════════════════════════════
# 2. Escaneo de archivos DXF
# ══════════════════════════════════════════════════════════════════════════════

def escanear_proyecto(carpeta_proyecto: Path) -> list[Path]:
    """
    Busca recursivamente todos los archivos .dxf en un proyecto.

    Incluye subcarpetas. Los archivos no encontrados localmente
    (Google Drive no sincronizado) se loguean como advertencia
    y se excluyen del resultado.

    Parameters
    ----------
    carpeta_proyecto : Path
        Carpeta raíz del proyecto a escanear.

    Returns
    -------
    list[Path]
        Rutas a los archivos .dxf accesibles, ordenadas por nombre.
    """
    if not carpeta_proyecto.exists():
        raise FileNotFoundError(f"Carpeta de proyecto no encontrada: {carpeta_proyecto}")

    archivos_encontrados: list[Path] = []
    archivos_no_sincronizados = 0

    for dxf in sorted(carpeta_proyecto.rglob("*.dxf")):
        # En Google Drive, un archivo puede aparecer en el sistema de archivos
        # pero tener tamaño 0 si no está descargado localmente.
        if dxf.stat().st_size == 0:
            logger.warning("Archivo no sincronizado (tamaño 0), se omite: %s", dxf.name)
            archivos_no_sincronizados += 1
            continue
        archivos_encontrados.append(dxf)

    logger.info(
        "Proyecto '%s': %d archivos DXF encontrados%s",
        carpeta_proyecto.name,
        len(archivos_encontrados),
        f" ({archivos_no_sincronizados} no sincronizados omitidos)"
        if archivos_no_sincronizados else "",
    )
    return archivos_encontrados


# ══════════════════════════════════════════════════════════════════════════════
# 3. Parseo de nombres de archivo
# ══════════════════════════════════════════════════════════════════════════════

_REGEX = re.compile(REGEX_NOMBRE_ARCHIVO, re.IGNORECASE)


def parsear_nombre(ruta_dxf: Path) -> tuple[float, int, str] | None:
    """
    Extrae espesor, cantidad y nombre de pieza desde el nombre del archivo.

    Formato esperado (sin extensión): "4.7 - cant 3 - Pos 6"
    El nombre de la pieza puede contener guiones: "3.2 - cant 2 - Soporte-lat-izq"

    Parameters
    ----------
    ruta_dxf : Path
        Ruta al archivo DXF.

    Returns
    -------
    tuple[float, int, str] | None
        (espesor_mm, cantidad, nombre_pieza) si el parseo fue exitoso.
        None si el nombre no cumple el formato esperado.
    """
    nombre_sin_ext = ruta_dxf.stem  # "4.7 - cant 3 - Pos 6"
    match = _REGEX.match(nombre_sin_ext)

    if not match:
        logger.warning(
            "Nombre de archivo no reconocido, se omite: '%s'\n"
            "  Formato esperado: '<espesor> - cant <cantidad> - <nombre>'\n"
            "  Ejemplo:          '4.7 - cant 3 - Pos 6'",
            ruta_dxf.name,
        )
        return None

    espesor_str, cantidad_str, nombre = match.groups()

    try:
        espesor = float(espesor_str)
    except ValueError:
        logger.error("No se pudo convertir el espesor '%s' a número: %s",
                     espesor_str, ruta_dxf.name)
        return None

    cantidad = int(cantidad_str)
    nombre   = nombre.strip()

    if espesor <= 0:
        logger.error("Espesor inválido (%.2f mm): %s", espesor, ruta_dxf.name)
        return None

    if cantidad <= 0:
        logger.error("Cantidad inválida (%d): %s", cantidad, ruta_dxf.name)
        return None

    logger.debug(
        "  Parseado: espesor=%.1fmm | cant=%d | nombre='%s' ← %s",
        espesor, cantidad, nombre, ruta_dxf.name,
    )
    return espesor, cantidad, nombre


# ══════════════════════════════════════════════════════════════════════════════
# 4. Agrupado por espesor y expansión por cantidad
# ══════════════════════════════════════════════════════════════════════════════

def agrupar_por_espesor(
    archivos_dxf: list[Path],
) -> dict[float, list[Piece]]:
    """
    Parsea todos los archivos DXF y agrupa las piezas por espesor,
    expandiendo cada archivo por su cantidad declarada.

    Por ejemplo, "4.7 - cant 3 - Pos 6.dxf" genera 3 instancias
    de Piece con instancia_id 1, 2 y 3.

    Las piezas en este punto tienen polygon_coords=[] — la geometría
    se extrae en la Fase B (geometry.py).

    Parameters
    ----------
    archivos_dxf : list[Path]
        Lista de archivos .dxf devuelta por escanear_proyecto().

    Returns
    -------
    dict[float, list[Piece]]
        Clave: espesor en mm (float).
        Valor: lista de Piece (una por instancia).
        Ordenado por espesor ascendente.

    Raises
    ------
    ValueError
        Si no se encontró ningún archivo con formato de nombre válido.
    """
    grupos: dict[float, list[Piece]] = defaultdict(list)
    archivos_ok       = 0
    archivos_fallidos = 0

    for ruta in archivos_dxf:
        resultado = parsear_nombre(ruta)

        if resultado is None:
            archivos_fallidos += 1
            continue

        espesor, cantidad, nombre = resultado
        archivos_ok += 1

        # Expandir por cantidad: una Piece por instancia
        for i in range(1, cantidad + 1):
            grupos[espesor].append(
                Piece(
                    espesor      = espesor,
                    cantidad     = cantidad,
                    nombre       = nombre,
                    origen_dxf   = ruta,
                    instancia_id = i,
                )
            )

    # ── Resumen de la operación ────────────────────────────────────────────
    if archivos_ok == 0 and archivos_fallidos > 0:
        raise ValueError(
            f"Ningún archivo DXF tiene el formato de nombre esperado. "
            f"Se procesaron {archivos_fallidos} archivos sin éxito.\n"
            "Formato requerido: '<espesor> - cant <cantidad> - <nombre>'"
        )

    espesores_ordenados = sorted(grupos.keys())
    logger.info("── Resumen de escaneo ──────────────────────────────────")
    logger.info("  Archivos parseados correctamente : %d", archivos_ok)
    if archivos_fallidos:
        logger.warning("  Archivos con nombre inválido     : %d (ver log)", archivos_fallidos)

    total_instancias = sum(len(v) for v in grupos.values())
    logger.info("  Total instancias de piezas       : %d", total_instancias)
    logger.info("  Espesores detectados             : %s mm",
                ", ".join(str(e) for e in espesores_ordenados))

    for espesor in espesores_ordenados:
        piezas = grupos[espesor]
        # Contar archivos únicos (no instancias)
        archivos_unicos = len({p.origen_dxf for p in piezas})
        logger.info(
            "    %s mm → %d archivos únicos → %d instancias totales",
            espesor, archivos_unicos, len(piezas),
        )

    logger.info("────────────────────────────────────────────────────────")

    # Devolver dict ordenado por espesor
    return {e: grupos[e] for e in espesores_ordenados}


# ══════════════════════════════════════════════════════════════════════════════
# 5. Función principal del módulo (punto de entrada para tests)
# ══════════════════════════════════════════════════════════════════════════════

def escanear(carpeta_proyecto: Path) -> dict[float, list[Piece]]:
    """
    Función de alto nivel que ejecuta los pasos 1-2-3 completos.

    Uso desde main.py:
        grupos = escanear(Path(r"G:\\Mi unidad\\...\\ProyectoX"))

    Parameters
    ----------
    carpeta_proyecto : Path
        Carpeta raíz del proyecto seleccionado.

    Returns
    -------
    dict[float, list[Piece]]
        Piezas agrupadas por espesor, listas para la Fase B.
    """
    logger.info("Iniciando escaneo: %s", carpeta_proyecto.name)
    archivos = escanear_proyecto(carpeta_proyecto)

    if not archivos:
        raise ValueError(
            f"No se encontraron archivos .dxf en: {carpeta_proyecto}"
        )

    return agrupar_por_espesor(archivos)
