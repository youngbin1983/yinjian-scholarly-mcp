"""Stdio MCP server exposing local BibTeX auditing and YinJian scholarly tools."""

from __future__ import annotations

import json
import sys
from typing import Any, BinaryIO, Dict, Optional, Tuple

from . import __version__
from .bibtex import audit_local_bibliography
from .client import YinJianMcpClient, YinJianMcpError


LOCAL_AUDIT_TOOL_SPEC: Dict[str, Any] = {
    "name": "audit_bibtex_text",
    "description": (
        "Run deterministic offline BibTeX and optional LaTeX \\cite{} preflight audit "
        "(duplicate keys, missing DOI/pages/year/author, LLM placeholders, undefined [?] keys). "
        "Runs 100% locally with zero network calls or quota consumption."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "bibtex": {"type": "string", "description": "Raw .bib file contents"},
            "latex": {
                "type": "string",
                "description": "Optional .tex source to check for undefined or uncited keys",
            },
        },
        "required": ["bibtex"],
    },
}


def _jsonrpc_result(rpc_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


def _jsonrpc_error(rpc_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": code, "message": message}}


def _read_message(stream: BinaryIO) -> Tuple[Optional[Dict[str, Any]], str]:
    """Read either a Content-Length framed payload or newline-delimited JSON."""
    while True:
        first_line = stream.readline()
        if not first_line:
            return None, "jsonl"
        stripped = first_line.strip()
        if not stripped:
            continue

        lower = stripped.lower()
        if lower.startswith(b"content-length:"):
            try:
                content_length = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                return {"_parse_error": "Invalid Content-Length header"}, "lsp"
            while True:
                hdr_line = stream.readline()
                if not hdr_line or hdr_line in (b"\r\n", b"\n"):
                    break
            payload_bytes = stream.read(content_length)
            try:
                return json.loads(payload_bytes.decode("utf-8")), "lsp"
            except Exception as exc:  # noqa: BLE001
                return {"_parse_error": f"Invalid JSON payload: {exc}"}, "lsp"

        try:
            return json.loads(stripped.decode("utf-8")), "jsonl"
        except Exception as exc:  # noqa: BLE001
            return {"_parse_error": f"Invalid JSON line: {exc}"}, "jsonl"


def _write_message(stream: BinaryIO, payload: Dict[str, Any], framing: str) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header + encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


class StdioMcpDispatcher:
    """Routes incoming MCP JSON-RPC requests to local audit tools or YinJian API."""

    def __init__(self, client: YinJianMcpClient) -> None:
        self.client = client

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if "_parse_error" in req:
            return _jsonrpc_error(None, -32700, str(req["_parse_error"]))

        rpc_id = req.get("id")
        method = str(req.get("method") or "")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}

        # Notifications do not carry an id and must not receive a JSON-RPC response.
        if rpc_id is None and method.startswith("notifications/"):
            return None

        if method == "initialize":
            protocol_version = str(params.get("protocolVersion") or "2025-03-26")
            return _jsonrpc_result(
                rpc_id,
                {
                    "protocolVersion": protocol_version,
                    "serverInfo": {
                        "name": "yinjian-scholarly-mcp",
                        "version": __version__,
                        "title": "YinJian Scholarly Citation Verification & BibTeX MCP Bridge",
                    },
                    "capabilities": {"tools": {"listChanged": False}},
                },
            )

        if method == "ping":
            return _jsonrpc_result(rpc_id, {})

        if method == "tools/list":
            tools = [LOCAL_AUDIT_TOOL_SPEC]
            try:
                remote = self.client.tools_list()
                remote_tools = remote.get("tools")
                if isinstance(remote_tools, list):
                    tools.extend(remote_tools)
            except YinJianMcpError:
                # Fall back cleanly when offline so local audit_bibtex_text remains usable.
                pass
            return _jsonrpc_result(rpc_id, {"tools": tools})

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}

            if tool_name == "audit_bibtex_text":
                bib_text = str(tool_args.get("bibtex") or "")
                tex_text = (
                    str(tool_args["latex"]) if tool_args.get("latex") is not None else None
                )
                if not bib_text.strip():
                    return _jsonrpc_result(
                        rpc_id,
                        {
                            "isError": True,
                            "content": [{"type": "text", "text": "Parameter 'bibtex' is required."}],
                        },
                    )
                report = audit_local_bibliography(bib_text, tex_text=tex_text).to_dict()
                return _jsonrpc_result(
                    rpc_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(report, ensure_ascii=False, indent=2)}],
                        "structuredContent": report,
                    },
                )

            try:
                result = self.client.call_tool(tool_name, tool_args)
                return _jsonrpc_result(rpc_id, result)
            except YinJianMcpError as exc:
                hint = ""
                if exc.status_code in (401, 402) or exc.code in (-32001, -32002):
                    hint = (
                        " (Configure YINJIAN_SESSION_TOKEN or YINJIAN_CDK from "
                        "https://www.yinjiansci.com/ to run additional remote checks.)"
                    )
                return _jsonrpc_result(
                    rpc_id,
                    {
                        "isError": True,
                        "content": [{"type": "text", "text": f"{exc.message}{hint}"}],
                    },
                )

        if rpc_id is None:
            return None
        return _jsonrpc_error(rpc_id, -32601, f"Method not found: {method}")


def serve_stdio(
    client: Optional[YinJianMcpClient] = None,
    *,
    in_stream: Optional[BinaryIO] = None,
    out_stream: Optional[BinaryIO] = None,
) -> int:
    """Serve JSON-RPC MCP requests over standard input/output."""
    inp = in_stream if in_stream is not None else sys.stdin.buffer
    out = out_stream if out_stream is not None else sys.stdout.buffer
    dispatcher = StdioMcpDispatcher(client or YinJianMcpClient())

    while True:
        req, framing = _read_message(inp)
        if req is None:
            return 0
        resp = dispatcher.handle_request(req)
        if resp is not None:
            _write_message(out, resp, framing)
