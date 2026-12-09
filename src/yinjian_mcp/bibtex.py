"""Balanced BibTeX parser and LaTeX cross-reference preflight auditor (stdlib only)."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Dict, List, Optional, Tuple


SKIPPED_ENTRY_TYPES = frozenset({"comment", "preamble", "string"})
VENUE_REQUIRING_PAGES = frozenset({"article", "inproceedings", "incollection"})
PLACEHOLDER_PATTERNS = (
    re.compile(r"\?\?\?\?+"),
    re.compile(r"\b(?:TBD|TODO|N/A|UNKNOWN)\b", re.IGNORECASE),
    re.compile(r"10\.(?:0000|xxxx)/", re.IGNORECASE),
    re.compile(r"arXiv:\s*0000\.00000", re.IGNORECASE),
)
CITE_COMMAND_RE = re.compile(
    r"\\(?:no|full|foot|paren|text|auto|super)?cite[a-zA-Z*]*\s*(?:\[[^\]]*\]\s*)*\{([^}]*)\}"
)


@dataclass(frozen=True)
class BibEntry:
    """Structured representation of a parsed BibTeX entry."""

    entry_type: str
    cite_key: str
    fields: Dict[str, str]
    line: int

    def first_author(self) -> str:
        author_raw = self.fields.get("author") or self.fields.get("editor") or ""
        if not author_raw:
            return ""
        first = author_raw.split(" and ")[0].strip()
        if "," in first:
            return first.split(",", 1)[0].strip()
        parts = first.split()
        return parts[-1].strip() if parts else ""

    def year_int(self) -> Optional[int]:
        raw = self.fields.get("year", "").strip()
        match = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", raw)
        return int(match.group(1)) if match else None


@dataclass
class AuditIssue:
    """Single preflight issue emitted by offline BibTeX/LaTeX checking."""

    severity: str  # "error" | "warning"
    code: str
    cite_key: str
    message: str
    line: Optional[int] = None

    def to_dict(self) -> Dict[str, object]:
        payload: Dict[str, object] = {
            "severity": self.severity,
            "code": self.code,
            "cite_key": self.cite_key,
            "message": self.message,
        }
        if self.line is not None:
            payload["line"] = self.line
        return payload


@dataclass
class AuditReport:
    """Aggregated local preflight result for a bibliography (and optional manuscript)."""

    entry_count: int
    entries: List[BibEntry] = field(default_factory=list)
    issues: List[AuditIssue] = field(default_factory=list)
    cited_keys_in_tex: List[str] = field(default_factory=list)
    undefined_in_bib: List[str] = field(default_factory=list)
    unused_in_tex: List[str] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.issues if item.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for item in self.issues if item.severity == "warning")

    def to_dict(self) -> Dict[str, object]:
        return {
            "entry_count": self.entry_count,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "cited_keys_count": len(self.cited_keys_in_tex),
            "undefined_in_bib": self.undefined_in_bib,
            "unused_in_tex": self.unused_in_tex,
            "issues": [item.to_dict() for item in self.issues],
        }


def _strip_tex_comments(tex_text: str) -> str:
    cleaned_lines: List[str] = []
    for line in tex_text.splitlines():
        buf: List[str] = []
        escaped = False
        for ch in line:
            if escaped:
                buf.append(ch)
                escaped = False
                continue
            if ch == "\\":
                buf.append(ch)
                escaped = True
                continue
            if ch == "%":
                break
            buf.append(ch)
        cleaned_lines.append("".join(buf))
    return "\n".join(cleaned_lines)


def extract_latex_cite_keys(tex_text: str) -> List[str]:
    """Extract unique citation keys in order of appearance from LaTeX source."""
    stripped = _strip_tex_comments(tex_text)
    seen = set()
    ordered: List[str] = []
    for match in CITE_COMMAND_RE.finditer(stripped):
        raw_group = match.group(1)
        for key in raw_group.split(","):
            clean_key = key.strip()
            if clean_key and clean_key not in seen:
                seen.add(clean_key)
                ordered.append(clean_key)
    return ordered


def _collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _read_balanced(text: str, start: int, open_ch: str, close_ch: str) -> Tuple[str, int]:
    """Read inside balanced delimiters; caller points at the opening delimiter."""
    depth = 0
    in_quotes = False
    escaped = False
    idx = start
    length = len(text)
    while idx < length:
        ch = text[idx]
        if escaped:
            escaped = False
        elif ch == "\\" and in_quotes:
            escaped = True
        elif ch == '"' and depth == 1 and open_ch == "{":
            in_quotes = not in_quotes
        elif not in_quotes or open_ch == "{":
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return text[start + 1 : idx], idx + 1
        idx += 1
    return text[start + 1 :], length


def _read_quoted_value(text: str, start: int) -> Tuple[str, int]:
    """Read BibTeX double-quoted value respecting nested {...} braces."""
    idx = start + 1
    brace_depth = 0
    escaped = False
    length = len(text)
    while idx < length:
        ch = text[idx]
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "{":
            brace_depth += 1
        elif ch == "}" and brace_depth > 0:
            brace_depth -= 1
        elif ch == '"' and brace_depth == 0:
            return text[start + 1 : idx], idx + 1
        idx += 1
    return text[start + 1 :], length


def _parse_fields(body: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    idx = 0
    length = len(body)
    while idx < length:
        while idx < length and body[idx] in " \t\r\n,":
            idx += 1
        if idx >= length:
            break
        key_start = idx
        while idx < length and (body[idx].isalnum() or body[idx] in "_-:"):
            idx += 1
        key = body[key_start:idx].strip().lower()
        while idx < length and body[idx] in " \t\r\n":
            idx += 1
        if not key or idx >= length or body[idx] != "=":
            while idx < length and body[idx] != ",":
                idx += 1
            continue
        idx += 1  # skip '='
        parts: List[str] = []
        while idx < length:
            while idx < length and body[idx] in " \t\r\n":
                idx += 1
            if idx >= length or body[idx] == ",":
                break
            if body[idx] == "{":
                chunk, idx = _read_balanced(body, idx, "{", "}")
                parts.append(chunk)
            elif body[idx] == '"':
                chunk, idx = _read_quoted_value(body, idx)
                parts.append(chunk)
            else:
                tok_start = idx
                while idx < length and body[idx] not in ",#\r\n":
                    idx += 1
                parts.append(body[tok_start:idx].strip())
            while idx < length and body[idx] in " \t\r\n":
                idx += 1
            if idx < length and body[idx] == "#":
                idx += 1
                continue
            break
        raw_val = _collapse_whitespace("".join(parts))
        if raw_val:
            fields[key] = raw_val
    return fields


def parse_bibtex(bib_text: str) -> List[BibEntry]:
    """Parse BibTeX source text into normalized BibEntry items."""
    entries: List[BibEntry] = []
    idx = 0
    length = len(bib_text)
    while idx < length:
        at_idx = bib_text.find("@", idx)
        if at_idx == -1:
            break
        line_no = bib_text.count("\n", 0, at_idx) + 1
        cursor = at_idx + 1
        while cursor < length and (bib_text[cursor].isalnum() or bib_text[cursor] in "_-"):
            cursor += 1
        entry_type = bib_text[at_idx + 1 : cursor].strip().lower()
        while cursor < length and bib_text[cursor] in " \t\r\n":
            cursor += 1
        if cursor >= length or bib_text[cursor] not in "{(":
            idx = cursor + 1
            continue
        open_ch = bib_text[cursor]
        close_ch = "}" if open_ch == "{" else ")"
        block, next_idx = _read_balanced(bib_text, cursor, open_ch, close_ch)
        idx = next_idx
        if not entry_type or entry_type in SKIPPED_ENTRY_TYPES:
            continue
        comma_idx = block.find(",")
        if comma_idx == -1:
            continue
        cite_key = block[:comma_idx].strip()
        if not cite_key:
            continue
        fields = _parse_fields(block[comma_idx + 1 :])
        entries.append(
            BibEntry(
                entry_type=entry_type,
                cite_key=cite_key,
                fields=fields,
                line=line_no,
            )
        )
    return entries


def audit_local_bibliography(bib_text: str, tex_text: Optional[str] = None) -> AuditReport:
    """Run deterministic offline quality and LaTeX cross-reference checks on BibTeX input."""
    entries = parse_bibtex(bib_text)
    issues: List[AuditIssue] = []
    seen_keys: Dict[str, int] = {}

    for entry in entries:
        key = entry.cite_key
        if key in seen_keys:
            issues.append(
                AuditIssue(
                    severity="error",
                    code="DUPLICATE_CITE_KEY",
                    cite_key=key,
                    line=entry.line,
                    message=f"Duplicate BibTeX key '{key}' (first seen on line {seen_keys[key]}).",
                )
            )
        else:
            seen_keys[key] = entry.line

        if not entry.fields.get("title"):
            issues.append(
                AuditIssue(
                    severity="error",
                    code="MISSING_TITLE",
                    cite_key=key,
                    line=entry.line,
                    message=f"Entry '{key}' is missing a title field.",
                )
            )
        if not (entry.fields.get("author") or entry.fields.get("editor")):
            issues.append(
                AuditIssue(
                    severity="error",
                    code="MISSING_AUTHOR",
                    cite_key=key,
                    line=entry.line,
                    message=f"Entry '{key}' is missing both author and editor fields.",
                )
            )
        if entry.year_int() is None:
            issues.append(
                AuditIssue(
                    severity="warning",
                    code="MISSING_YEAR",
                    cite_key=key,
                    line=entry.line,
                    message=f"Entry '{key}' has no valid 4-digit publication year.",
                )
            )
        if entry.entry_type in VENUE_REQUIRING_PAGES and not entry.fields.get("pages") and not entry.fields.get("eprint"):
            issues.append(
                AuditIssue(
                    severity="warning",
                    code="MISSING_PAGES",
                    cite_key=key,
                    line=entry.line,
                    message=f"Entry '{key}' ({entry.entry_type}) is missing page numbers / article number.",
                )
            )
        has_identifier = any(entry.fields.get(k) for k in ("doi", "url", "eprint", "pmid", "isbn"))
        if not has_identifier:
            issues.append(
                AuditIssue(
                    severity="warning",
                    code="MISSING_IDENTIFIER",
                    cite_key=key,
                    line=entry.line,
                    message=f"Entry '{key}' lacks a persistent identifier (doi, url, eprint, pmid, or isbn).",
                )
            )

        for field_name, field_val in entry.fields.items():
            for pat in PLACEHOLDER_PATTERNS:
                if pat.search(field_val):
                    issues.append(
                        AuditIssue(
                            severity="error",
                            code="PLACEHOLDER_DETECTED",
                            cite_key=key,
                            line=entry.line,
                            message=f"Suspicious placeholder text in '{key}.{field_name}': {field_val}",
                        )
                    )
                    break

    cited_keys: List[str] = []
    undefined_in_bib: List[str] = []
    unused_in_tex: List[str] = []

    if tex_text is not None:
        cited_keys = extract_latex_cite_keys(tex_text)
        bib_key_set = set(seen_keys.keys())
        cited_set = set(cited_keys)
        for key in cited_keys:
            if key not in bib_key_set:
                undefined_in_bib.append(key)
                issues.append(
                    AuditIssue(
                        severity="error",
                        code="UNDEFINED_TEX_CITE_KEY",
                        cite_key=key,
                        message=f"LaTeX \\cite{{{key}}} has no matching entry in .bib (renders as [?]).",
                    )
                )
        for key in seen_keys:
            if key not in cited_set:
                unused_in_tex.append(key)
                issues.append(
                    AuditIssue(
                        severity="warning",
                        code="UNCITED_BIB_ENTRY",
                        cite_key=key,
                        line=seen_keys[key],
                        message=f"BibTeX entry '{key}' is never referenced in the LaTeX document.",
                    )
                )

    return AuditReport(
        entry_count=len(entries),
        entries=entries,
        issues=issues,
        cited_keys_in_tex=cited_keys,
        undefined_in_bib=undefined_in_bib,
        unused_in_tex=unused_in_tex,
    )
