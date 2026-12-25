from app.agent.agent import RUN_SQL, Agent
from app.api import get_agent
from app.main import app
from app.rag.documents import load_chunks, reindex, search, split_markdown
from app.rag.embeddings import DIMENSIONS, HashingEmbedder
from app.tools.docs_tool import make_search_tool
from tests.fakes import ScriptedModel, say, sql_call, tool_call

EMBEDDER = HashingEmbedder()


def test_markdown_is_split_by_section():
    chunks = split_markdown("x", "# Title\n\nIntro\n\n## First\nHello there.\n\n## Second\nBye now.")
    assert [(c.document, c.section, c.content) for c in chunks] == [
        ("Title", "First", "Hello there."), ("Title", "Second", "Bye now.")]


def test_long_sections_are_cut_into_pieces():
    chunks = split_markdown("x", "# T\n## Long\n" + "word " * 700)
    assert len(chunks) == 3 and all(len(c.content.split()) <= 300 for c in chunks)


def test_all_policy_documents_load():
    docs = {c.document for c in load_chunks()}
    assert "Returns and refunds policy" in docs and "Shipping policy" in docs


def test_offline_embeddings_are_normalised_and_stable():
    a, b = EMBEDDER.embed(["free shipping", "free shipping"])
    assert a == b and len(a) == DIMENSIONS
    assert abs(sum(x * x for x in a) - 1) < 1e-9


def test_search_finds_the_right_section():
    reindex(EMBEDDER)
    hits = search("warranty on a blender", EMBEDDER)
    assert hits[0]["section"] == "Store warranty"
    hits = search("support hours on saturday", EMBEDDER)
    assert hits[0]["section"] == "Customer support hours"


def test_agent_quotes_its_sources():
    reindex(EMBEDDER)
    model = ScriptedModel(tool_call("search_documents", {"query": "free shipping minimum"}),
                          say("Orders of $75 or more ship free (Shipping policy)."))
    result = Agent(model, tools=[RUN_SQL, make_search_tool(EMBEDDER)]).answer("When is shipping free?")
    assert any(s["document"] == "Shipping policy" and s["section"] == "Shipping costs" for s in result.sources)
    assert "$75" in model.calls[1][-1]["content"]


def test_one_question_can_use_both_tools():
    reindex(EMBEDDER)
    model = ScriptedModel(
        sql_call("SELECT count(*) AS n FROM returns WHERE reason = 'Changed mind'"),
        tool_call("search_documents", {"query": "return shipping fee changed mind"}, "c2"),
        say("Many returns were 'changed mind', and those cost $6.99 to ship back."),
    )
    result = Agent(model, tools=[RUN_SQL, make_search_tool(EMBEDDER)]).answer("How many changed-mind returns, and what do they cost?")
    assert result.tools_used == ["run_sql", "search_documents"] and result.table and result.sources


def test_sources_reach_the_api(client, demo):
    reindex(EMBEDDER)
    app.dependency_overrides[get_agent] = lambda: Agent(ScriptedModel(
        tool_call("search_documents", {"query": "gift cards expire"}), say("Gift cards never expire.")),
        tools=[make_search_tool(EMBEDDER)])
    body = client.post("/api/ask", json={"question": "Do gift cards expire?"}, headers=demo).json()
    assert body["sources"][0]["document"] == "Accounts, payments and privacy"


def test_only_admins_can_reindex(client, demo, admin):
    assert client.post("/api/admin/documents/reindex", headers=demo).status_code == 403
    assert client.post("/api/admin/documents/reindex", headers=admin).json()["pieces"] == len(load_chunks())


def test_reader_cannot_read_documents_table():
    import pytest
    from sqlalchemy import text

    from app.db import readonly_engine
    with readonly_engine().connect() as conn, pytest.raises(Exception):
        conn.execute(text("SELECT * FROM doc_chunks"))
