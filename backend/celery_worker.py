"""Celery worker entry point."""
from dotenv import load_dotenv
load_dotenv()

from app import create_app
from app.extensions import celery

app = create_app()
app.app_context().push()

from celery.signals import worker_ready

@worker_ready.connect
def on_worker_ready(sender, **kwargs):
    from app.tasks import ingest_all
    ingest_all.delay()
