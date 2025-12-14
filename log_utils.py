import json
import time
from pathlib import Path
from typing import Any, Optional

from config import LOG_MAX_BYTES


def _rotate(path: Path, max_bytes: int) -> None:
    try:
        if not path.exists() or path.stat().st_size < max_bytes:
            return
    except Exception:
        return
    timestamp = int(time.time())
    rotated = path.with_name(f"{path.stem}-{timestamp}{path.suffix}")
    try:
        path.replace(rotated)
    except Exception:
        return


def append_jsonl(path: str | Path, payload: Any, max_bytes: Optional[int] = None) -> None:
    path_obj = Path(path)
    try:
        path_obj.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        return
    limit = max_bytes if max_bytes is not None else LOG_MAX_BYTES
    if limit and limit > 0:
        _rotate(path_obj, limit)
    try:
        with path_obj.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload) + "\n")
    except Exception:
        return
