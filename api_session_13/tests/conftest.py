"""Pytest fixtures for api_session_12 labs."""

import sys
from pathlib import Path
import pytest

SESSION_DIR = Path(__file__).resolve().parent.parent
if str(SESSION_DIR) not in sys.path:
    sys.path.insert(0, str(SESSION_DIR))

from app import create_app


@pytest.fixture()
def app_instance(tmp_path):
    """Create a fresh Flask app backed by a temporary SQLite database."""
    db_file = tmp_path / "test_analytics.db"
    flask_app = create_app(db_url=f"sqlite:///{db_file}")
    flask_app.config["TESTING"] = True
    return flask_app


@pytest.fixture()
def client(app_instance):
    """Return a Flask test client."""
    return app_instance.test_client()
