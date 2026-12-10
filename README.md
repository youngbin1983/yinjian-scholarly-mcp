# yinjian-scholarly-mcp

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-youngbin1983-yinjian-scholarly-mcp-3fcbb2e7/badge.svg)](https://www.tensorblock.co/mcp/servers/github-youngbin1983-yinjian-scholarly-mcp-3fcbb2e7)

Zero-dependency Python MCP server and CLI for **academic citation verification**, **retraction auditing**, **claim-to-source lookup**, and **offline BibTeX / LaTeX `\cite{}` preflight**, powered by [YinJian (引鉴)](https://www.yinjiansci.com/).

[![CI](https://github.com/youngbin1983/yinjian-scholarly-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/youngbin1983/yinjian-scholarly-mcp/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/yinjian-scholarly-mcp.svg)](https://pypi.org/project/yinjian-scholarly-mcp/)
[![youngbin1983/yinjian-scholarly-mcp MCP server](https://glama.ai/mcp/servers/@youngbin1983/yinjian-scholarly-mcp/badges/score.svg)](https://glama.ai/mcp/servers/@youngbin1983/yinjian-scholarly-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[中文文档](README_zh.md) · [Online Workbench](https://www.yinjiansci.com/) · [Academic Citation Guides](https://www.yinjiansci.com/guides/)

---

## Why This Exists

Large language models frequently fabricate plausible DOIs, swap real DOIs onto nonexistent titles ("citation grafting"), or cite retracted papers. This lightweight package keeps your bibliography safe in two layers:

1. **100% Local Offline Preflight (`audit_bibtex_text` / `yinjian-citecheck audit`)**:
   - Zero network calls, zero manuscript text uploaded, zero quota consumed.
   - Balanced BibTeX parser (handles nested `{...}` and `@string` macros).
   - Catches duplicate keys, missing titles/authors/years/pages/identifiers, LLM placeholder strings (`10.0000/`, `TBD`, `????`), plus LaTeX `\cite{}` mismatches that produce `[?]`.
2. **Authoritative Registry Verification via [YinJian MCP](https://www.yinjiansci.com/api/mcp)**:
   - Cross-checks titles, DOIs, authors, and years deterministically against **CrossRef**, **OpenAlex**, **PubMed**, and **arXiv** without synthetic fallback.
   - Surfaces retraction flags, citing sentence attitudes (supporting / mentioning / contrasting), and claim-level evidence.

---

## Installation

Requires Python 3.10+ (pure standard library — **no third-party dependencies**):

```bash
pip install yinjian-scholarly-mcp
```

Or install directly from source:

```bash
git clone https://github.com/youngbin1983/yinjian-scholarly-mcp.git
cd yinjian-scholarly-mcp
pip install -e .
```

---

## Quick Start (CLI)

### 1. Run Free Local BibTeX & LaTeX Preflight

```bash
yinjian-citecheck audit --bib references.bib --tex manuscript.tex --strict
```

Emit machine-readable JSON for CI checks:

```bash
yinjian-citecheck audit --bib references.bib --tex manuscript.tex --json
```

### 2. Verify Citations Against Live Registries

```bash
# List available local + remote MCP tools
yinjian-citecheck tools

# Verify a citation (optional auth via YINJIAN_SESSION_TOKEN or YINJIAN_CDK)
yinjian-citecheck verify \
  --title "Attention Is All You Need" \
  --doi "10.48550/arXiv.1706.03762" \
  --author "Vaswani" \
  --year 2017

# Also verify the first <=15 BibTeX entries online after local audit
yinjian-citecheck audit --bib references.bib --verify-online --limit 15
```

---

## MCP Client Configuration (Claude Desktop / Cursor / Codex)

Add `yinjian-mcp` as a stdio MCP server so AI coding and writing assistants automatically check citations instead of guessing:

```json
{
  "mcpServers": {
    "yinjian": {
      "command": "yinjian-mcp",
      "args": [],
      "env": {
        "YINJIAN_CDK": "optional-cdk-or-leave-empty-for-offline-audit"
      }
    }
  }
}
```

### Exposed MCP Tools

| Tool | Execution | Purpose |
|---|---|---|
| `audit_bibtex_text` | **Local offline** | Parse `.bib` & optional `.tex`, detect missing pages/DOIs, duplicate keys, `[?]` citations, and placeholder text |
| `verify_citation` | **YinJian API** | Deterministic verification & retraction check via CrossRef / OpenAlex / PubMed / arXiv |
| `search_papers` | **YinJian API** | Bilingual scholarly search with citation context counts & journal metadata |
| `get_citation_report` | **YinJian API** | Retrieve citing sentences (supporting / mentioning / contrasting) and retraction status |
| `source_finder` | **YinJian API** | Reverse-lookup peer-reviewed papers and DOI evidence supporting a scientific claim |

---

## Authentication & Privacy Model

- **Offline audits never leave your machine**: `audit_bibtex_text` and `yinjian-citecheck audit` (without `--verify-online`) only inspect files locally.
- **Metadata-only remote checks**: When calling remote MCP tools, only the citation metadata (`doi`, `title`, `firstAuthor`, `year`, or short search/claim strings) is sent over HTTPS to `https://www.yinjiansci.com/api/mcp`.
- **Optional credentials**: Public MCP handshake (`initialize`, `tools/list`) requires no key; `tools/call` supports `YINJIAN_SESSION_TOKEN` (`Authorization: Bearer`) or `YINJIAN_CDK` (`x-citepreflight-cdk`), matching YinJian's browser workbench tiers (`¥29 / ¥69 / ¥169` pay-once packages, zero auto-renewal).

---

## Related Guides & Resources

- [Zotero BibTeX Missing Pages, Volume & Encoding Fixes](https://www.yinjiansci.com/guides/zotero-bibtex-missing-pages-fix/)
- [Troubleshooting Undefined LaTeX Citations (`[?]`)](https://www.yinjiansci.com/guides/latex-cite-question-mark-undefined-references/)
- [Verifying AI-Generated References & Grafted DOIs](https://www.yinjiansci.com/guides/doubao-kimi-fake-reference-verification/)
- [12-Point Pre-Submission Audit for IEEE / Elsevier / Springer](https://www.yinjiansci.com/guides/ieee-elsevier-pre-submission-reference-audit/)
- [All YinJian Citation Verification Guides](https://www.yinjiansci.com/guides/)

## Try & Inspect Online (Glama & Package Directories)

- **Glama MCP Server Listing**: [YinJian Scholarly MCP on Glama](https://glama.ai/mcp/servers/@youngbin1983/yinjian-scholarly-mcp) — browse exposed MCP tools, inspect metadata and quality checks, or test online using [Glama MCP Inspector](https://glama.ai/mcp/inspector).
- **PyPI Package**: [`yinjian-scholarly-mcp` on PyPI](https://pypi.org/project/yinjian-scholarly-mcp/)
- **DevHunt Launch Page**: [YinJian (引鉴) on DevHunt](https://devhunt.org/tool/yinjian-)

## License

MIT License — see [LICENSE](LICENSE).

<!-- mcp-name: io.github.youngbin1983/yinjian-scholarly-mcp -->
