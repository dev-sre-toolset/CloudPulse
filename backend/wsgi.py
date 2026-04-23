"""WSGI entry point."""
from dotenv import load_dotenv
load_dotenv()

from app import create_app
from app.tasks import ingest_all, refresh_context_cache

app = create_app()

# Kick off initial ingestion and prime the context cache on startup
with app.app_context():
    ingest_all.delay()
    refresh_context_cache.delay()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
