"""JSONL call logging utilities for MCP tools (never writes to stdout)."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Literal

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_MCP_LOG_PATH = PROJECT_ROOT / "logs" / "mcp_calls.jsonl"


def get_mcp_log_path() -> Path:
    raw = os.getenv("MCP_LOG_PATH", "").strip()
    if not raw:
        return DEFAULT_MCP_LOG_PATH
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


def log_mcp_tool_call(
    *,
    tool_name: str,
    arguments: dict[str, Any],
    status: Literal["ok", "error"],
    duration_ms: float,
    result_summary: str | None = None,
    error: str | None = None,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Append a single MCP tool execution entry to the JSONL log file."""
    target = log_path or get_mcp_log_path()
    entry: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool_name": tool_name,
        "arguments": arguments,
        "status": status,
        "duration_ms": round(duration_ms, 2),
        "result_summary": result_summary,
        "error": error,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_mcp_tool_logs(
    *,
    limit: int = 50,
    log_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Read the most recent MCP tool call entries from the JSONL log file."""
    target = log_path or get_mcp_log_path()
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
