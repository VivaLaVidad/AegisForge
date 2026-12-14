"""JSON-RPC 2.0 MCP Server (HTTP endpoint dispatcher + stdio CLI entrypoint)."""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.mcp.registry import MCPPermissionDenied, UE5MCPToolRegistry


class JSONRPCMCPHandler:
    """Handles standard MCP methods: initialize, ping, tools/list, tools/call."""

    PROTOCOL_VERSION = "2025-03-26"
    SERVER_INFO = {"name": "aegisforge-ue5-mcp", "version": "2.0.0"}

    def __init__(self, registry: UE5MCPToolRegistry) -> None:
        self._registry = registry

    async def handle_request(
        self,
        *,
        payload: dict[str, Any],
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        req_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}

        if payload.get("jsonrpc") != "2.0" or not isinstance(method, str):
            return self._error(req_id, -32600, "Invalid JSON-RPC 2.0 request")

        if method == "initialize":
            return self._ok(
                req_id,
                {
                    "protocolVersion": self.PROTOCOL_VERSION,
                    "serverInfo": self.SERVER_INFO,
                    "capabilities": {"tools": {"listChanged": False}},
                },
            )
        if method == "ping":
            return self._ok(req_id, {"pong": True})
        if method == "tools/list":
            return self._ok(req_id, {"tools": self._registry.list_tools()})
        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            if not isinstance(tool_name, str) or not isinstance(arguments, dict):
                return self._error(req_id, -32602, "tools/call requires 'name' and 'arguments'")
            try:
                outcome = await self._registry.call_tool(
                    user=user,
                    tool_name=tool_name,
                    arguments=arguments,
                )
                return self._ok(
                    req_id,
                    {
                        "content": [
                            {"type": "text", "text": json.dumps(outcome, ensure_ascii=False)}
                        ],
                        "structuredContent": outcome,
                        "isError": False,
                    },
                )
            except MCPPermissionDenied as exc:
                return self._error(req_id, -32003, str(exc))
            except Exception as exc:
                return self._error(req_id, -32000, str(exc))

        return self._error(req_id, -32601, f"Method not found: {method}")

    @staticmethod
    def _ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


async def _run_stdio_loop() -> None:
    """Stdio transport allowing direct attachment from Cursor IDE / Claude Desktop."""
    from apps.forge_backend.core.config import get_settings
    from apps.forge_backend.core.database import DatabaseManager
    from apps.forge_backend.mcp.ue5_adapter import MockUE5Adapter
    from apps.forge_backend.schemas.datatables import DataTableBundle

    settings = get_settings()
    db = DatabaseManager("sqlite+aiosqlite:///:memory:")
    await db.init_schema()
    bundle = DataTableBundle.load_from_file(settings.seed_bundle_path)
    registry = UE5MCPToolRegistry(
        adapter=MockUE5Adapter(bundle),
        session_factory=db.session_factory,
        sandbox_mode=True,
    )
    handler = JSONRPCMCPHandler(registry)
    local_user = AuthenticatedUser(
        user_id="stdio-local-admin",
        tenant_id="default",
        username="local_ide",
        role=Role.ADMIN,
    )
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        resp = await handler.handle_request(payload=req, user=local_user)
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    await db.dispose()


if __name__ == "__main__":
    if "--stdio" in sys.argv:
        asyncio.run(_run_stdio_loop())
