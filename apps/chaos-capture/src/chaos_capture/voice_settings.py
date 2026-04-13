from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from chaos_capture.hotkeys import normalize_hotkey


@dataclass(slots=True)
class VoiceSettings:
    hotkey: str = field(default_factory=lambda: os.getenv("CHAOS_VOICE_HOTKEY", "ctrl+shift+v"))
    model_size: str = field(default_factory=lambda: os.getenv("CHAOS_VOICE_MODEL", "base.en"))
    compute_type: str = field(default_factory=lambda: os.getenv("CHAOS_VOICE_COMPUTE", "int8"))
    device: str = field(default_factory=lambda: os.getenv("CHAOS_VOICE_DEVICE", "cpu"))
    sample_rate: int = 16_000
    capture_api_url: str = field(default_factory=lambda: os.getenv("CHAOS_CAPTURE_URL", "http://127.0.0.1:8765"))
    save_audio: bool = True

    def __post_init__(self) -> None:
        self.hotkey = normalize_hotkey(self.hotkey, "ctrl+shift+v")

    @property
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[4]

    @property
    def audio_dir(self) -> Path:
        env = os.getenv("CHAOS_AUDIO_DIR")
        return Path(env) if env else self.repo_root / "data" / "dev" / "audio"
