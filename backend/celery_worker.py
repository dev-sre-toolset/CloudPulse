"""Celery worker entry point."""
from dotenv import load_dotenv
load_dotenv()

from app import create_app
from app.extensions import celery, db

app = create_app()
app.app_context().push()

from celery.signals import worker_ready, worker_process_init


@worker_process_init.connect
def _reset_db_engine_per_fork(**_kwargs):
    """Dispose the SQLAlchemy engine inherited from the Celery master.

    Celery's prefork pool forks worker processes after the Flask app factory
    has already opened psycopg2 sockets. Children inherit those file
    descriptors, and the first query from two forked workers against the
    same socket corrupts the protocol — psycopg2 reports
    ``PGRES_TUPLES_OK and no message`` and SQLAlchemy raises
    ``PendingRollbackError`` / ``server closed the connection``.

    Disposing the engine here closes the inherited pool handles without
    touching the parent's live connections; the pool re-creates fresh
    per-child connections lazily on first use.
    """
    db.engine.dispose()


@worker_ready.connect
def on_worker_ready(sender, **kwargs):
    from app.tasks import ingest_all
    ingest_all.delay()
