"""The app's own tables: chats and the log of every question.

These are separate from Sample Store's data, and the read-only user the AI's SQL
runs as cannot see them.
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, String, Text, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from app.db import admin_engine


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="user")  # "user" or "admin"
    created_at: Mapped[datetime] = mapped_column(default=_now, server_default=func.now())


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    # Set when the user deletes the chat. It disappears for them, but stays in the admin question log.
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=_now, server_default=func.now())
    messages: Mapped[list["Message"]] = relationship(order_by="Message.id", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # "user" or "assistant"
    content: Mapped[str] = mapped_column(Text)
    # Filled in for assistant messages only, so each one is also a row of the question log:
    question: Mapped[str | None] = mapped_column(Text)
    tool_errors: Mapped[list | None] = mapped_column(JSON)
    sql: Mapped[list | None] = mapped_column(JSON)
    result_table: Mapped[dict | None] = mapped_column(JSON)
    chart: Mapped[dict | None] = mapped_column(JSON)
    sources: Mapped[list | None] = mapped_column(JSON)
    tools_used: Mapped[list | None] = mapped_column(JSON)
    model: Mapped[str | None] = mapped_column(String(200))
    duration_ms: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(default=_now, server_default=func.now())


def create_tables() -> None:
    import app.rag.documents  # noqa: F401  (registers the doc_chunks table)

    with admin_engine().begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(admin_engine())
    # Columns added after the first release (create_all doesn't change existing tables).
    with admin_engine().begin() as conn:
        conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS deleted_at timestamptz"))


def session() -> Session:
    return Session(admin_engine(), expire_on_commit=False)
