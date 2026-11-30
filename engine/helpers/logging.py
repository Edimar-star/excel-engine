import logging
import sys


def configure_logging(level: str = "INFO"):
    logger = logging.getLogger("excel_engine")
    logger.setLevel(level)

    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)s "
        "step=%(step)s column=%(column)s op=%(operation)s "
        "%(message)s"
    )
    handler.setFormatter(formatter)

    logger.handlers = [handler]
    logger.propagate = False

    return logger
