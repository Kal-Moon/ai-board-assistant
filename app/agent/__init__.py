"""Agent package connecting Gemini Function Calling with the board MCP server."""

from app.agent.classifier import classify_request, extract_post_id_hint
from app.agent.logging import get_agent_log_path, log_agent_run, read_agent_logs
from app.agent.mcp_client import (
    InProcessMcpToolExecutor,
    McpToolExecutor,
    StdioMcpToolExecutor,
)
from app.agent.runner import (
    AgentModelClient,
    GeminiModelClient,
    ModelFunctionCall,
    ModelTurn,
    run_agent,
    set_executor_factory,
)
from app.agent.types import (
    AgentConfigError,
    AgentContext,
    AgentRuntimeError,
    REQUEST_TYPE_LABELS,
    RequestType,
    VALID_REQUEST_TYPES,
)

__all__ = [
    "AgentConfigError",
    "AgentContext",
    "AgentModelClient",
    "AgentRuntimeError",
    "GeminiModelClient",
    "InProcessMcpToolExecutor",
    "McpToolExecutor",
    "ModelFunctionCall",
    "ModelTurn",
    "REQUEST_TYPE_LABELS",
    "RequestType",
    "StdioMcpToolExecutor",
    "VALID_REQUEST_TYPES",
    "classify_request",
    "extract_post_id_hint",
    "get_agent_log_path",
    "log_agent_run",
    "read_agent_logs",
    "run_agent",
    "set_executor_factory",
]
