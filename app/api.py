"""The /api endpoints."""
import logging
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from app.agent.agent import RUN_SQL, Agent
from app.agent.models import default_model
from app.agent.prompts import SUGGESTED_QUESTIONS, TABLES_FOR_PEOPLE
from app.auth import (admin_user, authenticate, create_token, current_user, login_limiter,
                      question_limiter)
from app.db import readonly_engine
from app.store import Conversation, Message, User, session
from app.rag.documents import reindex
from app.rag.embeddings import default_embedder
from app.tools.chart_tool import MAKE_CHART
from app.tools.docs_tool import make_search_tool

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)


def model_error_hint(error: Exception) -> str:
    text = str(error)
    if "402" in text or "credit" in text.lower():
        return "your Hugging Face account has no inference credits left (see the README)."
    if "401" in text or "403" in text:
        return "the Hugging Face token was refused. Check HF_TOKEN in .env."
    return text.splitlines()[0][:200] if text else type(error).__name__


def get_agent() -> Agent:
    """Builds the agent. Tests replace this with one that uses a pretend model."""
    return Agent(default_model(), tools=[RUN_SQL, MAKE_CHART, make_search_tool(default_embedder())])


class LoginRequest(BaseModel):
    username: str = Field(max_length=50)
    password: str = Field(max_length=200)


@router.post("/auth/login", tags=["auth"])
def login(body: LoginRequest, request: Request) -> dict:
    login_limiter.hit(request.client.host if request.client else "unknown")
    user = authenticate(body.username, body.password)
    if user is None:
        raise HTTPException(401, "Wrong username or password")
    return {"access_token": create_token(user), "token_type": "bearer", "role": user.role}


@router.get("/auth/me", tags=["auth"])
def me(user: User = Depends(current_user)) -> dict:
    return {"id": user.id, "username": user.username, "role": user.role}


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    conversation_id: int | None = None


class AskResponse(BaseModel):
    conversation_id: int
    answer: str
    sql: list[str]
    table: dict | None
    chart: dict | None
    sources: list[dict]
    model: str
    duration_ms: int


def _own_conversation(db, conversation_id: int, user: User) -> Conversation:
    convo = db.get(Conversation, conversation_id)
    # Someone else's chat, or a deleted one, looks exactly like a missing one, so ids can't be probed.
    if convo is None or convo.user_id != user.id or convo.deleted_at is not None:
        raise HTTPException(404, "Conversation not found")
    return convo


class NewConversation(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@router.post("/conversations", status_code=201, tags=["conversations"])
def create_conversation(body: NewConversation, user: User = Depends(current_user)) -> dict:
    """Start an empty chat, so it shows in the list before the first answer arrives."""
    with session() as db:
        convo = Conversation(user_id=user.id, title=body.title)
        db.add(convo)
        db.commit()
        return {"id": convo.id, "title": convo.title, "created_at": convo.created_at}


@router.post("/ask", response_model=AskResponse, tags=["ask"])
def ask(body: AskRequest, user: User = Depends(current_user), agent: Agent = Depends(get_agent)) -> AskResponse:
    question_limiter.hit(f"user:{user.id}")

    # Save the question straight away, so it shows if the chat is opened while the answer loads.
    with session() as db:
        if body.conversation_id:
            convo = _own_conversation(db, body.conversation_id, user)
        else:
            convo = Conversation(user_id=user.id, title=body.question[:200])
            db.add(convo)
            db.flush()
        history = [{"role": m.role, "content": m.content} for m in convo.messages]
        db.add(Message(conversation_id=convo.id, role="user", content=body.question))
        db.commit()
        convo_id = convo.id

    # The model can take a while (minutes with a local model), so no database session is held here.
    started = time.perf_counter()
    try:
        result = agent.answer(body.question, history)
    except Exception as e:
        log.exception("The AI model could not answer")
        with session() as db:
            db.add(Message(conversation_id=convo_id, role="assistant", question=body.question,
                           content="Sorry, the AI model couldn't answer this one.", tool_errors=[str(e)[:500]]))
            db.commit()
        raise HTTPException(503, f"The AI model couldn't be reached: {model_error_hint(e)}") from e
    ms = int((time.perf_counter() - started) * 1000)

    with session() as db:
        db.add(Message(
            conversation_id=convo_id, role="assistant", content=result.answer, question=body.question,
            sql=result.sql, result_table=result.table, chart=result.chart, sources=result.sources,
            tools_used=result.tools_used, tool_errors=result.errors, model=result.model, duration_ms=ms,
        ))
        db.commit()
    return AskResponse(conversation_id=convo_id, answer=result.answer, sql=result.sql, table=result.table,
                       chart=result.chart, sources=result.sources, model=result.model, duration_ms=ms)


@router.get("/conversations", tags=["conversations"])
def list_conversations(user: User = Depends(current_user)) -> list[dict]:
    with session() as db:
        rows = db.scalars(select(Conversation)
                          .where(Conversation.user_id == user.id, Conversation.deleted_at.is_(None))
                          .order_by(Conversation.id.desc()).limit(50))
        return [{"id": c.id, "title": c.title, "created_at": c.created_at} for c in rows]


@router.get("/conversations/{conversation_id}", tags=["conversations"])
def get_conversation(conversation_id: int, user: User = Depends(current_user)) -> dict:
    with session() as db:
        convo = _own_conversation(db, conversation_id, user)
        return {"id": convo.id, "title": convo.title, "messages": [
            {"role": m.role, "content": m.content, "sql": m.sql, "table": m.result_table,
             "chart": m.chart, "sources": m.sources, "model": m.model}
            for m in convo.messages
        ]}


@router.delete("/conversations/{conversation_id}", status_code=204, tags=["conversations"])
def delete_conversation(conversation_id: int, user: User = Depends(current_user)) -> None:
    """Delete one of my chats. It's hidden from me, but kept in the admin question log for auditing."""
    with session() as db:
        convo = _own_conversation(db, conversation_id, user)
        convo.deleted_at = datetime.now(timezone.utc)
        db.commit()


@router.get("/schema", tags=["ask"])
def schema(user: User = Depends(current_user)) -> dict:
    """Example questions and the tables in plain words, for the 'What can I ask?' panel."""
    return {"suggestions": SUGGESTED_QUESTIONS, "tables": TABLES_FOR_PEOPLE}


OVERVIEW_SQL = """
WITH span AS (SELECT max(ordered_at)::date AS last_day FROM orders),
win AS (SELECT last_day - 29 AS first_day, last_day FROM span),
o AS (SELECT o.* FROM orders o, win
      WHERE o.status <> 'Cancelled' AND o.ordered_at >= win.first_day AND o.ordered_at < win.last_day + 1),
items AS (SELECT oi.*, o.discount_pct, o.customer_id FROM order_items oi JOIN o ON o.id = oi.order_id)
SELECT (SELECT first_day FROM win) AS first_day, (SELECT last_day FROM win) AS last_day,
       (SELECT ROUND(SUM(quantity * unit_price * (100 - discount_pct) / 100), 2) FROM items) AS revenue,
       (SELECT COUNT(*) FROM o) AS orders,
       (SELECT COUNT(DISTINCT customer_id) FROM o) AS customers,
       (SELECT ROUND(100.0 * COUNT(r.id) / NULLIF(COUNT(*), 0), 1)
          FROM items LEFT JOIN returns r ON r.order_item_id = items.id) AS return_rate
"""

DAILY_SQL = """
WITH win AS (SELECT max(ordered_at)::date - 29 AS first_day, max(ordered_at)::date AS last_day FROM orders)
SELECT d::date AS day, COUNT(o.id) AS orders
FROM win, generate_series(win.first_day, win.last_day, interval '1 day') d
LEFT JOIN orders o ON o.ordered_at::date = d::date AND o.status <> 'Cancelled'
GROUP BY d ORDER BY d
"""


@router.get("/overview", tags=["ask"])
def overview(user: User = Depends(current_user)) -> dict:
    """Headline numbers for the last 30 days of data, shown on the start screen."""
    with readonly_engine().connect() as conn:
        row = conn.execute(text(OVERVIEW_SQL)).mappings().one()
        daily = conn.execute(text(DAILY_SQL)).all()
    return {
        "first_day": row["first_day"].isoformat(), "last_day": row["last_day"].isoformat(),
        "revenue": float(row["revenue"] or 0), "orders": row["orders"], "customers": row["customers"],
        "return_rate": float(row["return_rate"] or 0),
        "daily_orders": [{"day": d.isoformat(), "orders": n} for d, n in daily],
    }


@router.get("/admin/question-log", tags=["admin"])
def question_log(limit: int = 100, admin: User = Depends(admin_user)) -> list[dict]:
    """Every question asked: who, the SQL, tools, time taken, model, and any errors."""
    with session() as db:
        rows = db.execute(
            select(Message, User.username, Conversation.deleted_at)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .join(User, User.id == Conversation.user_id)
            .where(Message.role == "assistant")
            .order_by(Message.id.desc())
            .limit(min(limit, 500))
        ).all()
        return [{"id": m.id, "asked_at": m.created_at, "user": username, "question": m.question,
                 "chat_deleted": deleted_at is not None,
                 "answer": m.content, "sql": m.sql, "tools_used": m.tools_used, "errors": m.tool_errors,
                 "model": m.model, "duration_ms": m.duration_ms} for m, username, deleted_at in rows]


@router.post("/admin/documents/reindex", tags=["admin"])
def reindex_documents(admin: User = Depends(admin_user)) -> dict:
    """Re-read the policy documents into the search index (after editing them)."""
    return {"pieces": reindex(default_embedder())}
