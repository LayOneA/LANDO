# Author: YANG Jiahao
# Github: LayOneA
# Email: layonea134@gmail.com

from __future__ import annotations

import os
import shutil
import subprocess

from .base import LLMProvider, ProviderError


class ClaudeCodeProvider(LLMProvider):
    def __init__(self, model: str, attempts: int = 3) -> None:
        super().__init__()
        self.model = model
        self.binary = os.getenv("CLAUDE_CODE_BIN", "claude")
        if not shutil.which(self.binary):
            raise ProviderError(f"Claude Code executable not found: {self.binary}")
        self.attempts = attempts

    def generate(self, system: str, prompt: str) -> str:
        full_prompt = f"SYSTEM INSTRUCTIONS:\n{system}\n\nUSER REQUEST:\n{prompt}"
        last_error = ""
        for _ in range(self.attempts):
            try:
                result = subprocess.run(
                    [
                        self.binary,
                        "-p",
                        "--model",
                        self.model,
                        "--output-format",
                        "text",
                        "--no-session-persistence",
                    ],
                    input=full_prompt,
                    text=True,
                    capture_output=True,
                    timeout=300,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                last_error = str(exc)
                continue
            if result.returncode == 0:
                output = result.stdout.strip()
                self.record_usage(system, prompt, output)
                return output
            last_error = result.stderr.strip()[:1000]
        raise ProviderError(f"Claude Code failed after {self.attempts} attempts: {last_error}")

