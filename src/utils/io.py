from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path


def new_run_dir(base_dir: Path, *, symbol: str, interval: str, strategy_name: str) -> Path:
    ts = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
    run_dir = base_dir / symbol / interval / strategy_name / ts
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


