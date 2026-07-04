# tests/test_scanner.py
"""
Tests del módulo core/scanner.py.

No requieren Google Drive ni archivos DXF reales.
Usan archivos temporales creados en memoria para simular la estructura
de carpetas y distintos formatos de nombre de archivo.

Ejecutar con:
    python -m pytest tests/test_scanner.py -v
"""

import pytest
from pathlib import Path
import sys

# Agregar raíz del proyecto al path para imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.scanner import parsear_nombre, agrupar_por_espesor, escanear_proyecto


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures
# ══════════════════════════════════════════════════════════════════════════════

@pytest.fixture
def proyecto_tmp(tmp_path: Path) -> Path:
    """
    Crea una carpeta de proyecto temporal con archivos DXF simulados.
    Los archivos tienen contenido mínimo (1 byte) para pasar el check
    de sincronización de Google Drive.
    """
    archivos = [
        "3.2 - cant 5 - Soporte.dxf",
        "3.2 - cant 2 - Tapa-lateral.dxf",    # nombre con guion
        "4.8 - cant 1 - Base principal.dxf",
        "1.6 - cant 10 - Chapa refuerzo.dxf",
    ]
    for nombre in archivos:
        (tmp_path / nombre).write_text("DXF_CONTENT")

    return tmp_path


@pytest.fixture
def proyecto_con_invalidos(tmp_path: Path) -> Path:
    """Proyecto con mezcla de archivos válidos e inválidos."""
    validos = [
        "3.2 - cant 3 - Pieza A.dxf",
        "6.4 - cant 1 - Pieza B.dxf",
    ]
    invalidos = [
        "plano_conjunto.dxf",         # sin formato correcto
        "SOPORTE.dxf",                # sin espesor ni cantidad
        "notas.txt",                  # no es DXF
    ]
    for nombre in validos + invalidos:
        (tmp_path / nombre).write_text("contenido")
    return tmp_path


@pytest.fixture
def proyecto_con_no_sincronizado(tmp_path: Path) -> Path:
    """Proyecto con un archivo vacío (simula Drive no sincronizado)."""
    (tmp_path / "3.2 - cant 2 - Pieza OK.dxf").write_text("contenido")
    (tmp_path / "4.8 - cant 1 - Sin sync.dxf").write_bytes(b"")  # vacío
    return tmp_path


# ══════════════════════════════════════════════════════════════════════════════
# Tests: parsear_nombre
# ══════════════════════════════════════════════════════════════════════════════

class TestParsearNombre:

    def test_formato_estandar(self, tmp_path):
        """Formato básico: '4.7 - cant 3 - Pos 6'"""
        p = tmp_path / "4.7 - cant 3 - Pos 6.dxf"
        p.write_text("x")
        result = parsear_nombre(p)
        assert result == (4.7, 3, "Pos 6")

    def test_nombre_con_guiones(self, tmp_path):
        """El nombre de la pieza puede contener guiones."""
        p = tmp_path / "3.2 - cant 2 - Soporte-lateral-izq.dxf"
        p.write_text("x")
        espesor, cant, nombre = parsear_nombre(p)
        assert espesor == 3.2
        assert cant == 2
        assert nombre == "Soporte-lateral-izq"

    def test_espesor_entero(self, tmp_path):
        """El espesor puede ser un entero sin decimales."""
        p = tmp_path / "3 - cant 1 - Base.dxf"
        p.write_text("x")
        result = parsear_nombre(p)
        assert result == (3.0, 1, "Base")

    def test_cantidad_grande(self, tmp_path):
        """Cantidades de dos dígitos."""
        p = tmp_path / "1.6 - cant 25 - Refuerzo.dxf"
        p.write_text("x")
        result = parsear_nombre(p)
        assert result == (1.6, 25, "Refuerzo")

    def test_espacios_variables(self, tmp_path):
        """El regex tolera espacios variables alrededor de los guiones."""
        p = tmp_path / "4.8-cant 4-Tapa.dxf"
        p.write_text("x")
        result = parsear_nombre(p)
        assert result is not None
        assert result[0] == 4.8
        assert result[1] == 4

    def test_formato_invalido_devuelve_none(self, tmp_path):
        """Nombres sin el formato esperado devuelven None."""
        casos_invalidos = [
            "plano_conjunto.dxf",
            "SOPORTE_3MM.dxf",
            "3.2mm - 5 piezas - Base.dxf",   # "cant" faltante
        ]
        for nombre in casos_invalidos:
            p = tmp_path / nombre
            p.write_text("x")
            assert parsear_nombre(p) is None, f"Debería fallar: {nombre}"

    def test_espesor_invalido_cero(self, tmp_path):
        """Espesor 0 debe retornar None."""
        p = tmp_path / "0 - cant 1 - Pieza.dxf"
        p.write_text("x")
        assert parsear_nombre(p) is None

    def test_cantidad_invalida_cero(self, tmp_path):
        """Cantidad 0 debe retornar None."""
        p = tmp_path / "3.2 - cant 0 - Pieza.dxf"
        p.write_text("x")
        assert parsear_nombre(p) is None


# ══════════════════════════════════════════════════════════════════════════════
# Tests: escanear_proyecto
# ══════════════════════════════════════════════════════════════════════════════

class TestEscanearProyecto:

    def test_encuentra_todos_los_dxf(self, proyecto_tmp):
        archivos = escanear_proyecto(proyecto_tmp)
        assert len(archivos) == 4

    def test_solo_devuelve_dxf(self, proyecto_con_invalidos):
        """Solo incluye archivos .dxf, ignora .txt u otros."""
        archivos = escanear_proyecto(proyecto_con_invalidos)
        assert all(a.suffix.lower() == ".dxf" for a in archivos)

    def test_excluye_no_sincronizados(self, proyecto_con_no_sincronizado):
        """Archivos con tamaño 0 se omiten (no sincronizados en Drive)."""
        archivos = escanear_proyecto(proyecto_con_no_sincronizado)
        assert len(archivos) == 1
        assert archivos[0].stat().st_size > 0

    def test_escaneo_recursivo(self, tmp_path):
        """Encuentra DXF en subcarpetas."""
        sub = tmp_path / "subproyecto"
        sub.mkdir()
        (sub / "3.2 - cant 1 - Pieza.dxf").write_text("x")
        (tmp_path / "4.8 - cant 2 - Otra.dxf").write_text("x")

        archivos = escanear_proyecto(tmp_path)
        assert len(archivos) == 2

    def test_carpeta_inexistente_lanza_error(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            escanear_proyecto(tmp_path / "no_existe")


# ══════════════════════════════════════════════════════════════════════════════
# Tests: agrupar_por_espesor
# ══════════════════════════════════════════════════════════════════════════════

class TestAgruparPorEspesor:

    def test_agrupa_correctamente(self, proyecto_tmp):
        archivos = escanear_proyecto(proyecto_tmp)
        grupos = agrupar_por_espesor(archivos)

        # Tres espesores distintos
        assert set(grupos.keys()) == {3.2, 4.8, 1.6}

    def test_expande_por_cantidad(self, proyecto_tmp):
        archivos = escanear_proyecto(proyecto_tmp)
        grupos = agrupar_por_espesor(archivos)

        # 3.2mm: "Soporte" × 5 + "Tapa-lateral" × 2 = 7 instancias
        assert len(grupos[3.2]) == 7

        # 4.8mm: "Base principal" × 1 = 1 instancia
        assert len(grupos[4.8]) == 1

        # 1.6mm: "Chapa refuerzo" × 10 = 10 instancias
        assert len(grupos[1.6]) == 10

    def test_instancia_id_correcto(self, proyecto_tmp):
        archivos = escanear_proyecto(proyecto_tmp)
        grupos = agrupar_por_espesor(archivos)

        # Las piezas de 4.8mm tienen instancia_id=1
        pieza = grupos[4.8][0]
        assert pieza.instancia_id == 1
        assert pieza.espesor == 4.8

    def test_ordenado_por_espesor(self, proyecto_tmp):
        archivos = escanear_proyecto(proyecto_tmp)
        grupos = agrupar_por_espesor(archivos)
        espesores = list(grupos.keys())
        assert espesores == sorted(espesores)

    def test_ignora_archivos_con_nombre_invalido(self, proyecto_con_invalidos):
        archivos = escanear_proyecto(proyecto_con_invalidos)
        grupos = agrupar_por_espesor(archivos)
        # Solo los 2 archivos válidos generan grupos
        assert set(grupos.keys()) == {3.2, 6.4}

    def test_sin_archivos_validos_lanza_error(self, tmp_path):
        """Si todos los nombres son inválidos, lanza ValueError."""
        (tmp_path / "plano_conjunto.dxf").write_text("x")
        (tmp_path / "notas_generales.dxf").write_text("x")

        archivos = escanear_proyecto(tmp_path)
        with pytest.raises(ValueError, match="Ningún archivo"):
            agrupar_por_espesor(archivos)

    def test_piece_tiene_origen_correcto(self, proyecto_tmp):
        archivos = escanear_proyecto(proyecto_tmp)
        grupos = agrupar_por_espesor(archivos)

        for espesor, piezas in grupos.items():
            for pieza in piezas:
                assert pieza.origen_dxf.exists()
                assert pieza.origen_dxf.suffix.lower() == ".dxf"
                assert pieza.espesor == espesor
