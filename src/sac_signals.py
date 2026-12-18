"""SAC signals: project lexicon of risk signals -> deterministic tag candidates and coverage.

The lexicon is project-owned (``.sac/signals.json`` or ``sac-context/docs/SAC_signals.json``;
never overwritten by tooling). It maps a category to regexes that mark a code line as a risk
signal (persistence, shared-state mutation, external I/O, boundary...). The engine stays
agnostic and ships only the loader and an example.

Per supported file (repo-map extractor: .dart .py .ts .tsx .js .jsx .mjs .go; generated files
excluded) every declaration gets a body span; a declaration is a *signal symbol* when a
non-comment line of its own span matches a lexicon regex. A signal symbol is *covered*
when it carries a SAC tag, or when it is private (``_name``) and referenced by the body
of a tagged declaration in the same file (subordinate helper).

Outputs:
- ``analyze(...)``: per-file symbols, coverage, and ``candidates`` (uncovered signal
  symbols) - the closed list an orchestrator hands to a tagging worker;
- ``coverage_warnings(...)``: ``untagged_signal_symbol`` warnings for validate
  (non-blocking: lexicon regexes are a proxy and over-match by design).

Limits: declarations come from line regexes (Dart top level + 2-space members, Python
top level + one indent, TS/JS/Go top level only). Members the extractor does not see are
attributed to the enclosing declaration. Unsupported extensions are reported, never
skipped silently.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from sac_domains import uses_embedded_layout
from sac_engine import _parse_line
from sac_repo_map import _CODE_EXTS, _GENERATED_RE, _scan_lines

_STANDALONE_LEXICON_REL = os.path.join(".sac", "signals.json")
_EMBEDDED_LEXICON_REL = os.path.join("sac-context", "docs", "SAC_signals.json")
LEXICON_REL = _STANDALONE_LEXICON_REL
_DECL_RE = re.compile(r"^L(\d+) (?:\S+ )?([A-Za-z_]\w*)")
_CATEGORY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_COMMENT_RE = re.compile(r"^\s*(?://|#|/\*|\*)")


class LexiconError(ValueError):
    pass


def lexicon_rel(root: str) -> str:
    """Repo-relative lexicon path: .sac/signals.json first, embedded fallback."""
    standalone = os.path.isfile(os.path.join(root, _STANDALONE_LEXICON_REL))
    embedded = os.path.isfile(os.path.join(root, _EMBEDDED_LEXICON_REL))
    if standalone:
        return _STANDALONE_LEXICON_REL.replace(os.sep, "/")
    if embedded or uses_embedded_layout(root):
        return _EMBEDDED_LEXICON_REL.replace(os.sep, "/")
    return _STANDALONE_LEXICON_REL.replace(os.sep, "/")


def lexicon_path(root: str) -> str:
    return os.path.normpath(os.path.join(root, lexicon_rel(root)))


def load_lexicon(root: str) -> dict[str, list[re.Pattern[str]]] | None:
    """Return {category: [compiled regex]} or None when the file is absent.

    Raises LexiconError with a stable reason when the file exists but is invalid.
    """
    path = lexicon_path(root)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise LexiconError(f"unreadable_json ({exc.__class__.__name__})") from exc
    if not isinstance(data, dict) or data.get("version") != 1:
        raise LexiconError("version_must_be_1")
    signals = data.get("signals")
    if not isinstance(signals, dict) or not signals:
        raise LexiconError("signals_must_be_non_empty_object")
    compiled: dict[str, list[re.Pattern[str]]] = {}
    for category in sorted(signals):
        patterns = signals[category]
        if not _CATEGORY_RE.match(category):
            raise LexiconError(f"bad_category={category}")
        if not isinstance(patterns, list) or not patterns or not all(isinstance(p, str) and p for p in patterns):
            raise LexiconError(f"category_needs_non_empty_string_list={category}")
        try:
            compiled[category] = [re.compile(p) for p in patterns]
        except re.error as exc:
            raise LexiconError(f"bad_regex category={category} ({exc})") from exc
    return compiled


def _span_end(lines: list[str], start: int, next_start: int) -> int:
    """Last line of a declaration, dropping the comment/tag/blank block that leads the next one."""
    end = next_start - 1
    while end > start:
        text = lines[end - 1].strip()
        if text and not _COMMENT_RE.match(text) and not text.startswith("@"):
            break
        end -= 1
    return end


def _code_lines(lines: list[str], start: int, end: int) -> list[str]:
    return [l for l in lines[start - 1:end] if l.strip() and not _COMMENT_RE.match(l)]


def analyze_file(root: str, rel: str, lexicon: dict[str, list[re.Pattern[str]]]) -> dict[str, Any]:
    rel = rel.replace("\\", "/")
    ext = os.path.splitext(rel)[1].lower()
    base = {"file": rel}
    full = os.path.join(root, rel)
    if not os.path.isfile(full):
        return {**base, "status": "missing"}
    if ext not in _CODE_EXTS or _GENERATED_RE.search(rel):
        return {**base, "status": "unsupported"}
    with open(full, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()

    tagged: set[str] = set()
    for line in lines:
        if "SAC:" in line:
            tag, _ = _parse_line(line)
            if tag is not None:
                tagged.add(tag.symbol.rsplit(".", 1)[-1])

    decls = [(int(m.group(1)), m.group(2)) for d in _scan_lines(lines, ext, None)[1] if (m := _DECL_RE.match(d))]
    spans: list[tuple[int, int, str]] = []
    for i, (start, name) in enumerate(decls):
        end = _span_end(lines, start, decls[i + 1][0]) if i + 1 < len(decls) else len(lines)
        spans.append((start, end, name))

    tagged_bodies = ["\n".join(_code_lines(lines, s, e)) for s, e, n in spans if n in tagged]

    symbols: list[dict[str, Any]] = []
    tagged_without_signal: list[str] = []
    for start, end, name in spans:
        body = _code_lines(lines, start, end)
        cats = [c for c, pats in lexicon.items() if any(p.search(l) for p in pats for l in body)]
        is_tagged = name in tagged
        if not cats:
            if is_tagged:
                tagged_without_signal.append(name)
            continue
        covered_by = "tag" if is_tagged else None
        if covered_by is None and name.startswith("_"):
            word = re.compile(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])")
            if any(word.search(b) for b in tagged_bodies):
                covered_by = "subordinate"
        symbols.append({
            "symbol": name,
            "line": start,
            "signals": cats,
            "covered": covered_by is not None,
            "covered_by": covered_by,
        })

    total = len(symbols)
    covered = sum(1 for s in symbols if s["covered"])
    return {
        **base,
        "status": "ok",
        "signal_symbols": total,
        "covered": covered,
        "coverage": round(covered / total, 3) if total else None,
        "symbols": symbols,
        "tagged_without_signal": sorted(set(tagged_without_signal)),
    }


def analyze(root: str, paths: list[str], lexicon: dict[str, list[re.Pattern[str]]]) -> dict[str, Any]:
    files = [analyze_file(root, p, lexicon) for p in sorted(dict.fromkeys(paths))]
    ok = [f for f in files if f["status"] == "ok"]
    total = sum(f["signal_symbols"] for f in ok)
    covered = sum(f["covered"] for f in ok)
    candidates = [
        {"file": f["file"], "line": s["line"], "symbol": s["symbol"], "signals": s["signals"]}
        for f in ok for s in f["symbols"] if not s["covered"]
    ]
    return {
        "lexicon": lexicon_rel(root),
        "categories": sorted(lexicon),
        "totals": {
            "files": len(files),
            "files_unsupported": sorted(f["file"] for f in files if f["status"] == "unsupported"),
            "files_missing": sorted(f["file"] for f in files if f["status"] == "missing"),
            "signal_symbols": total,
            "covered": covered,
            "coverage": round(covered / total, 3) if total else None,
        },
        "candidates": candidates,
        "files": files,
    }


def coverage_warnings(root: str, files_by_domain: dict[str, list[str]],
                      lexicon: dict[str, list[re.Pattern[str]]]) -> tuple[list[str], set[str]]:
    """Return (untagged_signal_symbol warnings, files analyzed with status ok)."""
    domains_by_file: dict[str, set[str]] = {}
    for domain_id, files in files_by_domain.items():
        for f in files:
            domains_by_file.setdefault(f.replace("\\", "/"), set()).add(domain_id)
    rows: list[tuple[str, int, str]] = []
    analyzed: set[str] = set()
    for rel in sorted(domains_by_file):
        result = analyze_file(root, rel, lexicon)
        if result["status"] != "ok":
            continue
        analyzed.add(rel)
        doms = ",".join(sorted(domains_by_file[rel]))
        for s in result["symbols"]:
            if not s["covered"]:
                rows.append((rel, s["line"],
                             f"untagged_signal_symbol domains={doms} symbol={s['symbol']} "
                             f"signals={','.join(s['signals'])}"))
    rows.sort()
    return [f"{f}:{line}: {msg}" for f, line, msg in rows], analyzed


def render_text(report: dict[str, Any]) -> str:
    t = report["totals"]
    cov = "n/a" if t["coverage"] is None else f"{t['coverage']:.0%}"
    out = [f"SAC signals: {t['covered']}/{t['signal_symbols']} signal symbols covered ({cov}); "
           f"{len(report['candidates'])} candidate(s)"]
    for c in report["candidates"]:
        out.append(f"  {c['file']}:{c['line']} {c['symbol']} [{','.join(c['signals'])}]")
    for f in report["files"]:
        if f["status"] == "ok" and f["tagged_without_signal"]:
            out.append(f"  {f['file']}: tagged_without_signal {', '.join(f['tagged_without_signal'])}")
    if t["files_unsupported"]:
        out.append(f"  unsupported: {', '.join(t['files_unsupported'])}")
    if t["files_missing"]:
        out.append(f"  missing: {', '.join(t['files_missing'])}")
    return "\n".join(out)
