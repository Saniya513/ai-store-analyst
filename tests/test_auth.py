from app.agent.agent import Agent
from app.api import get_agent
from app.config import get_settings
from app.main import app
from tests.conftest import login
from tests.fakes import ScriptedModel, say


def use_model(*replies):
    app.dependency_overrides[get_agent] = lambda: Agent(ScriptedModel(*replies))


def test_wrong_password_is_refused(client):
    res = client.post("/api/auth/login", json={"username": "demo", "password": "nope"})
    assert res.status_code == 401


def test_unknown_user_is_refused_the_same_way(client):
    res = client.post("/api/auth/login", json={"username": "ghost", "password": "nope"})
    assert res.status_code == 401
    assert res.json()["detail"] == "Wrong username or password"


def test_me_shows_who_is_signed_in(client, demo):
    assert client.get("/api/auth/me", headers=demo).json()["username"] == "demo"


def test_endpoints_need_a_token(client):
    assert client.post("/api/ask", json={"question": "hi"}).status_code == 401
    assert client.get("/api/conversations").status_code == 401
    assert client.get("/api/schema").status_code == 401


def test_a_forged_token_is_refused(client):
    bad = {"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.wrong"}
    assert client.get("/api/auth/me", headers=bad).status_code == 401


def test_users_cannot_see_each_others_chats(client, demo, admin):
    use_model(say("ok"))
    convo_id = client.post("/api/ask", json={"question": "mine"}, headers=demo).json()["conversation_id"]
    assert client.get(f"/api/conversations/{convo_id}", headers=admin).status_code == 404
    use_model(say("ok"))
    res = client.post("/api/ask", json={"question": "sneaky", "conversation_id": convo_id}, headers=admin)
    assert res.status_code == 404
    assert all(c["id"] != convo_id for c in client.get("/api/conversations", headers=admin).json())


def test_only_admins_see_the_question_log(client, demo, admin):
    use_model(say("Answer for the log."))
    client.post("/api/ask", json={"question": "Logged question"}, headers=demo)
    assert client.get("/api/admin/question-log", headers=demo).status_code == 403
    log = client.get("/api/admin/question-log", headers=admin).json()
    assert log[0]["question"] == "Logged question" and log[0]["user"] == "demo"


def test_question_rate_limit(client, demo):
    limit = get_settings().questions_per_minute
    for _ in range(limit):
        use_model(say("ok"))
        assert client.post("/api/ask", json={"question": "hi"}, headers=demo).status_code == 200
    use_model(say("ok"))
    res = client.post("/api/ask", json={"question": "one too many"}, headers=demo)
    assert res.status_code == 429
    assert "Retry-After" in res.headers


def test_login_rate_limit(client):
    for _ in range(get_settings().logins_per_minute):
        client.post("/api/auth/login", json={"username": "demo", "password": "wrong"})
    res = client.post("/api/auth/login", json={"username": "demo", "password": "demo1234"})
    assert res.status_code == 429


def test_reader_cannot_see_app_tables(client):
    import pytest
    from sqlalchemy import text

    from app.db import readonly_engine
    with readonly_engine().connect() as conn, pytest.raises(Exception):
        conn.execute(text("SELECT * FROM users"))


def test_deleting_a_chat_hides_it_but_keeps_the_audit_log(client, demo, admin):
    use_model(say("ok"))
    convo_id = client.post("/api/ask", json={"question": "Delete me later"}, headers=demo).json()["conversation_id"]
    assert client.delete(f"/api/conversations/{convo_id}", headers=demo).status_code == 204
    assert all(c["id"] != convo_id for c in client.get("/api/conversations", headers=demo).json())
    assert client.get(f"/api/conversations/{convo_id}", headers=demo).status_code == 404
    log = client.get("/api/admin/question-log", headers=admin).json()
    entry = next(r for r in log if r["question"] == "Delete me later")
    assert entry["chat_deleted"] is True


def test_cannot_delete_someone_elses_chat(client, demo, admin):
    use_model(say("ok"))
    convo_id = client.post("/api/ask", json={"question": "mine only"}, headers=demo).json()["conversation_id"]
    assert client.delete(f"/api/conversations/{convo_id}", headers=admin).status_code == 404
    assert client.get(f"/api/conversations/{convo_id}", headers=demo).status_code == 200


def test_cannot_ask_in_a_deleted_chat(client, demo):
    use_model(say("ok"))
    convo_id = client.post("/api/ask", json={"question": "x"}, headers=demo).json()["conversation_id"]
    client.delete(f"/api/conversations/{convo_id}", headers=demo)
    use_model(say("ok"))
    assert client.post("/api/ask", json={"question": "y", "conversation_id": convo_id}, headers=demo).status_code == 404
