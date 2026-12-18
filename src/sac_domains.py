"""Parse .sac/domains.md (or sac-context/docs/SAC_domains.md) Route index. Stdlib-only.

L0 catalog is compact (module/intent only). Expand with domain_id returns
files/anchors for Discover/Verify. Membership uses files: lists.
Discover/Hop1 scope resolves to domain files: (not full-repo).
"""

from __future__ import annotations

import os
import re
from typing import Any

_STANDALONE_DOMAINS_REL = os.path.join(".sac", "domains.md")
_EMBEDDED_DOMAINS_REL = os.path.join("sac-context", "docs", "SAC_domains.md")
_DOMAINS_REL = _STANDALONE_DOMAINS_REL
# Embedded layout fallback when standalone .sac/domains.md is absent.
_LEGACY_DOMAINS_REL = _EMBEDDED_DOMAINS_REL

PAUSE_HINT = (
    "Qual domain_id expandir, ou informe filepath direto?"
)

DISCOVER_HINT = (
    "Use discover_sac(domain_id), then get_sac_constraints(symbol, filepath)."
)

_SKIP_DOMAIN_IDS = frozenset(
    {
        "como usar",
        "_template",
        "example_domain",
    }
)

_HEADER_RE = re.compile(r"^##\s+(.+?)\s*$")
_FIELD_RE = re.compile(r"^- ([a-z_]+):\s*(.*)\s*$")
_FILE_ITEM_RE = re.compile(r"^  - (.+?)\s*$")

_BASE_SCENARIOS = frozenset({"SUMMARY", "EXTEND", "REGRESSION"})
_OPTIONAL_SCENARIOS = frozenset({"MIGRATION"})
_ALLOWED_SCENARIOS = _BASE_SCENARIOS | _OPTIONAL_SCENARIOS
_TAG_TYPES = frozenset({"ARCH", "REGR", "DEPRECATED"})
_CLAIM_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.$-]*$")

_KNOWN_GATE_ESCAPES: tuple[str, ...] = (
    "SAC_ALLOW_UNSCOPED",
    "SAC_ALLOW_FILEPATH_OUTSIDE_DOMAINS",
    "SAC_ALLOW_HOP1_FULL_SCAN",
)


def detect_bypassed_gates() -> list[str]:
    """Detect active HALT escape flags in os.environ."""
    return [
        var for var in _KNOWN_GATE_ESCAPES if (os.environ.get(var) or "").strip() == "1"
    ]


def attach_gates_bypassed(
    payload: dict[str, Any], bypassed: list[str] | None = None
) -> dict[str, Any]:
    """Attach gates_bypassed and explicit warnings if any gate was bypassed.

    When no gates are bypassed, gates_bypassed is completely omitted (0-byte overhead).
    """
    active = detect_bypassed_gates() if bypassed is None else bypassed
    if not active:
        return payload
    payload["gates_bypassed"] = list(active)
    warnings = payload.get("warnings")
    if isinstance(warnings, list):
        for var in active:
            msg = f"Gate bypassed by environment override: {var}"
            if msg not in warnings:
                warnings.append(msg)
    elif "warnings" not in payload and not payload.get("error"):
        payload["warnings"] = [
            f"Gate bypassed by environment override: {var}" for var in active
        ]
    return payload


def uses_embedded_layout(root: str) -> bool:
    """True when embedded sac-context/docs/SAC_domains.md is present and .sac/domains.md is absent."""
    standalone = os.path.isfile(os.path.join(root, _STANDALONE_DOMAINS_REL))
    embedded = os.path.isfile(os.path.join(root, _EMBEDDED_DOMAINS_REL))
    return embedded and not standalone


def drawer_template_for_root(root: str) -> str:
    """Default split-v1 drawer path template matching the active root layout."""
    return EMBEDDED_DRAWER_TEMPLATE if uses_embedded_layout(root) else STANDALONE_DRAWER_TEMPLATE


def sac_domains_index_rel(root: str) -> str:
    """Repo-relative index actually read: standalone .sac/domains.md first, embedded fallback."""
    rel = _EMBEDDED_DOMAINS_REL if uses_embedded_layout(root) else _STANDALONE_DOMAINS_REL
    return rel.replace(os.sep, "/")


def sac_domains_index_warnings(root: str) -> list[str]:
    """Closed warnings about index resolution (surfaced by Route)."""
    standalone = os.path.isfile(os.path.join(root, _STANDALONE_DOMAINS_REL))
    embedded = os.path.isfile(os.path.join(root, _EMBEDDED_DOMAINS_REL))
    if standalone and embedded:
        return ["domains_index_embedded_ignored: sac-context/docs/SAC_domains.md exists but .sac/domains.md wins"]
    return []


def sac_domains_path(root: str) -> str:
    return os.path.normpath(os.path.join(root, sac_domains_index_rel(root)))


def normalize_repo_path(path: str) -> str:
    """Normalize for membership compare (posix-ish, lower on Windows)."""
    p = path.strip().replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    if os.name == "nt":
        return p.lower()
    return p


# Block field -> parsed key. List fields take `  - item` lines (an inline value is
# the only item); CSV fields one line. A `  - item` under any other field is
# `domain_drawer_invalid`, never dropped.
_LIST_FIELDS = {
    "files": "files",
    "coverage_claims": "coverage_claims_raw",
    "rules": "rules_raw",
    "known_gaps": "known_gaps",
}
_CSV_FIELDS = {"anchor_symbols": "anchor_symbols", "directives": "directive_ids"}


def _new_block(domain_id: str) -> dict[str, Any]:
    block: dict[str, Any] = {"domain_id": domain_id, "_fields_seen": set()}
    for key in (*_LIST_FIELDS.values(), *_CSV_FIELDS.values()):
        block[key] = []
    return block


def _parse_blocks(lines: list[str]) -> list[dict[str, Any]]:
    """Parse `## id` + `- field:` blocks (monolith index body or one drawer)."""
    domains: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    list_key: str | None = None
    last_field: str | None = None

    def _flush() -> None:
        nonlocal current, list_key
        if current is None:
            return
        domain_id = str(current.get("domain_id", "")).strip()
        if domain_id and domain_id.lower() not in _SKIP_DOMAIN_IDS:
            domains.append(current)
        current = None
        list_key = None

    for number, raw in enumerate(lines, 1):
        header = _HEADER_RE.match(raw)
        if header:
            _flush()
            current = _new_block(header.group(1).strip())
            last_field = None
            continue

        if current is None:
            continue

        if list_key is not None:
            item = _FILE_ITEM_RE.match(raw)
            if item:
                value = item.group(1).strip()
                if list_key == "files":
                    value = value.replace("\\", "/")
                current[list_key].append(value)
                continue
            if raw.startswith("  - "):
                continue
            list_key = None

        field = _FIELD_RE.match(raw)
        if not field:
            domain_id = str(current["domain_id"]).strip()
            if raw.startswith("  - ") and domain_id.lower() not in _SKIP_DOMAIN_IDS:
                raise DomainIndexError(
                    "domain_drawer_invalid",
                    f"line {number}: `  - ` item outside a list field (after `{last_field}`).",
                    domain_id=domain_id,
                    field=last_field,
                    line=number,
                )
            continue
        key, value = field.group(1), field.group(2).strip()
        current["_fields_seen"].add(key)
        last_field = key
        if key in _LIST_FIELDS:
            if value:
                current[_LIST_FIELDS[key]].append(
                    value.replace("\\", "/") if key == "files" else value
                )
            else:
                list_key = _LIST_FIELDS[key]
            continue
        if key in _CSV_FIELDS:
            if value:
                current[_CSV_FIELDS[key]] = [
                    p.strip() for p in value.split(",") if p.strip()
                ]
            continue
        if key == "context_scenarios":
            current["context_scenarios_raw"] = value
            continue
        if key in {
            "intent",
            "summary",
            "onboarded",
            "drawer_file",
            "drawer_refs",
            "tag_count",
            "on_edit",
        }:
            current[key] = value

    _flush()
    return domains


# --- split-v1: compact manifest (Route L0) + one drawer file per domain ----------

SPLIT_FORMAT = "split-v1"
INTENT_MAX = 50
_SPLIT_MARKER_RE = re.compile(r"^format:\s*split-v1\s*$", re.MULTILINE)
_DRAWER_TEMPLATE_RE = re.compile(r"^sac_drawer:\s*(\S+)\s*$", re.MULTILINE)
_MANIFEST_ROW_RE = re.compile(r"^(\S+) \| (.*) \| (\d+)$")
_MANIFEST_META_RE = re.compile(r"^(#|>|format:|sac_drawer:|scan_ignore:|context_max_bytes:|ui_locale:)")
# Project-owned settings: `key: value` lines in the index preamble (before the first `## ` block).
INDEX_META_KEYS = ("scan_ignore", "context_max_bytes", "ui_locale")
UI_LOCALE_EXTS = frozenset({".json", ".arb", ".dart", ".ts", ".js"})
CONTEXT_MAX_BYTES_MIN = 512
_DOMAIN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
STANDALONE_DRAWER_TEMPLATE = ".sac/domains/{domain_id}.md"
EMBEDDED_DRAWER_TEMPLATE = "sac-context/docs/domains/{domain_id}.md"
DRAWER_TEMPLATE = STANDALONE_DRAWER_TEMPLATE


class DomainIndexError(Exception):
    """Explicit index/drawer failure; `.payload` is the MCP/CLI error body."""

    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.payload: dict[str, Any] = {
            "error": True,
            "code": code,
            "message": message,
            **extra,
        }


def truncate_intent(intent: str, limit: int = INTENT_MAX) -> str:
    """Manifest-sized intent: single line, no pipes, <= limit chars."""
    text = " ".join((intent or "").split()).replace("|", "/")
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _read_text(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def is_split_index(root: str) -> bool:
    """True when the active index declares `format: split-v1`."""
    path = sac_domains_path(root)
    text = _read_text(path) if os.path.isfile(path) else None
    return bool(text and _SPLIT_MARKER_RE.search(text))


def _drawer_template(text: str, index_rel: str | None = None) -> str:
    match = _DRAWER_TEMPLATE_RE.search(text)
    if match is None or "{domain_id}" not in match.group(1):
        raise DomainIndexError(
            "domain_manifest_invalid",
            "split-v1 manifest requires `sac_drawer: <path with {domain_id}>`.",
            index=index_rel or sac_domains_index_rel_posix(),
        )
    return match.group(1)


def sac_domains_index_rel_posix(root: str | None = None) -> str:
    if root is not None:
        return sac_domains_index_rel(root)
    return _DOMAINS_REL.replace(os.sep, "/")


def _parse_manifest_text(text: str, index_rel: str | None = None) -> tuple[str, list[dict[str, Any]]]:
    idx = index_rel or sac_domains_index_rel_posix()
    template = _drawer_template(text, index_rel=idx)
    cards: list[dict[str, Any]] = []
    seen: set[str] = set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not line or _MANIFEST_META_RE.match(line):
            continue
        row = _MANIFEST_ROW_RE.match(line)
        if row is None:
            raise DomainIndexError(
                "domain_manifest_invalid",
                f"manifest line {number} is not `domain_id | intent | files_count`.",
                index=idx,
                line=number,
            )
        domain_id = row.group(1)
        if not _DOMAIN_ID_RE.fullmatch(domain_id) or domain_id in seen:
            raise DomainIndexError(
                "domain_manifest_invalid",
                f"manifest line {number}: invalid or duplicate domain_id {domain_id!r}.",
                index=idx,
                line=number,
            )
        seen.add(domain_id)
        cards.append(
            {
                "domain_id": domain_id,
                "intent": row.group(2),
                "files_count": int(row.group(3)),
                "sac_drawer": template.replace("{domain_id}", domain_id),
            }
        )
    return template, cards


def parse_sac_manifest(root: str) -> list[dict[str, Any]]:
    """Route L0 cards: domain_id/intent/files_count (+ sac_drawer when split).

    Split index: reads only the compact manifest (no drawer I/O).
    Monolith: derives the same cards from the full parse.
    """
    if is_split_index(root):
        text = _read_text(sac_domains_path(root))
        if text is None:
            return []
        return _parse_manifest_text(text, index_rel=sac_domains_index_rel(root))[1]
    return [
        {
            "domain_id": d.get("domain_id"),
            "intent": _intent_of(d),
            "files_count": len(d.get("files") or []),
        }
        for d in parse_sac_domains(root)
    ]


def drawer_abs_path(root: str, card: dict[str, Any]) -> str:
    return os.path.normpath(os.path.join(root, card["sac_drawer"]))


def load_domain_drawer(
    root: str, domain_id: str, card: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Lazy-load exactly one drawer (split-v1). Raises DomainIndexError."""
    if card is None:
        card = next(
            (c for c in parse_sac_manifest(root) if c["domain_id"].lower() == domain_id.strip().lower()),
            None,
        )
    if card is None:
        raise DomainIndexError(
            "domain_not_found", f"domain_id not in manifest: {domain_id}", domain_id=domain_id
        )
    path = drawer_abs_path(root, card)
    text = _read_text(path)
    if text is None:
        raise DomainIndexError(
            "domain_drawer_missing",
            f"drawer file missing or unreadable for domain_id={card['domain_id']}.",
            domain_id=card["domain_id"],
            drawer=card["sac_drawer"],
        )
    blocks = _parse_blocks(text.splitlines())
    if len(blocks) != 1 or blocks[0].get("domain_id") != card["domain_id"]:
        raise DomainIndexError(
            "domain_drawer_invalid",
            f"drawer must hold exactly one `## {card['domain_id']}` block.",
            domain_id=card["domain_id"],
            drawer=card["sac_drawer"],
        )
    return blocks[0]


# SAC:ARCH: RULE - parse_sac_domains: MUST resolve standalone domains manifest before embedded fallback.
def parse_sac_domains(root: str, *, tolerant: bool = False) -> list[dict[str, Any]]:
    """Return onboarded domain blocks (excludes template / howto sections).

    Split index: loads EVERY drawer (full-scan paths only: validate, membership
    without domain_id). Use resolve_domain for single-domain operations.
    `tolerant=True` skips broken manifest/drawers (validate reports them).
    """
    if is_split_index(root):
        try:
            cards = parse_sac_manifest(root)
        except DomainIndexError:
            if tolerant:
                return []
            raise
        domains: list[dict[str, Any]] = []
        for card in cards:
            try:
                domains.append(load_domain_drawer(root, card["domain_id"]))
            except DomainIndexError:
                if not tolerant:
                    raise
        return domains

    path = sac_domains_path(root)
    if not os.path.isfile(path):
        return []
    text = _read_text(path)
    if text is None:
        return []
    try:
        return _parse_blocks(text.splitlines())
    except DomainIndexError:
        if tolerant:
            return []
        raise


# SAC:ARCH: RULE - resolve_domain: MUST resolve domains by stable id and fail on unknown ids.
def resolve_domain(
    root: str, domain_id: str, *, mode: str
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(domain, error_payload) for one domain_id; split reads only its drawer."""
    try:
        cards = parse_sac_manifest(root)
        card = find_domain(cards, domain_id)
        if card is None:
            return None, domain_not_found_error(cards, domain_id, mode=mode, root=root)
        if "sac_drawer" in card:
            return load_domain_drawer(root, domain_id, card), None
        return find_domain(parse_sac_domains(root), domain_id), None
    except DomainIndexError as exc:
        return None, {**exc.payload, "mode": mode}


def index_meta(root: str) -> dict[str, list[str]]:
    """Raw values of each INDEX_META_KEYS line in the index preamble (a key may repeat: reported, not merged)."""
    text = _read_text(sac_domains_path(root)) or ""
    found: dict[str, list[str]] = {key: [] for key in INDEX_META_KEYS}
    for line in text.splitlines():
        if line.startswith("## "):
            break
        for key in INDEX_META_KEYS:
            if line.startswith(f"{key}:"):
                found[key].append(line[len(key) + 1 :].strip())
    return found


def parse_context_max_bytes(raw: str) -> int | None:
    """Integer >= CONTEXT_MAX_BYTES_MIN, else None (caller reports the error)."""
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value >= CONTEXT_MAX_BYTES_MIN else None


def parse_ui_locale_path(raw: str) -> str | None:
    """Single repo-relative POSIX locale file path with supported extension, else None."""
    text = (raw or "").strip()
    if not text or "," in text:
        return None
    rel = text.replace("\\", "/").strip("/")
    if os.path.isabs(text) or text.startswith(("/", "\\")) or not rel or ".." in rel.split("/") or ":" in rel:
        return None
    if os.path.splitext(rel)[1].lower() not in UI_LOCALE_EXTS:
        return None
    return rel


def ui_locale_rel(root: str) -> tuple[str | None, str | None]:
    """Return (repo_relative_path | None, error_reason | None) from index `ui_locale:`."""
    declared = index_meta(root)["ui_locale"]
    if not declared:
        return None, None
    if len(declared) > 1:
        return None, f"duplicate_ui_locale count={len(declared)}"
    rel = parse_ui_locale_path(declared[0])
    if rel is None:
        return None, f"invalid_ui_locale value={declared[0]!r}"
    if not os.path.isfile(os.path.join(root, rel)):
        return None, f"missing_ui_locale path={rel}"
    return rel, None


def scan_ignore_entries(root: str) -> tuple[list[str], list[str]]:
    """(valid repo-relative dirs, invalid raw entries) from `scan_ignore:`; only valid ones are applied."""
    valid: list[str] = []
    invalid: list[str] = []
    for raw_line in index_meta(root)["scan_ignore"]:
        line_valid, line_invalid = split_scan_ignore(raw_line)
        valid += line_valid
        invalid += line_invalid
    return valid, invalid


def split_scan_ignore(raw_line: str) -> tuple[list[str], list[str]]:
    """One `scan_ignore:` value → (valid repo-relative dirs, invalid raw entries). Single rule for read and write."""
    valid: list[str] = []
    invalid: list[str] = []
    for raw in (p.strip() for p in raw_line.split(",")):
        if not raw:
            continue
        rel = raw.replace("\\", "/").strip("/")
        if os.path.isabs(raw) or raw.startswith(("/", "\\")) or not rel or ".." in rel.split("/") or ":" in rel:
            invalid.append(raw)
        else:
            valid.append(rel)
    return valid, invalid


def scan_ignore_keys(root: str) -> frozenset[str]:
    """normalize_repo_path keys of the valid `scan_ignore:` dirs (what every walker prunes)."""
    return frozenset(normalize_repo_path(rel) for rel in scan_ignore_entries(root)[0])


# SAC:ARCH: RULE - is_scan_ignored: MUST apply scan_ignore entries identically across scan and validate.
def is_scan_ignored(root: str, path: str, keys: frozenset[str]) -> bool:
    """True when `path` (a directory under root) is one of the ignored dirs."""
    if not keys:
        return False
    return normalize_repo_path(os.path.relpath(path, root)) in keys


def check_domain_index(root: str) -> list[str]:
    """Closed integrity findings for validate (manifest ↔ drawers, index settings). [] when sound."""
    return _check_index_structure(root) + _check_index_meta(root)


def _check_index_meta(root: str) -> list[str]:
    index = sac_domains_index_rel_posix(root)
    meta = index_meta(root)
    problems = [
        f"{index}:0: DOMAIN_INDEX_META_DUPLICATE key={key} count={len(values)}"
        for key, values in meta.items()
        if len(values) > 1
    ]
    for raw in meta["context_max_bytes"]:
        if parse_context_max_bytes(raw) is None:
            problems.append(
                f"{index}:0: DOMAIN_INDEX_CONTEXT_LIMIT_INVALID value={raw!r} min={CONTEXT_MAX_BYTES_MIN}"
            )
    for raw in meta["ui_locale"]:
        rel = parse_ui_locale_path(raw)
        if rel is None:
            problems.append(
                f"{index}:0: DOMAIN_INDEX_UI_LOCALE_INVALID value={raw!r}"
            )
        elif not os.path.isfile(os.path.join(root, rel)):
            problems.append(
                f"{index}:0: DOMAIN_INDEX_UI_LOCALE_INVALID path={rel} reason=not_a_file"
            )
    valid, invalid = scan_ignore_entries(root)
    problems += [f"{index}:0: DOMAIN_INDEX_SCAN_IGNORE_INVALID path={raw}" for raw in invalid]
    problems += [
        f"{index}:0: DOMAIN_INDEX_SCAN_IGNORE_INVALID path={rel} reason=not_a_directory"
        for rel in valid
        if not os.path.isdir(os.path.join(root, rel))
    ]
    keys = scan_ignore_keys(root)
    if not keys:
        return problems
    try:
        domains = parse_sac_domains(root)
    except DomainIndexError:
        return problems  # structure findings already report the unreadable index
    problems += [
        f"{index}:0: DOMAIN_INDEX_FILES_IGNORED domain={did} file={rel}" for did, rel in files_under(domains, keys)
    ]
    return problems


def files_under(domains: list[dict[str, Any]], keys: frozenset[str]) -> list[tuple[str, str]]:
    """(domain_id, file) for every `files:` entry inside one of the ignored dirs (normalize_repo_path keys)."""
    out: list[tuple[str, str]] = []
    for domain in domains:
        for rel in domain.get("files") or []:
            parts = normalize_repo_path(rel).split("/")
            if any("/".join(parts[:i]) in keys for i in range(1, len(parts))):
                out.append((domain["domain_id"], rel))
    return out


def _check_index_structure(root: str) -> list[str]:
    """Manifest ↔ drawers integrity (split-v1) or monolith parse."""
    index = sac_domains_index_rel_posix(root)
    drawers_dir = os.path.dirname(sac_domains_path(root))
    domains_dir = os.path.join(drawers_dir, "domains")
    if not is_split_index(root):
        leftovers = (
            sorted(f for f in os.listdir(domains_dir) if f.endswith(".md"))
            if os.path.isdir(domains_dir)
            else []
        )
        if leftovers:
            domains_rel = os.path.relpath(domains_dir, root).replace(os.sep, "/")
            return [
                f"{index}:0: DOMAIN_INDEX_AMBIGUOUS {domains_rel}/ has {len(leftovers)} "
                "drawer(s) but the index lacks `format: split-v1`"
            ]
        try:
            parse_sac_domains(root)
        except DomainIndexError as exc:
            return [f"{index}:0: DOMAIN_INDEX_DRAWER_INVALID {exc}"]
        return []

    problems: list[str] = []
    try:
        template, cards = _parse_manifest_text(_read_text(sac_domains_path(root)) or "", index_rel=index)
    except DomainIndexError as exc:
        return [f"{index}:0: DOMAIN_INDEX_MANIFEST_INVALID {exc}"]

    expected: set[str] = set()
    for card in cards:
        did = card["domain_id"]
        path = drawer_abs_path(root, card)
        expected.add(os.path.normcase(path))
        try:
            drawer = load_domain_drawer(root, did)
        except DomainIndexError as exc:
            code = "DRAWER_MISSING" if exc.payload["code"] == "domain_drawer_missing" else "DRAWER_INVALID"
            problems.append(f"{index}:0: DOMAIN_INDEX_{code} domain={did} drawer={card['sac_drawer']}")
            continue
        count = len(drawer.get("files") or [])
        if count != card["files_count"]:
            problems.append(
                f"{index}:0: DOMAIN_INDEX_FILES_COUNT_MISMATCH domain={did} "
                f"manifest={card['files_count']} drawer={count}"
            )
        if card["intent"] != truncate_intent(_intent_of(drawer)):
            problems.append(f"{index}:0: DOMAIN_INDEX_INTENT_DRIFT domain={did}")

    template_dir = os.path.dirname(
        os.path.normpath(os.path.join(root, template.replace("{domain_id}", "x")))
    )
    if os.path.isdir(template_dir):
        for name in sorted(os.listdir(template_dir)):
            full = os.path.normcase(os.path.join(template_dir, name))
            if name.endswith(".md") and full not in expected:
                problems.append(f"{index}:0: DOMAIN_INDEX_DRAWER_ORPHAN file={name}")
    return problems


def render_manifest(domains: list[dict[str, Any]], drawer_template: str | None = None) -> str:
    """Compact split-v1 manifest for the given full domain blocks."""
    lines = [
        "# SAC Domain Index",
        "format: split-v1",
        f"sac_drawer: {drawer_template or DRAWER_TEMPLATE}",
        "> Route L0 only. Drawer = anchors/files/claims; open via get_sac_context(domain_id).",
        "> domain_id | intent (<=50) | files_count",
    ]
    for d in domains:
        lines.append(
            f"{d['domain_id']} | {truncate_intent(_intent_of(d))} | {len(d.get('files') or [])}"
        )
    return "\n".join(lines) + "\n"


def split_monolith_blocks(text: str) -> list[tuple[str, list[str]]]:
    """Raw (domain_id, block_lines) for each onboarded domain in a monolith index."""
    blocks: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    name = ""
    for raw in text.splitlines():
        header = _HEADER_RE.match(raw)
        if header:
            name = header.group(1).strip()
            current = [raw] if name.lower() not in _SKIP_DOMAIN_IDS else None
            if current is not None:
                blocks.append((name, current))
            continue
        if current is not None:
            current.append(raw)
    cleaned: list[tuple[str, list[str]]] = []
    for did, block in blocks:
        while block and block[-1].strip() in {"", "---"}:
            block.pop()
        cleaned.append((did, block))
    return cleaned


def plan_split(root: str) -> tuple[str, dict[str, str]]:
    """(manifest_text, {domain_id: drawer_text}) for a monolith index.

    Each drawer is the verbatim domain block; it must re-parse to the identical
    domain dict, otherwise the split is refused (no lossy migration).
    """
    index_rel = sac_domains_index_rel(root)
    if is_split_index(root):
        raise DomainIndexError("split_already_done", "index already declares format: split-v1.")
    text = _read_text(sac_domains_path(root))
    if text is None:
        raise DomainIndexError("split_index_missing", f"{index_rel} not readable.")

    domains = _parse_blocks(text.splitlines())
    blocks = split_monolith_blocks(text)
    ids = [d["domain_id"] for d in domains]
    if not domains or ids != [b[0] for b in blocks]:
        raise DomainIndexError("split_no_domains", "no onboarded domain blocks parsed from the monolith index.")
    bad = [i for i in ids if not _DOMAIN_ID_RE.fullmatch(i)]
    if bad or len(set(ids)) != len(ids):
        raise DomainIndexError("split_invalid_ids", "domain_ids must be unique filesystem-safe tokens.", bad=bad)

    drawers: dict[str, str] = {}
    for (did, block), domain in zip(blocks, domains):
        drawer_text = "\n".join(block) + "\n"
        if _parse_blocks(drawer_text.splitlines()) != [domain]:
            raise DomainIndexError("split_roundtrip_mismatch", f"drawer re-parse differs for {did}.", domain_id=did)
        drawers[did] = drawer_text
    return render_manifest(domains, drawer_template=drawer_template_for_root(root)), drawers


def _parse_scenario_csv(raw: str) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for part in (raw or "").split(","):
        token = part.strip().upper()
        if not token or token in seen:
            continue
        seen.add(token)
        items.append(token)
    return items


def _claim_sort_key(claim: dict[str, str]) -> tuple[str, str, str, str]:
    return (
        claim.get("claim_id", ""),
        claim.get("filepath", ""),
        claim.get("symbol", ""),
        claim.get("tag_type", ""),
    )


def capillarity_contract_from_domain(domain: dict[str, Any]) -> dict[str, Any]:
    """Normalize/validate optional capillarity metadata for one domain.

    Does not match source tags (T2). L0 catalog/expand never include this payload.
    """
    seen = domain.get("_fields_seen") or set()
    has_scenarios = "context_scenarios" in seen
    has_claims = "coverage_claims" in seen
    files = [str(f).replace("\\", "/") for f in (domain.get("files") or [])]
    files_norm = {normalize_repo_path(f) for f in files}

    base: dict[str, Any] = {
        "domain_id": domain.get("domain_id"),
        "context_scenarios": [],
        "coverage_claims": [],
        "invalid_claims": [],
        "required_tag_tuples": [],
        "minimum_source_tag_lines": 0,
        "contract_errors": [],
    }

    if not has_scenarios and not has_claims:
        base["status"] = "UNRATED"
        return base

    if has_scenarios != has_claims:
        base["status"] = "INVALID_CONTRACT"
        base["contract_errors"].append("partial_fields")
        return base

    scenarios = _parse_scenario_csv(str(domain.get("context_scenarios_raw") or ""))
    base["context_scenarios"] = scenarios
    errors: list[str] = []

    if not scenarios:
        errors.append("scenarios_empty")
    unknown = [s for s in scenarios if s not in _ALLOWED_SCENARIOS]
    if unknown:
        errors.append("scenarios_unknown:" + ",".join(unknown))
    missing_base = sorted(_BASE_SCENARIOS - set(scenarios))
    if missing_base:
        errors.append("scenarios_base_missing:" + ",".join(missing_base))

    claim_ids: set[str] = set()
    claims: list[dict[str, str]] = []
    invalid_claims: list[dict[str, Any]] = []
    scenario_set = set(scenarios)

    for raw_line in domain.get("coverage_claims_raw") or []:
        parts = [p.strip() for p in raw_line.split("|")]
        entry: dict[str, Any] = {"raw": raw_line}
        if len(parts) != 5:
            entry["error"] = "column_count"
            invalid_claims.append(entry)
            continue
        claim_id, scenario, tag_type, symbol, filepath = parts
        filepath = filepath.replace("\\", "/")
        entry.update(
            {
                "claim_id": claim_id,
                "scenario": scenario,
                "tag_type": tag_type,
                "symbol": symbol,
                "filepath": filepath,
            }
        )
        row_errors: list[str] = []
        if not _CLAIM_ID_RE.fullmatch(claim_id):
            row_errors.append("claim_id")
        elif claim_id in claim_ids:
            row_errors.append("claim_id_duplicate")
        if scenario not in _ALLOWED_SCENARIOS:
            row_errors.append("scenario_unknown")
        elif scenario not in scenario_set:
            row_errors.append("scenario_undeclared")
        if tag_type not in _TAG_TYPES:
            row_errors.append("tag_type")
        if not _SYMBOL_RE.fullmatch(symbol):
            row_errors.append("symbol")
        if "|" in claim_id or "|" in scenario or "|" in tag_type or "|" in symbol:
            row_errors.append("embedded_pipe")
        if normalize_repo_path(filepath) not in files_norm:
            row_errors.append("filepath_not_in_files")
        if row_errors:
            entry["error"] = ",".join(row_errors)
            invalid_claims.append(entry)
            continue
        claim_ids.add(claim_id)
        claims.append(
            {
                "claim_id": claim_id,
                "scenario": scenario,
                "tag_type": tag_type,
                "symbol": symbol,
                "filepath": filepath,
            }
        )

    claims.sort(key=_claim_sort_key)
    invalid_claims.sort(
        key=lambda c: (
            str(c.get("claim_id") or ""),
            str(c.get("filepath") or ""),
            str(c.get("symbol") or ""),
            str(c.get("tag_type") or ""),
            str(c.get("raw") or ""),
        )
    )

    if not claims and not invalid_claims:
        errors.append("claims_empty")

    covered_scenarios = {c["scenario"] for c in claims}
    for sc in scenarios:
        if sc not in covered_scenarios:
            errors.append(f"scenario_without_claim:{sc}")

    tuples: list[dict[str, str]] = []
    seen_tuples: set[tuple[str, str, str]] = set()
    for claim in claims:
        key = (
            normalize_repo_path(claim["filepath"]),
            claim["symbol"],
            claim["tag_type"],
        )
        if key in seen_tuples:
            continue
        seen_tuples.add(key)
        tuples.append(
            {
                "filepath": claim["filepath"],
                "symbol": claim["symbol"],
                "tag_type": claim["tag_type"],
            }
        )
    tuples.sort(
        key=lambda t: (t["filepath"], t["symbol"], t["tag_type"])
    )

    base["coverage_claims"] = claims
    base["invalid_claims"] = invalid_claims
    base["required_tag_tuples"] = tuples
    base["minimum_source_tag_lines"] = len(tuples)
    base["contract_errors"] = errors

    if errors or invalid_claims:
        base["status"] = "INVALID_CONTRACT"
    else:
        base["status"] = "VALID"
    return base


def _intent_of(domain: dict[str, Any]) -> str:
    return str(domain.get("intent") or domain.get("summary") or "").strip()


def _compact_domain(card: dict[str, Any]) -> dict[str, Any]:
    """L0 catalog card from parse_sac_manifest — minimum fields only (COR-GATE-8)."""
    return {
        "domain_id": card.get("domain_id"),
        "summary": _intent_of(card),
        "files_count": card.get("files_count", 0),
    }


def _expanded_domain(domain: dict[str, Any]) -> dict[str, Any]:
    """L0b expand — full module surface for Discover/Verify."""
    files = list(domain.get("files") or [])
    anchors = list(domain.get("anchor_symbols") or [])
    return {
        "domain_id": domain.get("domain_id"),
        "summary": _intent_of(domain),
        "files_count": len(files),
        "drawer_file": domain.get("drawer_file") or "",
        "drawer_refs": domain.get("drawer_refs") or "",
        "on_edit": domain.get("on_edit")
        or "sac-execution-overlay + discover_sac + get_sac_constraints",
        "onboarded": domain.get("onboarded") or "",
        "known_gaps": list(domain["known_gaps"]),
        "directives": list(domain.get("directive_ids") or []),
        "files": files,
        "anchor_symbols": anchors,
        "coverage_claims": capillarity_contract_from_domain(domain)["coverage_claims"],
    }


def find_domain(
    domains: list[dict[str, Any]], domain_id: str
) -> dict[str, Any] | None:
    wanted = (domain_id or "").strip().lower()
    if not wanted:
        return None
    return next(
        (
            d
            for d in domains
            if str(d.get("domain_id", "")).lower() == wanted
        ),
        None,
    )


def domain_not_found_error(
    domains: list[dict[str, Any]], domain_id: str, *, mode: str, root: str | None = None
) -> dict[str, Any]:
    index_rel = sac_domains_index_rel(root) if root else _DOMAINS_REL.replace(os.sep, "/")
    return {
        "error": True,
        "code": "domain_not_found",
        "message": f"domain_id not found in {index_rel}: {domain_id}",
        "domain_id": domain_id,
        "index": index_rel,
        "available": [d.get("domain_id") for d in domains],
        "pause_hint": PAUSE_HINT,
        "mode": mode,
    }


def relativize_under_root(root: str, filepath: str) -> str:
    """Return repo-relative path for filepath (posix-ish separators)."""
    candidate = filepath
    root_norm = os.path.normpath(root)
    abs_candidate = os.path.normpath(
        filepath if os.path.isabs(filepath) else os.path.join(root, filepath)
    )
    try:
        rel = os.path.relpath(abs_candidate, root_norm)
        if not rel.startswith(".."):
            candidate = rel
    except ValueError:
        candidate = filepath
    return candidate.replace("\\", "/")


def list_sac_domains_payload(
    root: str, domain_id: str | None = None
) -> dict[str, Any]:
    """Catalog (compact) or expand one domain.

    Default: module cards only — no files[] / full anchors (token economy).
    With domain_id: full files + anchors for that module only.
    """
    wanted = (domain_id or "").strip()
    index_format = SPLIT_FORMAT if is_split_index(root) else "monolith"

    if wanted:
        match, err = resolve_domain(root, wanted, mode="expand")
        if err is not None:
            return attach_gates_bypassed(err)
        return attach_gates_bypassed({
            "index": sac_domains_index_rel(root),
            "index_format": index_format,
            "index_warnings": sac_domains_index_warnings(root),
            "mode": "expand",
            "count": 1,
            "domains": [_expanded_domain(match)],
            "pause_hint": (
                "Chame discover_sac(domain_id) ou escolha filepath ∈ files:, "
                "depois get_sac_constraints(symbol, filepath)."
            ),
        })

    try:
        cards = parse_sac_manifest(root)
    except DomainIndexError as exc:
        return attach_gates_bypassed({**exc.payload, "mode": "catalog"})
    compact = [_compact_domain(c) for c in cards]
    return attach_gates_bypassed({
        "index": sac_domains_index_rel(root),
        "index_format": index_format,
        "index_warnings": sac_domains_index_warnings(root),
        "mode": "catalog",
        "count": len(compact),
        "domains": compact,
        "pause_hint": PAUSE_HINT,
    })


def _all_domains(root: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    try:
        return parse_sac_domains(root), None
    except DomainIndexError as exc:
        return [], exc.payload


def domains_covering_filepath(
    domains: list[dict[str, Any]], filepath: str
) -> list[str]:
    target = normalize_repo_path(filepath)
    hits: list[str] = []
    for d in domains:
        for f in d.get("files") or []:
            if normalize_repo_path(str(f)) == target:
                hits.append(str(d.get("domain_id")))
                break
    return hits


# SAC:ARCH: RULE - route_payload: MUST route paths to domains deterministically and report unrouted paths explicitly.
def route_payload(root: str, paths: list[str]) -> dict[str, Any]:
    """File -> domain route: {path: [domain_id...]} from drawer files: only.

    An empty list means the file has no SAC domain (kernel directives gate).
    """
    root_abs = os.path.abspath(root)
    rels: list[str] = []
    for raw in paths:
        abs_path = os.path.abspath(raw if os.path.isabs(raw) else os.path.join(root_abs, raw))
        try:
            inside = os.path.commonpath([root_abs, abs_path]) == root_abs
        except ValueError:
            inside = False
        if not inside:
            return attach_gates_bypassed({
                "error": True,
                "code": "route_path_outside_root",
                "message": "route --path must remain inside --root.",
                "filepath": raw,
            })
        rels.append(relativize_under_root(root_abs, abs_path))
    domains, index_err = _all_domains(root)
    if index_err is not None:
        return attach_gates_bypassed({**index_err, "mode": "route"})
    return attach_gates_bypassed({
        "mode": "route",
        "index": sac_domains_index_rel(root),
        "routes": {rel: domains_covering_filepath(domains, rel) for rel in rels},
    })


def filepath_membership_error(
    root: str,
    filepath: str,
    domain_id: str | None = None,
) -> dict[str, Any] | None:
    """If domains exist and filepath is out of scope, return error payload.

    With domain_id: path must be in that domain's files: (P2).
    Without domain_id: path must be in the union of all domain files:.
    Escape: SAC_ALLOW_FILEPATH_OUTSIDE_DOMAINS=1
    """
    if (os.environ.get("SAC_ALLOW_FILEPATH_OUTSIDE_DOMAINS") or "").strip() == "1":
        return None
    try:
        cards = parse_sac_manifest(root)
    except DomainIndexError as exc:
        return exc.payload
    if not cards:
        return None

    index_rel = sac_domains_index_rel(root)
    candidate = relativize_under_root(root, filepath)
    wanted = (domain_id or "").strip()

    if wanted:
        match, err = resolve_domain(root, wanted, mode="verify")
        if err is not None:
            return err
        allowed = {
            normalize_repo_path(str(f)) for f in (match.get("files") or [])
        }
        if normalize_repo_path(candidate) in allowed:
            return None
        return {
            "error": True,
            "code": "filepath_not_in_domain",
            "message": (
                f"filepath is not listed under domain_id={wanted} files: "
                f"in {index_rel}."
            ),
            "filepath": candidate,
            "domain_id": wanted,
            "domains_hint": [d.get("domain_id") for d in cards],
            "pause_hint": PAUSE_HINT,
            "hint_tool": "list_sac_domains",
        }

    # Lazy by design: only this path-without-domain lookup opens every drawer.
    domains, index_err = _all_domains(root)
    if index_err is not None:
        return index_err
    hits = domains_covering_filepath(domains, candidate)
    if hits:
        return None
    return {
        "error": True,
        "code": "filepath_not_in_sac_domains",
        "message": (
            f"filepath is not listed under any domain files: in {index_rel}. "
            "Pick a module via list_sac_domains, discover_sac, or onboard."
        ),
        "filepath": candidate,
        "domains_hint": [d.get("domain_id") for d in cards],
        "pause_hint": PAUSE_HINT,
        "hint_tool": "list_sac_domains",
    }


def resolve_hop1_scope_rels(
    root: str,
    filepath: str | None = None,
    domain_id: str | None = None,
) -> tuple[list[str] | None, dict[str, Any] | None]:
    """Relative files for hop1 scope, or None for unscoped full index/scan.

    Returns (scope_rels, error_payload).
    Escape: SAC_ALLOW_HOP1_FULL_SCAN=1 → (None, None) full scan allowed.
    """
    if (os.environ.get("SAC_ALLOW_HOP1_FULL_SCAN") or "").strip() == "1":
        return None, None

    try:
        cards = parse_sac_manifest(root)
    except DomainIndexError as exc:
        return None, exc.payload
    if not cards:
        return None, None

    wanted = (domain_id or "").strip()
    if wanted:
        match, err = resolve_domain(root, wanted, mode="hop1")
        if err is not None:
            return None, err
        return [str(f).replace("\\", "/") for f in (match.get("files") or [])], None

    if not filepath:
        return None, None

    domains, index_err = _all_domains(root)
    if index_err is not None:
        return None, index_err
    candidate = relativize_under_root(root, filepath)
    hits = domains_covering_filepath(domains, candidate)
    if not hits:
        return None, None

    scope: list[str] = []
    seen: set[str] = set()
    for domain_name in hits:
        match = find_domain(domains, domain_name)
        if match is None:
            continue
        for f in match.get("files") or []:
            rel = str(f).replace("\\", "/")
            key = normalize_repo_path(rel)
            if key in seen:
                continue
            seen.add(key)
            scope.append(rel)
    return scope, None


def filepath_required_error() -> dict[str, Any]:
    return {
        "error": True,
        "code": "filepath_required",
        "message": (
            "Lookup requires filepath. Do not full-scan. "
            "Call list_sac_domains, discover_sac(domain_id), "
            "then get_sac_constraints(symbol, filepath)."
        ),
        "pause_hint": PAUSE_HINT,
        "hint_tool": "list_sac_domains",
    }


def domain_id_required_error() -> dict[str, Any]:
    return {
        "error": True,
        "code": "domain_id_required",
        "message": (
            "discover_sac requires domain_id. "
            "Call list_sac_domains() first, then discover_sac(domain_id)."
        ),
        "pause_hint": PAUSE_HINT,
        "hint_tool": "list_sac_domains",
    }
