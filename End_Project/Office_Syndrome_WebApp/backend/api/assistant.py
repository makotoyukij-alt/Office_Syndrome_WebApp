"""Rule-based assistant API backed by detection history."""

from flask import Blueprint, jsonify, request

from backend.services.chatbot_service import (
    QUESTIONS,
    answer_chat_question,
    answer_question,
    get_chat_history,
    save_chat_exchange,
)
from backend.utils.validators import parse_positive_integer

bp = Blueprint("assistant_api", __name__, url_prefix="/api/v1")


@bp.get("/assistant/questions")
def questions():
    return jsonify(items=QUESTIONS)


@bp.post("/assistant/ask")
def ask():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(
        payload.get("question_id"), str
    ):
        return jsonify(error="question_id must be a string"), 400
    try:
        answer = answer_question(payload["question_id"])
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    question = next(
        item["label"]
        for item in QUESTIONS
        if item["id"] == payload["question_id"]
    )
    messages = save_chat_exchange(question, answer)
    return jsonify(
        question_id=payload["question_id"],
        answer=answer,
        items=messages,
    )


@bp.post("/assistant/chat")
def chat():
    payload = request.get_json(silent=True)
    question = payload.get("question") if isinstance(payload, dict) else None
    if not isinstance(question, str) or not question.strip():
        return jsonify(error="question must be a non-empty string"), 400
    question = question.strip()
    if len(question) > 1000:
        return jsonify(error="question must be at most 1000 characters"), 400

    answer = answer_chat_question(question)
    return jsonify(items=save_chat_exchange(question, answer))


@bp.get("/assistant/history")
def chat_history():
    try:
        limit = parse_positive_integer(
            request.args.get("limit"),
            "limit",
            default=50,
            maximum=100,
        )
        before_text = request.args.get("before_id")
        before_id = (
            parse_positive_integer(
                before_text,
                "before_id",
                default=None,
                maximum=2**63 - 1,
            )
            if before_text is not None
            else None
        )
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    items, has_more = get_chat_history(before_id=before_id, limit=limit)
    return jsonify(items=items, has_more=has_more)
