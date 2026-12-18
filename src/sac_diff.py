#!/usr/bin/env python3
"""SAC diff-check engine.

Parses unified diffs, maps changed lines (+ and -) to declared symbols using
sac_repo_map lexical spans, and enforces 2-pass SAC:REGR coverage rules
(C5, C9, C16). Pure Python 3.12 stdlib.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Iterable

# Make the script runnable both as `python src/sac_diff.py` and from the
# embedded `sac-context/src/sac_diff.py` layout without requiring `tools` to be a package.
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from sac_domains import (  # noqa: E402
    domains_covering_filepath,
    is_scan_ignored,
    normalize_repo_path,
    parse_sac_domains,
    relativize_under_root,
    scan_ignore_keys,
)
from sac_engine import (  # noqa: E402
    _IGNORE_DIRS,
    SacTag,
    _parse_line,
    scan_paths,
    scan_ui_tags,
    ui_trigger_matches_symbol,
)
from sac_repo_map import SUPPORTED_DECL_EXTS, extract_declarations  # noqa: E402


_NON_CODE_EXTS = frozenset(
    {
        ".md",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".lock",
        ".txt",
        ".html",
        ".css",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".ico",
    }
)


def _registry_extensions() -> frozenset[str]:
    return SUPPORTED_DECL_EXTS


# ---------------------------------------------------------------------------
# Unified diff parser
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HunkLine:
    file_path: str
    new_line_no: int
    line_text: str


@dataclass
class _ParsedDiff:
    changed_lines: dict[str, set[int]]
    changed_files: set[str]
    deleted_tags_by_file: dict[str, list[SacTag]]
    diff_acks: set[str]


def _norm_diff_path(raw: str, strip_prefix: str | None = None) -> str:
    token = raw.split("\t", 1)[0].strip()
    if len(token) >= 2 and token[0] == '"' and token[-1] == '"':
        token = token[1:-1]
    token = token.replace("\\", "/")
    if strip_prefix and token.startswith(strip_prefix):
        token = token[len(strip_prefix):]
    while token.startswith("./"):
        token = token[2:]
    return token


# SAC:ARCH: RULE - _parse_diff: MUST parse unified diffs deterministically and preserve hunk line numbers.
def _parse_diff(diff_text: str) -> _ParsedDiff:
    """Parse unified diff for changed files, +/- line attributions, deleted SAC:REGR tags, and diff ACKs."""
    changed_lines: dict[str, set[int]] = {}
    changed_files: set[str] = set()
    deleted_tags_by_file: dict[str, list[SacTag]] = {}
    diff_acks: set[str] = set()

    current_old = 0
    current_new = 0
    in_hunk = False
    in_diff_body = False
    old_file_path: str | None = None
    new_file_path: str | None = None
    active_file_path: str | None = None

    for raw_line in diff_text.splitlines():
        line = raw_line.rstrip("\r\n")

        if line.startswith("diff --git "):
            in_hunk = False
            in_diff_body = True
            old_file_path = None
            new_file_path = None
            active_file_path = None
            continue

        if line.startswith("--- "):
            in_hunk = False
            in_diff_body = True
            token = line[4:].split("\t", 1)[0].strip()
            old_file_path = None if token == "/dev/null" else _norm_diff_path(token, "a/")
            continue

        if line.startswith("+++ "):
            in_hunk = False
            in_diff_body = True
            token = line[4:].split("\t", 1)[0].strip()
            if token == "/dev/null":
                new_file_path = None
                active_file_path = old_file_path
            else:
                new_file_path = _norm_diff_path(token, "b/")
                active_file_path = new_file_path
            if active_file_path:
                changed_files.add(active_file_path)
            continue

        hunk_header_match = re.match(
            r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@",
            line,
        )
        if hunk_header_match:
            in_hunk = True
            in_diff_body = True
            current_old = int(hunk_header_match.group(1))
            current_new = int(hunk_header_match.group(2))
            continue

        if not in_diff_body and not in_hunk:
            diff_acks.update(_extract_acks(line))
            continue

        if not in_hunk or active_file_path is None:
            continue

        if line.startswith(" "):
            current_old += 1
            current_new += 1
        elif line.startswith("-"):
            deleted_text = line[1:]
            if new_file_path is not None:
                changed_lines.setdefault(active_file_path, set()).add(max(1, current_new))
            if "SAC:" in deleted_text:
                tag, _ = _parse_line(deleted_text)
                if tag is not None and tag.tag_type == "REGR":
                    deleted_tags_by_file.setdefault(active_file_path, []).append(
                        SacTag(
                            file=active_file_path,
                            line=current_old,
                            tag_type=tag.tag_type,
                            trigger=tag.trigger,
                            symbol=tag.symbol,
                            constraint=tag.constraint,
                            verify=list(tag.verify),
                            replacement=tag.replacement,
                        )
                    )
            current_old += 1
        elif line.startswith("+"):
            added_text = line[1:]
            if new_file_path is not None:
                changed_lines.setdefault(active_file_path, set()).add(current_new)
            if "SAC-ACK:" in added_text or "sac-ack:" in added_text.lower():
                diff_acks.update(_extract_acks(added_text))
            current_new += 1
        elif line.startswith("\\"):
            # "\ No newline at end of file" - not a content line.
            continue
        elif line == "":
            # Empty added line represented as a bare "+" in the diff.
            if new_file_path is not None:
                changed_lines.setdefault(active_file_path, set()).add(current_new)
            current_new += 1

    return _ParsedDiff(
        changed_lines=changed_lines,
        changed_files=changed_files,
        deleted_tags_by_file=deleted_tags_by_file,
        diff_acks=diff_acks,
    )


def _iter_changed_lines(diff_text: str) -> Iterable[HunkLine]:
    """Yield added lines (in the new file) from a unified diff."""
    current_new = 0
    in_hunk = False
    file_path: str | None = None

    for raw_line in diff_text.splitlines():
        line = raw_line.rstrip("\r\n")

        if line.startswith("--- "):
            in_hunk = False
            continue

        if line.startswith("+++ "):
            in_hunk = False
            token = line[4:].split("\t", 1)[0].strip()
            file_path = None if token == "/dev/null" else _norm_diff_path(token, "b/")
            continue

        hunk_header_match = re.match(
            r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@",
            line,
        )
        if hunk_header_match:
            in_hunk = True
            current_new = int(hunk_header_match.group(2))
            continue

        if not in_hunk or file_path is None:
            continue

        if line.startswith(" "):
            current_new += 1
        elif line.startswith("-"):
            continue
        elif line.startswith("+"):
            yield HunkLine(file_path, current_new, line[1:])
            current_new += 1
        elif line.startswith("\\"):
            continue
        elif line == "":
            yield HunkLine(file_path, current_new, "")
            current_new += 1


# ---------------------------------------------------------------------------
# Diff-check core
# ---------------------------------------------------------------------------

@dataclass
class ChangedSymbol:
    file_path: str
    symbol: str
    line_numbers: set[int] = field(default_factory=set)
    qualified_name: str = ""
    kind: str = ""
    signature_changed: bool = False


@dataclass
class Violation:
    file_path: str
    symbol: str
    tag_type: str
    trigger: str
    constraint: str
    verify: list[str]
    uncovered: list[str]
    acked: bool = False


@dataclass
class DiffCheckResult:
    exit_code: int
    changed_symbols: list[ChangedSymbol]
    violations: list[Violation]
    acks: list[str]
    unknown_language_files: list[dict]
    report: dict
    warnings: list[Violation] = field(default_factory=list)
    affected_ui: list[dict] = field(default_factory=list)


def _extract_acks(text: str) -> set[str]:
    """Extract explicit SAC-ACK tokens from text.

    Format: ``SAC-ACK: <symbol>`` (per-symbol only; ``all`` is rejected).
    """
    acks: set[str] = set()
    for match in re.finditer(r"SAC-ACK:[ \t]*(\S+)", text, re.IGNORECASE):
        symbol = match.group(1).strip("`'\"").rstrip(".,;:)")
        if not symbol or symbol.lower() == "all":
            # Per contract C5, blanket ACK is prohibited and ignored.
            continue
        acks.add(symbol)
    return acks


def _gather_acks(base: str | None, pr_body: str | None, root: str, diff_acks: set[str] | None = None) -> set[str]:
    acks: set[str] = set(diff_acks or ())

    if base:
        try:
            result = subprocess.run(
                ["git", "log", f"{base}..HEAD", "--format=%B"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                cwd=root,
            )
            if result.returncode == 0:
                acks.update(_extract_acks(result.stdout))
        except FileNotFoundError:
            pass

    if pr_body:
        acks.update(_extract_acks(pr_body))

    return acks


def _is_self_symbol(
    cs: ChangedSymbol,
    source_file: str | None,
    source_symbol: str | None,
    source_qualified_name: str | None,
) -> bool:
    if source_file is None or cs.file_path != source_file:
        return False
    if source_qualified_name and cs.qualified_name:
        return cs.qualified_name == source_qualified_name
    return cs.symbol == source_symbol or (bool(cs.qualified_name) and cs.qualified_name == source_symbol)


def _is_covered(
    target: str,
    changed_symbols: list[ChangedSymbol],
    changed_files: set[str],
    source_file: str | None = None,
    source_symbol: str | None = None,
    source_qualified_name: str | None = None,
) -> bool:
    """Return True if ``target`` is covered per contract C16, excluding self-reference."""
    if "." in target:
        for file_path in changed_files:
            if source_file is not None and file_path == source_file:
                continue
            base = os.path.basename(file_path)
            stem = os.path.splitext(base)[0]
            if base == target or stem == target:
                return True

        owner, member = target.split(".", 1)
        for changed in changed_symbols:
            if _is_self_symbol(changed, source_file, source_symbol, source_qualified_name):
                continue
            if changed.qualified_name == target or changed.symbol == target:
                return True
            file_stem = os.path.splitext(os.path.basename(changed.file_path))[0]
            if file_stem == owner and changed.symbol == member:
                return True
        return False

    for changed in changed_symbols:
        if _is_self_symbol(changed, source_file, source_symbol, source_qualified_name):
            continue
        if changed.symbol == target or changed.qualified_name == target:
            return True
        if changed.qualified_name and changed.qualified_name.rsplit(".", 1)[-1] == target:
            return True

    for file_path in changed_files:
        if source_file is not None and file_path == source_file:
            continue
        base = os.path.basename(file_path)
        stem = os.path.splitext(base)[0]
        if stem == target or base == target:
            return True

    return False


def _is_ignored_rel(root: str, rel_path: str, ignored_keys: frozenset[str]) -> bool:
    parts = rel_path.replace("\\", "/").split("/")
    for part in parts[:-1]:
        if part in _IGNORE_DIRS or part.startswith("."):
            return True
    if ignored_keys:
        for i in range(1, len(parts)):
            dir_rel = "/".join(parts[:i])
            if normalize_repo_path(dir_rel) in ignored_keys:
                return True
            if is_scan_ignored(root, os.path.join(root, dir_rel), ignored_keys):
                return True
    return False


def _violation_to_dict(v: Violation) -> dict:
    return {
        "file_path": v.file_path,
        "symbol": v.symbol,
        "tag_type": v.tag_type,
        "trigger": v.trigger,
        "constraint": v.constraint,
        "verify": list(v.verify),
        "uncovered": list(v.uncovered),
        "acked": v.acked,
    }


# SAC:ARCH: RULE - diff_check: MUST fail closed when a changed tagged symbol lacks coverage or acknowledgement.
def diff_check(
    diff_text: str,
    root: str,
    base: str | None = None,
    pr_body: str | None = None,
) -> DiffCheckResult:
    """Run 2-pass O(N_diff) SAC diff-check over a unified diff."""
    root = os.path.abspath(root)
    parsed = _parse_diff(diff_text)
    changed_files = parsed.changed_files
    changed_lines = parsed.changed_lines
    deleted_tags_by_file = parsed.deleted_tags_by_file

    acks = _gather_acks(base, pr_body, root, diff_acks=parsed.diff_acks)
    registry_exts = _registry_extensions()
    ignored_keys = scan_ignore_keys(root)

    # Scan only existing changed files once (O(N_diff)).
    scan_targets: list[str] = []
    norm_to_rel: dict[str, str] = {}
    for file_path in sorted(changed_files):
        if _is_ignored_rel(root, file_path, ignored_keys):
            continue
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in registry_exts and ext in _NON_CODE_EXTS:
            continue
        full_path = os.path.normpath(os.path.join(root, file_path))
        if os.path.isfile(full_path):
            scan_targets.append(full_path)
            norm_to_rel[os.path.normcase(full_path)] = file_path

    scan_warnings: list[str] = []
    scanned_tags = scan_paths(scan_targets, warnings=scan_warnings)
    tags_by_file: dict[str, list[SacTag]] = {}
    for tag in scanned_tags:
        abs_tag_path = os.path.normpath(tag.file)
        rel_path = norm_to_rel.get(os.path.normcase(abs_tag_path)) or relativize_under_root(root, tag.file)
        tags_by_file.setdefault(rel_path, []).append(
            SacTag(
                file=rel_path,
                line=tag.line,
                tag_type=tag.tag_type,
                trigger=tag.trigger,
                symbol=tag.symbol,
                constraint=tag.constraint,
                verify=list(tag.verify),
                replacement=tag.replacement,
            )
        )

    unknown_language_files: list[dict] = []
    changed_symbols: list[ChangedSymbol] = []

    # Pass 1: collect changed_symbols across all changed supported files and C9 unknown-language files.
    for file_path in sorted(changed_files):
        if _is_ignored_rel(root, file_path, ignored_keys):
            continue
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in registry_exts:
            if ext not in _NON_CODE_EXTS:
                combined_tags = [
                    t.to_dict()
                    for t in (tags_by_file.get(file_path, []) + deleted_tags_by_file.get(file_path, []))
                ]
                if combined_tags:
                    unknown_language_files.append(
                        {
                            "file_path": file_path,
                            "tags": combined_tags,
                        }
                    )
            continue

        raw_lines = changed_lines.get(file_path)
        if not raw_lines:
            continue

        full_path = os.path.normpath(os.path.join(root, file_path))
        try:
            with open(full_path, "r", encoding="utf-8", errors="surrogateescape") as fh:
                file_lines = fh.readlines()
        except OSError:
            continue

        if not file_lines:
            continue

        spans = extract_declarations(file_lines, ext)
        if not spans:
            continue

        func_spans = [s for s in spans if s.kind == "function-like"]
        class_spans = [s for s in spans if s.kind == "class-like"]
        max_line = len(file_lines)
        clamped_lines = {max(1, min(ln, max_line)) for ln in raw_lines}

        symbol_map: dict[tuple[str, str], ChangedSymbol] = {}
        for line_no in sorted(clamped_lines):
            fn_hits = [s for s in func_spans if s.start_line <= line_no <= s.end_line]
            inner_fn = max(fn_hits, key=lambda s: (s.start_line, -s.end_line)) if fn_hits else None
            cls_hits = [s for s in class_spans if s.start_line <= line_no <= s.end_line]
            inner_cls = max(cls_hits, key=lambda s: (s.start_line, -s.end_line)) if cls_hits else None

            for span in (inner_fn, inner_cls):
                if span is None:
                    continue
                key = (span.qualified_name or span.name, span.kind)
                cs = symbol_map.get(key)
                if cs is None:
                    cs = ChangedSymbol(
                        file_path=file_path,
                        symbol=span.name,
                        qualified_name=span.qualified_name,
                        kind=span.kind,
                        signature_changed=False,
                    )
                    symbol_map[key] = cs
                cs.line_numbers.add(line_no)
                if span.start_line <= line_no <= span.sig_end_line:
                    cs.signature_changed = True

        changed_symbols.extend(
            sorted(
                symbol_map.values(),
                key=lambda cs: (min(cs.line_numbers) if cs.line_numbers else 0, cs.qualified_name or cs.symbol),
            )
        )

    # Pass 2: evaluate REGR rules across complete changed_symbols and deleted REGR tags.
    violations: list[Violation] = []
    warnings: list[Violation] = []
    seen_evals: set[tuple[str, int, str, str]] = set()

    for cs in changed_symbols:
        for tag in tags_by_file.get(cs.file_path, []):
            if tag.tag_type != "REGR":
                continue
            if tag.symbol != cs.symbol and (not cs.qualified_name or tag.symbol != cs.qualified_name):
                continue

            eval_key = (cs.file_path, tag.line, tag.symbol, cs.qualified_name or cs.symbol)
            if eval_key in seen_evals:
                continue
            seen_evals.add(eval_key)

            uncovered = [
                target
                for target in tag.verify
                if not _is_covered(
                    target,
                    changed_symbols,
                    changed_files,
                    source_file=cs.file_path,
                    source_symbol=cs.symbol,
                    source_qualified_name=cs.qualified_name,
                )
            ]
            if not uncovered:
                continue

            ack_candidates = {tag.symbol, cs.symbol}
            if cs.qualified_name:
                ack_candidates.add(cs.qualified_name)
            if "." in tag.symbol:
                ack_candidates.add(tag.symbol.rsplit(".", 1)[-1])
            if acks & ack_candidates:
                continue

            item = Violation(
                file_path=cs.file_path,
                symbol=tag.symbol,
                tag_type=tag.tag_type,
                trigger=tag.trigger,
                constraint=tag.constraint,
                verify=list(tag.verify),
                uncovered=uncovered,
                acked=False,
            )
            if tag.trigger.upper() == "CRITICAL" or cs.signature_changed:
                violations.append(item)
            else:
                warnings.append(item)

    for file_path in sorted(deleted_tags_by_file):
        if _is_ignored_rel(root, file_path, ignored_keys):
            continue
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in registry_exts:
            continue
        surviving_regr = {
            (t.symbol, t.tag_type)
            for t in tags_by_file.get(file_path, [])
            if t.tag_type == "REGR"
        }
        for del_tag in deleted_tags_by_file[file_path]:
            if (del_tag.symbol, "REGR") in surviving_regr:
                continue
            ack_candidates = {del_tag.symbol}
            if "." in del_tag.symbol:
                ack_candidates.add(del_tag.symbol.rsplit(".", 1)[-1])
            if acks & ack_candidates:
                continue
            uncovered = [
                target
                for target in del_tag.verify
                if not _is_covered(
                    target,
                    changed_symbols,
                    changed_files,
                    source_file=file_path,
                    source_symbol=del_tag.symbol,
                )
            ]
            if not uncovered:
                uncovered = [f"deleted_regr:{del_tag.symbol}"]
            violations.append(
                Violation(
                    file_path=file_path,
                    symbol=del_tag.symbol,
                    tag_type=del_tag.tag_type,
                    trigger=del_tag.trigger,
                    constraint=del_tag.constraint,
                    verify=list(del_tag.verify),
                    uncovered=uncovered,
                    acked=False,
                )
            )

    violations.sort(key=lambda v: (v.file_path, v.symbol, v.trigger))
    warnings.sort(key=lambda w: (w.file_path, w.symbol, w.trigger))
    unknown_language_files.sort(key=lambda u: u["file_path"])

    affected_ui: list[dict] = []
    if changed_symbols:
        ui_tags = scan_ui_tags(root)
        if ui_tags:
            domains = parse_sac_domains(root, tolerant=True)
            seen_ui: set[tuple[str, int, str, str]] = set()
            for cs in changed_symbols:
                for ui_tag in ui_tags:
                    ui_rel = relativize_under_root(root, ui_tag.file)
                    if ui_rel == cs.file_path:
                        continue
                    if not any(
                        ui_trigger_matches_symbol(tok, cs.symbol, cs.qualified_name)
                        for tok in ui_tag.ui_triggers
                    ):
                        continue
                    key = (ui_rel, ui_tag.line, cs.file_path, cs.qualified_name or cs.symbol)
                    if key in seen_ui:
                        continue
                    seen_ui.add(key)
                    covering = domains_covering_filepath(domains, ui_rel) if domains else []
                    affected_ui.append(
                        {
                            "domain_file": cs.file_path,
                            "domain_symbol": cs.qualified_name or cs.symbol,
                            "ui_file": ui_rel,
                            "ui_line": ui_tag.line,
                            "ui_symbol": ui_tag.symbol,
                            "trigger": ui_tag.trigger,
                            "screen": list(ui_tag.ui_screens),
                            "ui_domain": covering[0] if len(covering) == 1 else (covering or None),
                        }
                    )
            affected_ui.sort(key=lambda item: (item["ui_file"], item["ui_line"], item["domain_symbol"]))

    blocked = bool(violations) or bool(unknown_language_files)
    exit_code = 1 if blocked else 0

    report = {
        "exit_code": exit_code,
        "changed_files": sorted(changed_files),
        "changed_symbols": [
            {
                "file_path": cs.file_path,
                "symbol": cs.symbol,
                "qualified_name": cs.qualified_name,
                "kind": cs.kind,
                "signature_changed": cs.signature_changed,
                "lines": sorted(cs.line_numbers),
            }
            for cs in changed_symbols
        ],
        "acks": sorted(acks),
        "violations": [_violation_to_dict(v) for v in violations],
        "warnings": [_violation_to_dict(w) for w in warnings],
        "unknown_language_files": unknown_language_files,
        "affected_ui": affected_ui,
    }

    return DiffCheckResult(
        exit_code=exit_code,
        changed_symbols=changed_symbols,
        violations=violations,
        acks=sorted(acks),
        unknown_language_files=unknown_language_files,
        report=report,
        warnings=warnings,
        affected_ui=affected_ui,
    )


# SAC:ARCH: RULE - _git_diff: MUST call git non-interactively with explicit utf-8 decoding and surface failures.
def _git_diff(base: str, root: str) -> str:
    """Return unified diff from ``base`` to HEAD."""
    try:
        result = subprocess.run(
            ["git", "diff", f"{base}...HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            cwd=root,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("git executable not found") from exc

    if result.returncode != 0:
        raise RuntimeError(
            f"git diff failed (exit {result.returncode}): {result.stderr.strip()}"
        )

    return result.stdout


# SAC:ARCH: RULE - run_diff_check: MUST return nonzero exit when violations exist and never execute tests.
def run_diff_check(
    patch: str | None,
    base: str | None,
    root: str,
    pr_body: str | None,
    json_output: bool = False,
) -> tuple[int, str]:
    """High-level entry point used by the CLI.

    Returns ``(exit_code, output)``.
    """
    if patch is not None and base is not None:
        raise ValueError("use either --patch or --base, not both")

    if patch is not None:
        try:
            with open(patch, "r", encoding="utf-8") as fh:
                diff_text = fh.read()
        except OSError as exc:
            raise RuntimeError(f"cannot read patch file: {exc}") from exc
    elif base is not None:
        diff_text = _git_diff(base, root)
    else:
        raise ValueError("either --patch or --base is required")

    result = diff_check(diff_text, root, base=base, pr_body=pr_body)

    if json_output:
        return result.exit_code, json.dumps(result.report, indent=1)

    lines: list[str] = []
    lines.append(f"SAC diff-check: exit {result.exit_code}")
    lines.append("")

    if result.acks:
        lines.append("ACKs recognized:")
        for ack in result.acks:
            lines.append(f"  - SAC-ACK: {ack}")
        lines.append("")

    if result.unknown_language_files:
        lines.append("FAIL CLOSED - changed files in unsupported languages with SAC tags:")
        for entry in result.unknown_language_files:
            lines.append(f"  {entry['file_path']}")
            for tag in entry["tags"]:
                lines.append(
                    f"    {tag['file']}:{tag['line']} SAC:{tag['tag_type']} - {tag['symbol']}"
                )
        lines.append("")

    if result.violations:
        lines.append("REGR violations (blocked):")
        for v in result.violations:
            status = "ACKED" if v.acked else "NOT ACKED"
            lines.append(f"  {v.file_path}:{v.symbol} [{status}]")
            lines.append(f"    constraint: {v.constraint}")
            lines.append(f"    verify: {', '.join(v.verify)}")
            lines.append(f"    uncovered: {', '.join(v.uncovered)}")
        lines.append("")

    if result.warnings:
        lines.append("REGR warnings (non-blocking advisories):")
        for w in result.warnings:
            lines.append(f"  {w.file_path}:{w.symbol} [WARNING]")
            lines.append(f"    constraint: {w.constraint}")
            lines.append(f"    verify: {', '.join(w.verify)}")
            lines.append(f"    uncovered: {', '.join(w.uncovered)}")
        lines.append("")

    if not result.unknown_language_files and not result.violations:
        lines.append("No SAC violations found.")
        lines.append("")

    if result.affected_ui:
        lines.append("Affected UI screens/widgets (advisory):")
        for ui in result.affected_ui:
            screens = ",".join(ui.get("screen") or []) or "-"
            dom_label = ui.get("ui_domain")
            if isinstance(dom_label, list):
                dom_label = ",".join(dom_label)
            dom_txt = f" ui_domain={dom_label}" if dom_label else ""
            lines.append(
                f"  {ui['ui_file']}:{ui['ui_line']} [{ui['trigger']}/{ui['ui_symbol']}] "
                f"screen={screens}{dom_txt} <- {ui['domain_symbol']}"
            )
        lines.append("")

    lines.append("Changed symbols:")
    for cs in result.changed_symbols:
        lines.append(
            f"  {cs.file_path}:{cs.symbol} (lines {sorted(cs.line_numbers)})"
        )

    return result.exit_code, "\n".join(lines)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="SAC diff-check")
    parser.add_argument("--patch", help="Path to unified diff patch file")
    parser.add_argument("--base", help="Git base ref (e.g. origin/main)")
    parser.add_argument("--root", default=os.getcwd(), help="Project root")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args()

    try:
        exit_code, output = run_diff_check(
            patch=args.patch,
            base=args.base,
            root=args.root,
            pr_body=os.environ.get("SAC_PR_BODY"),
            json_output=args.json,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)

    print(output)
    sys.exit(exit_code)
