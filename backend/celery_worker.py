"""Celery worker entry point."""
from dotenv import load_dotenv
load_dotenv()

from app import create_app
from app.extensions import celery

app = create_app()
app.app_context().push()
