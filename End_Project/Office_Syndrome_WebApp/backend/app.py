"""จุดเริ่มต้นของ Web App (Application Factory)
รันจากโฟลเดอร์ราก:  python -m backend.app
"""
import hmac
import secrets

from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from backend.config import Config
from database.database import initialize_database

# หน้าเว็บ: (path, ชื่อ template, ชื่อเมนู, id สำหรับไฮไลต์เมนู)
PAGES = [
    ("/", "dashboard.html", "Dashboard", "dashboard"),
    ("/camera", "camera.html", "Live Camera", "camera"),
    ("/assistant", "assistant.html", "AI Health Assistant", "assistant"),
    ("/history", "history.html", "Detection History", "history"),
    ("/notifications", "notifications.html", "Notifications", "notifications"),
    ("/settings", "settings.html", "Settings", "settings"),
]


def create_app(test_config=None) -> Flask:
    app = Flask(
        __name__,
        template_folder=Config.TEMPLATE_FOLDER,
        static_folder=Config.STATIC_FOLDER,
    )
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    from backend.api.auth import bp as auth_bp
    from backend.api.assistant import bp as assistant_bp
    from backend.api.camera import bp as camera_bp
    from backend.api.dashboard import bp as dashboard_bp
    from backend.api.detection import bp as detection_bp
    from backend.api.device import bp as device_bp
    from backend.api.history import bp as history_bp
    from backend.api.notifications import bp as notifications_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(camera_bp)
    app.register_blueprint(detection_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(device_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(assistant_bp)

    with app.app_context():
        initialize_database()

    @app.before_request
    def protect_private_pages_and_apis():
        if request.endpoint in {"auth.login", "static", "health"}:
            return None
        if request.path in {"/api/v1/detection", "/api/v1/camera/frame"}:
            return None

        if not session.get("authenticated"):
            if request.path.startswith("/api/"):
                return jsonify(error="authentication required"), 401
            return redirect(url_for("auth.login"))

        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            expected_token = session.get("csrf_token", "")
            supplied_token = request.headers.get(
                "X-CSRF-Token",
                request.form.get("csrf_token", ""),
            )
            if not expected_token or not hmac.compare_digest(
                supplied_token, expected_token
            ):
                return jsonify(error="invalid CSRF token"), 403
        return None

    # ส่งรายการเมนูให้ทุก template ใช้สร้าง Sidebar
    @app.context_processor
    def inject_menu():
        return {"menu": [{"path": p, "title": t, "id": i} for p, _, t, i in PAGES]}

    @app.context_processor
    def inject_csrf_token():
        token = session.get("csrf_token")
        if not token:
            token = secrets.token_urlsafe(32)
            session["csrf_token"] = token
        return {"csrf_token": token}

    # สร้าง route หน้าเว็บจากรายการ PAGES
    for path, template, title, page_id in PAGES:
        def view(template=template, title=title, page_id=page_id):
            return render_template(template, title=title, active=page_id)
        app.add_url_rule(path, endpoint=page_id, view_func=view)

    # เช็กว่าเซิร์ฟเวอร์ทำงานอยู่
    @app.get("/api/v1/health")
    def health():
        return jsonify(status="ok", mock=app.config["USE_MOCK"])

    return app


if __name__ == "__main__":
    create_app().run(
        host=Config.HOST,
        port=Config.PORT,
        debug=Config.DEBUG,
        threaded=True,
        use_reloader=False,
    )
