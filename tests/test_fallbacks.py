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
