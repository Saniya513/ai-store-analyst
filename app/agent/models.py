"""Talking to the language model.

The agent only depends on the small ChatModel interface below, so tests can use a
pretend model and the real one can be swapped without touching the agent.
"""
import json
import time
from dataclasses import dataclass, field
from typing import Protocol

from huggingface_hub import InferenceClient


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON text, exactly as the model wrote it


@dataclass
class ChatReply:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""


class ChatModel(Protocol):
    def chat(self, messages: list[dict], tools: list[dict]) -> ChatReply: ...


class HuggingFaceModel:
    """An open model served through Hugging Face Inference Providers, or by a local server (base_url)."""

    def __init__(self, model: str, token: str, provider: str = "auto", timeout: float = 60, base_url: str = "",
                 reasoning_effort: str = "", fallbacks: list[str] | None = None):
        self.model = model
        extra = {}
        if reasoning_effort:
            extra["reasoning_effort"] = reasoning_effort
        if fallbacks:  # OpenRouter's "models" list: it tries the next one itself if a model is busy or down
            extra["models"] = list(dict.fromkeys([model, *fallbacks]))
        self.extra = extra or None
        if base_url:  # any OpenAI-compatible server: Ollama, Gemini, Groq...
            # Give the full address, because the client would otherwise add /v1 to bases like .../v1beta/openai.
            url = base_url.rstrip("/")
            if not url.endswith("/chat/completions"):
                url += "/chat/completions"
            self.client = InferenceClient(base_url=url, api_key=token or "none", timeout=timeout)
        else:
            self.client = InferenceClient(token=token or None, provider=provider, timeout=timeout)

    def chat(self, messages: list[dict], tools: list[dict]) -> ChatReply:
        response = self.client.chat_completion(
            model=self.model, messages=messages, tools=tools or None,
            tool_choice="auto" if tools else None, max_tokens=1024, temperature=0,
            extra_body=self.extra,
        )
        msg = response.choices[0].message
        calls = [
            ToolCall(
                id=c.id or f"call_{i}",
                name=c.function.name,
                arguments=c.function.arguments if isinstance(c.function.arguments, str)
                else json.dumps(c.function.arguments),
            )
            for i, c in enumerate(msg.tool_calls or [])
        ]
        return ChatReply(content=msg.content, tool_calls=calls, model=self.model)


class ModelWithBackup:
    """Uses the main model, and the backup one if the main one fails (down, busy, or out of credit).

    After a failure the backup is used for a while, so each agent step doesn't spend a request on a busy model.
    """

    def __init__(self, main: ChatModel, backup: ChatModel | None, cooldown_seconds: float = 120,
                 clock=time.monotonic):
        self.main = main
        self.backup = backup
        self.cooldown = cooldown_seconds
        self.clock = clock
        self.main_failed_at: float | None = None

    def chat(self, messages: list[dict], tools: list[dict]) -> ChatReply:
        if self.backup is not None and self.main_failed_at is not None \
                and self.clock() - self.main_failed_at < self.cooldown:
            return self.backup.chat(messages, tools)
        try:
            reply = self.main.chat(messages, tools)
            self.main_failed_at = None
            return reply
        except Exception:
            if self.backup is None:
                raise
            self.main_failed_at = self.clock()
            return self.backup.chat(messages, tools)


def default_model() -> ChatModel:
    from app.config import get_settings

    s = get_settings()
    fallbacks = [m.strip() for m in s.model_fallbacks.split(",") if m.strip()] if s.model_base_url else []
    main = HuggingFaceModel(s.hf_model, s.hf_token, s.hf_provider, s.model_timeout, s.model_base_url,
                            s.model_reasoning_effort, fallbacks)
    backup = (HuggingFaceModel(s.hf_backup_model, s.hf_token, s.hf_provider, s.model_timeout, s.model_base_url,
                               s.model_reasoning_effort)
              if s.hf_backup_model else None)
    return ModelWithBackup(main, backup)
