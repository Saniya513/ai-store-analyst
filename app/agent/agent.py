"""The agent loop: ask the model, run the tool it picks, repeat.

The model decides what to do. Only the tools, which this code controls, touch data.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from pydantic import BaseModel, ValidationError

from app.agent.models import ChatModel, ChatReply, ToolCall
from app.agent.prompts import SYSTEM_PROMPT
from app.tools.sql_guard import GuardError
from app.tools.sql_tool import SqlResult, run_sql

MAX_STEPS = 5
MAX_TOOL_ERRORS = 2
ROWS_SHOWN_TO_MODEL = 30
HISTORY_TURNS = 6


@dataclass
class AgentState:
    """Everything the tools produced while answering one question."""
    sql: list[str] = field(default_factory=list)
    result: SqlResult | None = None
    chart: dict | None = None
    sources: list[dict] = field(default_factory=list)
    tools_used: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class Tool:
    name: str
    description: str
    params: type[BaseModel]
    run: Callable[[BaseModel, AgentState], str]
    rule: str = ""  # an extra line for the system prompt

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": self.params.model_json_schema(),
        }}


@dataclass
class AgentAnswer:
    answer: str
    sql: list[str]
    table: dict | None
    chart: dict | None
    sources: list[dict]
    tools_used: list[str]
    steps: int
    model: str
    errors: list[str] = field(default_factory=list)


NUDGE = ("You answered without using a tool. If the question is about Sample Store's data, call run_sql. "
         "If it is about a store policy or rule, call search_documents. Call the tool now; don't write the SQL "
         "or the call as text. If the question is about neither, or asks to change data, just repeat your answer.")

_FENCE = re.compile(r"```(\w*)\s*\n?(.*?)```", re.S)
_TOOL_TAG = re.compile(r"<tool_call>\s*(.*?)\s*(?:</tool_call>|$)", re.S)


def _call_from_json(text: str, tool_names: set[str]) -> tuple[str, str] | None:
    """Reads {"name": ..., "arguments": {...}} (or "parameters"), the way models write a tool call."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if "function" in data and isinstance(data["function"], dict):
        data = data["function"]
    name = data.get("name")
    args = data.get("arguments", data.get("parameters", {}))
    if name not in tool_names:
        return None
    return name, args if isinstance(args, str) else json.dumps(args)


def calls_written_as_text(content: str | None, tool_names: set[str]) -> list[ToolCall]:
    """Small local models sometimes write a tool call as text instead of making it. This finds such calls:
    a <tool_call> tag, a JSON object with a tool name, or a ```sql block. Anything found still goes
    through the same tool code and SQL guard as a normal call."""
    if not content:
        return []
    found: list[tuple[str, str]] = []
    pieces = _TOOL_TAG.findall(content) + [body for lang, body in _FENCE.findall(content) if lang in ("", "json")]
    stripped = content.strip()
    if stripped.startswith("{"):
        pieces.append(stripped)
    for piece in pieces:
        call = _call_from_json(piece.strip(), tool_names)
        if call and call not in found:
            found.append(call)
    if not found and "run_sql" in tool_names:
        for lang, body in _FENCE.findall(content):
            if lang.lower() in ("sql", "postgresql", "postgres") or (lang == "" and body.lstrip().upper().startswith(("SELECT", "WITH"))):
                found.append(("run_sql", json.dumps({"query": body.strip()})))
                break
    return [ToolCall(f"text_call_{i}", name, args) for i, (name, args) in enumerate(found)]


class RunSqlParams(BaseModel):
    query: str


def _run_sql(params: RunSqlParams, state: AgentState) -> str:
    result = run_sql(params.query)
    state.sql.append(result.sql)
    state.result = result
    shown = result.rows[:ROWS_SHOWN_TO_MODEL]
    return json.dumps({
        "columns": result.columns,
        "rows": shown,
        "row_count": len(result.rows),
        "note": "Only the first rows are shown." if len(result.rows) > len(shown) else "",
    }, default=str)


RUN_SQL = Tool(
    name="run_sql",
    description="Run one read-only PostgreSQL SELECT query on Sample Store's data and get the rows back.",
    params=RunSqlParams,
    run=_run_sql,
)


class Agent:
    def __init__(self, model: ChatModel, tools: list[Tool] | None = None, max_steps: int = MAX_STEPS):
        self.model = model
        self.tools = {t.name: t for t in (tools or [RUN_SQL])}
        self.max_steps = max_steps

    def system_prompt(self) -> str:
        rules = "\n".join(t.rule for t in self.tools.values() if t.rule)
        return SYSTEM_PROMPT.format(today=date.today().isoformat(), extra_rules=rules)

    def answer(self, question: str, history: list[dict] | None = None) -> AgentAnswer:
        state = AgentState()
        messages = [{"role": "system", "content": self.system_prompt()}]
        messages += (history or [])[-HISTORY_TURNS:]
        messages.append({"role": "user", "content": question})
        schemas = [t.schema() for t in self.tools.values()]

        reply_text, model_name, steps, nudged = None, "", 0, False
        while steps < self.max_steps:
            steps += 1
            reply = self.model.chat(messages, schemas)
            model_name = reply.model or model_name
            if not reply.tool_calls:
                written = calls_written_as_text(reply.content, set(self.tools))
                if written:
                    reply = ChatReply(content=None, tool_calls=written, model=reply.model)
                elif not state.tools_used and not nudged and steps < self.max_steps:
                    # It answered from memory. Remind it once to look things up.
                    nudged = True
                    messages.append({"role": "assistant", "content": reply.content or ""})
                    messages.append({"role": "user", "content": NUDGE})
                    continue
                else:
                    reply_text = reply.content
                    break

            messages.append({"role": "assistant", "content": reply.content or "", "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                for c in reply.tool_calls
            ]})
            for call in reply.tool_calls:
                content = self._run_tool(call.name, call.arguments, state)
                messages.append({"role": "tool", "tool_call_id": call.id, "name": call.name, "content": content})
            if len(state.errors) > MAX_TOOL_ERRORS:
                reply_text = "Sorry, I couldn't build a working query for that. Try asking it a different way."
                break

        if reply_text is None:
            reply_text = "Sorry, that took too many steps. Try a simpler or more specific question."

        table = None
        if state.result is not None:
            table = {"columns": state.result.columns, "rows": state.result.rows[:200],
                     "truncated": state.result.truncated or len(state.result.rows) > 200}
        return AgentAnswer(
            answer=reply_text.strip(), sql=state.sql, table=table, chart=state.chart,
            sources=state.sources, tools_used=state.tools_used, steps=steps, model=model_name,
            errors=state.errors,
        )

    def _run_tool(self, name: str, arguments: str, state: AgentState) -> str:
        tool = self.tools.get(name)
        if tool is None:
            state.errors.append(f"unknown tool {name}")
            return f"Error: there is no tool called {name}. Use one of: {', '.join(self.tools)}."
        try:
            params = tool.params.model_validate_json(arguments or "{}")
        except ValidationError as e:
            state.errors.append(f"bad arguments for {name}")
            return f"Error: the arguments were not valid JSON for this tool: {e.errors()[0]['msg']}"
        state.tools_used.append(name)
        try:
            return tool.run(params, state)
        except GuardError as e:
            state.errors.append(str(e))
            return f"Error: {e}"
