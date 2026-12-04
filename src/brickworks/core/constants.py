import os
from enum import StrEnum
from pathlib import Path

BASE_DIR = Path(os.getenv("BRICKWORKS_BASE_DIR", Path.cwd()))
CORE_DIR = Path(__file__).resolve().parent


class CoreSignals(StrEnum):
    TIME_CHANGED = "time_changed"
    USER_CREATED = "user_created"
