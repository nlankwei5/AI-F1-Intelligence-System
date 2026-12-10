"""
Provider-agnostic access to a language model.

The rest of the app calls `get_provider().complete(system, user)` and never
imports a vendor SDK. Which model answers is configuration:

    LLM_PROVIDER   none | openai | anthropic | ollama | openai-compatible
    LLM_MODEL      model name (each provider has a default)
    LLM_API_KEY    the provider's API key (not needed for ollama)
    LLM_BASE_URL   endpoint override (required for openai-compatible)

"openai-compatible" covers any service that speaks the OpenAI Chat Completions
API: Groq, OpenRouter, Together, Mistral, Google Gemini's OpenAI endpoint,
LM Studio, vLLM, and so on. To add a provider with a different API, subclass
Provider and call register().
"""

from __future__ import annotations

import logging

from django.conf import settings

log = logging.getLogger(__name__)

TIMEOUT_S = 30


class LLMNotConfigured(RuntimeError):
    pass


class Provider:
    """One way of calling a language model."""

    name = "none"
    default_model = ""
    needs_key = True
    default_base_url: str | None = None

    def __init__(self, model=None, api_key=None, base_url=None):
        self.model = model or self.default_model
        self.api_key = api_key
        self.base_url = base_url or self.default_base_url

    @property
    def available(self) -> bool:
        return bool(self.model) and (bool(self.api_key) or not self.needs_key)

    @property
    def label(self) -> str:
        """What gets recorded as the briefing's model, e.g. 'anthropic:claude-haiku-5-5'."""
        return f"{self.name}:{self.model}"

    def complete(self, system: str, user: str, max_tokens: int = 350) -> str:
        raise NotImplementedError


class NoProvider(Provider):
    """No LLM: callers use their templated fallback."""

    name = "none"
    needs_key = False

    @property
    def available(self):
        return False

    @property
    def label(self):
        return "template"

    def complete(self, system, user, max_tokens=350):
        raise LLMNotConfigured("No LLM provider configured")


class OpenAICompatible(Provider):
    """OpenAI's Chat Completions API, or any service that implements it."""

    name = "openai-compatible"

    @property
    def available(self):
        return super().available and bool(self.base_url)

    def complete(self, system, user, max_tokens=350):
        from openai import OpenAI

        client = OpenAI(api_key=self.api_key or "not-needed", base_url=self.base_url, timeout=TIMEOUT_S)
        response = client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0.3,
            max_tokens=max_tokens,
        )
        return (response.choices[0].message.content or "").strip()


class OpenAIProvider(OpenAICompatible):
    name = "openai"
    default_model = "gpt-4o-mini"

    @property
    def available(self):
        return bool(self.model) and bool(self.api_key)  # base_url optional: the SDK defaults to OpenAI


class OllamaProvider(OpenAICompatible):
    """Local models through Ollama's OpenAI-compatible endpoint."""

    name = "ollama"
    default_model = "llama3.2"
    needs_key = False
    default_base_url = "http://localhost:11434/v1"


class AnthropicProvider(Provider):
    name = "anthropic"
    default_model = "claude-haiku-5-5"

    def complete(self, system, user, max_tokens=350):
        import anthropic

        client = anthropic.Anthropic(api_key=self.api_key, base_url=self.base_url, timeout=TIMEOUT_S)
        response = client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(block.text for block in response.content if block.type == "text").strip()


_PROVIDERS: dict[str, type[Provider]] = {}


def register(cls: type[Provider]):
    _PROVIDERS[cls.name] = cls
    return cls


for _cls in (NoProvider, OpenAICompatible, OpenAIProvider, OllamaProvider, AnthropicProvider):
    register(_cls)


def provider_names():
    return sorted(_PROVIDERS)


def get_provider() -> Provider:
    """The provider configured in settings (falls back to none on a bad name)."""
    name = (settings.LLM_PROVIDER or "none").lower()
    cls = _PROVIDERS.get(name)
    if cls is None:
        log.warning("Unknown LLM_PROVIDER %r (known: %s); using none", name, ", ".join(provider_names()))
        cls = NoProvider
    return cls(model=settings.LLM_MODEL, api_key=settings.LLM_API_KEY, base_url=settings.LLM_BASE_URL)
