from __future__ import annotations

import base64
import binascii
import math
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote


@dataclass(frozen=True)
class Finding:
    code: str
    source: str
    line: int
    column: int
    detail: str

    def render(self) -> str:
        return f"{self.source}:{self.line}:{self.column}: {self.code}: {self.detail}"


_PATTERNS = (
    (
        "github-token",
        re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b"),
        "GitHub token pattern detected",
    ),
    (
        "mapillary-token",
        re.compile(r"\bMLY\|[A-Za-z0-9._~-]{12,}\b"),
        "Mapillary token pattern detected",
    ),
    (
        "google-api-key",
        re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
        "Google API key pattern detected",
    ),
    (
        "bearer-token",
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}={0,2}"),
        "Bearer or OAuth credential detected",
    ),
    (
        "email-address",
        re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
        "Email address detected",
    ),
    (
        "cloud-project",
        re.compile(
            r"(?i)\b(?:cloud\s+)?project(?:\s+|[-_])?(?:id|number)\s*[:=]\s*"
            r"[\"']?[a-z0-9][a-z0-9-]{5,62}[\"']?"
        ),
        "Cloud project identifier detected",
    ),
    (
        "real-name",
        re.compile(
            r"(?i)\b(?:real\s+name|client\s+name|customer\s+name|employee\s+name)"
            r"\s*[:=]\s*[\"']?[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+)+"
        ),
        "Labeled real name detected",
    ),
    (
        "job-number",
        re.compile(
            r"(?i)\b(?:job|work\s+order|ticket)(?:\s+|[-_])?(?:number|no\.?|#)"
            r"\s*[:=]?\s*[A-Z0-9][A-Z0-9-]{3,}\b"
        ),
        "Job or work-order number detected",
    ),
    (
        "street-address",
        re.compile(
            r"(?i)\b\d{1,6}\s+(?:[A-Z0-9][A-Z0-9.'-]*\s+){0,5}"
            r"(?:street|st|avenue|ave|road|rd|boulevard|blvd|lane|ln|drive|dr|"
            r"court|ct|circle|cir|parkway|pkwy|highway|hwy|way)\b"
        ),
        "Street address detected",
    ),
)

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(?<![\w-])[\"']?(?:api(?:\s+|[-_])?key|token|secret|password|"
    r"authorization|auth)[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9._~+/\-=]{12,})"
)
_BASE64_CANDIDATE = re.compile(
    r"(?<![A-Za-z0-9+/])(?:[A-Za-z0-9+/]{4}){2,}"
    r"(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?(?![A-Za-z0-9+/])"
)
_SHA = re.compile(r"^(?:[0-9a-fA-F]{7}|[0-9a-fA-F]{40})$")
_REPO_SLUG = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _location(text: str, offset: int) -> tuple[int, int]:
    line = text.count("\n", 0, offset) + 1
    previous_newline = text.rfind("\n", 0, offset)
    column = offset + 1 if previous_newline < 0 else offset - previous_newline
    return line, column


def _entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = {character: value.count(character) for character in set(value)}
    return -sum((count / len(value)) * math.log2(count / len(value)) for count in counts.values())


def _safe_identifier(value: str) -> bool:
    return bool(_SHA.fullmatch(value) or _REPO_SLUG.fullmatch(value))


def _add(
    findings: list[Finding],
    seen: set[tuple[str, str, int]],
    code: str,
    source: str,
    text: str,
    offset: int,
    detail: str,
) -> None:
    key = (code, source, offset)
    if key in seen:
        return
    seen.add(key)
    line, column = _location(text, offset)
    findings.append(Finding(code, source, line, column, detail))


def _decoded_base64(value: str) -> str | None:
    if len(value) % 4:
        return None
    try:
        decoded = base64.b64decode(value, validate=True)
        candidate = decoded.decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return None
    if not candidate or sum(character.isprintable() for character in candidate) / len(candidate) < 0.9:
        return None
    return candidate


def scan_text(
    text: str,
    *,
    source: str = "<text>",
    blocked_terms: tuple[str, ...] = (),
    _depth: int = 0,
) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, str, int]] = set()

    for code, pattern, detail in _PATTERNS:
        for match in pattern.finditer(text):
            _add(findings, seen, code, source, text, match.start(), detail)

    for match in _SECRET_ASSIGNMENT.finditer(text):
        value = match.group(1)
        if _safe_identifier(value):
            continue
        if len(value) >= 16 and _entropy(value) >= 3.25:
            _add(
                findings,
                seen,
                "high-entropy-secret",
                source,
                text,
                match.start(1),
                "High-entropy value assigned to a credential field",
            )

    for term in blocked_terms:
        clean_term = term.strip()
        if not clean_term:
            continue
        pattern = re.compile(rf"(?i)(?<!\w){re.escape(clean_term)}(?!\w)")
        for match in pattern.finditer(text):
            _add(
                findings,
                seen,
                "blocked-term",
                source,
                text,
                match.start(),
                "Locally configured private name or outside product term detected",
            )

    if _depth < 2:
        decoded_text = unquote(text)
        if decoded_text != text:
            findings.extend(
                scan_text(
                    decoded_text,
                    source=f"{source}:url-decoded",
                    blocked_terms=blocked_terms,
                    _depth=_depth + 1,
                )
            )

        for match in _BASE64_CANDIDATE.finditer(text):
            value = match.group(0)
            if _safe_identifier(value):
                continue
            decoded = _decoded_base64(value)
            if decoded is None:
                continue
            for finding in scan_text(
                decoded,
                source=f"{source}:base64-decoded",
                blocked_terms=blocked_terms,
                _depth=_depth + 1,
            ):
                findings.append(finding)

    return sorted(set(findings), key=lambda finding: (finding.source, finding.line, finding.column, finding.code))


def scan_paths(paths: list[Path], *, blocked_terms: tuple[str, ...] = ()) -> list[Finding]:
    findings: list[Finding] = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        findings.extend(scan_text(text, source=str(path), blocked_terms=blocked_terms))
    return findings


def scan_value(
    value: object,
    *,
    source: str = "<value>",
    blocked_terms: tuple[str, ...] = (),
) -> list[Finding]:
    findings: list[Finding] = []
    if isinstance(value, str):
        return scan_text(value, source=source, blocked_terms=blocked_terms)
    if isinstance(value, dict):
        for index, (key, item) in enumerate(value.items()):
            findings.extend(
                scan_value(
                    key,
                    source=f"{source}.key[{index}]",
                    blocked_terms=blocked_terms,
                )
            )
            findings.extend(
                scan_value(
                    item,
                    source=f"{source}.value[{index}]",
                    blocked_terms=blocked_terms,
                )
            )
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            findings.extend(
                scan_value(
                    item,
                    source=f"{source}[{index}]",
                    blocked_terms=blocked_terms,
                )
            )
    return sorted(
        set(findings),
        key=lambda finding: (finding.source, finding.line, finding.column, finding.code),
    )


def load_blocked_terms(path: Path | None) -> tuple[str, ...]:
    if path is None:
        return ()
    return tuple(
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
