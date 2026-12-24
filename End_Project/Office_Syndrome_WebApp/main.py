"""Start the persistent web service and its controllable camera process."""

import os
import signal

from waitress import create_server


from backend.app import create_app
from backend.config import Config
from backend.services.camera_service import (
    start_camera_process,
    stop_camera_process,
)


def _request_shutdown(_signum, _frame):
    raise KeyboardInterrupt


def main():
    device_api_key = os.getenv("DEVICE_API_KEY", "").strip()
    web_api_key = os.getenv("WEB_API_KEY", "").strip()
    if not device_api_key or not web_api_key:
        raise SystemExit("Set DEVICE_API_KEY and WEB_API_KEY in .env")
    if device_api_key != web_api_key:
        raise SystemExit("DEVICE_API_KEY and WEB_API_KEY must match")
    if not Config.APP_PASSWORD:
        raise SystemExit("Set APP_PASSWORD in .env before starting the website")
    if Config.SECRET_KEY == "dev-secret-change-me":
        raise SystemExit("Set a random SECRET_KEY in .env before deployment")

    port = os.getenv("PORT", "5001")
    if not os.getenv("WEB_API_URL", "").strip():
        os.environ["WEB_API_URL"] = (
            f"http://127.0.0.1:{port}/api/v1/detection"
        )

    signal.signal(signal.SIGTERM, _request_shutdown)
    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, _request_shutdown)

    app = create_app()
    server = create_server(
        app,
        host=Config.HOST,
        port=Config.PORT,
        threads=8,
    )
    try:
        capture_status = start_camera_process()
        print(
            f"Web app ready at http://{Config.HOST}:{Config.PORT}; "
            f"camera status: {capture_status['capture_status']}",
            flush=True,
        )
        server.run()
    except KeyboardInterrupt:
        print("Stopping website and camera process...", flush=True)
    finally:
        stop_camera_process()
        server.close()


if __name__ == "__main__":
    main()
