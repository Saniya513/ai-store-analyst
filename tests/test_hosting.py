"""Settings and behaviour for the hosted demo (Neon database, Gemini or another OpenAI-compatible model)."""
from app.agent.models import HuggingFaceModel
from app.config import Settings


def test_neon_style_urls_get_the_psycopg_driver():
    s = Settings(database_url="postgresql://owner:pw@ep-x.neon.tech/store?sslmode=require")
    assert s.database_url == "postgresql+psycopg://owner:pw@ep-x.neon.tech/store?sslmode=require"


def test_readonly_url_is_made_from_the_admin_url_when_not_given():
    s = Settings(database_url="postgres://owner:pw@ep-x.neon.tech/store?sslmode=require",
                 readonly_database_url="", readonly_password="r3ad-only")
    assert s.readonly_database_url == "postgresql+psycopg://store_reader:r3ad-only@ep-x.neon.tech/store?sslmode=require"


def test_a_given_readonly_url_is_kept():
    s = Settings(readonly_database_url="postgresql+psycopg://me:pw@db:5432/store")
    assert s.readonly_database_url == "postgresql+psycopg://me:pw@db:5432/store"


def test_any_openai_compatible_base_url_gets_chat_completions_added_once():
    gemini = HuggingFaceModel("gemini-x", token="k", base_url="https://generativelanguage.googleapis.com/v1beta/openai/")
    assert gemini.client.model == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    ollama = HuggingFaceModel("qwen2.5:7b", token="", base_url="http://localhost:11434/v1")
    assert ollama.client.model == "http://localhost:11434/v1/chat/completions"


def test_reasoning_effort_is_only_sent_when_set():
    assert HuggingFaceModel("m", token="", base_url="http://x/v1").extra is None
    assert HuggingFaceModel("m", token="", base_url="http://x/v1", reasoning_effort="low").extra == {
        "reasoning_effort": "low"}


def test_hosted_embeddings_send_the_key_and_ask_for_384_numbers(monkeypatch):
    from app.rag import embeddings

    seen = {}

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"index": 0, "embedding": [1.0] * embeddings.DIMENSIONS}]}

    def fake_post(url, json, headers, timeout):
        seen.update(url=url, body=json, headers=headers)
        return Reply()

    monkeypatch.setattr(embeddings.httpx, "post", fake_post)
    e = embeddings.LocalEmbedder("gemini-embedding-001", "https://g.example/v1beta/openai/chat/completions", token="k")
    e.embed(["hello"])
    assert seen["url"] == "https://g.example/v1beta/openai/embeddings"
    assert seen["headers"] == {"Authorization": "Bearer k"}
    assert seen["body"]["dimensions"] == embeddings.DIMENSIONS


def test_seed_if_empty_keeps_existing_data(monkeypatch, capsys):
    from app.data import seed

    monkeypatch.setattr(seed, "get_settings", lambda: Settings(seed_if_empty=True))
    monkeypatch.setattr(seed, "load_store_data", lambda url: (_ for _ in ()).throw(AssertionError("reloaded")))
    seed.main()
    assert "already loaded" in capsys.readouterr().out


def test_openrouter_fallback_list_goes_in_the_request_body():
    m = HuggingFaceModel("a:free", token="k", base_url="https://openrouter.ai/api/v1", fallbacks=["b:free", "a:free"])
    assert m.extra == {"models": ["a:free", "b:free"]}


def test_a_429_from_the_main_model_switches_to_the_backup_for_a_while():
    import httpx
    from huggingface_hub.errors import HfHubHTTPError

    from app.agent.models import ChatReply, ModelWithBackup

    class Busy:
        calls = 0

        def chat(self, messages, tools):
            Busy.calls += 1
            response = httpx.Response(429, request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"))
            raise HfHubHTTPError("429 temporarily rate-limited upstream", response=response)

    class Backup:
        def chat(self, messages, tools):
            return ChatReply(content="from backup")

    now = [0.0]
    model = ModelWithBackup(Busy(), Backup(), cooldown_seconds=120, clock=lambda: now[0])
    assert model.chat([], []).content == "from backup"
    now[0] = 60
    assert model.chat([], []).content == "from backup"
    assert Busy.calls == 1  # the busy model isn't asked again during the cooldown
    now[0] = 200
    model.chat([], [])
    assert Busy.calls == 2  # tried again afterwards
