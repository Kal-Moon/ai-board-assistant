"""MCP server package for AI Board Assistant."""

from app.mcp.client import BoardApiClient, BoardApiError
from app.mcp.server import mcp

__all__ = ["BoardApiClient", "BoardApiError", "mcp"]
