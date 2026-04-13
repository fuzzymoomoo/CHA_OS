from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from chaos_capture.hotkeys import normalize_hotkey


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(slots=True)
class ListenSettings:
    hotkey: str = field(default_factory=lambda: os.getenv("CHAOS_LISTEN_HOTKEY", "ctrl+shift+z"))
    model_size: str = field(default_factory=lambda: os.getenv("CHAOS_LISTEN_MODEL", "base.en"))
    compute_type: str = field(default_factory=lambda: os.getenv("CHAOS_LISTEN_COMPUTE", "int8"))
    device: str = field(default_factory=lambda: os.getenv("CHAOS_LISTEN_DEVICE", "cpu"))
    sample_rate: int = field(default_factory=lambda: _env_int("CHAOS_LISTEN_SAMPLE_RATE", 16_000))
    capture_api_url: str = field(default_factory=lambda: os.getenv("CHAOS_CAPTURE_URL", "http://127.0.0.1:8765"))
    save_audio: bool = field(default_factory=lambda: _env_bool("CHAOS_LISTEN_SAVE_AUDIO", True))
    speech_start_debounce_ms: int = field(default_factory=lambda: _env_int("CHAOS_LISTEN_SPEECH_START_DEBOUNCE_MS", 300))
    silence_close_window_ms: int = field(default_factory=lambda: _env_int("CHAOS_LISTEN_SILENCE_CLOSE_MS", 900))
    discard_chunk_shorter_than_ms: int = field(default_factory=lambda: _env_int("CHAOS_LISTEN_MIN_CHUNK_MS", 350))
    calibration_window_ms: int = field(default_factory=lambda: _env_int("CHAOS_LISTEN_CALIBRATION_MS", 600))
    rms_threshold_multiplier: float = field(default_factory=lambda: _env_float("CHAOS_LISTEN_RMS_THRESHOLD_MULTIPLIER", 2.6))
    min_open_threshold: float = field(default_factory=lambda: _env_float("CHAOS_LISTEN_MIN_OPEN_THRESHOLD", 0.012))

    def __post_init__(self) -> None:
        self.hotkey = normalize_hotkey(self.hotkey, "ctrl+shift+z")

    @property
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[4]

    @property
    def audio_dir(self) -> Path:
        env = os.getenv("CHAOS_LISTEN_AUDIO_DIR")
        return Path(env) if env else self.repo_root / "data" / "dev" / "audio" / "listen"

    @property
    def recovery_dir(self) -> Path:
        env = os.getenv("CHAOS_LISTEN_RECOVERY_DIR")
        return Path(env) if env else self.repo_root / "data" / "dev" / "recovery"
