from zoneinfo import ZoneInfo

import pytest

from backend.app import create_app


@pytest.fixture
def app(tmp_path):
    database_path = tmp_path / "test-system.db"
    application = create_app(
        {
            "TESTING": True,
            "DATABASE_URL": f"sqlite:///{database_path}",
            "SECRET_KEY": "test-secret-key",
            "APP_USERNAME": "test-user",
            "APP_PASSWORD": "test-password",
            "DEVICE_API_KEY": "test-device-key",
            "APP_TIMEZONE": ZoneInfo("Asia/Bangkok"),
            "DEVICE_OFFLINE_THRESHOLD_SEC": 30,
            "RISK_NOTIFICATION_THRESHOLD_SEC": 10,
            "USE_MOCK": False,
        }
    )
    yield application


@pytest.fixture
def client(app):
    test_client = app.test_client()
    with test_client.session_transaction() as session:
        session["authenticated"] = True
        session["csrf_token"] = "test-csrf-token"
    test_client.environ_base["HTTP_X_CSRF_TOKEN"] = "test-csrf-token"
    return test_client
