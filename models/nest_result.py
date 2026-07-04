# models/nest_result.py
from __future__ import annotations
from dataclasses import dataclass, field
from .piece import Piece
from .sheet import Sheet


@dataclass
class PlacedPiece:
    """
    Una pieza con su transformación de posicionamiento final.

    El motor de nesting devuelve para cada pieza un desplazamiento
    (dx, dy) y un ángulo de rotación. Esta clase los agrupa junto
    con la pieza original para que el exportador pueda reconstruir
    el DXF sin buscar nada extra.

    Atributos
    ----------
    piece : Piece
        La pieza original con su geometría.
    dx : float
        Desplazamiento en X desde el origen de la chapa (mm).
    dy : float
        Desplazamiento en Y desde el origen de la chapa (mm).
    angle : float
        Ángulo de rotación en grados (0, 90, 180, 270).
    """

    piece:  Piece
    dx:     float
    dy:     float
    angle:  float = 0.0

    def __repr__(self) -> str:
        return (
            f"PlacedPiece('{self.piece.id_unico}', "
            f"dx={self.dx:.1f}, dy={self.dy:.1f}, angle={self.angle}°)"
        )


@dataclass
class NestResult:
    """
    Resultado completo del nesting para UNA chapa.

    El motor devuelve una NestResult por cada chapa utilizada.
    Si las piezas de un espesor requieren 3 chapas, habrá
    3 instancias NestResult en la lista del lote.

    Atributos
    ----------
    sheet : Sheet
        La chapa sobre la que se realizó el nesting.
    placed : list[PlacedPiece]
        Piezas posicionadas en esta chapa.
    eficiencia : float
        Porcentaje de material utilizado (0.0 a 100.0).
        Calculado como: área_piezas / área_chapa × 100
    es_parcial : bool
        True si el resultado proviene de un timeout — la solución
        es la mejor encontrada hasta el corte, no la óptima.
    """

    sheet:      Sheet
    placed:     list[PlacedPiece] = field(default_factory=list)
    eficiencia: float             = 0.0
    es_parcial: bool              = False

    # ── Propiedades de conveniencia ────────────────────────────────────────

    @property
    def cantidad_piezas(self) -> int:
        return len(self.placed)

    @property
    def area_ocupada(self) -> float:
        """Suma del área de bounding box de cada pieza posicionada (mm²)."""
        total = 0.0
        for pp in self.placed:
            if pp.piece.ancho_bbox and pp.piece.alto_bbox:
                total += pp.piece.ancho_bbox * pp.piece.alto_bbox
        return total

    def resumen(self) -> str:
        parcial = " [PARCIAL - timeout]" if self.es_parcial else ""
        return (
            f"{self.sheet.nombre_archivo}: "
            f"{self.cantidad_piezas} piezas | "
            f"eficiencia {self.eficiencia:.1f}%{parcial}"
        )

    def __repr__(self) -> str:
        return f"NestResult({self.resumen()})"
