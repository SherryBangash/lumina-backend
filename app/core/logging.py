"""
Phase 4: Centralized Logging Configuration
==========================================
Sets up structured JSON logging for the application, making it
easy to ingest logs into ELK (ElasticSearch, Logstash, Kibana)
or any other modern log aggregator.
"""
import logging
import sys
from pythonjsonlogger import jsonlogger

def setup_logging():
    """Configure structured JSON logging for the entire app."""
    logger = logging.getLogger()
    
    # Remove existing handlers
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        
    logger.setLevel(logging.INFO)

    logHandler = logging.StreamHandler(sys.stdout)
    formatter = jsonlogger.JsonFormatter(
        '%(asctime)s %(levelname)s %(name)s %(message)s',
        datefmt='%Y-%m-%dT%H:%M:%S%z'
    )
    logHandler.setFormatter(formatter)
    logger.addHandler(logHandler)

    # Make uvicorn and fastapi use our logger format
    for logger_name in ("uvicorn", "uvicorn.access", "fastapi"):
        l = logging.getLogger(logger_name)
        l.handlers = [logHandler]
        l.propagate = False

setup_logging()
