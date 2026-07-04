# models/sheet.py
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Sheet:
    """
    Representa una chapa de material disponible para el nesting.

    Una instancia de Sheet es UNA chapa física. Si el algoritmo
    necesita 3 chapas de 3.2mm, se crean 3 instancias Sheet con
    el mismo espesor pero distinto `numero`.

    Atributos
    ----------
    espesor : float
        Espesor del material en mm.
    ancho : float
        Dimensión en X en mm.
    alto : float
        Dimensión en Y en mm.
    numero : int
        Número de chapa dentro del grupo del mismo espesor (1, 2, 3...).
    """

    espesor: float
    ancho:   float
    alto:    float
    numero:  int = 1

    # ── Propiedades de conveniencia ────────────────────────────────────────

    @property
    def area(self) -> float:
        """Área total de la chapa en mm²."""
        return self.ancho * self.alto

    @property
    def nombre_archivo(self) -> str:
        """
        Nombre base para los archivos de salida.
        Ejemplo: '3.2mm_chapa_01'
        """
        espesor_str = str(self.espesor).replace(".", "_")
        return f"{espesor_str}mm_chapa_{self.numero:02d}"

    @property
    def contorno(self) -> list[tuple[float, float]]:
        """
        Contorno rectangular de la chapa como lista de vértices (x, y).
        Esquina inferior izquierda en el origen (0, 0).
        """
        return [
            (0.0,        0.0),
            (self.ancho, 0.0),
            (self.ancho, self.alto),
            (0.0,        self.alto),
        ]

    # ── Representación ─────────────────────────────────────────────────────

    def __repr__(self) -> str:
        return (
            f"Sheet(espesor={self.espesor}mm, "
            f"{self.ancho}×{self.alto}mm, "
            f"#{self.numero})"
        )
