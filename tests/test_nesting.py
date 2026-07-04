# tests/test_nesting.py
"""
Tests del módulo core/nesting.py.

Usa piezas rectangulares sintéticas (sin DXF) para verificar
el comportamiento del motor de forma rápida y determinista.

Ejecutar con:
    python -m pytest tests/test_nesting.py -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.nesting import (
    colocar_secuencia,
    validar_layout,
    calcular_timeout,
    anidar_grupo,
    _calcular_eficiencia,
    _construir_polygon,
    _angulos_disponibles,
)
from models import Piece, Sheet, PlacedPiece


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures de piezas sintéticas (sin DXF)
# ══════════════════════════════════════════════════════════════════════════════

def _pieza(nombre: str, ancho: float, alto: float, instancia: int = 1) -> Piece:
    """Crea una Piece con geometría rectangular ya cargada (sin DXF)."""
    coords = [(0, 0), (ancho, 0), (ancho, alto), (0, alto), (0, 0)]
    p = Piece(
        espesor=3.2, cantidad=1, nombre=nombre,
        origen_dxf=Path(f"fake/{nombre}.dxf"),
        instancia_id=instancia,
    )
    p.polygon_coords = coords
    from shapely.geometry import Polygon
    poly = Polygon(coords)
    p.bbox = poly.bounds
    return p


def _sheet(ancho=500, alto=500) -> Sheet:
    return Sheet(espesor=3.2, ancho=ancho, alto=alto)


# ══════════════════════════════════════════════════════════════════════════════
# Tests utilitarios
# ══════════════════════════════════════════════════════════════════════════════

class TestUtils:

    def test_angulos_4_rotaciones(self):
        angulos = _angulos_disponibles(4)
        assert angulos == [0.0, 90.0, 180.0, 270.0]

    def test_angulos_1_rotacion(self):
        assert _angulos_disponibles(1) == [0.0]

    def test_timeout_minimo(self):
        """Con pocas piezas, el timeout no baja del mínimo (30s)."""
        assert calcular_timeout(1) == 30

    def test_timeout_escala_con_piezas(self):
        """Con muchas piezas, el timeout escala linealmente."""
        t = calcular_timeout(100)
        assert t == min(300, max(30, 100 * 1.5))

    def test_timeout_maximo(self):
        """El timeout no supera el máximo configurado."""
        assert calcular_timeout(10000) == 300

    def test_construir_polygon_sin_rotacion(self):
        p = _pieza("A", 100, 50)
        poly = _construir_polygon(p, 0.0)
        assert poly is not None
        assert abs(poly.area - 5000) < 1

    def test_construir_polygon_con_rotacion_90(self):
        p = _pieza("A", 100, 50)
        poly = _construir_polygon(p, 90.0)
        assert poly is not None
        # El área se conserva tras la rotación
        assert abs(poly.area - 5000) < 5

    def test_construir_polygon_pieza_sin_geometria(self):
        p = Piece(espesor=3.2, cantidad=1, nombre="X",
                  origen_dxf=Path("x.dxf"), instancia_id=1)
        assert _construir_polygon(p) is None


# ══════════════════════════════════════════════════════════════════════════════
# Tests: colocar_secuencia (Bottom-Left Fill)
# ══════════════════════════════════════════════════════════════════════════════

class TestColocarSecuencia:

    def test_una_pieza_se_coloca(self):
        p = _pieza("A", 100, 100)
        sheet = _sheet(500, 500)
        placed = colocar_secuencia([(p, 0.0)], sheet)
        assert len(placed) == 1

    def test_pieza_mas_grande_que_chapa_no_se_coloca(self):
        p = _pieza("Grande", 600, 600)
        sheet = _sheet(500, 500)
        placed = colocar_secuencia([(p, 0.0)], sheet)
        assert len(placed) == 0

    def test_multiples_piezas_se_colocan(self):
        piezas = [_pieza(f"P{i}", 100, 100, i) for i in range(4)]
        sheet = _sheet(500, 500)
        secuencia = [(p, 0.0) for p in piezas]
        placed = colocar_secuencia(secuencia, sheet)
        assert len(placed) == 4

    def test_piezas_no_se_solapan(self):
        """Las piezas colocadas no deben solaparse entre sí."""
        from shapely.geometry import Polygon as SPoly
        from shapely.affinity import translate as strasl
        from core.nesting import _construir_polygon

        piezas = [_pieza(f"P{i}", 80, 80, i) for i in range(6)]
        sheet = _sheet(500, 500)
        secuencia = [(p, 0.0) for p in piezas]
        placed = colocar_secuencia(secuencia, sheet)

        # Reconstruir polígonos y verificar no-solapamiento
        polys = []
        for pp in placed:
            poly = _construir_polygon(pp.piece, pp.angle)
            from shapely.affinity import translate
            polys.append(translate(poly, pp.dx, pp.dy))

        for i, p1 in enumerate(polys):
            for j, p2 in enumerate(polys):
                if i >= j:
                    continue
                interseccion = p1.intersection(p2).area
                assert interseccion < 1.0, \
                    f"Piezas {i} y {j} se solapan: {interseccion:.2f} mm²"

    def test_pieza_sin_geometria_se_omite(self):
        p_sin_geo = Piece(espesor=3.2, cantidad=1, nombre="X",
                          origen_dxf=Path("x.dxf"), instancia_id=1)
        p_con_geo = _pieza("Y", 50, 50)
        sheet = _sheet(500, 500)
        placed = colocar_secuencia([(p_sin_geo, 0.0), (p_con_geo, 0.0)], sheet)
        assert len(placed) == 1


# ══════════════════════════════════════════════════════════════════════════════
# Tests: validar_layout
# ══════════════════════════════════════════════════════════════════════════════

class TestValidarLayout:

    def test_layout_valido_sin_errores(self):
        p = _pieza("A", 100, 100)
        sheet = _sheet(500, 500)
        placed = colocar_secuencia([(p, 0.0)], sheet)
        errores = validar_layout(placed, sheet)
        assert errores == []

    def test_detecta_pieza_fuera_de_chapa(self):
        p = _pieza("A", 100, 100)
        sheet = _sheet(500, 500)
        # Forzar posición fuera de chapa
        pp = PlacedPiece(piece=p, dx=490, dy=490, angle=0.0)
        errores = validar_layout([pp], sheet)
        assert any("fuera" in e.lower() for e in errores)

    def test_layout_vacio_sin_errores(self):
        sheet = _sheet(500, 500)
        errores = validar_layout([], sheet)
        assert errores == []


# ══════════════════════════════════════════════════════════════════════════════
# Tests: calcular_eficiencia
# ══════════════════════════════════════════════════════════════════════════════

class TestEficiencia:

    def test_eficiencia_logica(self):
        """Una pieza de 100×100 en chapa 200×200 = 25% eficiencia."""
        p = _pieza("A", 100, 100)
        sheet = _sheet(200, 200)
        placed = colocar_secuencia([(p, 0.0)], sheet)
        ef = _calcular_eficiencia(placed, sheet)
        # Área pieza = 10000, área chapa = 40000 → 25%
        assert abs(ef - 25.0) < 1.0

    def test_eficiencia_cero_sin_piezas(self):
        sheet = _sheet(500, 500)
        assert _calcular_eficiencia([], sheet) == 0.0


# ══════════════════════════════════════════════════════════════════════════════
# Tests: anidar_grupo (integración)
# ══════════════════════════════════════════════════════════════════════════════

class TestAnidarGrupo:

    def test_piezas_que_caben_en_una_chapa(self):
        piezas = [_pieza(f"P{i}", 80, 80, i) for i in range(4)]
        sheet = _sheet(500, 500)
        resultados = anidar_grupo(piezas, sheet, n_rotaciones=1)
        assert len(resultados) >= 1
        total_colocadas = sum(r.cantidad_piezas for r in resultados)
        assert total_colocadas == 4

    def test_piezas_overflow_generan_multiples_chapas(self):
        """Más piezas de las que caben en una chapa → múltiples NestResult."""
        # Chapa de 200×200, piezas de 90×90: caben 4 como máximo
        piezas = [_pieza(f"P{i}", 90, 90, i) for i in range(9)]
        sheet = _sheet(200, 200)
        resultados = anidar_grupo(piezas, sheet, n_rotaciones=1)
        assert len(resultados) >= 2

    def test_resultado_tiene_eficiencia_valida(self):
        piezas = [_pieza("A", 100, 100, 1)]
        sheet = _sheet(500, 500)
        resultados = anidar_grupo(piezas, sheet, n_rotaciones=1)
        for r in resultados:
            assert 0.0 <= r.eficiencia <= 100.0

    def test_sin_piezas_devuelve_lista_vacia(self):
        sheet = _sheet(500, 500)
        resultados = anidar_grupo([], sheet)
        assert resultados == []
