from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(slots=True)
class Settings:
    host: str = os.getenv("CHAOS_CAPTURE_HOST", "0.0.0.0")
    port: int = int(os.getenv("CHAOS_CAPTURE_PORT", "8765"))

    @property
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[4]

    @property
    def data_dir(self) -> Path:
        env = os.getenv("CHAOS_DATA_DIR")
        return Path(env) if env else self.repo_root / "data" / "dev"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "chaos.db"
