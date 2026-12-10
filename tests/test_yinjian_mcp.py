"""Offline deterministic tests for yinjian-scholarly-mcp."""

from __future__ import annotations

import http.server
import io
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest

from yinjian_mcp import __version__
from yinjian_mcp.bibtex import audit_local_bibliography, extract_latex_cite_keys, parse_bibtex
from yinjian_mcp.cli import main as cli_main
from yinjian_mcp.client import YinJianMcpClient, YinJianMcpError
from yinjian_mcp.stdio_server import serve_stdio


SAMPLE_BIB = r"""
@string{neurips = "Advances in Neural Information Processing Systems"}

@article{vaswani2017attention,
  title = {Attention Is {All} You Need},
  author = {Vaswani, Ashish and Shazeer, Noam and Parmar, Niki},
  journal = neurips,
  year = {2017},
  pages = {5998--6008},
  doi = {10.48550/arXiv.1706.03762}
}

@article{zotero_no_pages,
  title = "Deep Medical Auditing with Real Quotes",
  author = "Li, Ming and Zhang, Wei",
  journal = {Journal of Medical AI},
  year = 2024
}

@article{fake_llm_ref,
  title = {Hallucinated Clinical Trial},
  author = {Smith, John},
  year = {2025},
  doi = {10.0000/placeholder}
}

@article{vaswani2017attention,
  title = {Duplicate Key Entry},
  author = {Doe, Jane},
  year = {2020},
  doi = {10.1000/dup}
}
"""

SAMPLE_TEX = r"""
\section{Introduction}
Transformers changed sequence modeling \cite{vaswani2017attention, missing_key_2026}.
% \cite{commented_out_should_be_ignored}
We also check single author style \parencite[p.~12]{fake_llm_ref}.
"""


class BibtexAuditTests(unittest.TestCase):
    def test_parse_handles_nested_braces_and_string_macros(self) -> None:
        entries = parse_bibtex(SAMPLE_BIB)
        self.assertEqual(len(entries), 4)
        self.assertEqual(entries[0].cite_key, "vaswani2017attention")
        self.assertEqual(entries[0].fields["title"], "Attention Is {All} You Need")
        self.assertEqual(entries[0].first_author(), "Vaswani")
        self.assertEqual(entries[0].year_int(), 2017)

    def test_extract_latex_cite_keys_ignores_comments(self) -> None:
        keys = extract_latex_cite_keys(SAMPLE_TEX)
        self.assertEqual(keys, ["vaswani2017attention", "missing_key_2026", "fake_llm_ref"])

    def test_audit_detects_duplicates_missing_fields_placeholders_and_tex_mismatch(self) -> None:
        report = audit_local_bibliography(SAMPLE_BIB, tex_text=SAMPLE_TEX)
        codes = {issue.code for issue in report.issues}
        self.assertIn("DUPLICATE_CITE_KEY", codes)
        self.assertIn("MISSING_PAGES", codes)
        self.assertIn("MISSING_IDENTIFIER", codes)
        self.assertIn("PLACEHOLDER_DETECTED", codes)
        self.assertIn("UNDEFINED_TEX_CITE_KEY", codes)
        self.assertIn("UNCITED_BIB_ENTRY", codes)
        self.assertEqual(report.undefined_in_bib, ["missing_key_2026"])
        self.assertEqual(report.unused_in_tex, ["zotero_no_pages"])


class _MockMcpHandler(http.server.BaseHTTPRequestHandler):
    recorded_headers: dict = {}
    recorded_payloads: list = []

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        _MockMcpHandler.recorded_headers = {k.lower(): v for k, v in self.headers.items()}
        _MockMcpHandler.recorded_payloads.append(body)

        method = body.get("method")
        rpc_id = body.get("id")
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "serverInfo": {"name": "yinjian-scholarly-mcp", "version": "1.0.0"},
                },
            }
            status = 200
        elif method == "tools/list":
            resp = {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {"tools": [{"name": "verify_citation", "description": "mock", "inputSchema": {"type": "object"}}]},
            }
            status = 200
        elif method == "tools/call":
            tool_name = body.get("params", {}).get("name")
            if tool_name == "verify_citation" and not self.headers.get("x-citepreflight-cdk"):
                status = 401
                resp = {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {"code": -32001, "message": "Auth required", "data": {"code": "AUTH_REQUIRED"}},
                }
            else:
                status = 200
                resp = {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps({"status": "VERIFIED"})}],
                        "structuredContent": {"status": "VERIFIED", "tool": tool_name},
                    },
                }
        else:
            status = 200
            resp = {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": "Method not found"}}

        raw = json.dumps(resp).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class ClientAndStdioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockMcpHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def test_rejects_non_https_remote_endpoint(self) -> None:
        with self.assertRaises(ValueError):
            YinJianMcpClient("http://example.com/api/mcp")

    def test_client_sends_cdk_and_bearer_headers_and_handles_401(self) -> None:
        unauth = YinJianMcpClient(f"http://127.0.0.1:{self.port}/api/mcp")
        with self.assertRaises(YinJianMcpError) as ctx:
            unauth.verify_citation(title="Paper", doi="10.1000/1")
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.error_code, "AUTH_REQUIRED")

        authed = YinJianMcpClient(
            f"http://127.0.0.1:{self.port}/api/mcp",
            session_token="yjs_demo_token",
            cdk="YJ-TEST-CDK",
        )
        res = authed.verify_citation(title="Paper", doi="10.1000/1")
        self.assertEqual(res["structuredContent"]["status"], "VERIFIED")
        self.assertEqual(_MockMcpHandler.recorded_headers.get("authorization"), "Bearer yjs_demo_token")
        self.assertEqual(_MockMcpHandler.recorded_headers.get("x-citepreflight-cdk"), "YJ-TEST-CDK")

    def test_stdio_bridge_jsonl_and_lsp_framing(self) -> None:
        client = YinJianMcpClient(f"http://127.0.0.1:{self.port}/api/mcp", cdk="YJ-TEST-CDK")
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "audit_bibtex_text", "arguments": {"bibtex": SAMPLE_BIB}},
            },
        ]
        in_buf = io.BytesIO("\n".join(json.dumps(r) for r in requests).encode("utf-8") + b"\n")
        out_buf = io.BytesIO()
        rc = serve_stdio(client, in_stream=in_buf, out_stream=out_buf)
        self.assertEqual(rc, 0)

        out_lines = [json.loads(line) for line in out_buf.getvalue().decode("utf-8").splitlines() if line.strip()]
        self.assertEqual([msg["id"] for msg in out_lines], [1, 2, 3])
        tool_names = [t["name"] for t in out_lines[1]["result"]["tools"]]
        self.assertEqual(tool_names, ["audit_bibtex_text", "verify_citation"])
        self.assertEqual(out_lines[2]["result"]["structuredContent"]["entry_count"], 4)

        # Also test LSP Content-Length framing
        ping_body = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}).encode("utf-8")
        lsp_in = io.BytesIO(f"Content-Length: {len(ping_body)}\r\n\r\n".encode("ascii") + ping_body)
        lsp_out = io.BytesIO()
        serve_stdio(client, in_stream=lsp_in, out_stream=lsp_out)
        raw_lsp = lsp_out.getvalue().decode("utf-8")
        self.assertTrue(raw_lsp.startswith("Content-Length: "))
        self.assertIn('"id": 9', raw_lsp)

    def test_cli_audit_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bib_file = Path(tmp) / "refs.bib"
            tex_file = Path(tmp) / "main.tex"
            bib_file.write_text(SAMPLE_BIB, encoding="utf-8")
            tex_file.write_text(SAMPLE_TEX, encoding="utf-8")
            stdout_orig = io.StringIO()
            old_stdout = __import__("sys").stdout
            try:
                __import__("sys").stdout = stdout_orig
                code = cli_main(["audit", "--bib", str(bib_file), "--tex", str(tex_file), "--strict", "--json"])
            finally:
                __import__("sys").stdout = old_stdout
            self.assertEqual(code, 2)
            parsed = json.loads(stdout_orig.getvalue())
            self.assertGreater(parsed["error_count"], 0)
            self.assertEqual(parsed["undefined_in_bib"], ["missing_key_2026"])


class MetadataConsistencyTests(unittest.TestCase):
    def test_mcp_registry_metadata_matches_package_version_and_readme(self) -> None:
        root = Path(__file__).resolve().parent.parent
        pyproject_text = (root / "pyproject.toml").read_text(encoding="utf-8")
        version_match = re.search(r'(?m)^version\s*=\s*"([^"]+)"\s*$', pyproject_text)
        self.assertIsNotNone(version_match)
        assert version_match is not None
        self.assertEqual(version_match.group(1), __version__)

        server = json.loads((root / "server.json").read_text(encoding="utf-8"))
        self.assertEqual(server["version"], __version__)
        self.assertEqual(server["name"], "io.github.youngbin1983/yinjian-scholarly-mcp")
        self.assertLessEqual(len(server["title"]), 100)
        self.assertLessEqual(len(server["description"]), 100)
        self.assertEqual(server["packages"][0]["registryType"], "pypi")
        self.assertEqual(server["packages"][0]["identifier"], "yinjian-scholarly-mcp")
        self.assertEqual(server["packages"][0]["version"], __version__)
        self.assertEqual(server["remotes"][0]["type"], "streamable-http")
        self.assertEqual(server["remotes"][0]["url"], "https://www.yinjiansci.com/api/mcp")

        readme_text = (root / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"mcp-name: {server['name']}", readme_text)


if __name__ == "__main__":
    unittest.main()
