"""The /api endpoints."""
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.agent import RUN_SQL, Agent
from app.agent.models import default_model
from app.agent.prompts import SCHEMA
from app.store import Conversation, Message, session
from app.tools.chart_tool import MAKE_CHART

router = APIRouter(prefix="/api")


def get_agent() -> Agent:
    """Builds the agent. Tests replace this with one that uses a pretend model."""
    return Agent(default_model(), tools=[RUN_SQL, MAKE_CHART])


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


@router.post("/ask", response_model=AskResponse, tags=["ask"])
def ask(body: AskRequest, agent: Agent = Depends(get_agent)) -> AskResponse:
    with session() as db:
        if body.conversation_id:
            convo = db.get(Conversation, body.conversation_id)
            if convo is None:
                raise HTTPException(404, "Conversation not found")
        else:
            convo = Conversation(title=body.question[:200])
            db.add(convo)
            db.flush()
        history = [{"role": m.role, "content": m.content} for m in convo.messages]

        started = time.perf_counter()
        result = agent.answer(body.question, history)
        ms = int((time.perf_counter() - started) * 1000)

        db.add(Message(conversation_id=convo.id, role="user", content=body.question))
        db.add(Message(
            conversation_id=convo.id, role="assistant", content=result.answer, sql=result.sql,
            result_table=result.table, chart=result.chart, sources=result.sources,
            tools_used=result.tools_used, model=result.model, duration_ms=ms,
        ))
        db.commit()
        return AskResponse(conversation_id=convo.id, answer=result.answer, sql=result.sql, table=result.table,
                           chart=result.chart, sources=result.sources, model=result.model, duration_ms=ms)


@router.get("/conversations", tags=["conversations"])
def list_conversations() -> list[dict]:
    with session() as db:
        rows = db.scalars(select(Conversation).order_by(Conversation.id.desc()).limit(50))
        return [{"id": c.id, "title": c.title, "created_at": c.created_at} for c in rows]


@router.get("/conversations/{conversation_id}", tags=["conversations"])
def get_conversation(conversation_id: int) -> dict:
    with session() as db:
        convo = db.get(Conversation, conversation_id)
        if convo is None:
            raise HTTPException(404, "Conversation not found")
        return {"id": convo.id, "title": convo.title, "messages": [
            {"role": m.role, "content": m.content, "sql": m.sql, "table": m.result_table,
             "chart": m.chart, "sources": m.sources, "model": m.model}
            for m in convo.messages
        ]}


@router.get("/schema", tags=["ask"])
def schema() -> dict:
    """The tables the assistant knows, for the 'What can I ask?' panel."""
    return {"tables": SCHEMA}
