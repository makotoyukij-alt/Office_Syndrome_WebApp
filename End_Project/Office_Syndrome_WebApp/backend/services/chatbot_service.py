"""Rule-based assistant answers derived from stored detection data."""

from datetime import datetime

from flask import current_app

from database.database import get_connection
from backend.services.detection_service import get_dashboard_summary
from backend.services.device_service import get_device_status


QUESTIONS = [
    {"id": "today_summary", "label": "สรุปการตรวจจับวันนี้"},
    {"id": "current_posture", "label": "ตอนนี้ท่านั่งเป็นอย่างไร"},
    {"id": "warning_events", "label": "วันนี้มีช่วงท่าเสี่ยงกี่ครั้ง"},
    {"id": "risk_duration", "label": "วันนี้อยู่ในท่าเสี่ยงนานเท่าไร"},
    {"id": "last_detection", "label": "กล้องตรวจพบข้อมูลล่าสุดเมื่อไร"},
    {"id": "head_angle", "label": "มุมคอล่าสุดเป็นเท่าไร"},
    {"id": "recommendation", "label": "ควรปรับท่านั่งอย่างไร"},
    {"id": "device_connection", "label": "อุปกรณ์ยังเชื่อมต่ออยู่ไหม"},
]


def _format_duration(seconds):
    minutes, remaining_seconds = divmod(seconds, 60)
    if minutes:
        return f"{minutes} นาที {remaining_seconds} วินาที"
    return f"{remaining_seconds} วินาที"


def answer_question(question_id):
    if question_id not in {question["id"] for question in QUESTIONS}:
        raise ValueError("unknown question_id")

    summary = get_dashboard_summary()
    latest = summary["latest_detection"]
    no_data = "วันนี้ยังไม่มีข้อมูลตรวจจับจากอุปกรณ์"

    if question_id == "today_summary":
        if not latest:
            return f"{no_data} ({summary['date']})"
        return (
            f"สรุปวันนี้ ({summary['date']}): พบข้อมูล "
            f"{summary['detection_count']} รายการ, ท่าเสี่ยง "
            f"{summary['warning_count']} ช่วง, รวม "
            f"{_format_duration(summary['risk_duration_seconds'])}; "
            f"สถานะล่าสุดคือ {summary['latest_status']}."
        )
    if question_id == "current_posture":
        if not latest:
            return no_data
        labels = {
            "GOOD": "ท่านั่งล่าสุดอยู่ในเกณฑ์ดี",
            "WARNING": "ตรวจพบท่านั่งเสี่ยง ควรปรับท่านั่งและพักยืดเหยียด",
            "NO_PERSON": "กล้องไม่พบผู้ใช้งานในข้อมูลล่าสุด",
        }
        return labels[latest["posture_status"]]
    if question_id == "warning_events":
        return f"วันนี้ตรวจพบช่วงท่าเสี่ยง {summary['warning_count']} ครั้ง"
    if question_id == "risk_duration":
        return (
            "วันนี้มีเวลาสะสมในช่วงท่าเสี่ยง "
            f"{_format_duration(summary['risk_duration_seconds'])}"
        )
    if question_id == "last_detection":
        return (
            f"ข้อมูลล่าสุดของวันนี้คือ {latest['timestamp']}"
            if latest
            else no_data
        )
    if question_id == "head_angle":
        if not latest or latest["head_angle"] is None:
            return "ยังไม่มีค่ามุมคอจากโหมดตรวจครึ่งตัวในข้อมูลล่าสุด"
        return f"มุมคอล่าสุด {latest['head_angle']:.1f} องศา"
    if question_id == "recommendation":
        if not latest:
            return "เริ่มกล้องและนั่งให้เห็นศีรษะกับไหล่ชัดเจนเพื่อเก็บข้อมูลก่อน"
        if latest["posture_status"] == "WARNING":
            return (
                "ปรับศีรษะให้อยู่เหนือแนวไหล่ คลายไหล่ "
                "และพักยืดคอ/ไหล่สั้น ๆ"
            )
        if latest["posture_status"] == "NO_PERSON":
            return "จัดกล้องให้เห็นศีรษะและไหล่ แล้วนั่งในระยะที่ตรวจจับได้"
        return "รักษาศีรษะให้อยู่เหนือแนวไหล่ ไหล่ผ่อนคลาย และเปลี่ยนอิริยาบถเป็นระยะ"

    device_status = get_device_status()
    if not device_status["devices"]:
        return "ยังไม่มีอุปกรณ์ส่งข้อมูลเข้าระบบ"
    return (
        f"อุปกรณ์ออนไลน์ {device_status['online_count']} เครื่อง, "
        f"ออฟไลน์ {device_status['offline_count']} เครื่อง"
    )


def answer_chat_question(question):
    """Answer local posture-data questions and common ergonomic health questions."""
    normalized = question.casefold()
    if any(
        keyword in normalized
        for keyword in (
            "สถิติ",
            "ข้อมูลตรวจจับ",
            "ท่าเสี่ยง",
            "ตรวจจับ",
            "มุมคอ",
            "วันนี้",
        )
    ):
        if any(keyword in normalized for keyword in ("กี่ครั้ง", "จำนวน", "ครั้ง")):
            return answer_question("warning_events")
        if any(keyword in normalized for keyword in ("นาน", "เวลา", "ระยะเวลา")):
            return answer_question("risk_duration")
        if "มุมคอ" in normalized:
            return answer_question("head_angle")
        if any(keyword in normalized for keyword in ("ล่าสุด", "ตอนนี้", "ท่านั่ง")):
            return answer_question("current_posture")
        return answer_question("today_summary")

    if any(keyword in normalized for keyword in ("ชา", "อ่อนแรง", "กลั้นปัสสาวะ")):
        return (
            "อาการชา อ่อนแรงมากขึ้น หรือควบคุมการขับถ่ายผิดปกติควรได้รับการ "
            "ประเมินจากบุคลากรทางการแพทย์โดยเร็ว โดยเฉพาะหากเกิดขึ้นฉับพลัน "
            "คำตอบนี้ไม่ใช่การวินิจฉัยโรค"
        )
    if any(keyword in normalized for keyword in ("คอ", "บ่า", "ไหล่")):
        return (
            "ลองผ่อนคลายไหล่ ปรับจอให้อยู่ระดับสายตา และขยับคอ/ไหล่เบา ๆ "
            "โดยไม่ฝืนหรือทำให้เจ็บ พักเปลี่ยนอิริยาบถเป็นระยะ หากปวดมาก "
            "ต่อเนื่อง หรือมีอาการชา ควรปรึกษาบุคลากรทางการแพทย์"
        )
    if any(keyword in normalized for keyword in ("หลัง", "เอว")):
        return (
            "ลองวางเท้าให้มั่นคง ปรับพนักพิงให้รองรับหลัง และลุกเปลี่ยนอิริยาบถ "
            "เป็นระยะ หลีกเลี่ยงการฝืนท่าที่ทำให้ปวด หากปวดรุนแรง ต่อเนื่อง "
            "หรือมีอาการชา/อ่อนแรง ควรปรึกษาบุคลากรทางการแพทย์"
        )
    if any(keyword in normalized for keyword in ("ข้อมือ", "มือ", "พิมพ์")):
        return (
            "วางข้อมือให้อยู่แนวกลาง ไม่กดทับขอบโต๊ะ ปรับเมาส์และคีย์บอร์ดให้อยู่ "
            "ในระยะสบาย และพักมือเป็นช่วง ๆ หากมีอาการชา อ่อนแรง หรือปวดต่อเนื่อง "
            "ควรปรึกษาบุคลากรทางการแพทย์"
        )
    if any(keyword in normalized for keyword in ("ตา", "ปวดหัว", "สายตา")):
        return (
            "พักสายตาเป็นระยะ เช่น มองไกลประมาณ 20 วินาทีทุก 20 นาที "
            "ปรับแสงและระยะจอให้สบาย หากปวดศีรษะรุนแรงหรือมีการเปลี่ยนแปลง "
            "การมองเห็นฉับพลัน ควรรับคำแนะนำจากบุคลากรทางการแพทย์"
        )
    if any(keyword in normalized for keyword in ("ยืด", "พัก", "ออกกำลัง", "ออฟฟิศซินโดรม")):
        return (
            "เริ่มจากลุกเดินหรือขยับตัวเบา ๆ และยืดกล้ามเนื้อในช่วงที่ไม่เจ็บ "
            "เปลี่ยนอิริยาบถระหว่างวัน หากมีอาการปวดหรือไม่แน่ใจว่าท่าใดเหมาะสม "
            "ให้หยุดและปรึกษาผู้เชี่ยวชาญ"
        )
    return (
        "ฉันให้ข้อมูลทั่วไปด้านการยศาสตร์และสรุปข้อมูลท่านั่งในระบบได้ "
        "ลองระบุบริเวณที่มีอาการ ระยะเวลาที่เป็น หรือถามสถิติการตรวจจับวันนี้ "
        "คำตอบนี้ไม่ใช้วินิจฉัยหรือแทนคำแนะนำจากบุคลากรทางการแพทย์"
    )


def save_chat_exchange(question, answer):
    created_at = datetime.now(
        current_app.config["APP_TIMEZONE"]
    ).isoformat(timespec="seconds")
    with get_connection() as connection:
        message_ids = []
        for role, content in (("user", question), ("assistant", answer)):
            cursor = connection.execute(
                """
                INSERT INTO assistant_messages (role, content, created_at)
                VALUES (?, ?, ?)
                """,
                (role, content, created_at),
            )
            message_ids.append(cursor.lastrowid)
        rows = connection.execute(
            """
            SELECT id, role, content, created_at
            FROM assistant_messages
            WHERE id IN (?, ?)
            ORDER BY id
            """,
            message_ids,
        ).fetchall()
    return [dict(row) for row in rows]


def get_chat_history(before_id=None, limit=50):
    query = """
        SELECT id, role, content, created_at
        FROM assistant_messages
    """
    parameters = []
    if before_id is not None:
        query += " WHERE id < ?"
        parameters.append(before_id)
    query += " ORDER BY id DESC LIMIT ?"
    parameters.append(limit + 1)

    with get_connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    has_more = len(rows) > limit
    page = [dict(row) for row in rows[:limit]]
    page.reverse()
    return page, has_more
