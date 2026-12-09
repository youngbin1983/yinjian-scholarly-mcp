"""HTTP JSON-RPC client for YinJian's /api/mcp endpoint (stdlib only)."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

from . import __version__


DEFAULT_MCP_ENDPOINT = "https://www.yinjiansci.com/api/mcp"
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class YinJianMcpError(RuntimeError):
    """Structured error returned by YinJian MCP endpoint or transport layer."""

    def __init__(
        self,
        message: str,
        *,
        code: int = -32000,
        status_code: int = 0,
        error_code: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.error_code = error_code


def _validate_endpoint(endpoint: str) -> str:
    parsed = urllib_parse.urlparse(endpoint.strip())
    if parsed.scheme == "https" and parsed.netloc:
        return endpoint.strip()
    if parsed.scheme == "http" and (parsed.hostname or "").lower() in LOCAL_HOSTS:
        return endpoint.strip()
    raise ValueError(
        f"Refusing insecure MCP endpoint '{endpoint}': use HTTPS or loopback HTTP only."
    )


class YinJianMcpClient:
    """Thin JSON-RPC 2.0 client targeting YinJian's /api/mcp endpoint."""

    def __init__(
        self,
        endpoint: Optional[str] = None,
        *,
        session_token: Optional[str] = None,
        cdk: Optional[str] = None,
        timeout: float = 30.0,
    ) -> None:
        raw_endpoint = endpoint or os.environ.get("YINJIAN_MCP_URL") or DEFAULT_MCP_ENDPOINT
        self.endpoint = _validate_endpoint(raw_endpoint)
        self.session_token = (
            session_token
            if session_token is not None
            else os.environ.get("YINJIAN_SESSION_TOKEN", "")
        ).strip()
        self.cdk = (cdk if cdk is not None else os.environ.get("YINJIAN_CDK", "")).strip()
        self.timeout = float(timeout)
        self._req_counter = 0

    def rpc(
        self,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        *,
        rpc_id: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Send one JSON-RPC 2.0 request and return the parsed JSON envelope."""
        if rpc_id is None:
            self._req_counter += 1
            rpc_id = self._req_counter

        body_bytes = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "method": method,
                "params": params if params is not None else {},
            }
        ).encode("utf-8")

        headers: Dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"yinjian-scholarly-mcp/{__version__}",
        }
        if self.session_token:
            headers["Authorization"] = f"Bearer {self.session_token}"
        if self.cdk:
            headers["x-citepreflight-cdk"] = self.cdk

        req = urllib_request.Request(
            self.endpoint,
            data=body_bytes,
            headers=headers,
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=self.timeout) as resp:
                status_code = resp.status
                raw_body = resp.read().decode("utf-8", errors="replace")
        except urllib_error.HTTPError as exc:
            status_code = exc.code
            raw_body = exc.read().decode("utf-8", errors="replace")
            try:
                parsed_err = json.loads(raw_body)
            except json.JSONDecodeError:
                raise YinJianMcpError(
                    f"HTTP {status_code} from {self.endpoint}: {raw_body[:300]}",
                    status_code=status_code,
                ) from exc
            err_obj = parsed_err.get("error") or {}
            raise YinJianMcpError(
                str(err_obj.get("message") or parsed_err.get("error") or f"HTTP {status_code}"),
                code=int(err_obj.get("code", -32000)),
                status_code=status_code,
                error_code=(err_obj.get("data") or {}).get("code")
                if isinstance(err_obj.get("data"), dict)
                else None,
            ) from exc
        except urllib_error.URLError as exc:
            raise YinJianMcpError(
                f"Failed to connect to {self.endpoint}: {exc.reason}"
            ) from exc

        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise YinJianMcpError(
                f"Invalid JSON from {self.endpoint}: {raw_body[:200]}",
                status_code=status_code,
            ) from exc

        if isinstance(parsed, dict) and parsed.get("error"):
            err_obj = parsed["error"]
            raise YinJianMcpError(
                str(err_obj.get("message") or "Unknown MCP error"),
                code=int(err_obj.get("code", -32000)),
                status_code=status_code,
                error_code=(err_obj.get("data") or {}).get("code")
                if isinstance(err_obj.get("data"), dict)
                else None,
            )
        return parsed

    def initialize(self, protocol_version: str = "2025-03-26") -> Dict[str, Any]:
        return self.rpc("initialize", {"protocolVersion": protocol_version}).get("result", {})

    def tools_list(self) -> Dict[str, Any]:
        return self.rpc("tools/list", {}).get("result", {})

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return self.rpc("tools/call", {"name": name, "arguments": arguments}).get("result", {})

    def verify_citation(
        self,
        *,
        title: str = "",
        doi: str = "",
        first_author: str = "",
        year: Optional[int] = None,
    ) -> Dict[str, Any]:
        args: Dict[str, Any] = {}
        if doi:
            args["doi"] = doi
        if title:
            args["title"] = title
        if first_author:
            args["firstAuthor"] = first_author
        if year is not None:
            args["year"] = int(year)
        return self.call_tool("verify_citation", args)

    def search_papers(self, query: str, *, limit: int = 6) -> Dict[str, Any]:
        return self.call_tool("search_papers", {"query": query, "limit": int(limit)})

    def get_citation_report(self, paper_id_or_doi: str) -> Dict[str, Any]:
        return self.call_tool("get_citation_report", {"paperIdOrDoi": paper_id_or_doi})

    def source_finder(self, claim: str) -> Dict[str, Any]:
        return self.call_tool("source_finder", {"claim": claim})
