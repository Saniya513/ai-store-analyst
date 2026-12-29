"""Talking to the language model.

The agent only depends on the small ChatModel interface below, so tests can use a
pretend model and the real one can be swapped without touching the agent.
"""
import json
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

    def __init__(self, model: str, token: str, provider: str = "auto", timeout: float = 60, base_url: str = ""):
        self.model = model
        if base_url:  # a local or self-hosted server, such as Ollama
            self.client = InferenceClient(base_url=base_url, api_key=token or "none", timeout=timeout)
        else:
            self.client = InferenceClient(token=token or None, provider=provider, timeout=timeout)

    def chat(self, messages: list[dict], tools: list[dict]) -> ChatReply:
        response = self.client.chat_completion(
            model=self.model, messages=messages, tools=tools or None,
            tool_choice="auto" if tools else None, max_tokens=1024, temperature=0,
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
    """Uses the main model, and the backup one if the main one fails (down, busy, or out of credit)."""

    def __init__(self, main: ChatModel, backup: ChatModel | None):
        self.main = main
        self.backup = backup

    def chat(self, messages: list[dict], tools: list[dict]) -> ChatReply:
        try:
            return self.main.chat(messages, tools)
        except Exception:
            if self.backup is None:
                raise
            return self.backup.chat(messages, tools)


def default_model() -> ChatModel:
    from app.config import get_settings

    s = get_settings()
    main = HuggingFaceModel(s.hf_model, s.hf_token, s.hf_provider, s.model_timeout, s.model_base_url)
    backup = (HuggingFaceModel(s.hf_backup_model, s.hf_token, s.hf_provider, s.model_timeout, s.model_base_url)
              if s.hf_backup_model else None)
    return ModelWithBackup(main, backup)
