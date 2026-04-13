from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class Settings:
    host: str = os.getenv("CHAOS_BRAIN_HOST", "0.0.0.0")
    port: int = int(os.getenv("CHAOS_BRAIN_PORT", "8766"))
    mempalace_enabled: bool = os.getenv("CHAOS_MEMPALACE_ENABLED", "true").lower() not in {"0", "false", "no"}
    mempalace_cmd: str = os.getenv("CHAOS_MEMPALACE_CMD", "mempalace")

    # AI provider priority (comma-separated, first available wins)
    provider_priority: list[str] = field(
        default_factory=lambda: os.getenv(
            "CHAOS_AI_PROVIDERS", "chatgpt-claw,openai-api,local-llm,claude-cli,heuristic"
        ).split(",")
    )

    # Local LLM (Ollama)
    local_llm_url: str = os.getenv("CHAOS_LOCAL_LLM_URL", "http://localhost:11434")
    local_llm_model: str = os.getenv("CHAOS_LOCAL_MODEL", "llama3.2:3b-instruct-q4_K_M")

    # ChatGPT Claw
    chatgpt_model: str = os.getenv("CHAOS_CHATGPT_MODEL", "auto")

    @property
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[4]

    @property
    def chatgpt_token_path(self) -> Path:
        return self.repo_root / "data" / "dev" / ".chatgpt_session"

    @property
    def _config_path(self) -> Path:
        return self.repo_root / "data" / "dev" / ".brain_settings.json"

    @property
    def data_dir(self) -> Path:
        return self.repo_root / "data" / "dev"

    @property
    def chaos_db_path(self) -> Path:
        return self.data_dir / "chaos.db"

    @property
    def review_dir(self) -> Path:
        return self.data_dir / "reviews"

    @property
    def mempalace_root(self) -> Path:
        return self.data_dir / "mempalace"

    @property
    def mempalace_palace_dir(self) -> Path:
        return self.mempalace_root / "palace"

    @property
    def mempalace_materialized_dir(self) -> Path:
        return self.mempalace_root / "materialized"

    @property
    def mempalace_state_path(self) -> Path:
        return self.mempalace_root / "state.json"

    def load_persisted(self) -> None:
        """Overlay any previously saved settings on top of env defaults."""
        if not self._config_path.exists():
            return
        try:
            data = json.loads(self._config_path.read_text())
            if "provider_priority" in data:
                self.provider_priority = data["provider_priority"]
            if "local_llm_model" in data:
                self.local_llm_model = data["local_llm_model"]
            if "local_llm_url" in data:
                self.local_llm_url = data["local_llm_url"]
        except Exception:
            pass  # corrupt file — fall back to defaults

    def save(self) -> None:
        """Persist mutable settings to disk."""
        self._config_path.parent.mkdir(parents=True, exist_ok=True)
        self._config_path.write_text(json.dumps({
            "provider_priority": self.provider_priority,
            "local_llm_model": self.local_llm_model,
            "local_llm_url": self.local_llm_url,
        }, indent=2))
