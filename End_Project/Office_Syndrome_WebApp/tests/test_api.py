from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

from backend.services.camera_service import clear_camera_frame


def _payload(timestamp, status="WARNING", duration=12):
    return {
        "device_id": "RASPBERRY_PI_01",
        "posture_status": status,
        "body_status": "HUNCHING" if status == "WARNING" else (
            "UNKNOWN" if status == "NO_PERSON" else "UPRIGHT"
        ),
        "head_angle": 25.5 if status != "NO_PERSON" else None,
        "risk_duration": duration if status == "WARNING" else 0,
        "timestamp": timestamp.isoformat(timespec="seconds"),
    }


def _post_detection(client, timestamp, status="WARNING", duration=12):
    return client.post(
        "/api/v1/detection",
        headers={"X-API-Key": "test-device-key"},
        json=_payload(timestamp, status, duration),
    )


def test_health_and_pages(client):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok", "mock": False}
    for path in ["/", "/camera", "/assistant", "/history", "/notifications", "/settings"]:
        assert client.get(path).status_code == 200


def test_login_protects_pages_and_private_apis(app):
    unauthenticated = app.test_client()
    response = unauthenticated.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    assert unauthenticated.get("/api/v1/camera/status").status_code == 401

    login_page = unauthenticated.get("/login")
    csrf_token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        login_page.get_data(as_text=True),
    ).group(1)
    logged_in = unauthenticated.post(
        "/login",
        data={
            "username": "test-user",
            "password": "test-password",
            "csrf_token": csrf_token,
        },
        follow_redirects=True,
    )
    assert logged_in.status_code == 200
    assert b"Dashboard" in logged_in.data
    assert unauthenticated.post(
        "/api/v1/assistant/chat",
        json={"question": "ท่านั่ง"},
    ).status_code == 403


def test_detection_requires_key_and_rejects_bad_payload(client):
    assert client.post("/api/v1/detection", json={}).status_code == 401
    response = client.post(
        "/api/v1/detection",
        headers={"X-API-Key": "test-device-key"},
        json={"device_id": "RASPBERRY_PI_01"},
    )
    assert response.status_code == 400


def test_detection_rejects_invalid_types_and_values(client):
    timestamp = datetime.now(ZoneInfo("Asia/Bangkok")).replace(microsecond=0)
    invalid_payloads = [
        _payload(timestamp, status=[]),
        {**_payload(timestamp), "body_status": {}},
        {**_payload(timestamp), "head_angle": 10**400},
        {**_payload(timestamp), "risk_duration": 1 << 63},
    ]

    for payload in invalid_payloads:
        response = client.post(
            "/api/v1/detection",
            headers={"X-API-Key": "test-device-key"},
            json=payload,
        )
        assert response.status_code == 400


def test_detection_dashboard_history_and_risk_notification(client):
    now = datetime.now(ZoneInfo("Asia/Bangkok")).replace(microsecond=0)
    sample_data = [
        ("WARNING", 2),
        ("WARNING", 10),
        ("WARNING", 12),
        ("GOOD", 0),
        ("WARNING", 3),
    ]
    for index, (status, duration) in enumerate(sample_data):
        response = _post_detection(
            client,
            now - timedelta(seconds=(len(sample_data) - index - 1) * 2),
            status,
            duration,
        )
        assert response.status_code == 201

    dashboard = client.get("/api/v1/dashboard").get_json()
    assert dashboard["latest_status"] == "WARNING"
    assert dashboard["warning_count"] == 2
    assert dashboard["risk_duration_seconds"] == 15
    assert dashboard["detection_count"] == 5

    history = client.get(
        f"/api/v1/history?date={now.date().isoformat()}&event_type=WARNING"
    ).get_json()
    assert history["count"] == 4
    assert all(item["posture_status"] == "WARNING" for item in history["items"])

    notifications = client.get("/api/v1/notifications").get_json()
    risk_notifications = [
        item for item in notifications["items"]
        if item["type"] == "risk_duration"
    ]
    assert len(risk_notifications) == 1
    notification_id = risk_notifications[0]["id"]
    marked = client.post(
        f"/api/v1/notifications/{notification_id}/read"
    )
    assert marked.status_code == 200
    assert marked.get_json()["is_read"] is True


def test_device_goes_offline_once_after_threshold(client):
    old_timestamp = datetime.now(ZoneInfo("Asia/Bangkok")) - timedelta(seconds=60)
    assert _post_detection(client, old_timestamp, "GOOD").status_code == 201

    first = client.get("/api/v1/device/status").get_json()
    assert _post_detection(
        client,
        old_timestamp - timedelta(seconds=60),
        "GOOD",
    ).status_code == 201
    second = client.get("/api/v1/device/status").get_json()
    assert first["status"] == "OFFLINE"
    assert first["devices"][0]["online"] is False
    assert second["offline_count"] == 1

    notifications = client.get("/api/v1/notifications").get_json()
    offline_notifications = [
        item for item in notifications["items"]
        if item["type"] == "device_offline"
    ]
    assert len(offline_notifications) == 1


def test_device_status_uses_latest_timestamp_not_arrival_order(client):
    now = datetime.now(ZoneInfo("Asia/Bangkok")).replace(microsecond=0)
    assert _post_detection(client, now, "GOOD").status_code == 201
    assert _post_detection(
        client,
        now - timedelta(seconds=60),
        "WARNING",
    ).status_code == 201

    device = client.get("/api/v1/device/status").get_json()["devices"][0]
    assert device["status"] == "ONLINE"
    assert device["last_seen"] == now.isoformat()


def test_history_rejects_invalid_filters(client):
    assert client.get("/api/v1/history?date=not-a-date").status_code == 400
    assert client.get("/api/v1/history?event_type=UNKNOWN").status_code == 400


def test_assistant_exposes_eight_data_backed_questions(client):
    questions = client.get("/api/v1/assistant/questions").get_json()["items"]
    assert len(questions) == 8
    for question in questions:
        response = client.post(
            "/api/v1/assistant/ask",
            json={"question_id": question["id"]},
        )
        assert response.status_code == 200
        assert isinstance(response.get_json()["answer"], str)

    assert client.post(
        "/api/v1/assistant/ask",
        json={"question_id": "not-a-question"},
    ).status_code == 400


def test_health_chat_answers_locally_and_persists_history(client):
    response = client.post(
        "/api/v1/assistant/chat",
        json={"question": "ปวดคอจากทำงานหน้าคอมควรทำอย่างไร"},
    )
    assert response.status_code == 200
    messages = response.get_json()["items"]
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert "ไม่ใช่การวินิจฉัย" not in messages[1]["content"]
    assert "บุคลากรทางการแพทย์" in messages[1]["content"]

    history = client.get("/api/v1/assistant/history").get_json()
    assert history["items"] == messages


def test_chat_history_paginates_without_losing_older_messages(client):
    for question in ("ปวดคอ", "ปวดหลัง", "พักสายตา"):
        response = client.post(
            "/api/v1/assistant/chat",
            json={"question": question},
        )
        assert response.status_code == 200

    recent = client.get("/api/v1/assistant/history?limit=4").get_json()
    assert recent["has_more"] is True
    assert len(recent["items"]) == 4
    older = client.get(
        f"/api/v1/assistant/history?limit=4&before_id={recent['items'][0]['id']}"
    ).get_json()
    assert older["has_more"] is False
    assert [item["role"] for item in older["items"]] == ["user", "assistant"]


def test_camera_frame_upload_and_authenticated_stream(client):
    clear_camera_frame()
    jpeg = b"\xff\xd8test-frame\xff\xd9"
    unauthorized = client.post(
        "/api/v1/camera/frame",
        data=jpeg,
        content_type="image/jpeg",
    )
    assert unauthorized.status_code == 401

    uploaded = client.post(
        "/api/v1/camera/frame",
        headers={"X-API-Key": "test-device-key"},
        data=jpeg,
        content_type="image/jpeg",
    )
    assert uploaded.status_code == 202
    assert client.get("/api/v1/camera/status").get_json()["stream_online"]

    stream = client.get("/api/v1/camera/stream", buffered=False)
    try:
        first_frame = next(stream.response)
        assert b"Content-Type: image/jpeg" in first_frame
        assert jpeg in first_frame
    finally:
        stream.close()
        clear_camera_frame()


def test_camera_control_uses_authenticated_session_and_keeps_web_up(
    client, monkeypatch
):
    import backend.api.camera as camera_api

    monkeypatch.setattr(
        camera_api,
        "start_camera_process",
        lambda: {"capture_status": "running"},
    )
    monkeypatch.setattr(
        camera_api,
        "stop_camera_process",
        lambda: {"capture_status": "stopped"},
    )
    started = client.post(
        "/api/v1/camera/control",
        json={"action": "start"},
    )
    assert started.status_code == 200
    assert started.get_json()["status"]["capture_status"] == "running"
    stopped = client.post(
        "/api/v1/camera/control",
        json={"action": "stop"},
    )
    assert stopped.status_code == 200
    assert stopped.get_json()["status"]["capture_status"] == "stopped"
    assert client.get("/api/v1/health").status_code == 200


def test_camera_child_uses_utf8_for_thai_console_output(monkeypatch):
    from backend.services import camera_service

    captured = {}

    class RunningProcess:
        def poll(self):
            return None

    def fake_popen(_command, **kwargs):
        captured.update(kwargs)
        return RunningProcess()

    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    monkeypatch.setattr(camera_service, "_capture_process", None)
    monkeypatch.setattr(camera_service.subprocess, "Popen", fake_popen)

    camera_service.start_camera_process()

    assert captured["env"]["PYTHONIOENCODING"] == "utf-8"
