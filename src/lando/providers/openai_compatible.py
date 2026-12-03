# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import os

from .base import LLMProvider, ProviderError
from .http import post_json


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, model: str, api_key: str, base_url: str, attempts: int = 3) -> None:
        super().__init__()
        if not api_key:
            raise ProviderError("The provider API key is not configured")
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.attempts = attempts

    def generate(self, system: str, prompt: str) -> str:
        data = post_json(
            f"{self.base_url}/chat/completions",
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
            },
            {"Authorization": f"Bearer {self.api_key}"},
            attempts=self.attempts,
        )
        try:
            content = data["choices"][0]["message"]["content"]
            if isinstance(content, list):
                output = "".join(part.get("text", "") for part in content)
            else:
                output = str(content)
            self.record_usage(system, prompt, output, data.get("usage"))
            return output
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Unexpected provider response: {data}") from exc


def openai_provider(model: str, attempts: int = 3) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        model,
        os.getenv("OPENAI_API_KEY", ""),
        os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        attempts,
    )


def deepseek_provider(model: str, attempts: int = 3) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        model,
        os.getenv("DEEPSEEK_API_KEY", ""),
        os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        attempts,
    )


def doubao_provider(model: str, attempts: int = 3) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        model,
        os.getenv("DOUBAO_API_KEY", ""),
        os.getenv("DOUBAO_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"),
        attempts,
    )
