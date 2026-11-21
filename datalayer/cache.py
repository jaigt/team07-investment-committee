"""Date-aware cache paths shared by live and offline data calls."""
import os
from datetime import date
from pathlib import Path


def as_of():
    value = os.getenv("EVALUATION_AS_OF")
    return date.fromisoformat(value) if value else date.today()


def cache_path(directory, name, extension):
    if Path(name).name != name or any(char in name for char in "\\/:"):
        raise ValueError("Invalid cache name")
    root = os.getenv("EVALUATION_CACHE")
    path = Path(root or directory) / f"{name}_{as_of():%Y%m%d}.{extension}"
    if not path.is_file():
        if root and os.getenv("EVALUATION_CAPTURE") != "1":
            raise FileNotFoundError(f"Snapshot is missing {path.name}")
        path.parent.mkdir(parents=True, exist_ok=True)
    return path
