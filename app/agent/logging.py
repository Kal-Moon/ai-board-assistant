"""JSONL execution log storage for Agent runs."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_AGENT_LOG_PATH = PROJECT_ROOT / "logs" / "agent_runs.jsonl"


def get_agent_log_path() -> Path:
    raw = os.getenv("AGENT_LOG_PATH", "").strip()
    if not raw:
        return DEFAULT_AGENT_LOG_PATH
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


def log_agent_run(
    entry: dict[str, Any],
    *,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Append an Agent execution trace entry to the JSONL log file."""
    target = log_path or get_agent_log_path()
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **entry,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_agent_logs(
    *,
    limit: int = 50,
    log_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Read the most recent Agent execution logs from the JSONL file."""
    target = log_path or get_agent_log_path()
    if not target.exists():
        return []
    entries: list[dict[str, Any]] = []
    with target.open("r", encoding="utf-8") as fp:
        for line in fp:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                entries.append(parsed)
    return entries[-limit:] if limit > 0 else entries
