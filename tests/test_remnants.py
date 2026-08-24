# tests/test_remnants.py
"""
Tests del módulo core/remnants.py.

Usa layouts sintéticos construidos a mano (sin DXF ni GA) para que las
medidas esperadas sean verificables con aritmética simple.

Ejecutar con:
    python -m pytest tests/test_remnants.py -v
"""

import sys
from pathlib import Path

import pytest
from shapely.geometry import Polygon, box

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.remnants import (
    calcular_region_libre,
    extraer_retazos,
    _rasterizar,
    _mayor_rectangulo,
    _extraer_rectangulos,
)
from models import Piece, Sheet, PlacedPiece, Remnant


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures
# ══════════════════════════════════════════════════════════════════════════════

def _pieza(nombre: str, ancho: float, alto: float, instancia: int = 1) -> Piece:
    """Crea una Piece rectangular con geometría ya cargada (sin DXF)."""
    coords = [(0, 0), (ancho, 0), (ancho, alto), (0, alto), (0, 0)]
    p = Piece(
        espesor=3.2, cantidad=1, nombre=nombre,
        origen_dxf=Path(f"fake/{nombre}.dxf"),
        instancia_id=instancia,
    )
    p.polygon_coords = coords
    p.bbox = Polygon(coords).bounds
    return p


def _colocada(nombre, ancho, alto, dx, dy, instancia=1) -> PlacedPiece:
    """Coloca una pieza rectangular en una posición exacta de la chapa."""
    return PlacedPiece(
        piece=_pieza(nombre, ancho, alto, instancia),
        dx=dx, dy=dy, angle=0.0,
    )


def _sheet(ancho=1000.0, alto=1000.0) -> Sheet:
    return Sheet(espesor=3.2, ancho=ancho, alto=alto)


# ══════════════════════════════════════════════════════════════════════════════
# Tests: región libre
# ══════════════════════════════════════════════════════════════════════════════

class TestRegionLibre:

    def test_chapa_vacia_queda_libre_completa(self):
        """Sin piezas, la región libre es la chapa menos el margen de borde."""
        sheet = _sheet(1000, 1000)
        region = calcular_region_libre([], sheet, espaciado=3.0, margen_borde=5.0)
        # 990 × 990 = 980100
        assert abs(region.area - 990 * 990) < 1.0

    def test_pieza_reduce_la_region_libre(self):
        sheet = _sheet(1000, 1000)
        placed = [_colocada("A", 400, 400, 100, 100)]
        region = calcular_region_libre(placed, sheet, espaciado=3.0, margen_borde=5.0)
        assert region.area < 990 * 990
        # La pieza dilatada ocupa al menos su propia área
        assert region.area < 990 * 990 - 400 * 400

    def test_region_libre_no_toca_la_pieza(self):
        """La región libre no puede solaparse con material ya cortado."""
        sheet = _sheet(1000, 1000)
        placed = [_colocada("A", 400, 400, 100, 100)]
        region = calcular_region_libre(placed, sheet, espaciado=3.0, margen_borde=5.0)
        pieza_poly = box(100, 100, 500, 500)
        assert region.intersection(pieza_poly).area < 1.0

    def test_chapa_totalmente_ocupada_no_deja_region(self):
        sheet = _sheet(500, 500)
        placed = [_colocada("Full", 500, 500, 0, 0)]
        region = calcular_region_libre(placed, sheet, espaciado=3.0, margen_borde=5.0)
        assert region.is_empty or region.area < 1.0


# ══════════════════════════════════════════════════════════════════════════════
# Tests: rasterización
# ══════════════════════════════════════════════════════════════════════════════

class TestRasterizar:

    def test_rectangulo_simple(self):
        """Un rectángulo de 100×200 con paso 10 da una máscara de 20×10."""
        region = box(0, 0, 100, 200)
        mascara, ox, oy = _rasterizar(region, paso=10.0)
        assert mascara.shape == (20, 10)
        assert mascara.all()
        assert ox == 0 and oy == 0

    def test_celdas_parciales_quedan_fuera(self):
        """
        Una celda solo cuenta si está íntegramente dentro de la región.
        Con un triángulo, la diagonal no puede dar la máscara llena.
        """
        region = Polygon([(0, 0), (100, 0), (0, 100)])
        mascara, _, _ = _rasterizar(region, paso=10.0)
        assert not mascara.all()
        assert mascara.any()

    def test_region_menor_que_el_paso(self):
        region = box(0, 0, 5, 5)
        mascara, _, _ = _rasterizar(region, paso=10.0)
        assert mascara.size == 0


# ══════════════════════════════════════════════════════════════════════════════
# Tests: rectángulo máximo inscrito
# ══════════════════════════════════════════════════════════════════════════════

class TestMayorRectangulo:

    def test_mascara_llena(self):
        import numpy as np
        mascara = np.ones((10, 20), dtype=bool)
        rect = _mayor_rectangulo(mascara, lado_min_celdas=1)
        assert rect == (0, 0, 10, 20)

    def test_mascara_vacia_devuelve_none(self):
        import numpy as np
        mascara = np.zeros((10, 20), dtype=bool)
        assert _mayor_rectangulo(mascara, lado_min_celdas=1) is None

    def test_forma_l_encuentra_el_brazo_mayor(self):
        """
        Una L de 10×10 con un cuadrante de 6×6 vacío arriba a la derecha.
        El mayor rectángulo es la franja inferior de 4 filas × 10 columnas.
        """
        import numpy as np
        mascara = np.ones((10, 10), dtype=bool)
        mascara[4:, 4:] = False   # vacía el cuadrante superior derecho
        rect = _mayor_rectangulo(mascara, lado_min_celdas=1)
        f0, c0, alto, ancho = rect
        # Franja inferior 4×10 = 40, o columna izquierda 10×4 = 40. Ambas válidas.
        assert alto * ancho == 40

    def test_lado_minimo_descarta_la_tira_fina(self):
        """
        Una tira de 1×50 tiene más área que un cuadrado de 6×6, pero no
        sirve en planta. Con lado mínimo 5, debe ganar el cuadrado.
        """
        import numpy as np
        mascara = np.zeros((20, 50), dtype=bool)
        mascara[0, :] = True        # tira de 1×50 = 50 celdas
        mascara[5:11, 0:6] = True   # cuadrado de 6×6 = 36 celdas
        rect = _mayor_rectangulo(mascara, lado_min_celdas=5)
        assert rect is not None
        _, _, alto, ancho = rect
        assert alto >= 5 and ancho >= 5
        assert alto * ancho == 36

    def test_lado_minimo_imposible_devuelve_none(self):
        import numpy as np
        mascara = np.ones((3, 3), dtype=bool)
        assert _mayor_rectangulo(mascara, lado_min_celdas=5) is None


class TestExtraerRectangulos:

    def test_extrae_multiples_sin_pisarse(self):
        """Dos bloques separados dan dos rectángulos distintos."""
        import numpy as np
        mascara = np.zeros((10, 30), dtype=bool)
        mascara[0:10, 0:10]  = True
        mascara[0:10, 20:30] = True
        rects = _extraer_rectangulos(mascara, lado_min_celdas=5, maximo=3)
        assert len(rects) == 2

    def test_respeta_el_maximo(self):
        """
        `maximo` es un techo, no una cuota: con cuatro bloques disponibles
        y maximo=2 se devuelven exactamente 2.
        """
        import numpy as np
        mascara = np.zeros((30, 30), dtype=bool)
        for f in (0, 20):
            for c in (0, 20):
                mascara[f:f + 10, c:c + 10] = True
        rects = _extraer_rectangulos(mascara, lado_min_celdas=2, maximo=2)
        assert len(rects) == 2

    def test_mascara_llena_se_consume_en_un_rectangulo(self):
        """Si un solo rectángulo cubre todo, no hay un segundo que extraer."""
        import numpy as np
        mascara = np.ones((30, 30), dtype=bool)
        rects = _extraer_rectangulos(mascara, lado_min_celdas=2, maximo=3)
        assert rects == [(0, 0, 30, 30)]


# ══════════════════════════════════════════════════════════════════════════════
# Tests: extraer_retazos (integración)
# ══════════════════════════════════════════════════════════════════════════════

class TestExtraerRetazos:

    def test_chapa_vacia_da_un_retazo_casi_completo(self):
        """Sin piezas, el retazo es prácticamente la chapa entera."""
        sheet = _sheet(1000, 1000)
        retazos = extraer_retazos([], sheet, paso=10.0)
        assert len(retazos) >= 1
        mayor = retazos[0]
        # 990×990 disponible, redondeado hacia abajo a múltiplos de 10
        assert mayor.ancho >= 980 and mayor.alto >= 980
        assert mayor.ancho <= 990 and mayor.alto <= 990

    def test_pieza_en_esquina_deja_retazo_al_costado(self):
        """
        Chapa de 1000×1000 con una pieza de 600×1000 pegada a la izquierda.
        Debe quedar una franja aprovechable a la derecha, de ~390 mm de ancho.
        """
        sheet = _sheet(1000, 1000)
        placed = [_colocada("A", 600, 1000, 0, 0)]
        retazos = extraer_retazos(placed, sheet, paso=10.0)
        assert len(retazos) >= 1
        mayor = retazos[0]
        # Libre en X: de 603 (600 + espaciado) a 995 → ~390 mm
        assert 350 <= mayor.lado_menor <= 400
        assert mayor.lado_mayor >= 950

    def test_retazo_no_se_solapa_con_las_piezas(self):
        """Garantía central: el retazo nunca invade material ya cortado."""
        sheet = _sheet(1000, 1000)
        placed = [
            _colocada("A", 300, 300, 50, 50, 1),
            _colocada("B", 300, 300, 400, 50, 2),
            _colocada("C", 300, 300, 50, 400, 3),
        ]
        retazos = extraer_retazos(placed, sheet, paso=10.0)

        piezas_poly = [
            box(pp.dx, pp.dy,
                pp.dx + pp.piece.ancho_bbox,
                pp.dy + pp.piece.alto_bbox)
            for pp in placed
        ]
        for retazo in retazos:
            rect = box(retazo.x, retazo.y,
                       retazo.x + retazo.ancho,
                       retazo.y + retazo.alto)
            for pieza in piezas_poly:
                assert rect.intersection(pieza).area < 1.0, \
                    f"El retazo {retazo.medida} pisa una pieza"

    def test_retazo_cae_dentro_de_la_chapa(self):
        sheet = _sheet(1000, 1000)
        placed = [_colocada("A", 400, 400, 100, 100)]
        retazos = extraer_retazos(placed, sheet, paso=10.0)
        for r in retazos:
            assert r.x >= 0 and r.y >= 0
            assert r.x + r.ancho <= sheet.ancho
            assert r.y + r.alto  <= sheet.alto

    def test_chapa_llena_no_deja_retazos(self):
        sheet = _sheet(500, 500)
        placed = [_colocada("Full", 500, 500, 0, 0)]
        assert extraer_retazos(placed, sheet, paso=10.0) == []

    def test_sobrante_bajo_el_minimo_se_descarta(self):
        """
        Chapa de 1000×1000 con una pieza de 900×1000: sobra una franja de
        ~90 mm, por debajo del lado mínimo de 150. No es retazo, es scrap.
        """
        sheet = _sheet(1000, 1000)
        placed = [_colocada("A", 900, 1000, 0, 0)]
        retazos = extraer_retazos(placed, sheet, paso=10.0, lado_min=150.0)
        assert retazos == []

    def test_respeta_el_maximo_por_chapa(self):
        sheet = _sheet(2000, 2000)
        retazos = extraer_retazos([], sheet, paso=20.0, maximo=2)
        assert len(retazos) <= 2

    def test_retazos_ordenados_por_area_descendente(self):
        sheet = _sheet(2000, 2000)
        placed = [_colocada("A", 500, 500, 700, 700)]
        retazos = extraer_retazos(placed, sheet, paso=20.0, maximo=3)
        areas = [r.area for r in retazos]
        assert areas == sorted(areas, reverse=True)

    def test_medidas_son_conservadoras(self):
        """
        El barrido redondea hacia abajo: la medida informada nunca puede
        ser mayor que el espacio libre real.
        """
        sheet = _sheet(1000, 1000)
        placed = [_colocada("A", 600, 1000, 0, 0)]
        retazos = extraer_retazos(placed, sheet, paso=10.0)
        region = calcular_region_libre(placed, sheet)
        for r in retazos:
            rect = box(r.x, r.y, r.x + r.ancho, r.y + r.alto)
            # El rectángulo está contenido en la región libre
            assert region.contains(rect) or region.buffer(0.01).contains(rect)

    def test_hereda_el_espesor_de_la_chapa(self):
        sheet = Sheet(espesor=6.4, ancho=1000, alto=1000, numero=7)
        retazos = extraer_retazos([], sheet, paso=20.0)
        assert all(r.espesor == 6.4 for r in retazos)
        assert all(r.chapa_numero == 7 for r in retazos)


# ══════════════════════════════════════════════════════════════════════════════
# Tests: modelo Remnant
# ══════════════════════════════════════════════════════════════════════════════

class TestRemnant:

    def test_area_y_conversion_a_m2(self):
        r = Remnant(espesor=3.2, ancho=1000, alto=500, x=0, y=0)
        assert r.area == 500_000
        assert abs(r.area_m2 - 0.5) < 1e-9

    def test_medida_pone_el_lado_mayor_primero(self):
        r = Remnant(espesor=3.2, ancho=400, alto=1200, x=0, y=0)
        assert r.medida == "1200 × 400 mm"

    def test_acepta_pieza_que_entra(self):
        r = Remnant(espesor=3.2, ancho=1000, alto=500, x=0, y=0)
        assert r.acepta(800, 400)

    def test_acepta_pieza_rotada_90(self):
        """Una pieza de 400×800 no entra derecha, pero sí girada."""
        r = Remnant(espesor=3.2, ancho=1000, alto=500, x=0, y=0)
        assert r.acepta(400, 800)

    def test_rechaza_pieza_mas_grande(self):
        r = Remnant(espesor=3.2, ancho=1000, alto=500, x=0, y=0)
        assert not r.acepta(1200, 600)


# ══════════════════════════════════════════════════════════════════════════════
# Tests: métricas de NestResult
# ══════════════════════════════════════════════════════════════════════════════

class TestMetricasNestResult:

    def test_porcentajes_suman_cien(self):
        """eficiencia + retazo + scrap debe cerrar en 100%."""
        from models import NestResult
        sheet = _sheet(1000, 1000)
        r = NestResult(
            sheet=sheet,
            placed=[],
            eficiencia=60.0,
            retazos=[Remnant(espesor=3.2, ancho=500, alto=500, x=0, y=0)],
        )
        # 500×500 sobre 1000×1000 = 25%
        assert abs(r.porcentaje_retazo - 25.0) < 0.01
        assert abs(r.porcentaje_scrap - 15.0) < 0.01
        total = r.eficiencia + r.porcentaje_retazo + r.porcentaje_scrap
        assert abs(total - 100.0) < 0.01

    def test_sin_retazos_todo_el_sobrante_es_scrap(self):
        from models import NestResult
        r = NestResult(sheet=_sheet(1000, 1000), placed=[], eficiencia=70.0)
        assert r.porcentaje_retazo == 0.0
        assert abs(r.porcentaje_scrap - 30.0) < 0.01
