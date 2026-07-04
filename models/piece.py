# models/piece.py
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class Piece:
    """
    Representa una pieza individual extraída de un archivo DXF.

    Una instancia de Piece corresponde a UNA unidad de la pieza.
    Si el archivo dice "cant 5", se crean 5 instancias con el mismo
    polygon pero distinto `instancia_id`.

    Atributos
    ----------
    espesor : float
        Espesor del material en mm (extraído del nombre del archivo).
    cantidad : int
        Total de unidades de esta pieza en el proyecto.
    nombre : str
        Nombre descriptivo (extraído del nombre del archivo).
    origen_dxf : Path
        Ruta absoluta al archivo DXF original.
    instancia_id : int
        Número de instancia (1 a cantidad). Permite identificar cada
        copia en el layout final.
    polygon_coords : list[tuple[float, float]]
        Coordenadas del contorno exterior en mm, como lista de (x, y).
        Se llena en la Fase B (geometry.py). Vacío hasta ese momento.
    bbox : tuple[float, float, float, float] | None
        Bounding box (min_x, min_y, max_x, max_y) en mm.
        Se calcula junto con polygon_coords.
    """

    espesor:        float
    cantidad:       int
    nombre:         str
    origen_dxf:     Path
    instancia_id:   int = 1

    polygon_coords: list[tuple[float, float]] = field(default_factory=list)
    bbox:           Optional[tuple[float, float, float, float]] = None

    # ── Propiedades de conveniencia ────────────────────────────────────────

    @property
    def ancho_bbox(self) -> Optional[float]:
        """Ancho del bounding box (eje X) en mm."""
        if self.bbox is None:
            return None
        return self.bbox[2] - self.bbox[0]

    @property
    def alto_bbox(self) -> Optional[float]:
        """Alto del bounding box (eje Y) en mm."""
        if self.bbox is None:
            return None
        return self.bbox[3] - self.bbox[1]

    @property
    def tiene_geometria(self) -> bool:
        """True si ya se extrajeron las coordenadas del polígono."""
        return len(self.polygon_coords) >= 3

    @property
    def id_unico(self) -> str:
        """Identificador legible: nombre + número de instancia."""
        return f"{self.nombre}_#{self.instancia_id}"

    # ── Representación ─────────────────────────────────────────────────────

    def __repr__(self) -> str:
        geo = f"{len(self.polygon_coords)} pts" if self.tiene_geometria else "sin geometría"
        return (
            f"Piece(espesor={self.espesor}mm, "
            f"nombre='{self.nombre}', "
            f"inst={self.instancia_id}/{self.cantidad}, "
            f"geo={geo})"
        )
