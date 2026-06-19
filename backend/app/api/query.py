"""Query (chat) API — synchronous NL queries via IIAA/Gemini."""
from datetime import datetime
from flask import Blueprint, jsonify, request

from ..extensions import db
from ..models import Query
from ..agents.iiaa import IIAAAgent
from ..config import Config

query_bp = Blueprint("query", __name__)
CLIENT_ID = Config.DEFAULT_CLIENT_ID


@query_bp.post("/submit")
def submit_query():
    data = request.get_json(silent=True) or {}
    persona    = data.get("persona", "devops")
    query_text = data.get("query_text", "").strip()

    if not query_text:
        return jsonify({"error": "query_text is required"}), 400
    if persona not in ("executive", "techlead", "devops"):
        return jsonify({"error": "persona must be executive, techlead, or devops"}), 400

    q = Query(
        client_id=CLIENT_ID,
        user_persona=persona,
        query_text=query_text,
        status="processing",
    )
    db.session.add(q)
    db.session.commit()

    try:
        agent = IIAAAgent(CLIENT_ID, account_id=request.args.get("account_id") or None)
        response_text, response_data = agent.answer(query_text, persona)
        q.status = "complete"
        q.ai_response_text = response_text
        q.response_data_json = response_data
        q.completed_at = datetime.utcnow()
    except Exception as e:
        q.status = "error"
        q.error_message = str(e)
        response_text = "Sorry, I encountered an error processing your request."
        response_data = {}

    db.session.commit()

    return jsonify({
        "query_id": q.query_id,
        "status": q.status,
        "response_text": response_text,
        "response_data_json": response_data,
    })


@query_bp.get("/history")
def query_history():
    qs = (
        Query.query
        .filter_by(client_id=CLIENT_ID)
        .order_by(Query.created_at.desc())
        .limit(20)
        .all()
    )
    return jsonify([
        {
            "query_id": q.query_id,
            "persona": q.user_persona,
            "query_text": q.query_text,
            "status": q.status,
            "response_preview": (q.ai_response_text or "")[:150],
            "created_at": q.created_at.isoformat(),
        }
        for q in qs
    ])
