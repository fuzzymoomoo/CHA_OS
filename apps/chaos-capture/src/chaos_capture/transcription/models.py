from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class TranscriptionModelInfo:
    model_size: str = "base.en"
    compute_type: str = "int8"
    device: str = "cpu"
