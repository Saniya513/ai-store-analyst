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


def test_new_chat_can_be_created_before_asking(client, demo):
    convo = client.post("/api/conversations", json={"title": "My question"}, headers=demo)
    assert convo.status_code == 201
    listed = client.get("/api/conversations", headers=demo).json()
    assert listed[0]["id"] == convo.json()["id"] and listed[0]["title"] == "My question"


def test_question_is_saved_while_the_answer_is_loading(client, demo):
    convo_id = client.post("/api/conversations", json={"title": "Slow one"}, headers=demo).json()["id"]
    seen_during_answer = {}

    class Peeking:
        def answer(self, question, history=None):
            msgs = client.get(f"/api/conversations/{convo_id}", headers=demo).json()["messages"]
            seen_during_answer["messages"] = [(m["role"], m["content"]) for m in msgs]
            return Agent(ScriptedModel(say("Done."))).answer(question, history)

    app.dependency_overrides[get_agent] = lambda: Peeking()
    client.post("/api/ask", json={"question": "Slow question", "conversation_id": convo_id}, headers=demo)
    assert seen_during_answer["messages"] == [("user", "Slow question")]


def test_failed_answer_keeps_the_question_and_an_apology(client, demo):
    from tests.fakes import BrokenModel
    app.dependency_overrides[get_agent] = lambda: Agent(BrokenModel())
    convo_id = client.post("/api/conversations", json={"title": "x"}, headers=demo).json()["id"]
    assert client.post("/api/ask", json={"question": "Q", "conversation_id": convo_id}, headers=demo).status_code == 503
    msgs = client.get(f"/api/conversations/{convo_id}", headers=demo).json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_pages_have_a_tab_icon(client):
    assert client.get("/static/favicon.svg").status_code == 200
    for page in ("/", "/admin"):
        assert 'href="/static/favicon.svg"' in client.get(page).text


def test_overview_gives_headline_numbers_for_the_last_30_days(client, demo):
    data = client.get("/api/overview", headers=demo).json()
    assert data["last_day"] == "2026-12-24" and data["first_day"] == "2026-11-25"
    assert data["orders"] > 0 and data["revenue"] > 0 and 0 < data["return_rate"] < 100
    assert len(data["daily_orders"]) == 30
    assert sum(d["orders"] for d in data["daily_orders"]) == data["orders"]


def test_overview_needs_sign_in(client):
    assert client.get("/api/overview").status_code == 401


def test_hidden_links_stay_hidden():
    from pathlib import Path
    css = Path("app/static/style.css").read_text()
    assert "[hidden] { display: none !important; }" in css


def test_page_scripts_never_insert_html():
    # Answers come from a model, so the page builds elements with textContent only.
    from pathlib import Path
    for path in Path("app/static").glob("*.*"):
        if path.suffix in (".js", ".html"):
            text = path.read_text()
            for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
                assert risky not in text, f"{risky} in {path.name}"
