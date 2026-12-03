# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class LLMProvider(ABC):
    def __init__(self) -> None:
        self.usage_events: list[dict[str, Any]] = []

    def record_usage(
        self,
        system: str,
        prompt: str,
        output: str,
        provider_usage: dict[str, Any] | None = None,
    ) -> None:
        self.usage_events.append(
            {
                "input_characters": len(system) + len(prompt),
                "output_characters": len(output),
                "provider_usage": provider_usage or {},
            }
        )

    @abstractmethod
    def generate(self, system: str, prompt: str) -> str:
        """Generate a text response for one isolated model call."""


class ProviderError(RuntimeError):
    pass

