"""What happens when Hugging Face can't be used (no credits, bad token, no network)."""
from app.agent.agent import Agent
from app.agent.models import HuggingFaceModel
from app.api import get_agent
from app.config import Settings
from app.main import app
from app.rag import embeddings
from app.rag.documents import DocChunk, reindex, search
from app.rag.embeddings import HashingEmbedder
from app.store import session
from tests.fakes import BrokenModel


def test_embeddings_fall_back_to_offline_when_hugging_face_fails(monkeypatch):
    monkeypatch.setattr("app.config.get_settings", lambda: Settings(hf_token="hf_fake"))

    def refuse(self, texts):
        raise RuntimeError("402 Payment Required")

    monkeypatch.setattr(embeddings.HuggingFaceEmbedder, "embed", refuse)
    embeddings.default_embedder.cache_clear()
    try:
        assert isinstance(embeddings.default_embedder(), HashingEmbedder)
    finally:
        embeddings.default_embedder.cache_clear()


def test_index_is_rebuilt_when_the_embedder_changes():
    class Other(HashingEmbedder):
        name = "other"

    reindex(HashingEmbedder())
    search("free shipping", Other())
    with session() as db:
        assert {c.embedder for c in db.query(DocChunk)} == {"other"}
    reindex(HashingEmbedder())


def test_no_credits_gives_a_clear_message(client, demo):
    class NoCredits:
        def chat(self, messages, tools):
            raise RuntimeError("402 Client Error: Payment Required")

    app.dependency_overrides[get_agent] = lambda: Agent(NoCredits())
    res = client.post("/api/ask", json={"question": "hi"}, headers=demo)
    assert res.status_code == 503
    assert "no inference credits" in res.json()["detail"]


def test_model_down_is_a_503_not_a_crash(client, demo):
    app.dependency_overrides[get_agent] = lambda: Agent(BrokenModel())
    assert client.post("/api/ask", json={"question": "hi"}, headers=demo).status_code == 503


def test_local_server_such_as_ollama_can_be_used():
    model = HuggingFaceModel("qwen2.5:7b", token="", base_url="http://localhost:11434/v1")
    assert "11434" in str(model.client.model)


def _fake_embedding_server(dims):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            data = [{"index": i, "embedding": [float(len(t))] + [1.0] * (dims - 1)} for i, t in enumerate(body["input"])]
            out = json.dumps({"data": data}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_local_embeddings_from_an_ollama_style_server():
    from app.rag.embeddings import DIMENSIONS, LocalEmbedder
    server = _fake_embedding_server(DIMENSIONS)
    try:
        vectors = LocalEmbedder("all-minilm", f"http://127.0.0.1:{server.server_port}/v1").embed(["a", "bbb"])
        assert len(vectors) == 2 and len(vectors[0]) == DIMENSIONS
    finally:
        server.shutdown()


def test_local_embeddings_with_the_wrong_size_are_refused():
    import pytest

    from app.rag.embeddings import LocalEmbedder
    server = _fake_embedding_server(768)
    try:
        with pytest.raises(ValueError, match="384"):
            LocalEmbedder("nomic-embed-text", f"http://127.0.0.1:{server.server_port}/v1").embed(["a"])
    finally:
        server.shutdown()


def test_sql_errors_come_with_a_hint():
    import pytest

    from app.tools.sql_guard import GuardError
    from app.tools.sql_tool import run_sql
    with pytest.raises(GuardError, match="check the table and column names"):
        run_sql("SELECT product_id FROM returns")
