from __future__ import annotations

import logging

import sounddevice as sd

logger = logging.getLogger(__name__)


class DeviceManager:
    SAMPLE_RATE = 16_000
    CHANNELS = 1

    def list_input_devices(self) -> list[dict]:
        devices = sd.query_devices()
        return [
            {"index": i, "name": d["name"], "max_input_channels": d["max_input_channels"]}
            for i, d in enumerate(devices)
            if d["max_input_channels"] > 0
        ]

    def get_default_input(self) -> int:
        info = sd.query_devices(kind="input")
        return int(info["index"])

    def get_device_info(self, index: int) -> dict:
        info = sd.query_devices(index)
        return {
            "index": index,
            "name": info["name"],
            "max_input_channels": info["max_input_channels"],
            "default_samplerate": info["default_samplerate"],
        }

    def validate_device(self, index: int | None = None) -> bool:
        try:
            sd.check_input_settings(
                device=index,
                samplerate=self.SAMPLE_RATE,
                channels=self.CHANNELS,
                dtype="float32",
            )
            return True
        except Exception as exc:
            logger.warning("Device %s failed validation: %s", index, exc)
            return False
