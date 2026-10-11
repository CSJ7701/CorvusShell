
import logging
import sys

def setup_logging(level: int | str = logging.INFO) -> logging.Logger:
    """Configure root logger with."""
    logger = logging.getLogger("corvus")

    if isinstance(level, str):
        level = getattr(logging, level.upper(), logging.INFO)
        
    logger.setLevel(level)

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)

        formatter = logging.Formatter(
            fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger

def get_logger(name: str) -> logging.Logger:
    """Convenience helper - obtain hierarchical sub-loggers (e.g. corvus.loader)"""
    return logging.getLogger(f"corvus.{name}")
