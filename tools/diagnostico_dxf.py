#!/usr/bin/env python
# tools/diagnostico_dxf.py
"""
Herramienta de diagnóstico para archivos DXF que fallan en el sistema de nesting.

Uso:
    python tools/diagnostico_dxf.py "ruta/al/archivo.dxf"
    python tools/diagnostico_dxf.py "G:/Mi unidad/Biblioteca/Cliente/Proyecto/pieza.dxf"

Reporta:
  - Todos los tipos de entidades presentes (directas y dentro de bloques)
  - Coordenadas min/max para detectar problemas de escala
  - Capas con geometría
  - Si la extracción y sanitización funcionan con el código actual
"""

import sys
import math
from pathlib import Path

# Agregar raíz del proyecto al path
sys.path.insert(0, str(Path(__file__).parent.parent))

import ezdxf


def diagnosticar(ruta_str: str) -> None:
    ruta = Path(ruta_str)
    sep  = "=" * 60

    print(f"\n{sep}")
    print(f"  DIAGNÓSTICO DXF")
    print(f"  Archivo: {ruta.name}")
    print(sep)

    # ── 1. Leer el archivo ────────────────────────────────────────────────
    try:
        doc = ezdxf.readfile(str(ruta))
    except Exception as e:
        print(f"\n  ERROR: No se pudo leer el archivo: {e}")
        return

    msp = doc.modelspace()
    print(f"\n  Versión DXF  : {doc.dxfversion}")
    print(f"  Unidades     : {doc.units} (4=mm, 6=m, 1=pulgadas)")

    # ── 2. Inventario de entidades ────────────────────────────────────────
    conteo_directo: dict[str, int] = {}
    conteo_blocks:  dict[str, int] = {}
    coords_x: list[float] = []
    coords_y: list[float] = []
    capas: set[str] = set()

    for entidad in msp:
        tipo = entidad.dxftype()
        conteo_directo[tipo] = conteo_directo.get(tipo, 0) + 1

        # Registrar capa
        try:
            capas.add(entidad.dxf.layer)
        except Exception:
            pass

        if tipo == "INSERT":
            try:
                for virtual in entidad.virtual_entities():
                    tv = virtual.dxftype()
                    conteo_blocks[tv] = conteo_blocks.get(tv, 0) + 1
                    _recolectar_coords(virtual, coords_x, coords_y)
            except Exception as e:
                print(f"  ⚠ INSERT no expandible: {e}")
        else:
            _recolectar_coords(entidad, coords_x, coords_y)

    print(f"\n  ── Entidades en modelspace (directas) ──")
    if not conteo_directo:
        print("    (ninguna)")
    for tipo, n in sorted(conteo_directo.items()):
        marca = "✓" if tipo in ("LINE","LWPOLYLINE","POLYLINE","ARC","CIRCLE","SPLINE","ELLIPSE","INSERT") else "○"
        print(f"    {marca} {tipo:<20} {n:>4}x")

    if conteo_blocks:
        print(f"\n  ── Entidades dentro de bloques (INSERT expandido) ──")
        for tipo, n in sorted(conteo_blocks.items()):
            marca = "✓" if tipo in ("LINE","LWPOLYLINE","POLYLINE","ARC","CIRCLE","SPLINE","ELLIPSE") else "○"
            print(f"    {marca} {tipo:<20} {n:>4}x")

    print(f"\n  ── Capas con geometría ──")
    for capa in sorted(capas):
        print(f"    • {capa}")

    # ── 3. Rango de coordenadas ───────────────────────────────────────────
    if coords_x and coords_y:
        print(f"\n  ── Rango de coordenadas ──")
        print(f"    X: {min(coords_x):.3f} → {max(coords_x):.3f}  (ancho: {max(coords_x)-min(coords_x):.3f})")
        print(f"    Y: {min(coords_y):.3f} → {max(coords_y):.3f}  (alto:  {max(coords_y)-min(coords_y):.3f})")
        ancho = max(coords_x) - min(coords_x)
        alto  = max(coords_y) - min(coords_y)
        if ancho > 10000 or alto > 10000:
            print("    ⚠ Coordenadas muy grandes — ¿el DXF está en metros en vez de mm?")
        elif ancho < 1 and alto < 1:
            print("    ⚠ Coordenadas muy pequeñas — ¿el DXF está en metros en vez de mm?")
    else:
        print("\n  ⚠ No se encontraron coordenadas extraíbles")

    # ── 4. Probar extracción con el sistema ───────────────────────────────
    print(f"\n  ── Test de extracción del sistema ──")
    try:
        from core.geometry import extraer_segmentos_dxf, sanitizar_geometria
        segs = extraer_segmentos_dxf(ruta)
        print(f"    Segmentos extraídos: {len(segs)}")

        if segs:
            poly = sanitizar_geometria(segs)
            if poly:
                min_x, min_y, max_x, max_y = poly.bounds
                print(f"    Polígono construido: ✓")
                print(f"    Área:    {poly.area:.1f} mm²")
                print(f"    Tamaño:  {max_x-min_x:.1f} × {max_y-min_y:.1f} mm")
                print(f"    Vértices:{len(poly.exterior.coords)}")
            else:
                print(f"    Polígono construido: ✗ (sanitización falló)")
                print(f"    → Verificar que los segmentos formen un contorno cerrado")
        else:
            print(f"    Segmentos extraídos: 0")
            print(f"    → El DXF no tiene entidades soportadas o están en BLOCKS no expandibles")

    except Exception as e:
        print(f"    Error en extracción: {e}")

    print(f"\n{sep}\n")


def _recolectar_coords(entidad, coords_x: list, coords_y: list) -> None:
    """Extrae coordenadas de una entidad para análisis de rango."""
    tipo = entidad.dxftype()
    try:
        if tipo == "LINE":
            for attr in ("start", "end"):
                p = getattr(entidad.dxf, attr)
                coords_x.append(p.x); coords_y.append(p.y)
        elif tipo in ("LWPOLYLINE",):
            for v in entidad.get_points():
                coords_x.append(v[0]); coords_y.append(v[1])
        elif tipo in ("ARC", "CIRCLE"):
            c = entidad.dxf.center
            r = entidad.dxf.radius
            coords_x.extend([c.x - r, c.x + r])
            coords_y.extend([c.y - r, c.y + r])
        elif tipo == "ELLIPSE":
            c = entidad.dxf.center
            coords_x.append(c.x); coords_y.append(c.y)
    except Exception:
        pass


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("\nUso: python tools/diagnostico_dxf.py <ruta_al_dxf>")
        print("Ejemplo:")
        print('  python tools/diagnostico_dxf.py "4.8 - cant 1 - base de pie.DXF"')
        sys.exit(1)

    diagnosticar(sys.argv[1])
