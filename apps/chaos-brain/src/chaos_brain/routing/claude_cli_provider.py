"""Claude CLI provider — shells out to claude code CLI for AI completion."""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys

from chaos_brain.routing.base_provider import AIProvider

logger = logging.getLogger(__name__)

# On Windows, .CMD scripts like npx need shell=True
_SHELL = sys.platform == "win32"


class ClaudeCliProvider(AIProvider):
    def __init__(self, timeout: int = 60) -> None:
        self._timeout = timeout
        self._cmd: list[str] | None = None

    def name(self) -> str:
        return "claude-cli"

    def is_available(self) -> bool:
        return self._resolve_cmd() is not None

    def complete(self, system_prompt: str, user_message: str) -> str:
        cmd = self._resolve_cmd()
        if not cmd:
            raise RuntimeError("Claude CLI not found")

        prompt = f"{system_prompt}\n\n{user_message}"
        try:
            import tempfile
            result = subprocess.run(
                [*cmd, "-p", prompt, "--output-format", "text", "--bare"],
                capture_output=True,
                text=True,
                timeout=self._timeout,
                shell=_SHELL,
                cwd=tempfile.gettempdir(),
            )
            if result.returncode != 0:
                logger.warning("Claude CLI exited with code %d: %s", result.returncode, result.stderr)
                raise RuntimeError(f"Claude CLI error: {result.stderr}")
            return result.stdout.strip()
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Claude CLI timed out after {self._timeout}s")

    def _resolve_cmd(self) -> list[str] | None:
        """Find the claude CLI — direct binary or via npx."""
        if self._cmd is not None:
            return self._cmd

        # Try direct `claude` on PATH first
        if shutil.which("claude"):
            self._cmd = ["claude"]
            return self._cmd

        # Try npx (Claude Code installed as npm package)
        if shutil.which("npx"):
            try:
                result = subprocess.run(
                    ["npx", "-y", "@anthropic-ai/claude-code", "--version"],
                    capture_output=True, text=True, timeout=30,
                    shell=_SHELL,
                )
                if result.returncode == 0:
                    self._cmd = ["npx", "-y", "@anthropic-ai/claude-code"]
                    return self._cmd
            except Exception:
                pass

        return None
