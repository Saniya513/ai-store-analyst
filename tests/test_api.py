import pytest
from fastapi.testclient import TestClient

from app.agent.agent import RUN_SQL, Agent
from app.api import get_agent
from app.main import app
from app.tools.chart_tool import MAKE_CHART
from tests.fakes import ScriptedModel, say, sql_call, tool_call


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def use_model(*replies):
    model = ScriptedModel(*replies)
    app.dependency_overrides[get_agent] = lambda: Agent(model, tools=[RUN_SQL, MAKE_CHART])
    return model


def test_ask_returns_answer_chart_and_sql(client):
    use_model(
        sql_call("SELECT segment, count(*) AS n FROM customers GROUP BY segment ORDER BY segment"),
        tool_call("make_chart", {"kind": "pie", "x": "segment", "y": "n"}, "c2"),
        say("Most customers are Everyday customers."),
    )
    res = client.post("/api/ask", json={"question": "Customers by segment"})
    assert res.status_code == 200
    body = res.json()
    assert body["answer"] == "Most customers are Everyday customers."
    assert body["chart"]["data"][0]["type"] == "pie"
    assert " ".join(body["sql"][0].split()).startswith("SELECT segment")
    assert body["table"]["columns"] == ["segment", "n"]


def test_follow_up_questions_keep_the_conversation(client):
    use_model(say("First answer."))
    first = client.post("/api/ask", json={"question": "Customers per branch?"}).json()

    model = use_model(say("Second answer."))
    client.post("/api/ask", json={"question": "Now only students", "conversation_id": first["conversation_id"]})
    sent = [m["content"] for m in model.calls[0] if m["role"] != "system"]
    assert sent == ["Customers per branch?", "First answer.", "Now only students"]

    convo = client.get(f"/api/conversations/{first['conversation_id']}").json()
    assert [m["role"] for m in convo["messages"]] == ["user", "assistant", "user", "assistant"]


def test_unknown_conversation_is_404(client):
    use_model()
    assert client.post("/api/ask", json={"question": "hi", "conversation_id": 999999}).status_code == 404


def test_empty_question_is_rejected(client):
    use_model()
    assert client.post("/api/ask", json={"question": ""}).status_code == 422


def test_home_page_and_schema(client):
    assert "AI Bank Assistant" in client.get("/").text
    assert "card_payments" in client.get("/api/schema").json()["tables"]
