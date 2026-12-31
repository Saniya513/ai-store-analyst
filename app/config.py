"""App settings, read from environment variables or a .env file.

Nothing secret is written in the code: passwords and tokens come from the environment.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/store"
    readonly_database_url: str = "postgresql+psycopg://store_reader:reader_pw@localhost:5432/store"
    readonly_password: str = "reader_pw"

    # Login. Set JWT_SECRET to a long random value; if it is empty a random one is made
    # at start-up, which signs everyone out whenever the app restarts.
    jwt_secret: str = ""
    token_minutes: int = 120
    demo_password: str = "demo1234"
    admin_password: str = "admin1234"

    # Limits
    questions_per_minute: int = 20
    logins_per_minute: int = 5

    # Hugging Face: a free token from https://huggingface.co/settings/tokens
    hf_token: str = ""
    hf_provider: str = "auto"  # let Hugging Face pick the fastest provider
    hf_model: str = "Qwen/Qwen2.5-72B-Instruct"
    hf_backup_model: str = "meta-llama/Llama-3.3-70B-Instruct"
    # Optional: use a model on your own computer instead (e.g. Ollama: http://localhost:11434/v1).
    model_base_url: str = ""
    # Seconds to wait for one model reply. Raise it for slow local models (e.g. 300 for Ollama).
    model_timeout: float = 60
    # Turns text into vectors for document search. Without a token, a simple
    # offline word-hashing method is used instead (fine for tests, weaker results).
    hf_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    # With MODEL_BASE_URL (Ollama): the same small model, run locally. Get it with `ollama pull all-minilm`.
    local_embedding_model: str = "all-minilm"


@lru_cache
def get_settings() -> Settings:
    return Settings()
