"""SAC quality: repo-aware checks that the per-line grammar cannot see.

Stdlib only, no per-language parser, no network, no LLM. Deterministic: same tree,
same output (warnings sorted by file, line, code).

Codes (reported as ``<file>:<line>: <code> key=value ...``):

- ``verify_target_unresolved`` (blocking): a ``REGR verify:`` target names nothing in
  the repo. A target resolves when it is a file or directory name (with or without
  extension) under root, or when every dotted segment appears as a whole-word
  identifier in a code file, outside SAC lines.
- ``replacement_target_unresolved`` (blocking): same rule for ``DEPRECATED
  replacement:`` (``none`` is always valid; a path-like target resolves by basename).
- ``constraint_unresolved_identifier`` (warning): a code-shaped token in the
  constraint (snake_case, camelCase, PascalCase with two humps, CONST_CASE) that
  appears nowhere in code. Warning, not blocking: a ``NEVER`` rule may name an API the
  code correctly never uses.
- ``tag_obligation_overload`` (warning): more than ``MAX_OBLIGATIONS`` modals
  (``MUST``/``MUST NOT``/``NEVER``/``ONLY``) in one constraint, excluding the
  terminal ``MUST verify:`` clause. Proxy for a tag that should be split.

SAC lines never count as evidence: a tag cannot resolve its own references.
"""

from __future__ import annotations

import os
import re
from typing import Iterable

from sac_engine import _DEFAULT_EXTS, _IGNORE_DIRS, SacTag

MAX_OBLIGATIONS = 2
_MAX_FILE_BYTES = 2 * 1024 * 1024

# Code files whose identifiers count as evidence. Wider than the tag-scan set:
# schemas and configs name tables, columns, routes and keys that tags may cite.
_EVIDENCE_EXTS = frozenset(
    set(_DEFAULT_EXTS)
    | {".tsx", ".jsx", ".mjs", ".cjs", ".sql", ".graphql", ".gql", ".proto", ".yaml", ".yml"}
)

_IDENT_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_CHAIN_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*")
_TERMINAL_RE = re.compile(r"\b(?:verify|replacement):.*$", re.IGNORECASE)
_TRAILING_MUST_RE = re.compile(r"(?:\byou\s+)?\bMUST\s*$")
_MODAL_RE = re.compile(r"\b(?:MUST(?:\s+NOT)?|NEVER|ONLY)\b")


class RepoEvidence:
    """Identifiers and path names present in the repo, built once per validate run."""

    def __init__(self, identifiers: set[str], names: set[str]):
        self.identifiers = identifiers
        self.names = names

    def has_name(self, token: str) -> bool:
        return token in self.names

    def has_identifier(self, token: str) -> bool:
        return token in self.identifiers


def build_evidence(root: str, ignore_dirs: Iterable[str] | None = None) -> RepoEvidence:
    skip = set(_IGNORE_DIRS)
    if ignore_dirs:
        skip.update(ignore_dirs)
    from sac_domains import is_scan_ignored, scan_ignore_keys

    ignored = scan_ignore_keys(root)
    identifiers: set[str] = set()
    names: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in skip and not is_scan_ignored(root, os.path.join(dirpath, d), ignored)
        )
        for d in dirnames:
            names.add(d)
        for filename in filenames:
            names.add(filename)
            stem, ext = os.path.splitext(filename)
            names.add(stem)
            if ext.lower() not in _EVIDENCE_EXTS:
                continue
            path = os.path.join(dirpath, filename)
            try:
                if os.path.getsize(path) > _MAX_FILE_BYTES:
                    continue
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    for line in fh:
                        if "SAC:" in line:
                            continue
                        identifiers.update(_IDENT_RE.findall(line))
            except OSError:
                continue
    return RepoEvidence(identifiers, names)


def _resolves(target: str, ev: RepoEvidence) -> bool:
    if ev.has_name(target):
        return True
    segments = [s for s in target.split(".") if s]
    return bool(segments) and all(ev.has_identifier(s) for s in segments)


def _resolves_replacement(target: str, ev: RepoEvidence) -> bool:
    if target.lower() == "none":
        return True
    if "/" in target or ":" in target:
        base = re.split(r"[/:]", target.rstrip("."))[-1]
        return ev.has_name(base) or _resolves(base, ev)
    return _resolves(target.rstrip("."), ev)


def _is_code_shaped(token: str) -> bool:
    if not re.search(r"[A-Za-z]", token):
        return False
    if "_" in token.strip("_") or token.startswith("_"):
        return True
    return re.search(r"[a-z0-9][A-Z]", token) is not None


def constraint_body(constraint: str) -> str:
    """Constraint without the terminal verify:/replacement: clause and its leading MUST."""
    body = _TERMINAL_RE.sub("", constraint)
    return _TRAILING_MUST_RE.sub("", body).strip()


def count_obligations(constraint: str) -> int:
    return len(_MODAL_RE.findall(constraint_body(constraint)))


def tag_quality_warnings(
    tag: SacTag,
    ev: RepoEvidence,
    known_domains: set[str] | None = None,
) -> list[tuple[str, int, str, str]]:
    """Return (file, line, code, detail) tuples for one tag."""
    out: list[tuple[str, int, str, str]] = []
    if tag.tag_type == "UI":
        for target in tag.ui_triggers:
            if target == tag.symbol:
                out.append((tag.file, tag.line, "ui_trigger_self_reference",
                            f"symbol={tag.symbol} target={target}"))
            if not _resolves(target, ev):
                out.append((tag.file, tag.line, "ui_trigger_unresolved",
                            f"symbol={tag.symbol} target={target}"))
        if known_domains is not None:
            for dom in tag.ui_domains:
                if dom not in known_domains:
                    out.append((tag.file, tag.line, "ui_domain_unresolved",
                                f"symbol={tag.symbol} domain={dom}"))
        return out
    if tag.tag_type == "REGR":
        for target in tag.verify:
            if target == tag.symbol:
                out.append((tag.file, tag.line, "regr_verify_self_reference",
                            f"symbol={tag.symbol} target={target}"))
            if not _resolves(target, ev):
                out.append((tag.file, tag.line, "verify_target_unresolved",
                            f"symbol={tag.symbol} target={target}"))
    if tag.tag_type == "DEPRECATED" and tag.replacement is not None:
        if not _resolves_replacement(tag.replacement, ev):
            out.append((tag.file, tag.line, "replacement_target_unresolved",
                        f"symbol={tag.symbol} target={tag.replacement}"))

    own = set(tag.symbol.split("."))
    seen: set[str] = set()
    for chain in _CHAIN_RE.findall(constraint_body(tag.constraint)):
        for part in chain.split("."):
            if part in own or part in seen or not _is_code_shaped(part):
                continue
            seen.add(part)
            if not ev.has_identifier(part) and not ev.has_name(part):
                out.append((tag.file, tag.line, "constraint_unresolved_identifier",
                            f"symbol={tag.symbol} identifier={part}"))

    n = count_obligations(tag.constraint)
    if n > MAX_OBLIGATIONS:
        out.append((tag.file, tag.line, "tag_obligation_overload",
                    f"symbol={tag.symbol} obligations={n} max={MAX_OBLIGATIONS}"))
    return out


def quality_warnings(
    root: str,
    tags: list[SacTag],
    ignore_dirs: Iterable[str] | None = None,
    known_domains: set[str] | None = None,
) -> list[str]:
    if not tags:
        return []
    if known_domains is None and any(t.tag_type == "UI" and t.ui_domains for t in tags):
        from sac_domains import parse_sac_domains

        doms = parse_sac_domains(root, tolerant=True)
        known_domains = {str(d.get("domain_id") or "").strip() for d in doms if d.get("domain_id")} if doms else None
    ev = build_evidence(root, ignore_dirs)
    rows: list[tuple[str, int, str, str]] = []
    for tag in tags:
        rows.extend(tag_quality_warnings(tag, ev, known_domains=known_domains))
    rows.sort()
    return [f"{f}:{line}: {code} {detail}" for f, line, code, detail in rows]
