# Nesting System — Optimización de corte 2D de chapas

Motor de nesting (anidamiento de piezas en chapas) para una fábrica metalúrgica
que trabaja por proyectos. Lee los archivos DXF de las piezas a cortar,
las agrupa por espesor de material y calcula automáticamente cómo distribuirlas
en las chapas disponibles para minimizar el desperdicio.

## El problema

En una metalúrgica que fabrica por proyectos, el corte de chapa es uno de los
consumos de materia prima más grandes y menos trazados. Las preguntas que nadie
podía responder con datos:

- ¿Cuántas chapas de cada espesor hay que comprar para un proyecto, **antes** de cortarlo?
- ¿Qué eficiencia de aprovechamiento se logra por chapa, y cuánto material queda como sobrante?
- ¿Qué sobrantes (retazos) quedan con tamaño útil como para recuperarse en un proyecto futuro?

El nesting se resolvía en el software del proveedor de corte, sin registro
propio: la fábrica no conservaba ni el layout ni las métricas de eficiencia.
Sin ese dato, no hay trazabilidad de sobrantes ni base para mejorar la compra
de materia prima.

## La solución

Un pipeline en Python que recorre la biblioteca de planos de la empresa
(organizada por cliente y proyecto), procesa la geometría de cada pieza y
genera el plan de corte:

```
A. Ingesta     → escanea la biblioteca DXF y parsea los nombres de archivo
                 (espesor, cantidad, identificación de pieza)
B. Geometría   → reconstruye contornos cerrados: tolerancia de cierre,
                 discretización de arcos y splines, validación con Shapely
C. Nesting     → ubica las piezas en la chapa con Bottom-Left Fill +
                 algoritmo genético (DEAP) que evoluciona el orden y la
                 rotación de las piezas
D. Entregable  → layout DXF listo para revisar, preview PNG por chapa y
                 reporte de eficiencia por espesor
```

## Decisiones técnicas (y por qué)

| Decisión | Por qué |
|---|---|
| **Bottom-Left Fill + algoritmo genético** en lugar de un solver exacto | El nesting es NP-hard: un solver exacto no escala a 50+ piezas. BLF da soluciones válidas rápido y el GA mejora el orden/rotación de las piezas dentro de un tiempo controlado. |
| **Doble resolución de grilla** (gruesa para evolucionar, fina para el layout final) | La búsqueda del GA es exponencial respecto a la resolución. Evolucionar con paso de 50 mm y reconstruir con 10 mm da el mejor balance calidad/tiempo medido. |
| **Timeout dinámico por chapa** (`t = base + piezas × factor`) | Una chapa con 60 piezas legítimamente necesita más tiempo que una con 6. El timeout fijo cortaba los casos grandes a mitad de búsqueda. |
| **Tolerancia de cierre de contornos** (1 mm) | Los DXF reales vienen de CAD con microaberturas entre entidades. Sin sanitización geométrica, la mitad de las piezas reales no forma un polígono válido. |
| **`ezdxf` + `shapely` + `pyclipper`** | Lectura DXF robusta, geometría 2D validada y operaciones de polígonos con wheels precompilados para Windows (sin fricción de instalación en la máquina de planta). |

## Estructura del proyecto

```
nesting-system/
├── main.py            Punto de entrada: orquesta el pipeline A→D
├── config.py          Único archivo de configuración (rutas, tolerancias, GA)
├── core/
│   ├── scanner.py     Escaneo de la biblioteca por cliente/proyecto
│   ├── geometry.py    Reconstrucción y sanitización de contornos
│   ├── nesting.py     Motor BLF + algoritmo genético
│   ├── visualizer.py  Previews PNG por chapa
│   └── exporter.py    Export del layout a DXF + reporte de texto
├── models/            Dataclasses: Piece, Sheet, NestResult
├── utils/             CLI interactiva y logging
├── tools/             Diagnóstico de archivos DXF problemáticos
└── tests/             pytest: geometría, nesting y scanner
```

## Uso

```bash
pip install -r requirements.txt
python main.py
```

La CLI pide seleccionar cliente y proyecto de la biblioteca configurada en
`config.py` (`BIBLIOTECA_BASE`), confirma los tamaños de chapa por espesor y
genera los entregables en `data/output/`.

**Nota sobre los datos:** la biblioteca DXF real pertenece a la empresa y no se
incluye en este repositorio (ver `.gitignore`). El formato esperado de los
nombres de archivo está documentado en `config.py`
(`"<espesor> - cant <n> - <pieza>.dxf"`).

## Estado y roadmap

Proyecto en desarrollo activo, nacido de una necesidad real de planta.

- [x] Pipeline completo DXF → layout + reporte de eficiencia
- [x] Sanitización geométrica de DXF reales (contornos abiertos, arcos, splines)
- [x] Tests de geometría, nesting y scanner
- [ ] Mejorar eficiencia de aprovechamiento en chapas con muchas piezas (NFP con `pyclipper` en lugar de grilla)
- [ ] Registro histórico de sobrantes por chapa para recuperación en proyectos futuros
- [ ] Integración con el sistema de gestión central (SET IN 4.0) como fuente de listas de corte

## Contexto

Este proyecto es una de las extensiones analíticas del ecosistema
[Sistema de Gestión 4.0](https://github.com/DimasIsaiasRumay): la capa central
registra qué se fabrica; herramientas como esta convierten ese dato en
decisiones de compra y aprovechamiento de materia prima.

---
*Dimas Isaías Rumay — Analista de Producción y Datos*
