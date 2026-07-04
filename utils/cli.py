# utils/cli.py
"""
Módulo de interacción con el usuario en terminal.

Responsabilidades:
  - Mostrar el selector de cliente y proyecto (navegación de G:\)
  - Confirmar o modificar las dimensiones de chapa por espesor
  - Mostrar el progreso y resumen final al usuario
  - Ninguna lógica de negocio: solo lectura de input y presentación

Dependencias: solo librería estándar + config.
"""

from __future__ import annotations

from pathlib import Path

from config import CHAPAS_DEFAULT
from utils.logger import get_logger

logger = get_logger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Helpers de presentación
# ══════════════════════════════════════════════════════════════════════════════

def _linea(caracter: str = "─", ancho: int = 58) -> None:
    print(caracter * ancho)


def _titulo(texto: str) -> None:
    _linea()
    print(f"  {texto}")
    _linea()


def _menu(opciones: list[str], titulo: str) -> int:
    """
    Muestra una lista numerada y devuelve el índice elegido (0-based).
    Valida que el input sea un número dentro del rango.
    """
    _titulo(titulo)
    for i, opcion in enumerate(opciones, start=1):
        print(f"  [{i:>2}]  {opcion}")
    _linea()

    while True:
        try:
            raw = input(f"  Elegí un número (1–{len(opciones)}): ").strip()
            eleccion = int(raw)
            if 1 <= eleccion <= len(opciones):
                return eleccion - 1          # convertir a 0-based
            print(f"  Número fuera de rango. Ingresá entre 1 y {len(opciones)}.")
        except ValueError:
            print("  Entrada inválida. Ingresá solo el número.")


# ══════════════════════════════════════════════════════════════════════════════
# Selección de cliente y proyecto
# ══════════════════════════════════════════════════════════════════════════════

def seleccionar_cliente(clientes: list[Path]) -> Path:
    """
    Muestra la lista de clientes y devuelve la carpeta elegida.

    Parameters
    ----------
    clientes : list[Path]
        Lista devuelta por scanner.listar_clientes().

    Returns
    -------
    Path
        Carpeta del cliente seleccionado.
    """
    if not clientes:
        raise ValueError("No se encontraron carpetas de clientes en la biblioteca.")

    nombres = [c.name for c in clientes]
    idx = _menu(nombres, "CLIENTES DISPONIBLES")
    elegido = clientes[idx]
    print(f"\n  Cliente seleccionado: {elegido.name}\n")
    logger.info("Cliente seleccionado: %s", elegido.name)
    return elegido


def seleccionar_proyecto(proyectos: list[Path]) -> Path:
    """
    Muestra la lista de proyectos del cliente y devuelve la carpeta elegida.

    Parameters
    ----------
    proyectos : list[Path]
        Lista devuelta por scanner.listar_proyectos().

    Returns
    -------
    Path
        Carpeta del proyecto seleccionado.
    """
    if not proyectos:
        raise ValueError("Este cliente no tiene carpetas de proyecto.")

    nombres = [p.name for p in proyectos]
    idx = _menu(nombres, "PROYECTOS DEL CLIENTE")
    elegido = proyectos[idx]
    print(f"\n  Proyecto seleccionado: {elegido.name}\n")
    logger.info("Proyecto seleccionado: %s", elegido.name)
    return elegido


# ══════════════════════════════════════════════════════════════════════════════
# Confirmación de dimensiones de chapa
# ══════════════════════════════════════════════════════════════════════════════

def _pedir_dimensiones_custom() -> tuple[float, float]:
    """
    Solicita ancho y alto manualmente cuando no hay default o el usuario
    quiere usar una medida diferente.
    """
    while True:
        try:
            raw = input("  Ingresá las dimensiones (ancho alto en mm, ej: 1500 3000): ").strip()
            partes = raw.replace(",", " ").split()
            if len(partes) != 2:
                print("  Ingresá exactamente dos números separados por espacio.")
                continue
            ancho, alto = float(partes[0]), float(partes[1])
            if ancho <= 0 or alto <= 0:
                print("  Las dimensiones deben ser mayores a cero.")
                continue
            return ancho, alto
        except ValueError:
            print("  Entrada inválida. Usá solo números (ej: 1500 3000).")


def confirmar_chapas(espesores: list[float]) -> dict[float, tuple[float, float]]:
    """
    Para cada espesor detectado, muestra las dimensiones de chapa disponibles
    y permite al usuario confirmar o cambiar.

    Si el espesor no está en CHAPAS_DEFAULT, pide las dimensiones manualmente.

    Parameters
    ----------
    espesores : list[float]
        Lista de espesores únicos detectados por el scanner.

    Returns
    -------
    dict[float, tuple[float, float]]
        Clave: espesor (mm).
        Valor: (ancho_mm, alto_mm) de la chapa a usar.
    """
    _titulo("CONFIRMACIÓN DE CHAPAS POR ESPESOR")
    print("  Revisá las dimensiones de chapa para cada espesor detectado.")
    print("  Presioná Enter para confirmar el default o elegí otra opción.\n")

    resultado: dict[float, tuple[float, float]] = {}

    for espesor in sorted(espesores):
        print(f"  ── Espesor {espesor} mm ─────────────────────────────")
        opciones_config = CHAPAS_DEFAULT.get(espesor, [])

        if not opciones_config:
            # Espesor desconocido — pedir siempre manualmente
            print(f"  Espesor {espesor}mm no tiene default configurado.")
            ancho, alto = _pedir_dimensiones_custom()
        elif len(opciones_config) == 1:
            # Una sola opción — confirmar o cambiar
            ancho_def, alto_def = opciones_config[0]
            raw = input(
                f"  Default: {ancho_def} × {alto_def} mm  "
                f"[Enter para confirmar / 'c' para cambiar]: "
            ).strip().lower()

            if raw == "c":
                ancho, alto = _pedir_dimensiones_custom()
            else:
                ancho, alto = ancho_def, alto_def
        else:
            # Múltiples opciones — mostrar menú
            opts_str = [f"{o[0]} × {o[1]} mm" for o in opciones_config]
            opts_str.append("Otra dimensión (ingresar manualmente)")
            idx = _menu(opts_str, f"Opciones para {espesor}mm")

            if idx == len(opciones_config):
                ancho, alto = _pedir_dimensiones_custom()
            else:
                ancho, alto = opciones_config[idx]

        resultado[espesor] = (ancho, alto)
        print(f"  Chapa confirmada: {ancho} × {alto} mm\n")
        logger.info("Chapa confirmada: espesor=%.1fmm | %g × %g mm", espesor, ancho, alto)

    return resultado


# ══════════════════════════════════════════════════════════════════════════════
# Presentación de progreso y resumen
# ══════════════════════════════════════════════════════════════════════════════

def mostrar_resumen_escaneo(grupos: dict[float, list]) -> None:
    """
    Muestra en consola el resumen de lo encontrado en el proyecto
    antes de iniciar el procesamiento geométrico.
    """
    _titulo("RESUMEN DEL ESCANEO")
    total_instancias = sum(len(v) for v in grupos.values())
    print(f"  Espesores detectados : {len(grupos)}")
    print(f"  Total de piezas      : {total_instancias} instancias\n")

    for espesor in sorted(grupos.keys()):
        piezas = grupos[espesor]
        archivos_unicos = len({p.origen_dxf for p in piezas})
        print(f"  {espesor:>5} mm  →  {archivos_unicos:>2} modelos  →  {len(piezas):>3} instancias")

    print()


def mostrar_progreso(mensaje: str) -> None:
    """Línea de progreso simple para operaciones largas."""
    print(f"  ... {mensaje}")


def mostrar_resumen_final(resultados: list) -> None:
    """
    Muestra el resumen de eficiencia al terminar el nesting.

    Parameters
    ----------
    resultados : list[NestResult]
        Lista de resultados del motor de nesting.
    """
    _titulo("RESULTADO FINAL")

    for res in resultados:
        parcial = " ⚠ solución parcial (timeout)" if res.es_parcial else ""
        print(
            f"  {res.sheet.nombre_archivo:<30}"
            f"  {res.cantidad_piezas:>3} piezas"
            f"  {res.eficiencia:>5.1f}% eficiencia"
            f"{parcial}"
        )

    if resultados:
        ef_promedio = sum(r.eficiencia for r in resultados) / len(resultados)
        total_chapas = len(resultados)
        print()
        print(f"  Total chapas usadas  : {total_chapas}")
        print(f"  Eficiencia promedio  : {ef_promedio:.1f}%")

    print()


def confirmar_continuar(mensaje: str = "¿Continuar?") -> bool:
    """Prompt de confirmación simple s/n."""
    while True:
        raw = input(f"  {mensaje} [s/n]: ").strip().lower()
        if raw in ("s", "si", "sí", "y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        print("  Ingresá 's' para sí o 'n' para no.")
