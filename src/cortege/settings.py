"""What the service is told when it is started."""

from dataclasses import dataclass
from datetime import time
from pathlib import Path

from . import catalog


@dataclass(frozen=True)
class Settings:
    library: Path
    data: Path
    cache: Path
    scan_at: time | None = None  # local time of the daily scan
    scan_on_start: bool = True
    jobs: int = 4

    @property
    def database(self) -> Path:
        return self.data / catalog.NAME
