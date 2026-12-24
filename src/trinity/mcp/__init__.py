"""MCP (Model Context Protocol) layer for Trinity."""

from trinity.mcp.client import MCPClient
from trinity.mcp.protocol import MCPError, MCPNotification, MCPRequest, MCPResponse
from trinity.mcp.server import MCPServer
from trinity.mcp.transport import (
    InProcessTransport,
    MCPTransport,
    SSETransport,
    StdioTransport,
    StreamableHTTPTransport,
)

__all__ = [
    "MCPClient",
    "MCPError",
    "MCPNotification",
    "MCPRequest",
    "MCPResponse",
    "MCPServer",
    "MCPTransport",
    "InProcessTransport",
    "SSETransport",
    "StdioTransport",
    "StreamableHTTPTransport",
]
