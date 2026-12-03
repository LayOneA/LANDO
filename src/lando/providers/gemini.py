# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import os
import urllib.parse

from .base import LLMProvider, ProviderError
from .http import post_json


class GeminiProvider(LLMProvider):
    def __init__(self, model: str, attempts: int = 3) -> None:
        super().__init__()
        self.model = model
        self.api_key = os.getenv("GEMINI_API_KEY", "")
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not configured")
        self.attempts = attempts

    def generate(self, system: str, prompt: str) -> str:
        model = urllib.parse.quote(self.model, safe="")
        key = urllib.parse.quote(self.api_key, safe="")
        data = post_json(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
            {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2},
            },
            {},
            attempts=self.attempts,
        )
        try:
            output = "".join(
                part.get("text", "")
                for part in data["candidates"][0]["content"]["parts"]
            )
            self.record_usage(system, prompt, output, data.get("usageMetadata"))
            return output
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Unexpected Gemini response: {data}") from exc

