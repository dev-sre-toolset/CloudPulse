"""Shared Flask extensions."""
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager
from celery import Celery
import redis as redis_lib

db = SQLAlchemy()
jwt = JWTManager()
celery = Celery()

# Module-level Redis client — lazy initialised on first use
_redis_client = None

def get_redis():
    global _redis_client
    if _redis_client is None:
        from .config import Config
        _redis_client = redis_lib.from_url(Config.REDIS_URL, decode_responses=True)
    return _redis_client
