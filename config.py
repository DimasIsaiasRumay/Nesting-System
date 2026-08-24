# config.py
# Constantes globales del sistema de nesting.
# Este es el único archivo que debe modificarse para ajustar parámetros.

# ── Rutas ──────────────────────────────────────────────────────────────────
BIBLIOTECA_BASE = r"D:\Proyectos\Datos"
DIR_OUTPUT      = "data/output"
DIR_CACHE       = "data/cache"
DIR_LOGS        = "logs"

# ── Parseo de nombres de archivo ───────────────────────────────────────────
# Formato base  : "4.7 - cant 3 - Pos 6.dxf"
# Con calificador: "3.2 semillada - cant 1 - nombre.dxf"
#                  "1.2 galva - cant 2 - nombre.dxf"
#                  "2 mm galva - cant 2 - nombre.dxf"
# El .*? no-greedy captura calificadores opcionales de material (galva,
# semillada, inox, etc.) sin consumir el nombre de pieza al final.
REGEX_NOMBRE_ARCHIVO = r"^([\d.]+).*?-\s*cant\s*(\d+)\s*-\s*(.+)$"

# ── Geometría ──────────────────────────────────────────────────────────────
TOLERANCIA_CIERRE_MM = 1.0    # cierra contornos con apertura menor a este valor
SEGMENTOS_POR_ARCO   = 32     # resolución de discretización de ARCs y SPLINEs
ENTIDADES_SOPORTADAS = ("LINE", "LWPOLYLINE", "ARC", "CIRCLE", "SPLINE")

# ── Nesting ────────────────────────────────────────────────────────────────
ESPACIADO_PIEZAS_MM   = 3.0   # margen mínimo entre piezas en el layout
ROTACIONES_GA         = 4     # 4 = 0°/90°/180°/270° | 8 agrega 45°/135°/...

# Timeout dinámico: t = min(TIMEOUT_MAX, max(TIMEOUT_BASE, n_piezas × POR_PIEZA))
# IMPORTANTE: NO modificar estos valores para acelerar el proceso.
# El cuello de botella es el algoritmo, no el tiempo. Ver PASO_GRILLA_GA abajo.
TIMEOUT_BASE_SEG      = 30    # segundos mínimos garantizados por chapa
TIMEOUT_POR_PIEZA_SEG = 1.5   # segundos adicionales por pieza
TIMEOUT_MAX_SEG       = 300   # techo absoluto: nunca más de 5 minutos por chapa

# ── Performance del motor de nesting ───────────────────────────────────────
# El paso de grilla controla la resolución del algoritmo Bottom-Left Fill.
# Menor paso = más preciso pero EXPONENCIALMENTE más lento.
# En una chapa de 1500×3000, con paso 50mm hay 1800 posiciones a evaluar.
# Con paso 10mm hay 45.000 posiciones. Con paso 5mm hay 180.000.
#
# El GA usa PASO_GRILLA_GA (rápido) para evolucionar.
# La solución final se reconstruye con PASO_GRILLA_FINAL (más preciso).
PASO_GRILLA_GA    = 50.0   # mm — resolución durante la evolución del GA
PASO_GRILLA_FINAL = 10.0   # mm — resolución para el layout final

# Parámetros del algoritmo genético
GA_POBLACION    = 15   # individuos por generación
GA_GENERACIONES = 30   # generaciones máximas antes del timeout

# ── Retazos (sobrante recuperable) ─────────────────────────────────────────
# Un retazo es un rectángulo libre de la chapa, lo bastante grande como para
# volver a entrar a stock. Por debajo de estos mínimos el sobrante es scrap:
# material que se descarta y que no tiene sentido registrar como inventario.
#
# Los mínimos los define la planta, no el algoritmo: un recorte de 80×90 mm
# ocupa lugar en el rack y nunca se usa. Ajustar según el criterio del taller.
RETAZO_LADO_MIN_MM     = 150.0    # ningún lado del retazo puede ser menor
RETAZO_AREA_MIN_MM2    = 60000.0  # área mínima (equivale a 200×300 mm)
RETAZO_MARGEN_BORDE_MM = 5.0      # borde de chapa no recuperable (amarre/corte)
RETAZO_MAX_POR_CHAPA   = 3        # cuántos retazos extraer como máximo por chapa

# Resolución del barrido que busca el rectángulo máximo inscrito.
# Menor paso = medidas más ajustadas, pero el costo crece cuadráticamente.
# El barrido siempre redondea HACIA ABAJO: el retazo informado nunca es más
# grande que el real, para que la medida sirva sin verificar en planta.
RETAZO_PASO_MM         = 10.0

# ── Chapas por espesor (defaults confirmables en CLI) ──────────────────────
# Clave  : espesor como float (mm)
# Valor  : lista de opciones de tamaño disponibles → [ancho_mm, alto_mm]
# Si el espesor detectado no está en este dict, el CLI pedirá las dimensiones.
CHAPAS_DEFAULT: dict[float, list[list[int]]] = {
    0.9:  [[1000, 2000], [1245, 2445]],
    1.2:  [[1000, 2000], [1245, 2445]],
    1.6:  [[1000, 2000], [1245, 2445]],
    2.0:  [[1000, 2000], [1245, 2445]],
    2.5:  [[1000, 2000], [1245, 2445]],
    3.2:  [[1500, 3000]],
    4.8:  [[1500, 3000]],
    6.4:  [[1500, 3000]],
    8.0:  [[1500, 3000]],
    9.5:  [[1500, 3000]],
    12.7: [[1500, 3000]],
}
