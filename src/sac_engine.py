"""Semantic Architecture Context (SAC) engine.

Stateless scanner/parser for SAC tags embedded in source-code comments.
Pure Python 3.12 stdlib; no third-party dependencies.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

# Default Context payload budget (bytes). Override via SAC_CONTEXT_MAX_BYTES (wins) or the
# index preamble line `context_max_bytes: <int>` (project-owned, survives the mirror).
# Overflow returns a partial overlay (payload_status OVER_BUDGET): hop1 compacted
# first, then constraints cut by priority REGR > DEPRECATED > ARCH into
# omitted_constraints[]. Never zero rules, never silent truncation.
DEFAULT_CONTEXT_MAX_BYTES = 12288

_OVERFLOW_PRIORITY = {"REGR": 0, "DEPRECATED": 1, "ARCH": 2}
_OVERFLOW_ACTION = (
    "Payload over SAC_CONTEXT_MAX_BYTES: hop1 lists only symbol/file/line; "
    "call get_sac_constraints(symbol, file) for every omitted_constraints[] item "
    "and for any hop1 target the change touches."
)


# Canonical form:  <marker> SAC:<TAG>: <TRIGGER> - <Symbol>: <Constraint>
# where <marker> is the language's inline comment token (// or #).
_CANONICAL_RE = re.compile(
    r"^(?P<marker>\s*(?://|#)\s*)"
    r"SAC:(?P<tag>ARCH|REGR|DEPRECATED|UI):\s+"
    r"(?P<trigger>\S+)\s+"
    r"-\s+"
    r"(?P<symbol>[^:]+):\s*"
    r"(?P<constraint>.*)$"
)

_SAC_HEADER_RE = re.compile(r"^\s*(?://|#)\s*SAC:")

TOK = r"[A-Za-z_][A-Za-z0-9_.$-]*"

# Legacy REGR form, still parsed per contract C6:
#   // SAC:REGR: <TRIGGER> - If modifying <symbol>, ... verify: a, b.
_LEGACY_REGR_RE = re.compile(
    r"SAC:REGR:\s+(?P<trigger>\S+)\s+"
    r"-\s+"
    r"If modifying\s+(?P<symbol>[^,]+),\s+"
    r".*?"
    r"(?:verify|MUST verify|you MUST verify):\s*(?P<verify>.+)",
    re.IGNORECASE,
)

# Last `verify:` on the line, terminal, comma-separated, optional trailing dot.
_VERIFY_TERMINAL_RE = re.compile(
    r".*\bverify:\s*(?P<targets>" + TOK + r"(?:\s*,\s*" + TOK + r")*)\s*$",
    re.IGNORECASE,
)

_REPLACEMENT_TERMINAL_RE = re.compile(
    r".*\breplacement:\s*(?P<target>[A-Za-z0-9_.$:/-]+)\.?\s*$",
    re.IGNORECASE,
)

# Directories that never contain SAC tags we care about.
_IGNORE_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        "build",
        "dist",
        ".dart_tool",
        "Pods",
        ".gradle",
        "coverage",
        "__pycache__",
        ".venv",
        "vendor",
        ".pub-cache",
        "sac-context",
        ".context",
    }
)

_DEFAULT_WARNINGS_CAP = 20

# Default extensions scanned for SAC tags.
_DEFAULT_EXTS = frozenset(
    {
        ".dart",
        ".py",
        ".ps1",
        ".js",
        ".jsx",
        ".mjs",
        ".ts",
        ".tsx",
        ".kt",
        ".swift",
        ".java",
        ".go",
        ".rs",
        ".cs",
        ".c",
        ".cc",
        ".cpp",
        ".h",
        ".hpp",
    }
)

# One-hop expansion cap per contract C12.
_HOP1_CAP = 10

# Known SAC tag types and canonical trigger matrix.
# _RULE_TAGS enter rule budget (context constraints[]) and capillarity contracts.
_RULE_TAGS = frozenset({"ARCH", "REGR", "DEPRECATED"})
_KNOWN_TAGS = frozenset({"ARCH", "REGR", "DEPRECATED", "UI"})
_ALLOWED_TRIGGERS = {
    "ARCH": ("RULE", "CONSTRAINT"),
    "REGR": ("WARNING", "CRITICAL"),
    "DEPRECATED": ("WARNING", "CRITICAL"),
    "UI": ("SCREEN", "FLOW", "ACTION"),
}
_UI_SCREEN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_UI_DOMAIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_UI_TOK_RE = re.compile(r"^" + TOK + r"$")
_ARCH_IMPERATIVE_RE = re.compile(r"\b(?:MUST|NEVER|ONLY)\b")
_FORBIDDEN_NARRATIVE_RE = re.compile(
    r"\b(?:"
    r"guardi[ãa]o(?:\s+de)?|"
    r"guardian(?:\s+of)?|"
    r"respons[áa]vel\s+por|"
    r"responsible\s+for|"
    r"para\s+que|"
    r"so\s+that|"
    r"a\s+fim\s+de|"
    r"in\s+order\s+to|"
    r"porque|"
    r"because|"
    r"servir\s+de|"
    r"servir\s+como|"
    r"act\s+as|"
    r"serve\s+as"
    r")\b",
    re.IGNORECASE,
)
_MAX_CONSTRAINT_WORDS = 25
# Terminal verify:/replacement: clauses are targets, not prose; they do not count toward the cap.
_TERMINAL_CLAUSE_RE = re.compile(r"\b(?:verify|replacement):.*$", re.IGNORECASE)
_FORBIDDEN_MARKUP_RE = re.compile(r"[`\[\]{}]")


def constraint_word_count(constraint: str) -> int:
    """Words counted against _MAX_CONSTRAINT_WORDS (terminal verify:/replacement: excluded)."""
    return len(_TERMINAL_CLAUSE_RE.sub("", constraint).split())


@dataclass(frozen=True)
class SacTag:
    file: str
    line: int
    tag_type: str
    trigger: str
    symbol: str
    constraint: str
    verify: list[str] = field(default_factory=list)
    replacement: str | None = None
    ui_screens: list[str] = field(default_factory=list)
    ui_triggers: list[str] = field(default_factory=list)
    ui_domains: list[str] = field(default_factory=list)
    ui_keys: list[str] = field(default_factory=list)
    ui_slot_errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = {
            "file": self.file,
            "line": self.line,
            "tag_type": self.tag_type,
            "trigger": self.trigger,
            "symbol": self.symbol,
            "constraint": self.constraint,
            "verify": list(self.verify),
        }
        if self.replacement is not None:
            data["replacement"] = self.replacement
        if self.tag_type == "UI":
            if self.ui_screens:
                data["screen"] = list(self.ui_screens)
            if self.ui_triggers:
                data["triggers"] = list(self.ui_triggers)
            if self.ui_domains:
                data["domain"] = list(self.ui_domains)
            if self.ui_keys:
                data["keys"] = list(self.ui_keys)
        return data


def _strip_trailing_punctuation(targets: str) -> str:
    """Remove trailing dot/semicolon from a comma-separated verify list."""
    return targets.rstrip(".;")


def _parse_verify(constraint: str) -> list[str]:
    """Extract the terminal verify: list from a constraint string.

    Returns an empty list if no verify clause is present.
    """
    match = _VERIFY_TERMINAL_RE.match(constraint)
    if not match:
        return []
    raw = _strip_trailing_punctuation(match.group("targets"))
    return [item.strip() for item in raw.split(",") if item.strip()]


def _parse_ui_slots(
    constraint: str,
) -> tuple[list[str], list[str], list[str], list[str], list[str]]:
    """Parse closed `;`-separated slots for SAC:UI tags."""
    screens: list[str] = []
    triggers: list[str] = []
    domains: list[str] = []
    keys: list[str] = []
    errors: list[str] = []

    raw = constraint.strip()
    if not raw:
        return screens, triggers, domains, keys, ["ui_slot_invalid reason=empty_slots"]

    parts = [p.strip() for p in raw.split(";")]
    if parts and parts[-1] == "":
        parts = parts[:-1]

    seen_slots: set[str] = set()
    for part in parts:
        if not part:
            errors.append("ui_slot_invalid reason=empty_segment")
            continue
        if part.lower().startswith("screen="):
            slot = "screen"
            val = part[len("screen=") :].strip()
        elif ":" in part:
            key_raw, val_raw = part.split(":", 1)
            slot = key_raw.strip().lower()
            val = val_raw.strip()
        else:
            errors.append(f"ui_slot_invalid segment={part!r}")
            continue

        if slot not in {"screen", "triggers", "domain", "keys"}:
            errors.append(f"ui_slot_invalid slot={slot!r}")
            continue
        if slot in seen_slots:
            errors.append(f"ui_slot_invalid reason=duplicate_slot slot={slot}")
            continue
        seen_slots.add(slot)

        items = [item.strip() for item in val.split(",") if item.strip()]
        if not items:
            errors.append(f"ui_slot_invalid reason=empty_value slot={slot}")
            continue

        if slot == "screen":
            for item in items:
                if not _UI_SCREEN_RE.match(item):
                    errors.append(f"ui_slot_invalid slot=screen value={item!r}")
                else:
                    screens.append(item)
        elif slot == "triggers":
            for item in items:
                if not _UI_TOK_RE.match(item):
                    errors.append(f"ui_slot_invalid slot=triggers value={item!r}")
                else:
                    triggers.append(item)
        elif slot == "domain":
            for item in items:
                if not _UI_DOMAIN_RE.match(item):
                    errors.append(f"ui_slot_invalid slot=domain value={item!r}")
                else:
                    domains.append(item)
        elif slot == "keys":
            for item in items:
                if _FORBIDDEN_MARKUP_RE.search(item):
                    errors.append(f"ui_slot_invalid slot=keys value={item!r}")
                else:
                    keys.append(item)

    return screens, triggers, domains, keys, errors


def _parse_canonical(line: str) -> SacTag | None:
    match = _CANONICAL_RE.match(line)
    if not match:
        return None
    tag_type = match.group("tag")
    constraint = match.group("constraint").strip()
    verify: list[str] = []
    replacement: str | None = None
    ui_screens: list[str] = []
    ui_triggers: list[str] = []
    ui_domains: list[str] = []
    ui_keys: list[str] = []
    ui_slot_errors: list[str] = []
    if tag_type == "REGR":
        verify = _parse_verify(constraint)
    elif tag_type == "DEPRECATED":
        replacement_match = _REPLACEMENT_TERMINAL_RE.match(constraint)
        if replacement_match:
            replacement = replacement_match.group("target")
    elif tag_type == "UI":
        ui_screens, ui_triggers, ui_domains, ui_keys, ui_slot_errors = _parse_ui_slots(constraint)
    return SacTag(
        file="",
        line=0,
        tag_type=tag_type,
        trigger=match.group("trigger"),
        symbol=match.group("symbol").strip(),
        constraint=constraint,
        verify=verify,
        replacement=replacement,
        ui_screens=ui_screens,
        ui_triggers=ui_triggers,
        ui_domains=ui_domains,
        ui_keys=ui_keys,
        ui_slot_errors=ui_slot_errors,
    )


def _parse_legacy_regr(line: str) -> SacTag | None:
    match = _LEGACY_REGR_RE.search(line)
    if not match:
        return None
    line_stripped = line.strip()
    return SacTag(
        file="",
        line=0,
        tag_type="REGR",
        trigger=match.group("trigger"),
        symbol=match.group("symbol").strip(),
        constraint=match.group(0).strip(),
        verify=_parse_verify(line_stripped),
    )


def _tag_contract_warnings(tag: SacTag) -> list[str]:
    """Return canonical contract warnings without hiding a parseable tag."""
    warnings: list[str] = []
    allowed = _ALLOWED_TRIGGERS[tag.tag_type]
    if tag.trigger not in allowed:
        warnings.append(
            f"invalid_trigger tag={tag.tag_type} trigger={tag.trigger} "
            f"allowed={'|'.join(allowed)}"
        )
    if _FORBIDDEN_MARKUP_RE.search(tag.constraint):
        warnings.append(f"forbidden_markup_in_constraint symbol={tag.symbol}")

    if tag.tag_type == "UI":
        for err in tag.ui_slot_errors:
            warnings.append(f"{err} symbol={tag.symbol}")
        trig = tag.trigger.upper()
        if trig in {"SCREEN", "FLOW"} and not tag.ui_screens:
            warnings.append(f"ui_screen_required symbol={tag.symbol}")
        if trig in {"SCREEN", "ACTION"} and not tag.ui_triggers:
            warnings.append(f"ui_triggers_required symbol={tag.symbol}")
        if trig == "FLOW" and not tag.ui_triggers and not tag.ui_domains:
            warnings.append(f"ui_flow_target_required symbol={tag.symbol}")
        return warnings

    if tag.tag_type == "ARCH" and not _ARCH_IMPERATIVE_RE.search(tag.constraint):
        warnings.append("arch_imperative_required")
    if tag.tag_type == "REGR":
        if not tag.verify:
            warnings.append("regr_verify_required")
        elif tag.constraint.rstrip().endswith((".", ";", ":")):
            warnings.append(f"regr_verify_trailing_punctuation symbol={tag.symbol}")
    if tag.tag_type == "DEPRECATED" and tag.replacement is None:
        warnings.append("deprecated_replacement_required")

    narrative_match = _FORBIDDEN_NARRATIVE_RE.search(tag.constraint)
    if narrative_match:
        warnings.append(
            f"verbose_narrative_constraint symbol={tag.symbol} "
            f"term='{narrative_match.group(0)}'"
        )

    words_count = constraint_word_count(tag.constraint)
    if words_count > _MAX_CONSTRAINT_WORDS:
        warnings.append(
            f"constraint_too_verbose symbol={tag.symbol} "
            f"words={words_count} max={_MAX_CONSTRAINT_WORDS}"
        )

    return warnings


def _parse_line(line: str) -> tuple[SacTag | None, list[str]]:
    """Parse a SAC line and return every canonical contract warning."""
    if not _is_sac_header(line):
        return None, []

    if "If modifying" in line:
        tag = _parse_legacy_regr(line)
        if tag is not None:
            return tag, _tag_contract_warnings(tag)

    tag = _parse_canonical(line)
    if tag is not None:
        return tag, _tag_contract_warnings(tag)

    tag = _parse_legacy_regr(line)
    if tag is not None:
        return tag, _tag_contract_warnings(tag)

    # A SAC marker is present but did not match any supported grammar.
    return None, ["unsupported_sac_grammar"]


def _is_sac_header(line: str) -> bool:
    """Return True if the line starts with a comment SAC marker."""
    return bool(_SAC_HEADER_RE.match(line))


def _extract_unknown_tag_warning(line: str, file: str, line_no: int) -> str | None:
    """If a SAC marker names an unknown tag type, build a warning."""
    if not _is_sac_header(line):
        return None
    # Cheap scan: SAC:<TAG>:
    m = re.search(r"SAC:([A-Za-z0-9_]+):", line)
    if not m:
        return None
    tag_type = m.group(1)
    if tag_type not in _KNOWN_TAGS:
        return f"{file}:{line_no}: unknown_tag SAC:{tag_type}"
    return None


def _scan_file(path: str, warnings: list[str]) -> list[SacTag]:
    """Scan a single file for SAC tags."""
    # Every tag path and scan warning is emitted POSIX (`/`), whatever the host separator.
    path = path.replace(os.sep, "/")
    tags: list[SacTag] = []
    try:
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as fh:
            lines = fh.readlines()
    except UnicodeDecodeError as exc:
        warnings.append(f"{path}:0: decode_error {exc}")
        return tags
    except OSError as exc:
        warnings.append(f"{path}:0: read_error {exc}")
        return tags

    for line_no, raw_line in enumerate(lines, start=1):
        line = raw_line.rstrip("\n")
        if not _is_sac_header(line):
            continue

        unknown_warning = _extract_unknown_tag_warning(line, path, line_no)
        if unknown_warning:
            warnings.append(unknown_warning)

        tag, parse_warnings = _parse_line(line)
        if tag is not None:
            tags.append(
                SacTag(
                    file=path,
                    line=line_no,
                    tag_type=tag.tag_type,
                    trigger=tag.trigger,
                    symbol=tag.symbol,
                    constraint=tag.constraint,
                    verify=tag.verify,
                    replacement=tag.replacement,
                    ui_screens=tag.ui_screens,
                    ui_triggers=tag.ui_triggers,
                    ui_domains=tag.ui_domains,
                    ui_keys=tag.ui_keys,
                    ui_slot_errors=tag.ui_slot_errors,
                )
            )
            warnings.extend(
                f"{path}:{line_no}: {warning}" for warning in parse_warnings
            )
        elif parse_warnings and not unknown_warning:
            # A known-tag line that still failed grammar is reported; unknown
            # tags are already reported as unknown_tag (C11).
            warnings.extend(
                f"{path}:{line_no}: {warning}" for warning in parse_warnings
            )

    return tags


# SAC:ARCH: RULE - scan: MUST scan only supported files and report grammar errors with file and line.
def scan(
    root: str,
    extra_exts: Iterable[str] | None = None,
    ignore_dirs: Iterable[str] | None = None,
    warnings: list[str] | None = None,
) -> list[SacTag]:
    """Recursively scan ``root`` for SAC tags.

    Args:
        root: Directory to scan.
        extra_exts: Additional file extensions to include.
        ignore_dirs: Directory names to skip. Defaults to a sensible set.
        warnings: Mutable list to collect warnings.

    Returns:
        A list of ``SacTag`` objects found under ``root``.
    """
    allowed_exts = set(_DEFAULT_EXTS)
    if extra_exts:
        allowed_exts.update(ext if ext.startswith(".") else f".{ext}" for ext in extra_exts)

    skip_dirs = set(_IGNORE_DIRS)
    if ignore_dirs:
        skip_dirs.update(ignore_dirs)

    from sac_domains import is_scan_ignored, scan_ignore_keys

    ignored = scan_ignore_keys(root)
    warnings = warnings if warnings is not None else []
    tags: list[SacTag] = []

    for dirpath, dirnames, filenames in os.walk(root):
        # Filter in-place so os.walk does not descend into ignored dirs (names + index `scan_ignore:`).
        dirnames[:] = [
            d for d in dirnames
            if d not in skip_dirs and not is_scan_ignored(root, os.path.join(dirpath, d), ignored)
        ]

        for filename in filenames:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in allowed_exts:
                continue
            full_path = os.path.normpath(os.path.join(dirpath, filename))
            tags.extend(_scan_file(full_path, warnings))

    return tags


_DECL_SPAN_CACHE: dict[str, tuple[int, int, list[Any]]] = {}


def _cached_file_declarations(path: str) -> list[Any]:
    """Return cached lexical DeclSpan entries for ``path`` keyed by (mtime_ns, size)."""
    norm_path = os.path.normpath(path)
    try:
        st = os.stat(norm_path)
    except OSError:
        return []
    sig = (st.st_mtime_ns, st.st_size)
    cached = _DECL_SPAN_CACHE.get(norm_path)
    if cached is not None and cached[0] == sig[0] and cached[1] == sig[1]:
        return cached[2]
    from sac_repo_map import extract_file_declarations

    spans = extract_file_declarations(norm_path)
    _DECL_SPAN_CACHE[norm_path] = (sig[0], sig[1], spans)
    return spans


def _tag_matches_owner(tag: SacTag, owner: str) -> bool:
    """True when ``tag`` belongs to ``owner`` via file stem, declaration span, or enclosing class-like span."""
    if os.path.splitext(os.path.basename(tag.file))[0] == owner:
        return True
    spans = _cached_file_declarations(tag.file)
    if not spans:
        return False
    below = [d for d in spans if d.start_line >= tag.line]
    if below:
        first_line = min(d.start_line for d in below)
        for d in below:
            if (
                d.start_line == first_line
                and d.name == tag.symbol
                and d.qualified_name == f"{owner}.{tag.symbol}"
            ):
                return True
    enclosing = [
        d for d in spans if d.kind == "class-like" and d.start_line <= tag.line <= d.end_line
    ]
    if enclosing:
        innermost = max(enclosing, key=lambda d: (d.start_line, -d.end_line))
        if innermost.name == owner:
            return True
    return False


def _symbol_matches_tag(symbol: str, tag: SacTag) -> bool:
    """Match exact symbol, qualified ``Owner.member`` -> ``member``, or bare ``member`` -> ``Owner.member``."""
    if tag.symbol == symbol:
        return True
    if "." in symbol:
        owner, member = symbol.rsplit(".", 1)
        return tag.symbol == member and _tag_matches_owner(tag, owner)
    return "." in tag.symbol and tag.symbol.rsplit(".", 1)[-1] == symbol


def _lookup_symbol(
    symbol: str,
    tags: list[SacTag],
    filepath: str | None = None,
) -> list[SacTag]:
    """Return all tags matching ``symbol`` (and optionally filtered by filepath)."""
    norm_filter = filepath.replace(os.sep, "/") if filepath is not None else None
    matches: list[SacTag] = []
    for tag in tags:
        if norm_filter is not None and tag.file.replace(os.sep, "/") != norm_filter:
            continue
        if _symbol_matches_tag(symbol, tag):
            matches.append(tag)
    return matches


def _expand_hop1(
    tag: SacTag,
    all_tags: list[SacTag],
    warnings: list[str],
    cap: int = _HOP1_CAP,
) -> tuple[list[dict], bool]:
    """Expand 1-hop dependencies for a REGR tag.

    Returns a tuple of (hop1_entries, truncated).
    """
    hop1: list[dict] = []
    if tag.tag_type != "REGR" or not tag.verify:
        return hop1, False

    truncated = False
    for target in tag.verify:
        if len(hop1) >= cap:
            truncated = True
            break

        target_matches = [
            t
            for t in _lookup_symbol(target, all_tags)
            if not (t.file == tag.file and t.line == tag.line and t.symbol == tag.symbol)
        ]
        if target_matches:
            for target_tag in target_matches:
                if len(hop1) >= cap:
                    truncated = True
                    break
                hop1.append(
                    {
                        "symbol": target,
                        "found": True,
                        "match": target_tag.to_dict(),
                    }
                )
        else:
            hop1.append(
                {
                    "symbol": target,
                    "found": False,
                    "matches": [],
                    "untagged": True,
                }
            )

    return hop1, truncated


def _normalize_filepath(root: str, filepath: str) -> str:
    """Resolve ``filepath`` relative to ``root`` when not absolute."""
    filepath = os.path.normpath(filepath)
    if not os.path.isabs(filepath):
        filepath = os.path.normpath(os.path.join(root, filepath))
    return filepath


def _needs_hop1_root_scan(matches: list[SacTag]) -> bool:
    """True when any match is REGR with verify targets (hop1 needs root index)."""
    return any(tag.tag_type == "REGR" and tag.verify for tag in matches)


def scan_paths(
    paths: Iterable[str],
    warnings: list[str] | None = None,
) -> list[SacTag]:
    """Scan an explicit file list (Discover / scoped hop1)."""
    warnings = warnings if warnings is not None else []
    tags: list[SacTag] = []
    for path in paths:
        if not path or not os.path.isfile(path):
            continue
        tags.extend(_scan_file(os.path.normpath(path), warnings))
    return tags


def discover_domain(
    root: str,
    domain_id: str,
) -> dict:
    """Discover SAC tags only under domain files: (no full-repo walk).

    Token-slim inventory cards (L1): file, line, tag_type, symbol.
    REGR may include verify[]. Constraint/trigger live in Verify (L2).
    """
    from sac_domains import (
        DISCOVER_HINT,
        domain_id_required_error,
        relativize_under_root,
        resolve_domain,
        sac_domains_index_rel,
    )

    wanted = (domain_id or "").strip()
    if not wanted:
        return domain_id_required_error()

    match, err = resolve_domain(root, wanted, mode="discover")
    if err is not None:
        return err

    warnings: list[str] = []
    files_rel = [str(f).replace("\\", "/") for f in (match.get("files") or [])]
    missing_files: list[str] = []
    abs_paths: list[str] = []
    for rel in files_rel:
        abs_path = os.path.normpath(os.path.join(root, rel))
        if not os.path.isfile(abs_path):
            missing_files.append(rel)
            continue
        abs_paths.append(abs_path)

    tags = scan_paths(abs_paths, warnings)
    compact: list[dict] = []
    for tag in tags:
        entry = {
            "file": relativize_under_root(root, tag.file),
            "line": tag.line,
            "tag_type": tag.tag_type,
            "symbol": tag.symbol,
        }
        if tag.tag_type == "UI":
            entry["trigger"] = tag.trigger
            if tag.ui_screens:
                entry["screen"] = list(tag.ui_screens)
            if tag.ui_triggers:
                entry["triggers"] = list(tag.ui_triggers)
            if tag.ui_domains:
                entry["domain"] = list(tag.ui_domains)
        if tag.verify:
            entry["verify"] = list(tag.verify)
        if tag.replacement is not None:
            entry["replacement"] = tag.replacement
        compact.append(entry)

    return {
        "mode": "discover",
        "domain_id": match.get("domain_id"),
        "index": sac_domains_index_rel(root),
        "files_listed": len(files_rel),
        "files_scanned": len(abs_paths),
        "missing_files": missing_files,
        "tag_count": len(compact),
        "tags": compact,
        "warnings": warnings,
        "pause_hint": DISCOVER_HINT,
        "hint_tool": "get_sac_constraints",
    }


# SAC:ARCH: RULE - build_domain_context: MUST honor the context byte budget and drop lower-priority constraints first.
def build_domain_context(
    root: str,
    domain_id: str,
    enforce_contract: bool = True,
    include_ui: bool = False,
) -> dict:
    """Build a compact overlay from anchors plus every REGR/DEPRECATED tag."""
    from sac_domains import (
        domain_id_required_error,
        relativize_under_root,
        resolve_domain,
    )

    wanted = (domain_id or "").strip()
    if not wanted:
        return domain_id_required_error()

    domain, err = resolve_domain(root, wanted, mode="context")
    if err is not None:
        return err

    if enforce_contract and os.environ.get("SAC_ENFORCE_DOMAIN_CONTRACT", "1") != "0":
        has_claims = bool(domain.get("coverage_claims") or domain.get("coverage_claims_raw"))
        if has_claims:
            cap_contract = assess_domain_capillarity(root, wanted)
            if cap_contract.get("status") != "UNRATED" and cap_contract.get("quality_status") == "FAIL":
                reasons: list[str] = []
                if cap_contract.get("fitness_status") and cap_contract.get("fitness_status") != "FIT":
                    reasons.append(f"fitness_status: {cap_contract['fitness_status']}")
                if cap_contract.get("missing_roles"):
                    reasons.append(f"missing_roles: {', '.join(cap_contract['missing_roles'])}")
                if cap_contract.get("uncovered_scenarios"):
                    reasons.append(f"uncovered_scenarios: {', '.join(cap_contract['uncovered_scenarios'])}")
                if cap_contract.get("non_contract_tag_count", 0) > 0:
                    reasons.append(f"non_contract_tag_count: {cap_contract['non_contract_tag_count']}")
                if cap_contract.get("invalid_claims"):
                    reasons.append(f"invalid_claims: {', '.join(cap_contract['invalid_claims'])}")
                return {
                    "error": True,
                    "code": "domain_contract_violation",
                    "domain_id": wanted,
                    "quality_status": "FAIL",
                    "status": cap_contract.get("status"),
                    "fitness_status": cap_contract.get("fitness_status"),
                    "reasons": reasons,
                    "message": f"Contrato de coverage_claims do domínio '{wanted}' falhou na validação de capilaridade ({'; '.join(reasons)}).",
                    "pause_hint": f"Execute 'sac-onboard mode=ASSESS' para auditar e alinhar os claims do domínio '{wanted}' antes de editar código.",
                    "hint_tool": "assess_sac_capillarity",
                }

    warnings: list[str] = []
    files_rel = [str(f).replace("\\", "/") for f in (domain.get("files") or [])]
    missing_files: list[str] = []
    abs_paths: list[str] = []
    for rel in files_rel:
        abs_path = os.path.normpath(os.path.join(root, rel))
        if not os.path.isfile(abs_path):
            missing_files.append(rel)
            continue
        abs_paths.append(abs_path)

    tags = scan_paths(abs_paths, warnings)
    rule_tags = [tag for tag in tags if tag.tag_type in _RULE_TAGS]
    ui_tags = [tag for tag in tags if tag.tag_type == "UI"]
    anchors = [str(s) for s in (domain.get("anchor_symbols") or [])]
    anchor_set = set(anchors)
    matched_anchor_symbols = set(anchor_set)
    for anchor in anchors:
        for matched_tag in _lookup_symbol(anchor, rule_tags):
            matched_anchor_symbols.add(matched_tag.symbol)

    contract_gated_tags = [
        tag
        for tag in rule_tags
        if (tag.symbol in matched_anchor_symbols or tag.tag_type in {"REGR", "DEPRECATED"})
    ]
    supplemental_arch_tags = [
        tag
        for tag in rule_tags
        if not (tag.symbol in matched_anchor_symbols or tag.tag_type in {"REGR", "DEPRECATED"})
    ]
    selected = contract_gated_tags + supplemental_arch_tags
    tagged_symbols = {tag.symbol for tag in rule_tags}
    constraints: list[dict] = []
    any_truncated = False
    indexed_domain_tags: list[SacTag] | None = None

    for tag in selected:
        hop1, truncated = _expand_hop1(tag, tags, warnings)
        if any(not entry.get("found") for entry in hop1):
            if indexed_domain_tags is None:
                from sac_domains import parse_sac_domains

                scanned_paths = {os.path.normcase(os.path.normpath(p)) for p in abs_paths}
                extra_paths: list[str] = []
                for other_domain in parse_sac_domains(root, tolerant=True):
                    for rel in other_domain.get("files") or []:
                        abs_path = os.path.normpath(
                            os.path.join(root, str(rel).replace("\\", "/"))
                        )
                        key = os.path.normcase(abs_path)
                        if key in scanned_paths or not os.path.isfile(abs_path):
                            continue
                        scanned_paths.add(key)
                        extra_paths.append(abs_path)
                scratch_warnings: list[str] = []
                indexed_domain_tags = list(tags) + scan_paths(extra_paths, scratch_warnings)
            hop1, truncated = _expand_hop1(tag, indexed_domain_tags, [])
        any_truncated = any_truncated or truncated
        compact_hop1: list[dict] = []
        for entry in hop1:
            compact_entry = {
                "symbol": entry.get("symbol"),
                "found": bool(entry.get("found")),
            }
            if compact_entry["found"]:
                target = dict(entry.get("match") or {})
                target["file"] = relativize_under_root(root, target.get("file", ""))
                compact_entry["match"] = target
            else:
                compact_entry["untagged"] = True
            compact_hop1.append(compact_entry)

        item = tag.to_dict()
        item["file"] = relativize_under_root(root, tag.file)
        item["hop1"] = compact_hop1
        constraints.append(item)

    intent = str(domain.get("intent") or domain.get("summary") or "").strip()
    missing_anchors = [
        anchor
        for anchor in anchors
        if anchor not in tagged_symbols and not _lookup_symbol(anchor, rule_tags)
    ]
    payload = {
        "mode": "context",
        "domain_id": domain.get("domain_id"),
        "intent": intent,
        "files_listed": len(files_rel),
        "files_scanned": len(abs_paths),
        "missing_files": missing_files,
        "anchors_requested": anchors,
        "missing_anchors": missing_anchors,
        "selected_count": len(constraints),
        "constraints": constraints,
        "known_gaps": list(domain["known_gaps"]),
        "truncated": any_truncated,
        "warnings": warnings,
    }

    max_bytes, limit_source = _context_payload_limit(root)
    if max_bytes is None:
        return {
            "error": True,
            "code": "invalid_context_payload_limit",
            "message": f"context payload limit from {limit_source} must be an integer >= 512.",
            "source": limit_source,
        }

    payload_bytes = _json_bytes(payload)
    over = payload_bytes > max_bytes
    payload["source_payload_bytes"] = payload_bytes
    payload["max_payload_bytes"] = max_bytes
    payload["max_payload_source"] = limit_source
    payload["payload_status"] = "OVER_BUDGET" if over else "OK"
    if over:
        _fit_overlay(payload, max_bytes, anchor_set=matched_anchor_symbols)
    # Directive layer is mandatory reading, so it stays outside the thinnable tag budget.
    from sac_directives import domain_layer

    layer = domain_layer(root, domain)
    if layer.get("error"):
        return {**layer, "mode": "context"}
    payload.update(layer)
    if ui_tags:
        payload["ui_tag_count"] = len(ui_tags)
    if include_ui and ui_tags:
        payload["ui_routes"] = [
            {
                "file": relativize_under_root(root, t.file),
                "line": t.line,
                "trigger": t.trigger,
                "symbol": t.symbol,
                "screen": list(t.ui_screens),
                "triggers": list(t.ui_triggers),
                "domain": list(t.ui_domains),
                "keys": list(t.ui_keys),
            }
            for t in ui_tags
        ]
    return payload


def _context_payload_limit(root: str) -> tuple[int | None, str]:
    """(limit | None when invalid, source): SAC_CONTEXT_MAX_BYTES > index `context_max_bytes:` > default."""
    from sac_domains import index_meta, parse_context_max_bytes

    raw_env = os.environ.get("SAC_CONTEXT_MAX_BYTES")
    if raw_env is not None:
        return parse_context_max_bytes(raw_env), "env"
    declared = index_meta(root)["context_max_bytes"]
    if declared:
        # More than one line is an index finding (DOMAIN_INDEX_META_DUPLICATE); never pick one of them.
        return (parse_context_max_bytes(declared[0]) if len(declared) == 1 else None), "manifest"
    return DEFAULT_CONTEXT_MAX_BYTES, "default"


def _json_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _retention_key(item: dict, index: int, anchors: set[str]) -> tuple[int, int, int, int]:
    """Retention sort key (most retained first): REGR > DEPRECATED > anchor ARCH > non-anchor ARCH."""
    tag_type = item.get("tag_type", "")
    trigger = str(item.get("trigger", "")).upper()
    symbol = str(item.get("symbol", ""))
    type_rank = _OVERFLOW_PRIORITY.get(tag_type, 3)
    if tag_type == "REGR":
        return (type_rank, 0, 0 if trigger == "CRITICAL" else 1, index)
    if tag_type == "DEPRECATED":
        return (type_rank, 0, 0 if trigger == "CRITICAL" else 1, index)
    if tag_type == "ARCH":
        is_anchor = symbol in anchors or (
            "." in symbol and symbol.rsplit(".", 1)[-1] in anchors
        )
        return (type_rank, 0 if is_anchor else 1, 0 if trigger == "RULE" else 1, index)
    return (type_rank, 1, 1, index)


def _fit_overlay(payload: dict, max_bytes: int, anchor_set: set[str] | None = None) -> None:
    """Degrade an over-budget overlay deterministically, in place.

    Stage 1: hop1 entries keep only symbol/found/file/line.
    Stage 2: drop constraints in reverse retention order (non-anchor ARCH CONSTRAINT,
    non-anchor ARCH RULE, anchor ARCH CONSTRAINT, anchor ARCH RULE, DEPRECATED,
    REGR WARNING, REGR CRITICAL) into omitted_constraints[] until it fits.
    """
    payload["payload_warn"] = "OVER_BUDGET"
    payload["required_action"] = _OVERFLOW_ACTION
    payload["hint_tool"] = "get_sac_constraints"
    payload["hop1_compact"] = True
    for item in payload["constraints"]:
        compact: list[dict] = []
        for entry in item["hop1"]:
            slim = {"symbol": entry["symbol"], "found": entry["found"]}
            if entry["found"]:
                slim["file"] = entry["match"].get("file")
                slim["line"] = entry["match"].get("line")
            compact.append(slim)
        item["hop1"] = compact

    anchors = anchor_set or set()
    kept = list(payload["constraints"])
    by_priority = sorted(
        range(len(kept)),
        key=lambda i: _retention_key(kept[i], i, anchors),
    )
    dropped: set[int] = set()
    dropped_order: list[int] = []
    payload["omitted_constraints"] = []
    while _json_bytes(payload) > max_bytes and len(dropped) < len(kept):
        drop_idx = by_priority[len(kept) - 1 - len(dropped)]
        dropped.add(drop_idx)
        dropped_order.append(drop_idx)
        payload["constraints"] = [c for i, c in enumerate(kept) if i not in dropped]
        payload["omitted_constraints"] = [
            {
                "symbol": kept[i]["symbol"],
                "file": kept[i]["file"],
                "line": kept[i]["line"],
                "tag_type": kept[i]["tag_type"],
            }
            for i in dropped_order
        ]


def _resolve_hop1_tags(
    root: str,
    matches: list[SacTag],
    file_tags: list[SacTag],
    extra_exts: Iterable[str] | None,
    ignore_dirs: Iterable[str] | None,
    warnings: list[str],
    hop1_scope_rels: list[str] | None = None,
) -> list[SacTag]:
    # Hop1 always reads source: a cached line index drifts silently between edits.
    if not _needs_hop1_root_scan(matches):
        return file_tags

    if hop1_scope_rels is not None:
        abs_paths = [
            os.path.normpath(os.path.join(root, rel)) for rel in hop1_scope_rels
        ]
        warnings.append(f"{root}:0: hop1_domain_scan")
        return scan_paths(abs_paths, warnings)

    warnings.append(f"{root}:0: hop1_full_scan")
    return scan(
        root,
        extra_exts=extra_exts,
        ignore_dirs=ignore_dirs,
        warnings=warnings,
    )


def _trim_warnings(
    warnings: list[str],
    cap: int | None,
) -> tuple[list[str], bool]:
    if cap is None or cap <= 0 or len(warnings) <= cap:
        return warnings, False
    return warnings[:cap], True


def _scan_ui_file(path: str) -> list[SacTag]:
    """Fast-path scan of a single file for SAC:UI: lines only."""
    norm_path = path.replace(os.sep, "/")
    tags: list[SacTag] = []
    try:
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as fh:
            for line_no, raw_line in enumerate(fh, start=1):
                if "SAC:UI:" not in raw_line:
                    continue
                tag, _ = _parse_line(raw_line.rstrip("\n"))
                if tag is not None and tag.tag_type == "UI":
                    tags.append(
                        SacTag(
                            file=norm_path,
                            line=line_no,
                            tag_type=tag.tag_type,
                            trigger=tag.trigger,
                            symbol=tag.symbol,
                            constraint=tag.constraint,
                            ui_screens=tag.ui_screens,
                            ui_triggers=tag.ui_triggers,
                            ui_domains=tag.ui_domains,
                            ui_keys=tag.ui_keys,
                            ui_slot_errors=tag.ui_slot_errors,
                        )
                    )
    except OSError:
        return tags
    return tags


def scan_ui_tags(
    root: str,
    paths: Iterable[str] | None = None,
    extra_exts: Iterable[str] | None = None,
    ignore_dirs: Iterable[str] | None = None,
) -> list[SacTag]:
    """Scan explicit paths or the repo tree for SAC:UI tags only."""
    if paths is not None:
        tags: list[SacTag] = []
        for path in paths:
            if path and os.path.isfile(path):
                tags.extend(_scan_ui_file(os.path.normpath(path)))
        return tags

    allowed_exts = set(_DEFAULT_EXTS)
    if extra_exts:
        allowed_exts.update(ext if ext.startswith(".") else f".{ext}" for ext in extra_exts)
    skip_dirs = set(_IGNORE_DIRS)
    if ignore_dirs:
        skip_dirs.update(ignore_dirs)

    from sac_domains import is_scan_ignored, scan_ignore_keys

    ignored = scan_ignore_keys(root)
    tags = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in skip_dirs and not is_scan_ignored(root, os.path.join(dirpath, d), ignored)
        )
        for filename in sorted(filenames):
            if os.path.splitext(filename)[1].lower() not in allowed_exts:
                continue
            tags.extend(_scan_ui_file(os.path.normpath(os.path.join(dirpath, filename))))
    return tags


def ui_trigger_matches_symbol(trigger_tok: str, symbol: str, qualified_symbol: str = "") -> bool:
    """True when a SAC:UI triggers: token references `symbol` (exact or bare-member match)."""
    if trigger_tok == symbol or (qualified_symbol and trigger_tok == qualified_symbol):
        return True
    if "." in trigger_tok:
        owner_t, member_t = trigger_tok.rsplit(".", 1)
        if "." in symbol:
            owner_s, member_s = symbol.rsplit(".", 1)
            return owner_t == owner_s and member_t == member_s
        if qualified_symbol and "." in qualified_symbol:
            owner_q, member_q = qualified_symbol.rsplit(".", 1)
            return owner_t == owner_q and member_t == member_q
        return member_t == symbol
    if "." in symbol:
        return trigger_tok == symbol.rsplit(".", 1)[-1]
    if qualified_symbol and "." in qualified_symbol:
        return trigger_tok == qualified_symbol.rsplit(".", 1)[-1]
    return False


# SAC:ARCH: RULE - find_incoming_ui: MUST return reverse UI references as advisory data outside the context budget.
def find_incoming_ui(
    root: str,
    symbol: str,
    *,
    domain_files_only: bool = True,
) -> list[dict]:
    """Return UI screens/widgets whose SAC:UI triggers: reference `symbol`."""
    from sac_domains import (
        domains_covering_filepath,
        normalize_repo_path,
        parse_sac_domains,
        relativize_under_root,
    )

    domains = parse_sac_domains(root, tolerant=True)
    paths_to_scan: list[str] | None = None
    if domain_files_only and domains:
        seen_norm: set[str] = set()
        paths_to_scan = []
        for dom in domains:
            for rel in dom.get("files") or []:
                abs_p = os.path.normpath(os.path.join(root, str(rel).replace("\\", "/")))
                key = normalize_repo_path(abs_p)
                if key not in seen_norm and os.path.isfile(abs_p):
                    seen_norm.add(key)
                    paths_to_scan.append(abs_p)

    ui_tags = scan_ui_tags(root, paths=paths_to_scan)
    hits: list[dict] = []
    for tag in ui_tags:
        if not any(ui_trigger_matches_symbol(trig, symbol) for trig in tag.ui_triggers):
            continue
        rel = relativize_under_root(root, tag.file)
        covering = domains_covering_filepath(domains, rel) if domains else []
        hits.append(
            {
                "ui_file": rel,
                "ui_line": tag.line,
                "ui_symbol": tag.symbol,
                "trigger": tag.trigger,
                "screen": list(tag.ui_screens),
                "ui_domain": covering[0] if len(covering) == 1 else (covering or None),
            }
        )
    hits.sort(key=lambda h: (h["ui_file"], h["ui_line"], h["ui_symbol"]))
    return hits


# SAC:ARCH: RULE - lookup: MUST keep deterministic lookup and scoped hop1 resolution.
def lookup(
    symbol: str,
    root: str,
    filepath: str | None = None,
    extra_exts: Iterable[str] | None = None,
    ignore_dirs: Iterable[str] | None = None,
    trim_warnings_cap: int | None = None,
    hop1_scope_rels: list[str] | None = None,
) -> dict:
    """Look up SAC context for ``symbol`` under ``root``.

    When ``filepath`` is set, only that file is parsed for symbol matches.
    REGR hop1 scans the ``hop1_scope_rels`` files (domain files:) from source.
    Without scope, it runs an announced full scan.
    Without ``filepath``, behavior is a full root scan (CLI/smoke only).

    Returns a JSON-serializable dict with all matches, 1-hop expansion,
    truncation flag, and warnings.
    """
    warnings: list[str] = []

    if filepath is not None:
        filepath = _normalize_filepath(root, filepath)
        file_tags = _scan_file(filepath, warnings)
        matches = _lookup_symbol(symbol, file_tags)
        all_tags = _resolve_hop1_tags(
            root,
            matches,
            file_tags,
            extra_exts,
            ignore_dirs,
            warnings,
            hop1_scope_rels=hop1_scope_rels,
        )
    else:
        all_tags = scan(
            root,
            extra_exts=extra_exts,
            ignore_dirs=ignore_dirs,
            warnings=warnings,
        )
        matches = _lookup_symbol(symbol, all_tags, filepath)

    trimmed_warnings, warnings_truncated = _trim_warnings(warnings, trim_warnings_cap)

    result = {
        "found": bool(matches),
        "matches": [],
        "truncated": False,
        "warnings": trimmed_warnings,
        "warnings_truncated": warnings_truncated,
    }

    incoming = find_incoming_ui(root, symbol)

    if not matches:
        if incoming:
            result["incoming_ui"] = incoming
        return result

    any_truncated = False
    for tag in matches:
        hop1, truncated = _expand_hop1(tag, all_tags, warnings)
        if truncated:
            any_truncated = True
        match_dict = tag.to_dict()
        match_dict["hop1"] = hop1
        result["matches"].append(match_dict)

    if (
        filepath is not None
        and hop1_scope_rels is not None
        and any(
            not entry.get("found")
            for m in result["matches"]
            for entry in m.get("hop1", [])
        )
    ):
        repo_tags = scan(
            root,
            extra_exts=extra_exts,
            ignore_dirs=ignore_dirs,
            warnings=[],
        )
        any_truncated = False
        for tag, match_dict in zip(matches, result["matches"]):
            hop1, truncated = _expand_hop1(tag, repo_tags, [])
            if truncated:
                any_truncated = True
            match_dict["hop1"] = hop1

    result["truncated"] = any_truncated
    _mark_untagged_resolution(root, result["matches"], ignore_dirs)
    if incoming:
        result["incoming_ui"] = incoming
    return result


def _mark_untagged_resolution(root: str, matches: list[dict], ignore_dirs: Iterable[str] | None) -> None:
    """Untagged hop1 targets get `resolved` by validate's verify_target_unresolved rule (one repo walk)."""
    untagged = [e for m in matches for e in m["hop1"] if not e.get("found")]
    if not untagged:
        return
    from sac_quality import _resolves, build_evidence

    evidence = build_evidence(root, ignore_dirs)
    for entry in untagged:
        entry["resolved"] = _resolves(entry["symbol"], evidence)


_CANONICAL_WARNING_MARKERS = (
    "invalid_trigger",
    "arch_imperative_required",
    "regr_verify_required",
    "deprecated_replacement_required",
    "unsupported_sac_grammar",
)


def _context_byte_metrics(root: str, domain_id: str) -> tuple[int, int, str] | dict:
    """Return (payload_bytes, max_bytes, payload_status) or an error payload dict."""
    probe = build_domain_context(root, domain_id, enforce_contract=False)
    if probe.get("error"):
        return probe
    return (
        int(probe["source_payload_bytes"]),
        int(probe["max_payload_bytes"]),
        probe["payload_status"],
    )


def _slim_tag_card(root: str, tag: SacTag) -> dict:
    from sac_domains import relativize_under_root

    card = {
        "file": relativize_under_root(root, tag.file),
        "line": tag.line,
        "tag_type": tag.tag_type,
        "symbol": tag.symbol,
    }
    if tag.verify:
        card["verify"] = list(tag.verify)
    if tag.replacement is not None:
        card["replacement"] = tag.replacement
    return card


def _tag_has_contract_warning(tag: SacTag, file_warnings: list[str]) -> bool:
    if _tag_contract_warnings(tag):
        return True
    needle = f":{tag.line}:"
    for warning in file_warnings:
        if needle not in warning:
            continue
        if any(marker in warning for marker in _CANONICAL_WARNING_MARKERS):
            return True
    return False


# Closed structural fitness: scenario → required tag_type (no new SAC tags; 5-col claims).
_SCENARIO_REQUIRED_TAG_TYPE = {
    "SUMMARY": "ARCH",
    "EXTEND": "ARCH",
    "REGRESSION": "REGR",
    "MIGRATION": "ARCH",
}


def _context_selected_keys(
    root: str,
    tags: list[SacTag],
    anchor_symbols: list[str] | None = None,
) -> set[tuple[str, str, str]]:
    """Keys (filepath_norm, symbol, tag_type) that get_sac_context selects."""
    from sac_domains import normalize_repo_path, relativize_under_root

    del anchor_symbols
    selected: set[tuple[str, str, str]] = set()
    for tag in tags:
        if tag.tag_type in _RULE_TAGS:
            rel = relativize_under_root(root, tag.file)
            selected.add((normalize_repo_path(rel), tag.symbol, tag.tag_type))
    return selected


def _contract_gated_keys(
    root: str,
    tags: list[SacTag],
    anchor_symbols: list[str],
) -> set[tuple[str, str, str]]:
    """Keys (filepath_norm, symbol, tag_type) subject to OVER_SELECT claims."""
    from sac_domains import normalize_repo_path, relativize_under_root

    matched_anchors = set(anchor_symbols)
    for anchor in anchor_symbols:
        for matched_tag in _lookup_symbol(anchor, tags):
            matched_anchors.add(matched_tag.symbol)

    gated: set[tuple[str, str, str]] = set()
    for tag in tags:
        if tag.tag_type in {"REGR", "DEPRECATED"} or tag.symbol in matched_anchors:
            rel = relativize_under_root(root, tag.file)
            gated.add((normalize_repo_path(rel), tag.symbol, tag.tag_type))
    return gated


def _evaluate_context_fitness(
    *,
    scenarios: list[str],
    declared_claims: list[dict],
    matched_claims: list[dict],
    context_selected: set[tuple[str, str, str]],
    contract_gated: set[tuple[str, str, str]] | None = None,
) -> dict[str, Any]:
    """Fitness axis B: domain usable for agent context assembly.

    Payload budget (axis C) is evaluated separately and must not force OVER_SELECT.
    """
    from sac_domains import normalize_repo_path

    uncovered_scenarios: list[str] = []
    missing_roles: list[str] = []
    context_unfit_claims: list[dict] = []

    # Prefer matched claims for role coverage; fall back to declared for TOO_THIN signal.
    pool = matched_claims if matched_claims else declared_claims
    for scenario in scenarios:
        required_type = _SCENARIO_REQUIRED_TAG_TYPE.get(scenario)
        if not required_type:
            continue
        role_key = f"{scenario}:{required_type}"
        if not any(
            c.get("scenario") == scenario and c.get("tag_type") == required_type
            for c in pool
        ):
            uncovered_scenarios.append(scenario)
            missing_roles.append(role_key)

    for claim in matched_claims:
        key = (
            normalize_repo_path(claim["filepath"]),
            claim["symbol"],
            claim["tag_type"],
        )
        if key not in context_selected:
            context_unfit_claims.append(dict(claim))

    contracted_keys = {
        (
            normalize_repo_path(claim["filepath"]),
            claim["symbol"],
            claim["tag_type"],
        )
        for claim in matched_claims
    } & context_selected
    gated_selected = (
        context_selected if contract_gated is None else (contract_gated & context_selected)
    )
    uncontracted_context_count = len(gated_selected - contracted_keys)

    if uncovered_scenarios or missing_roles:
        fitness = "TOO_THIN"
    elif context_unfit_claims:
        fitness = "UNFIT"
    elif uncontracted_context_count > 0:
        # Selected Context tags beyond declared claims (surface beyond contract).
        # OVER_BUDGET is axis C only — does not force OVER_SELECT.
        fitness = "OVER_SELECT"
    else:
        fitness = "FIT"

    return {
        "fitness_status": fitness,
        "uncovered_scenarios": sorted(set(uncovered_scenarios)),
        "missing_roles": sorted(set(missing_roles)),
        "context_unfit_claims": sorted(
            context_unfit_claims,
            key=lambda c: (
                c.get("claim_id", ""),
                c.get("filepath", ""),
                c.get("symbol", ""),
                c.get("tag_type", ""),
            ),
        ),
        "uncontracted_context_tag_count": uncontracted_context_count,
        "context_selected_tag_count": len(context_selected),
    }


def assess_domain_capillarity(root: str, domain_id: str) -> dict:
    """On-demand capillarity: claim coverage (A) + context fitness (B) + payload (C)."""
    from sac_domains import (
        capillarity_contract_from_domain,
        domain_id_required_error,
        normalize_repo_path,
        relativize_under_root,
        resolve_domain,
    )

    wanted = (domain_id or "").strip()
    if not wanted:
        return domain_id_required_error()

    domain, err = resolve_domain(root, wanted, mode="capillarity")
    if err is not None:
        return err

    contract = capillarity_contract_from_domain(domain)
    metrics = _context_byte_metrics(root, wanted)
    if isinstance(metrics, dict):
        return metrics
    context_payload_bytes, max_payload_bytes, payload_status = metrics

    warnings: list[str] = []
    files_rel = [str(f).replace("\\", "/") for f in (domain.get("files") or [])]
    missing_files: list[str] = []
    abs_paths: list[str] = []
    for rel in files_rel:
        abs_path = os.path.normpath(os.path.join(root, rel))
        if not os.path.isfile(abs_path):
            missing_files.append(rel)
            continue
        abs_paths.append(abs_path)

    tags = [t for t in scan_paths(abs_paths, warnings) if t.tag_type in _RULE_TAGS]
    anchors = [str(s) for s in (domain.get("anchor_symbols") or [])]
    anchor_set = set(anchors)
    context_selected = _context_selected_keys(root, tags, anchors)
    contract_gated = _contract_gated_keys(root, tags, anchors)

    def _quality(status: str, fitness: str | None) -> str:
        # Axis C OVER_BUDGET is WARN-only when coverage (A) is SUFFICIENT and
        # fitness (B) is FIT. MUST NOT thin files:/tags/claims to chase PASS.
        if status == "SUFFICIENT" and fitness == "FIT":
            if payload_status in {"OK", "OVER_BUDGET"}:
                return "PASS"
        return "FAIL"

    payload_warn = "OVER_BUDGET" if payload_status == "OVER_BUDGET" else None

    def _base(status: str, *, coverage=None, required=0, minimum=0) -> dict:
        fitness_block = {
            "fitness_status": None,
            "uncovered_scenarios": [],
            "missing_roles": [],
            "context_unfit_claims": [],
            "uncontracted_context_tag_count": 0,
            "context_selected_tag_count": len(context_selected),
        }
        return {
            "mode": "capillarity",
            "domain_id": domain.get("domain_id"),
            "status": status,
            "quality_status": _quality(status, None),
            "context_scenarios": list(contract.get("context_scenarios") or []),
            "required_claim_count": required,
            "minimum_source_tag_lines": minimum,
            "matched_claim_count": 0,
            "matched_source_tag_lines": 0,
            "missing_source_tag_lines": 0,
            "claim_coverage_pct": coverage,
            "missing_claims": [],
            "invalid_claims": list(contract.get("invalid_claims") or []),
            "non_contract_tag_count": 0,
            "non_contract_tags": [],
            "files_listed": len(files_rel),
            "files_scanned": len(abs_paths),
            "missing_files": missing_files,
            "context_payload_bytes": context_payload_bytes,
            "max_payload_bytes": max_payload_bytes,
            "payload_status": payload_status,
            "payload_warn": payload_warn,
            "warnings": list(warnings),
            **fitness_block,
        }

    if contract["status"] == "UNRATED":
        non_contract = sorted(
            (_slim_tag_card(root, tag) for tag in tags),
            key=lambda c: (c["file"], c["symbol"], c["tag_type"], c["line"]),
        )
        payload = _base("UNRATED")
        payload["non_contract_tag_count"] = len(non_contract)
        payload["non_contract_tags"] = non_contract
        # Legado: sem contrato não há fitness avaliável; payload ainda reportado.
        return payload

    if contract["status"] == "INVALID_CONTRACT":
        return _base(
            "INVALID_CONTRACT",
            required=len(contract.get("coverage_claims") or []),
            minimum=int(contract.get("minimum_source_tag_lines") or 0),
        )

    claims = list(contract.get("coverage_claims") or [])
    required_tuples = list(contract.get("required_tag_tuples") or [])
    scenarios = list(contract.get("context_scenarios") or [])

    by_tuple: dict[tuple[str, str, str], list[SacTag]] = {}
    for tag in tags:
        rel = relativize_under_root(root, tag.file)
        key = (normalize_repo_path(rel), tag.symbol, tag.tag_type)
        by_tuple.setdefault(key, []).append(tag)

    matched_claims: list[dict] = []
    missing_claims: list[dict] = []
    matched_tuple_keys: set[tuple[str, str, str]] = set()
    extra_warnings: list[str] = []

    for claim in claims:
        key = (
            normalize_repo_path(claim["filepath"]),
            claim["symbol"],
            claim["tag_type"],
        )
        candidates = by_tuple.get(key) or []
        chosen: SacTag | None = None
        for tag in candidates:
            if not _tag_has_contract_warning(tag, warnings):
                chosen = tag
                break
        if chosen is None:
            for tag in candidates:
                for w in _tag_contract_warnings(tag):
                    extra_warnings.append(
                        f"{relativize_under_root(root, tag.file)}:{tag.line}: {w}"
                    )
            missing_claims.append(dict(claim))
            continue
        matched_claims.append(dict(claim))
        matched_tuple_keys.add(key)

    missing_tuple_count = 0
    for tup in required_tuples:
        key = (
            normalize_repo_path(tup["filepath"]),
            tup["symbol"],
            tup["tag_type"],
        )
        if key not in matched_tuple_keys:
            missing_tuple_count += 1

    declared_keys = {
        (
            normalize_repo_path(t["filepath"]),
            t["symbol"],
            t["tag_type"],
        )
        for t in required_tuples
    }
    non_contract = []
    for tag in tags:
        rel = relativize_under_root(root, tag.file)
        key = (normalize_repo_path(rel), tag.symbol, tag.tag_type)
        if key not in declared_keys:
            non_contract.append(_slim_tag_card(root, tag))
    non_contract.sort(
        key=lambda c: (c["file"], c["symbol"], c["tag_type"], c["line"])
    )

    required_claim_count = len(claims)
    matched_claim_count = len(matched_claims)
    coverage = (
        round(100.0 * matched_claim_count / required_claim_count, 4)
        if required_claim_count
        else None
    )

    status = "SUFFICIENT"
    if missing_claims or missing_tuple_count:
        status = "INSUFFICIENT"
    for tag in tags:
        rel = relativize_under_root(root, tag.file)
        key = (normalize_repo_path(rel), tag.symbol, tag.tag_type)
        if key in declared_keys and _tag_has_contract_warning(tag, warnings):
            status = "INSUFFICIENT"
            break

    fitness = _evaluate_context_fitness(
        scenarios=scenarios,
        declared_claims=claims,
        matched_claims=matched_claims,
        context_selected=context_selected,
        contract_gated=contract_gated,
    )

    missing_claims.sort(
        key=lambda c: (
            c.get("claim_id", ""),
            c.get("filepath", ""),
            c.get("symbol", ""),
            c.get("tag_type", ""),
        )
    )

    return {
        "mode": "capillarity",
        "domain_id": domain.get("domain_id"),
        "status": status,
        "quality_status": _quality(status, fitness["fitness_status"]),
        "context_scenarios": scenarios,
        "required_claim_count": required_claim_count,
        "minimum_source_tag_lines": len(required_tuples),
        "matched_claim_count": matched_claim_count,
        "matched_source_tag_lines": len(matched_tuple_keys),
        "missing_source_tag_lines": missing_tuple_count,
        "claim_coverage_pct": coverage,
        "missing_claims": missing_claims,
        "invalid_claims": [],
        "non_contract_tag_count": len(non_contract),
        "non_contract_tags": non_contract,
        "files_listed": len(files_rel),
        "files_scanned": len(abs_paths),
        "missing_files": missing_files,
        "context_payload_bytes": context_payload_bytes,
        "max_payload_bytes": max_payload_bytes,
        "payload_status": payload_status,
        "payload_warn": payload_warn,
        "warnings": list(warnings) + extra_warnings,
        **fitness,
    }


def main() -> None:
    import sys

    args = sys.argv[1:]
    if len(args) < 2:
        print("usage: python sac_engine.py <command> <symbol> [root]", file=sys.stderr)
        sys.exit(2)
    command, symbol, *rest = args
    root = rest[0] if rest else os.getcwd()
    if command != "lookup":
        print(f"unknown command: {command}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(lookup(symbol, root), indent=1))


if __name__ == "__main__":
    main()
