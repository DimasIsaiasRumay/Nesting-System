# utils/logger.py
import logging
import sys
from pathlib import Path
from datetime import date
from config import DIR_LOGS


def get_logger(name: str) -> logging.Logger:
    """
    Devuelve un logger configurado con dos handlers:
    - Consola (INFO): muestra el progreso al usuario.
    - Archivo rotativo diario (DEBUG): registro completo para diagnóstico.

    Uso:
        from utils.logger import get_logger
        logger = get_logger(__name__)
        logger.info("Procesando proyecto...")
        logger.error("Archivo no encontrado: %s", path)
    """
    logger = logging.getLogger(name)

    # Evitar handlers duplicados si get_logger se llama varias veces
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    # ── Formato ───────────────────────────────────────────────────────────
    fmt_consola = logging.Formatter(
        "%(levelname)-8s %(message)s"
    )
    fmt_archivo = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    # ── Handler consola ───────────────────────────────────────────────────
    h_consola = logging.StreamHandler(sys.stdout)
    h_consola.setLevel(logging.INFO)
    h_consola.setFormatter(fmt_consola)

    # ── Handler archivo ───────────────────────────────────────────────────
    log_dir = Path(DIR_LOGS)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"nesting_{date.today()}.log"

    h_archivo = logging.FileHandler(log_file, encoding="utf-8")
    h_archivo.setLevel(logging.DEBUG)
    h_archivo.setFormatter(fmt_archivo)

    logger.addHandler(h_consola)
    logger.addHandler(h_archivo)

    return logger
