"""Command-line entrypoint for yinjian-citecheck and yinjian-mcp."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import List, Optional

from . import __version__
from .bibtex import audit_local_bibliography
from .client import DEFAULT_MCP_ENDPOINT, YinJianMcpClient, YinJianMcpError
from .stdio_server import LOCAL_AUDIT_TOOL_SPEC, serve_stdio


def _build_client(args: argparse.Namespace) -> YinJianMcpClient:
    return YinJianMcpClient(
        endpoint=getattr(args, "endpoint", None),
        session_token=getattr(args, "token", None),
        cdk=getattr(args, "cdk", None),
        timeout=getattr(args, "timeout", 30.0),
    )


def _add_connection_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--endpoint",
        default=None,
        help=f"Override YinJian MCP endpoint (default: $YINJIAN_MCP_URL or {DEFAULT_MCP_ENDPOINT})",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="Optional YinJian session Bearer token (or set YINJIAN_SESSION_TOKEN)",
    )
    parser.add_argument(
        "--cdk",
        default=None,
        help="Optional YinJian CDK voucher key (or set YINJIAN_CDK)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="HTTP request timeout in seconds (default: 30)",
    )


def _cmd_audit(args: argparse.Namespace) -> int:
    bib_path = Path(args.bib)
    bib_text = bib_path.read_text(encoding="utf-8")
    tex_text = Path(args.tex).read_text(encoding="utf-8") if args.tex else None

    report = audit_local_bibliography(bib_text, tex_text=tex_text)
    payload = report.to_dict()

    if args.verify_online:
        client = _build_client(args)
        online_results: List[dict] = []
        limit = min(max(int(args.limit), 1), 15)
        for entry in report.entries[:limit]:
            doi = entry.fields.get("doi", "")
            title = entry.fields.get("title", "")
            if not (title or doi):
                continue
            try:
                res = client.verify_citation(
                    title=title,
                    doi=doi,
                    first_author=entry.first_author(),
                    year=entry.year_int(),
                )
                online_results.append(
                    {
                        "cite_key": entry.cite_key,
                        "result": res.get("structuredContent") or res,
                    }
                )
            except YinJianMcpError as exc:
                online_results.append(
                    {
                        "cite_key": entry.cite_key,
                        "error": exc.message,
                        "status_code": exc.status_code,
                    }
                )
                if exc.status_code in (401, 402):
                    break
        payload["online_verification"] = online_results

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(
            f"Audited {report.entry_count} BibTeX entries: "
            f"{report.error_count} error(s), {report.warning_count} warning(s)."
        )
        for issue in report.issues:
            loc = f"line {issue.line}" if issue.line else "global"
            print(f"  [{issue.severity.upper()}] {issue.code} ({loc}): {issue.message}")
        if "online_verification" in payload:
            print(f"\nOnline verification results ({len(payload['online_verification'])} checked):")
            print(json.dumps(payload["online_verification"], ensure_ascii=False, indent=2))

    if args.strict and report.error_count > 0:
        return 2
    return 0


def _print_tool_result(res: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    if "structuredContent" in res and res["structuredContent"] is not None:
        print(json.dumps(res["structuredContent"], ensure_ascii=False, indent=2))
        return
    for item in res.get("content", []):
        if isinstance(item, dict) and "text" in item:
            print(item["text"])


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="yinjian-citecheck",
        description="YinJian scholarly citation preflight CLI & stdio MCP bridge.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_stdio = sub.add_parser("stdio", help="Start stdio MCP bridge for IDE / LLM agents")
    _add_connection_flags(p_stdio)

    p_tools = sub.add_parser("tools", help="List local and remote YinJian MCP tools")
    _add_connection_flags(p_tools)
    p_tools.add_argument("--offline", action="store_true", help="List local tools only")

    p_audit = sub.add_parser(
        "audit",
        help="Run local BibTeX + LaTeX \\cite{} preflight audit (and optional live check)",
    )
    p_audit.add_argument("--bib", required=True, help="Path to .bib bibliography file")
    p_audit.add_argument("--tex", default=None, help="Optional path to .tex manuscript")
    p_audit.add_argument(
        "--verify-online",
        action="store_true",
        help="Also verify up to --limit entries against YinJian /api/mcp",
    )
    p_audit.add_argument("--limit", type=int, default=15, help="Max entries per batch (<= 15)")
    p_audit.add_argument("--strict", action="store_true", help="Exit 2 when errors are found")
    p_audit.add_argument("--json", action="store_true", help="Emit JSON output")
    _add_connection_flags(p_audit)

    p_verify = sub.add_parser("verify", help="Verify one paper against CrossRef/OpenAlex/PubMed")
    p_verify.add_argument("--title", default="", help="Paper title")
    p_verify.add_argument("--doi", default="", help="Optional paper DOI")
    p_verify.add_argument("--author", default="", help="Optional first author surname")
    p_verify.add_argument("--year", type=int, default=None, help="Optional publication year")
    p_verify.add_argument("--json", action="store_true", help="Emit raw MCP envelope")
    _add_connection_flags(p_verify)

    p_search = sub.add_parser("search", help="Bilingual scholarly paper & citation search")
    p_search.add_argument("query", help="Search keywords or question")
    p_search.add_argument("--limit", type=int, default=6, help="Max papers (1-12)")
    p_search.add_argument("--json", action="store_true", help="Emit raw MCP envelope")
    _add_connection_flags(p_search)

    p_report = sub.add_parser("report", help="Fetch retraction & citation attitude report")
    p_report.add_argument("paper_id", help="DOI, arXiv ID, or YinJian paper ID")
    p_report.add_argument("--json", action="store_true", help="Emit raw MCP envelope")
    _add_connection_flags(p_report)

    p_sf = sub.add_parser("source-finder", help="Reverse-lookup peer-reviewed paper for a claim")
    p_sf.add_argument("claim", help="Scientific claim text to verify")
    p_sf.add_argument("--json", action="store_true", help="Emit raw MCP envelope")
    _add_connection_flags(p_sf)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "stdio":
            return serve_stdio(_build_client(args))

        if args.command == "tools":
            tools = [LOCAL_AUDIT_TOOL_SPEC]
            if not args.offline:
                remote = _build_client(args).tools_list()
                if isinstance(remote.get("tools"), list):
                    tools.extend(remote["tools"])
            print(json.dumps({"tools": tools}, ensure_ascii=False, indent=2))
            return 0

        if args.command == "audit":
            return _cmd_audit(args)

        client = _build_client(args)
        if args.command == "verify":
            if not (args.title.strip() or args.doi.strip()):
                print("Error: --title or --doi is required.", file=sys.stderr)
                return 2
            res = client.verify_citation(
                title=args.title,
                doi=args.doi,
                first_author=args.author,
                year=args.year,
            )
            _print_tool_result(res, args.json)
            return 0

        if args.command == "search":
            res = client.search_papers(args.query, limit=args.limit)
            _print_tool_result(res, args.json)
            return 0

        if args.command == "report":
            res = client.get_citation_report(args.paper_id)
            _print_tool_result(res, args.json)
            return 0

        if args.command == "source-finder":
            res = client.source_finder(args.claim)
            _print_tool_result(res, args.json)
            return 0
    except YinJianMcpError as exc:
        print(f"YinJian MCP error: {exc.message}", file=sys.stderr)
        return 1

    return 0


def run_mcp_stdio(argv: Optional[List[str]] = None) -> int:
    """Dedicated entrypoint for `yinjian-mcp` console script."""
    parser = argparse.ArgumentParser(
        prog="yinjian-mcp",
        description="Run YinJian scholarly MCP bridge over stdio.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    _add_connection_flags(parser)
    args = parser.parse_args(argv)
    return serve_stdio(_build_client(args))


if __name__ == "__main__":
    raise SystemExit(main())
