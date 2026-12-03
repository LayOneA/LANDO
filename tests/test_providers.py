# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from types import SimpleNamespace

import pytest

import lando.providers.claude_code as claude_module
import lando.providers.gemini as gemini_module
import lando.providers.openai_compatible as openai_module
from lando.providers import ProviderError, create_provider


def test_openai_compatible_response(monkeypatch) -> None:
    monkeypatch.setattr(
        openai_module,
        "post_json",
        lambda *args, **kwargs: {"choices": [{"message": {"content": "result"}}]},
    )
    provider = openai_module.OpenAICompatibleProvider("model", "key", "https://example.test/v1")
    assert provider.generate("system", "prompt") == "result"
    assert provider.usage_events[0]["output_characters"] == 6


def test_gemini_response(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    monkeypatch.setattr(
        gemini_module,
        "post_json",
        lambda *args, **kwargs: {
            "candidates": [{"content": {"parts": [{"text": "gemini result"}]}}]
        },
    )
    provider = gemini_module.GeminiProvider("model")
    assert provider.generate("system", "prompt") == "gemini result"
    assert len(provider.usage_events) == 1


def test_claude_code_invocation(monkeypatch) -> None:
    monkeypatch.setattr(claude_module.shutil, "which", lambda _: "/usr/bin/claude")
    monkeypatch.setattr(
        claude_module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="claude result\n", stderr=""),
    )
    assert claude_module.ClaudeCodeProvider("sonnet").generate("system", "prompt") == "claude result"


def test_unknown_provider_is_rejected() -> None:
    with pytest.raises(ProviderError):
        create_provider("not-a-provider", "model")
