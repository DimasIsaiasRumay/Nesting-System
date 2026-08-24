# models/remnant.py
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Remnant:
    """
    Un retazo: el rectángulo útil que sobra de una chapa después del corte.

    Una instancia de Remnant es UNA pieza de material recuperable, con
    medidas conocidas y ubicación en la chapa de origen. Es el registro
    que convierte el sobrante en inventario: sus campos están pensados
    para persistirse tal cual como fila de una tabla de stock.

    El rectángulo es siempre el máximo inscrito en una región libre, con
    los lados alineados a los ejes de la chapa. Se calcula por barrido de
    grilla redondeando hacia abajo: las medidas son conservadoras, nunca
    optimistas.

    Atributos
    ----------
    espesor : float
        Espesor del material en mm. Junto con el ancho y el alto es lo
        que identifica el retazo en el stock.
    ancho : float
        Dimensión en X en mm.
    alto : float
        Dimensión en Y en mm.
    x : float
        Coordenada X de la esquina inferior izquierda dentro de la chapa (mm).
    y : float
        Coordenada Y de la esquina inferior izquierda dentro de la chapa (mm).
    chapa_numero : int
        Número de la chapa de la que proviene, dentro del grupo del espesor.
    """

    espesor:      float
    ancho:        float
    alto:         float
    x:            float
    y:            float
    chapa_numero: int = 1

    # ── Propiedades de conveniencia ────────────────────────────────────────

    @property
    def area(self) -> float:
        """Área del retazo en mm²."""
        return self.ancho * self.alto

    @property
    def area_m2(self) -> float:
        """Área del retazo en m² — la unidad en la que se compra la chapa."""
        return self.area / 1_000_000.0

    @property
    def lado_mayor(self) -> float:
        return max(self.ancho, self.alto)

    @property
    def lado_menor(self) -> float:
        return min(self.ancho, self.alto)

    @property
    def medida(self) -> str:
        """
        Medida en el formato que se usa en planta, lado mayor primero.
        Ejemplo: '1200 × 400 mm'
        """
        return f"{self.lado_mayor:.0f} × {self.lado_menor:.0f} mm"

    def acepta(self, ancho: float, alto: float) -> bool:
        """
        True si una pieza de `ancho`×`alto` entra en este retazo,
        probando las dos orientaciones a 90°.

        Es la consulta que justifica registrar el retazo: saber si un
        corte futuro puede resolverse con material que ya está en el rack
        en lugar de con una chapa nueva.
        """
        return (
            (ancho <= self.ancho and alto <= self.alto) or
            (alto  <= self.ancho and ancho <= self.alto)
        )

    # ── Representación ─────────────────────────────────────────────────────

    def __repr__(self) -> str:
        return (
            f"Remnant({self.espesor}mm, {self.medida}, "
            f"chapa #{self.chapa_numero})"
        )
