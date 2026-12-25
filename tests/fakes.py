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

    def chat(self, messages, tools):
        self.calls.append([dict(m) for m in messages])
        if not self.replies:
            raise AssertionError("The pretend model ran out of replies")
        return self.replies.pop(0)


class BrokenModel:
    def chat(self, messages, tools):
        raise ConnectionError("model is down")
