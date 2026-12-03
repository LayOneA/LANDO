# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

from .base import LLMProvider, ProviderError
from .claude_code import ClaudeCodeProvider
from .gemini import GeminiProvider
from .openai_compatible import (
    deepseek_provider,
    doubao_provider,
    openai_provider,
)


def create_provider(provider: str, model: str, request_retries: int = 3) -> LLMProvider:
    normalized = provider.lower().strip()
    factories = {
        "gpt": openai_provider,
        "openai": openai_provider,
        "gemini": GeminiProvider,
        "claude-code": ClaudeCodeProvider,
        "deepseek": deepseek_provider,
        "doubao": doubao_provider,
    }
    try:
        return factories[normalized](model, request_retries)
    except KeyError as exc:
        supported = ", ".join(sorted(factories))
        raise ProviderError(f"Unknown provider '{provider}'. Supported: {supported}") from exc


__all__ = ["LLMProvider", "ProviderError", "create_provider"]
