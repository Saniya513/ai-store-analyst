from app.agent.agent import RUN_SQL, Agent
from app.api import get_agent
from app.main import app
from app.tools.chart_tool import MAKE_CHART
from tests.fakes import ScriptedModel, say, sql_call, tool_call


def use_model(*replies):
    model = ScriptedModel(*replies)
    app.dependency_overrides[get_agent] = lambda: Agent(model, tools=[RUN_SQL, MAKE_CHART])
    return model


def test_ask_returns_answer_chart_and_sql(client, demo):
    use_model(
        sql_call("SELECT segment, count(*) AS n FROM customers GROUP BY segment ORDER BY segment"),
        tool_call("make_chart", {"kind": "pie", "x": "segment", "y": "n"}, "c2"),
        say("Most customers are Regular customers."),
    )
    res = client.post("/api/ask", json={"question": "Customers by segment"}, headers=demo)
    assert res.status_code == 200
    body = res.json()
    assert body["answer"] == "Most customers are Regular customers."
    assert body["chart"]["data"][0]["type"] == "pie"
    assert " ".join(body["sql"][0].split()).startswith("SELECT segment")
    assert body["table"]["columns"] == ["segment", "n"]


def test_follow_up_questions_keep_the_conversation(client, demo):
    use_model(say("First answer."))
    first = client.post("/api/ask", json={"question": "Revenue per category?"}, headers=demo).json()

    model = use_model(say("Second answer."))
    client.post("/api/ask", json={"question": "Now only 2026", "conversation_id": first["conversation_id"]},
                headers=demo)
    sent = [m["content"] for m in model.calls[0] if m["role"] != "system"]
    assert sent == ["Revenue per category?", "First answer.", "Now only 2026"]

    convo = client.get(f"/api/conversations/{first['conversation_id']}", headers=demo).json()
    assert [m["role"] for m in convo["messages"]] == ["user", "assistant", "user", "assistant"]


def test_unknown_conversation_is_404(client, demo):
    use_model()
    res = client.post("/api/ask", json={"question": "hi", "conversation_id": 999999}, headers=demo)
    assert res.status_code == 404


def test_empty_question_is_rejected(client, demo):
    use_model()
    assert client.post("/api/ask", json={"question": ""}, headers=demo).status_code == 422


def test_home_page_and_schema(client, demo):
    assert client.get("/").status_code == 200
    help = client.get("/api/schema", headers=demo).json()
    assert "order_items" in [t["table"] for t in help["tables"]]
    assert any("return" in q.lower() for g in help["suggestions"] for q in g["questions"])
