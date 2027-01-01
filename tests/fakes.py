"""A pretend model for tests: it replies with a fixed script, so tests are fast, free and repeatable."""
import json

from app.agent.models import ChatReply, ToolCall


def sql_call(query: str, call_id: str = "c1") -> ChatReply:
    return ChatReply(content=None, tool_calls=[ToolCall(call_id, "run_sql", json.dumps({"query": query}))], model="fake")


def tool_call(name: str, args: dict | str, call_id: str = "c1") -> ChatReply:
    text = args if isinstance(args, str) else json.dumps(args)
    return ChatReply(content=None, tool_calls=[ToolCall(call_id, name, text)], model="fake")


def say(text: str) -> ChatReply:
    return ChatReply(content=text, model="fake")


class ScriptedModel:
    def __init__(self, *replies: ChatReply):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []  # the messages it was sent each time
        self.last_text: str | None = None

    def chat(self, messages, tools):
        self.calls.append([dict(m) for m in messages])
        from app.agent.agent import NUDGE
        next_calls_tool = bool(self.replies and self.replies[0].tool_calls)
        if messages[-1].get("content") == NUDGE and self.last_text is not None and not next_calls_tool:
            # Reminded to use a tool: a scripted answer with no tool call just says the same thing again.
            return say(self.last_text)
        if not self.replies:
            raise AssertionError("The pretend model ran out of replies")
        reply = self.replies.pop(0)
        self.last_text = reply.content if not reply.tool_calls else None
        return reply


class BrokenModel:
    def chat(self, messages, tools):
        raise ConnectionError("model is down")
