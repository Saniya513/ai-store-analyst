import json
from types import SimpleNamespace

from app.agent.agent import MAX_STEPS, Agent
from app.agent.models import HuggingFaceModel, ModelWithBackup
from tests.fakes import BrokenModel, ScriptedModel, say, sql_call, tool_call


def test_answers_from_a_sql_result():
    model = ScriptedModel(sql_call("SELECT count(*) AS n FROM products"), say("Sample Store sells 112 products."))
    result = Agent(model).answer("How many products are there?")
    assert result.answer == "Sample Store sells 112 products."
    assert result.table == {"columns": ["n"], "rows": [[112]], "truncated": False}
    assert [" ".join(q.split()) for q in result.sql] == ["SELECT COUNT(*) AS n FROM products LIMIT 1000"]
    # The model was shown the real rows before it answered.
    tool_msg = model.calls[1][-1]
    assert tool_msg["role"] == "tool" and json.loads(tool_msg["content"])["rows"] == [[112]]


def test_bad_sql_gets_its_error_back_and_one_more_try():
    model = ScriptedModel(
        sql_call("SELECT count(*) FROM productz"),
        sql_call("SELECT count(*) FROM products", "c2"),
        say("112 products."),
    )
    result = Agent(model).answer("How many products?")
    assert result.answer == "112 products."
    assert "Unknown table" in model.calls[1][-1]["content"]


def test_gives_up_after_repeated_errors():
    model = ScriptedModel(*[sql_call("DELETE FROM returns", f"c{i}") for i in range(5)])
    result = Agent(model).answer("Delete all returns")
    assert result.answer.startswith("Sorry")
    assert result.sql == []


def test_stops_after_the_step_limit():
    model = ScriptedModel(*[sql_call("SELECT 1 FROM products LIMIT 1", f"c{i}") for i in range(10)])
    result = Agent(model).answer("Loop forever")
    assert result.steps == MAX_STEPS
    assert len(model.calls) == MAX_STEPS
    assert "too many steps" in result.answer


def test_refusal_without_tools():
    model = ScriptedModel(say("Sorry, I can only read data, not change it."))
    result = Agent(model).answer("Cancel every order")
    assert result.sql == [] and result.tools_used == []


def test_broken_tool_arguments_are_handled():
    model = ScriptedModel(tool_call("run_sql", "{not json"), sql_call("SELECT 1 FROM products LIMIT 1", "c2"), say("Done."))
    result = Agent(model).answer("Anything")
    assert result.answer == "Done."
    assert "not valid JSON" in model.calls[1][-1]["content"]


def test_unknown_tool_is_reported_to_the_model():
    model = ScriptedModel(tool_call("send_email", {"to": "x"}), say("I can't send emails."))
    Agent(model).answer("Email this")
    assert "no tool called send_email" in model.calls[1][-1]["content"]


def test_history_is_sent_to_the_model():
    model = ScriptedModel(say("ok"))
    history = [{"role": "user", "content": "Revenue per category?"}, {"role": "assistant", "content": "Electronics has most."}]
    Agent(model).answer("Now only 2026", history)
    assert [m["content"] for m in model.calls[0][1:]] == ["Revenue per category?", "Electronics has most.", "Now only 2026"]


def test_backup_model_answers_when_main_is_down():
    backup = ScriptedModel(say("from backup"))
    result = Agent(ModelWithBackup(BrokenModel(), backup)).answer("hi")
    assert result.answer == "from backup"


def test_hugging_face_reply_is_converted(monkeypatch):
    fn = SimpleNamespace(name="run_sql", arguments={"query": "SELECT 1"})
    msg = SimpleNamespace(content=None, tool_calls=[SimpleNamespace(id="abc", function=fn)])
    fake_response = SimpleNamespace(choices=[SimpleNamespace(message=msg)])
    model = HuggingFaceModel("some/model", token="x")
    monkeypatch.setattr(model.client, "chat_completion", lambda **kw: fake_response)
    reply = model.chat([{"role": "user", "content": "hi"}], [])
    assert reply.tool_calls[0].name == "run_sql"
    assert json.loads(reply.tool_calls[0].arguments) == {"query": "SELECT 1"}
    assert reply.model == "some/model"


def test_prompt_forbids_guessing_reasons():
    prompt = Agent(ScriptedModel()).system_prompt()
    assert "Never guess reasons" in prompt and "returns.reason" in prompt
