"""Entrypoint for a single FastAPI worker behind an HTTPS host."""

import os

from app import create_app


origins = os.getenv("LEGALTECH_ORIGINS") or os.environ["RENDER_EXTERNAL_URL"]
app = create_app(
    db_path=os.getenv("LEGALTECH_DB_PATH"),
    public_origins=tuple(origin.strip() for origin in origins.split(",")),
    demo_password=os.environ["LEGALTECH_DEMO_PASSWORD"],
)
