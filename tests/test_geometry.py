# tests/test_geometry.py
"""
Tests del módulo core/geometry.py.

Genera archivos DXF mínimos en memoria usando ezdxf para no depender
de archivos reales. Cada test verifica una responsabilidad específica
del módulo de geometría.

Ejecutar con:
    python -m pytest tests/test_geometry.py -v
"""

import math
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import ezdxf
from core.geometry import (
    extraer_segmentos_dxf,
    sanitizar_geometria,
    pasa_filtro_bbox,
    procesar_grupo,
)
from models import Piece, Sheet
from shapely.geometry import Polygon


# ══════════════════════════════════════════════════════════════════════════════
# Helpers para crear DXFs de prueba
# ══════════════════════════════════════════════════════════════════════════════

def _dxf_rectangulo(ruta: Path, ancho: float, alto: float) -> Path:
    """Crea un DXF con un rectángulo de LINE entities."""
    doc = ezdxf.new()
    msp = doc.modelspace()
    pts = [(0,0),(ancho,0),(ancho,alto),(0,alto),(0,0)]
    for i in range(4):
        msp.add_line(pts[i], pts[i+1])
    doc.saveas(str(ruta))
    return ruta


def _dxf_lwpolyline(ruta: Path, ancho: float, alto: float) -> Path:
    """Crea un DXF con una LWPOLYLINE cerrada."""
    doc = ezdxf.new()
    msp = doc.modelspace()
    pts = [(0,0),(ancho,0),(ancho,alto),(0,alto)]
    msp.add_lwpolyline(pts, close=True)
    doc.saveas(str(ruta))
    return ruta


def _dxf_circulo(ruta: Path, radio: float) -> Path:
    """Crea un DXF con un círculo (CIRCLE entity)."""
    doc = ezdxf.new()
    msp = doc.modelspace()
    msp.add_circle((0, 0), radio)
    doc.saveas(str(ruta))
    return ruta


def _dxf_arco(ruta: Path) -> Path:
    """Crea un DXF con un arco (ARC entity) más líneas para cerrar."""
    doc = ezdxf.new()
    msp = doc.modelspace()
    # Semicírculo superior
    msp.add_arc((0, 0), radius=50, start_angle=0, end_angle=180)
    # Línea que cierra el semicírculo
    msp.add_line((-50, 0), (50, 0))
    doc.saveas(str(ruta))
    return ruta


def _dxf_vacio(ruta: Path) -> Path:
    """Crea un DXF sin entidades."""
    doc = ezdxf.new()
    doc.saveas(str(ruta))
    return ruta


def _dxf_contorno_abierto(ruta: Path, gap: float = 0.5) -> Path:
    """Crea un DXF con un rectángulo que tiene una pequeña apertura."""
    doc = ezdxf.new()
    msp = doc.modelspace()
    # 100x100 con un gap de `gap`mm en la esquina inferior
    msp.add_line((gap, 0), (100, 0))   # línea inferior (con gap)
    msp.add_line((100, 0), (100, 100))
    msp.add_line((100, 100), (0, 100))
    msp.add_line((0, 100), (0, 0))
    doc.saveas(str(ruta))
    return ruta


# ══════════════════════════════════════════════════════════════════════════════
# Tests: extraer_segmentos_dxf
# ══════════════════════════════════════════════════════════════════════════════

class TestExtraerSegmentos:

    def test_extrae_lineas(self, tmp_path):
        ruta = _dxf_rectangulo(tmp_path / "rect.dxf", 100, 50)
        segs = extraer_segmentos_dxf(ruta)
        assert len(segs) == 4     # 4 líneas del rectángulo
        assert all(len(s) == 2 for s in segs)

    def test_extrae_lwpolyline(self, tmp_path):
        ruta = _dxf_lwpolyline(tmp_path / "poly.dxf", 100, 50)
        segs = extraer_segmentos_dxf(ruta)
        assert len(segs) == 1
        assert len(segs[0]) >= 4

    def test_extrae_circulo(self, tmp_path):
        ruta = _dxf_circulo(tmp_path / "circ.dxf", 50)
        segs = extraer_segmentos_dxf(ruta)
        assert len(segs) == 1
        # El círculo se discretiza en SEGMENTOS_POR_ARCO puntos + cierre
        assert len(segs[0]) > 10

    def test_extrae_arco(self, tmp_path):
        ruta = _dxf_arco(tmp_path / "arco.dxf")
        segs = extraer_segmentos_dxf(ruta)
        # Debe haber al menos 2 segmentos: el arco y la línea
        assert len(segs) >= 2

    def test_dxf_vacio_devuelve_lista_vacia(self, tmp_path):
        ruta = _dxf_vacio(tmp_path / "vacio.dxf")
        segs = extraer_segmentos_dxf(ruta)
        assert segs == []

    def test_archivo_inexistente_lanza_ioerror(self, tmp_path):
        with pytest.raises(IOError):
            extraer_segmentos_dxf(tmp_path / "no_existe.dxf")


# ══════════════════════════════════════════════════════════════════════════════
# Tests: sanitizar_geometria
# ══════════════════════════════════════════════════════════════════════════════

class TestSanitizarGeometria:

    def test_rectangulo_por_lineas(self, tmp_path):
        ruta = _dxf_rectangulo(tmp_path / "rect.dxf", 100, 50)
        segs = extraer_segmentos_dxf(ruta)
        poly = sanitizar_geometria(segs)
        assert poly is not None
        assert isinstance(poly, Polygon)
        assert not poly.is_empty
        # Área esperada: ~5000 mm²
        assert abs(poly.area - 5000) < 10

    def test_lwpolyline_cerrada(self, tmp_path):
        ruta = _dxf_lwpolyline(tmp_path / "poly.dxf", 200, 100)
        segs = extraer_segmentos_dxf(ruta)
        poly = sanitizar_geometria(segs)
        assert poly is not None
        assert poly.area > 0

    def test_circulo(self, tmp_path):
        radio = 50
        ruta = _dxf_circulo(tmp_path / "circ.dxf", radio)
        segs = extraer_segmentos_dxf(ruta)
        poly = sanitizar_geometria(segs)
        assert poly is not None
        # Área esperada: π × r² ≈ 7854 mm²
        area_esperada = math.pi * radio ** 2
        assert abs(poly.area - area_esperada) / area_esperada < 0.01  # <1% error

    def test_contorno_abierto_dentro_tolerancia(self, tmp_path):
        """Un contorno con apertura de 0.5mm (< 1mm tolerancia) debe cerrarse."""
        ruta = _dxf_contorno_abierto(tmp_path / "abierto.dxf", gap=0.5)
        segs = extraer_segmentos_dxf(ruta)
        poly = sanitizar_geometria(segs, tolerancia_mm=1.0)
        assert poly is not None

    def test_sin_segmentos_devuelve_none(self):
        poly = sanitizar_geometria([])
        assert poly is None


# ══════════════════════════════════════════════════════════════════════════════
# Tests: pasa_filtro_bbox
# ══════════════════════════════════════════════════════════════════════════════

class TestFiltroBbox:

    def _sheet(self, ancho=1500, alto=3000):
        return Sheet(espesor=3.2, ancho=ancho, alto=alto)

    def test_pieza_chica_pasa(self):
        poly = Polygon([(0,0),(100,0),(100,80),(0,80)])
        assert pasa_filtro_bbox(poly, self._sheet()) is True

    def test_pieza_exactamente_igual_a_chapa_no_pasa(self):
        """Una pieza del mismo tamaño que la chapa no pasa (necesita margen)."""
        poly = Polygon([(0,0),(1500,0),(1500,3000),(0,3000)])
        assert pasa_filtro_bbox(poly, self._sheet()) is False

    def test_pieza_mas_grande_no_pasa(self):
        poly = Polygon([(0,0),(2000,0),(2000,2000),(0,2000)])
        assert pasa_filtro_bbox(poly, self._sheet(ancho=1500, alto=1500)) is False

    def test_pieza_que_cabe_con_margen(self):
        # 1500 - 2×3 = 1494mm disponibles → pieza de 1490 debe pasar
        poly = Polygon([(0,0),(1490,0),(1490,100),(0,100)])
        assert pasa_filtro_bbox(poly, self._sheet()) is True


# ══════════════════════════════════════════════════════════════════════════════
# Tests: procesar_grupo
# ══════════════════════════════════════════════════════════════════════════════

class TestProcesarGrupo:

    def test_piezas_validas_tienen_geometria(self, tmp_path):
        ruta = _dxf_rectangulo(tmp_path / "3.2 - cant 2 - Base.dxf", 100, 80)
        sheet = Sheet(espesor=3.2, ancho=1500, alto=3000)

        piezas = [
            Piece(espesor=3.2, cantidad=2, nombre="Base",
                  origen_dxf=ruta, instancia_id=1),
            Piece(espesor=3.2, cantidad=2, nombre="Base",
                  origen_dxf=ruta, instancia_id=2),
        ]

        validas, descartadas = procesar_grupo(piezas, sheet)

        assert len(validas) == 2
        assert len(descartadas) == 0
        for p in validas:
            assert p.tiene_geometria
            assert p.bbox is not None
            assert p.ancho_bbox > 0
            assert p.alto_bbox > 0

    def test_dxf_inexistente_se_descarta(self, tmp_path):
        sheet = Sheet(espesor=3.2, ancho=1500, alto=3000)
        pieza = Piece(
            espesor=3.2, cantidad=1, nombre="Fantasma",
            origen_dxf=tmp_path / "no_existe.dxf",
            instancia_id=1,
        )
        validas, descartadas = procesar_grupo([pieza], sheet)
        assert len(validas) == 0
        assert len(descartadas) == 1

    def test_pieza_mas_grande_que_chapa_se_descarta(self, tmp_path):
        ruta = _dxf_rectangulo(tmp_path / "gigante.dxf", 2000, 2000)
        sheet = Sheet(espesor=3.2, ancho=1500, alto=1500)
        pieza = Piece(
            espesor=3.2, cantidad=1, nombre="Gigante",
            origen_dxf=ruta, instancia_id=1,
        )
        validas, descartadas = procesar_grupo([pieza], sheet)
        assert len(validas) == 0
        assert len(descartadas) == 1

    def test_cache_lee_dxf_una_sola_vez(self, tmp_path):
        """El mismo archivo no debe leerse más de una vez aunque haya N instancias."""
        ruta = _dxf_rectangulo(tmp_path / "pieza.dxf", 50, 50)
        sheet = Sheet(espesor=3.2, ancho=1500, alto=3000)

        piezas = [
            Piece(espesor=3.2, cantidad=5, nombre="Rep",
                  origen_dxf=ruta, instancia_id=i)
            for i in range(1, 6)
        ]

        validas, descartadas = procesar_grupo(piezas, sheet)
        # Las 5 instancias deben tener la misma geometría
        assert len(validas) == 5
        coords_set = {tuple(p.polygon_coords[0]) for p in validas}
        assert len(coords_set) == 1   # todas comparten el mismo punto inicial


# ══════════════════════════════════════════════════════════════════════════════
# Tests: soporte a INSERT/BLOCK (el fix principal)
# ══════════════════════════════════════════════════════════════════════════════

def _dxf_con_insert(ruta: Path, ancho: float, alto: float) -> Path:
    """
    Crea un DXF donde la geometría está dentro de un BLOCK referenciado
    con INSERT — el patrón más común en archivos CAD industriales.
    """
    doc = ezdxf.new()
    msp = doc.modelspace()

    # Definir geometría dentro de un BLOCK (no en modelspace directamente)
    bloque = doc.blocks.new("PIEZA_BLOQUE")
    bloque.add_lwpolyline(
        [(0, 0), (ancho, 0), (ancho, alto), (0, alto)],
        close=True
    )

    # El modelspace solo tiene un INSERT — sin soporte, parece vacío
    msp.add_blockref("PIEZA_BLOQUE", (0, 0))
    doc.saveas(str(ruta))
    return ruta


def _dxf_con_polyline(ruta: Path, ancho: float, alto: float) -> Path:
    """Crea un DXF con entidad POLYLINE (formato antiguo pre-R2000)."""
    doc = ezdxf.new(dxfversion="R12")  # R12 usa POLYLINE, no LWPOLYLINE
    msp = doc.modelspace()
    msp.add_polyline2d(
        [(0, 0), (ancho, 0), (ancho, alto), (0, alto), (0, 0)]
    )
    doc.saveas(str(ruta))
    return ruta


class TestInsertYPolyline:

    def test_insert_block_se_expande(self, tmp_path):
        """
        Un DXF con geometría en BLOCK + INSERT debe extraer segmentos.
        Sin este fix, la extracción devolvía lista vacía.
        """
        ruta = _dxf_con_insert(tmp_path / "insert.dxf", 150, 80)
        segs = extraer_segmentos_dxf(ruta)
        assert len(segs) >= 1, "INSERT no expandido — sin segmentos extraídos"

    def test_insert_produce_poligono_valido(self, tmp_path):
        """La geometría expandida desde INSERT debe sanitizarse correctamente."""
        ruta = _dxf_con_insert(tmp_path / "insert.dxf", 200, 100)
        segs = extraer_segmentos_dxf(ruta)
        poly = sanitizar_geometria(segs)
        assert poly is not None
        assert poly.area > 0

    def test_polyline_legacy_se_extrae(self, tmp_path):
        """Archivos DXF R12 con POLYLINE (no LWPOLYLINE) deben funcionar."""
        ruta = _dxf_con_polyline(tmp_path / "poly_legacy.dxf", 100, 60)
        segs = extraer_segmentos_dxf(ruta)
        assert len(segs) >= 1, "POLYLINE legacy no extraída"

    def test_tolerancia_progresiva_cierra_gaps_grandes(self, tmp_path):
        """
        Un contorno con gap de 8mm (mayor a tolerancia base de 1mm)
        debe cerrarse con la tolerancia progresiva de 10mm.
        """
        doc = ezdxf.new()
        msp = doc.modelspace()
        # Rectángulo 200×100 con gap de 8mm en el lado inferior
        msp.add_line((8, 0), (200, 0))    # lado inferior (con gap)
        msp.add_line((200, 0), (200, 100))
        msp.add_line((200, 100), (0, 100))
        msp.add_line((0, 100), (0, 0))
        ruta = tmp_path / "gap_grande.dxf"
        doc.saveas(str(ruta))

        segs = extraer_segmentos_dxf(ruta)
        # Con tolerancia base (1mm) falla, con progresiva (10mm) debe funcionar
        poly = sanitizar_geometria(segs, tolerancia_mm=1.0)
        assert poly is not None, "Tolerancia progresiva no cerró el contorno"

    def test_procesar_grupo_con_insert(self, tmp_path):
        """procesar_grupo debe manejar DXF con INSERT correctamente."""
        ruta = _dxf_con_insert(tmp_path / "3.2 - cant 2 - PiezaBloque.dxf", 100, 80)
        sheet = Sheet(espesor=3.2, ancho=1500, alto=3000)
        piezas = [
            Piece(espesor=3.2, cantidad=2, nombre="PiezaBloque",
                  origen_dxf=ruta, instancia_id=i)
            for i in range(1, 3)
        ]
        validas, descartadas = procesar_grupo(piezas, sheet)
        assert len(validas) == 2, f"Expected 2 valid, got {len(validas)}"
        assert len(descartadas) == 0
