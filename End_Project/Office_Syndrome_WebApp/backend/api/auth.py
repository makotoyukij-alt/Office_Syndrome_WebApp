"""Single-user login for the private monitoring portal."""

import hmac
import secrets

from flask import (
    Blueprint,
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)


bp = Blueprint("auth", __name__)


def _new_csrf_token():
    token = secrets.token_urlsafe(32)
    session["csrf_token"] = token
    return token


@bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("authenticated"):
        return redirect(url_for("dashboard"))

    if request.method == "GET":
        token = session.get("csrf_token") or _new_csrf_token()
        return render_template("login.html", csrf_token=token, error=None)

    expected_csrf = session.get("csrf_token", "")
    supplied_csrf = request.form.get("csrf_token", "")
    if not expected_csrf or not hmac.compare_digest(
        supplied_csrf, expected_csrf
    ):
        return (
            render_template(
                "login.html",
                csrf_token=expected_csrf,
                error="เซสชันหมดอายุ กรุณาโหลดหน้าใหม่แล้วลองอีกครั้ง",
            ),
            400,
        )

    expected_username = current_app.config["APP_USERNAME"]
    expected_password = current_app.config["APP_PASSWORD"]
    if not expected_password:
        return (
            render_template(
                "login.html",
                csrf_token=expected_csrf,
                error="ยังไม่ได้ตั้งค่า APP_PASSWORD ในไฟล์ .env",
            ),
            503,
        )

    username = request.form.get("username", "")
    password = request.form.get("password", "")
    if not (
        hmac.compare_digest(username, expected_username)
        and hmac.compare_digest(password, expected_password)
    ):
        return (
            render_template(
                "login.html",
                csrf_token=expected_csrf,
                error="ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง",
            ),
            401,
        )

    session.clear()
    session["authenticated"] = True
    _new_csrf_token()
    return redirect(url_for("dashboard"))


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
