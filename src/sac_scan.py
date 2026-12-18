#!/usr/bin/env python3
"""SAC scanner CLI.

Stateless command-line surface for the SAC engine. Pure Python 3.12 stdlib.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
import os
from pathlib import Path
import sys

# Make the script runnable both as `python src/sac_scan.py` and from the
# embedded `sac-context/src/sac_scan.py` layout without package installation.
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from sac_engine import (  # noqa: E402
    assess_domain_capillarity,
    build_domain_context,
    discover_domain,
    lookup,
)
from sac_domains import (  # noqa: E402
    INDEX_META_KEYS,
    DomainIndexError,
    _parse_blocks,
    filepath_membership_error,
    filepath_required_error,
    list_sac_domains_payload,
    parse_sac_domains,
    plan_split,
    relativize_under_root,
    resolve_domain,
    resolve_hop1_scope_rels,
    route_payload,
    sac_domains_path,
    uses_embedded_layout,
)
from sac_diff import run_diff_check  # noqa: E402
from sac_repo_map import (  # noqa: E402
    check_repo_map,
    query_repo_map,
    repo_map_path,
    unrouted_imports,
    write_repo_map,
)
from sac_signals import (  # noqa: E402
    LexiconError,
    analyze as analyze_signals,
    lexicon_path,
    load_lexicon,
    render_text as render_signals_text,
)
from sac_validate import (  # noqa: E402
    BaselineError,
    Orphan,
    baseline_document,
    compare_baseline,
    find_cross_domain_violations,
    is_blocking,
    lint_tags,
    load_baseline,
    parse_tag_table,
    render_cross_domain_violations,
    render_orphans,
    summary_by_code,
    validate,
)
from sac_directives import (  # noqa: E402
    DeltaError,
    ModelReadError,
    apply_delta,
    compare_with_base,
    lint_model,
    parse_delta,
    read_base_sources,
    read_table_text,
    select_directives,
)
from sac_refs import audit_refs, rename_symbol, render_audit_refs, render_rename  # noqa: E402
from sac_drawer_apply import (  # noqa: E402
    FIELD_TABLE_FIELDS,
    apply_plan,
    parse_expect,
    plan_directives_table,
    plan_field_table,
    plan_meta,
    plan_spec,
)
from sac_directives_convert import (  # noqa: E402
    ConvertError,
    convert_table,
    manifest as directives_manifest,
    verify_against,
    write_drawer_specs,
)
from sac_tag_diff import diff_range as diff_tag_range  # noqa: E402
from sac_ui_map import (  # noqa: E402
    check_ui_map,
    query_ui_map,
    ui_map_path,
)


class SacArgumentParser(argparse.ArgumentParser):
    """Custom ArgumentParser emitting structured JSON on usage errors with exit code 2."""

    def error(self, message: str) -> None:
        payload = {
            "error": True,
            "code": "sac.environment.invalid_arguments",
            "message": message,
            "remediation": "Check command-line syntax.",
        }
        print(json.dumps(payload, indent=1))
        sys.exit(2)


# SAC:ARCH: RULE - resolve_package_version: MUST read the version from the single package manifest and fail if missing.
def resolve_package_version() -> str:
    """Resolve project version from mcp/package.json (SSOT).

    Fails explicitly with a descriptive error and exit != 0 if unreadable or invalid.
    Never falls back to a default version.
    """
    pkg_path = Path(__file__).resolve().parent.parent / "mcp" / "package.json"
    try:
        with open(pkg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        version = data.get("version")
        if not version or not isinstance(version, str) or not version.strip():
            raise ValueError(f"Invalid or missing 'version' field in {pkg_path}")
        return version.strip()
    except Exception as exc:
        print(f"error: failed to read project version from {pkg_path}: {exc}", file=sys.stderr)
        sys.exit(1)


def _build_parser() -> SacArgumentParser:
    version = resolve_package_version()
    parser = SacArgumentParser(
        prog="sac_scan",
        description="Semantic Architecture Context (SAC) scanner.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=version,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    lookup_parser = subparsers.add_parser(
        "lookup",
        help="Look up SAC context for a symbol.",
    )
    lookup_parser.add_argument(
        "symbol",
        help="Symbol name to look up.",
    )
    lookup_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Root directory to scan (default: current working directory).",
    )
    lookup_parser.add_argument(
        "--path",
        dest="filepath",
        default=None,
        help=(
            "Required for execution lookups (relative or absolute file). "
            "Without --path, exit 1 unless SAC_ALLOW_UNSCOPED=1 (CI/debug only). "
            "Hop1 scopes to domain files: when domains exist; else index/full scan."
        ),
    )
    lookup_parser.add_argument(
        "--pre-onboard",
        action="store_true",
        help=(
            "Verify a human-approved physical tag before its path is added to "
            ".sac/domains.md (or SAC_domains.md). Requires --path, forbids --domain, "
            "and scans only that explicit repo-local file."
        ),
    )
    lookup_parser.add_argument(
        "--domain",
        dest="domain_id",
        default=None,
        help=(
            "Optional domain_id: membership must be in that domain's files:; "
            "hop1 scopes to that domain."
        ),
    )
    lookup_parser.add_argument(
        "--trim-warnings",
        type=int,
        default=None,
        metavar="N",
        help="Cap warnings in JSON output (default: no cap; MCP uses SAC_TRIM_WARNINGS).",
    )
    lookup_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit raw engine JSON to stdout.",
    )

    diff_parser = subparsers.add_parser(
        "diff-check",
        help="Check a diff for SAC:REGR violations.",
    )
    diff_parser.add_argument(
        "--patch",
        default=None,
        help="Path to a unified diff patch file (mutually exclusive with --base).",
    )
    diff_parser.add_argument(
        "--base",
        default=None,
        help="Git base ref to diff against (mutually exclusive with --patch).",
    )
    diff_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    diff_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON report to stdout.",
    )

    validate_parser = subparsers.add_parser(
        "validate",
        help="Detect orphan SAC:ARCH/SAC:REGR/SAC:DEPRECATED tags via AST.",
    )
    validate_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Root directory to scan (default: current working directory).",
    )
    validate_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON report to stdout.",
    )
    validate_parser.add_argument(
        "--warning-only",
        action="store_true",
        dest="warning_only",
        help="Exit 0 even if orphan tags are detected (warning mode).",
    )
    strictness = validate_parser.add_mutually_exclusive_group()
    strictness.add_argument(
        "--strict",
        action="store_true",
        dest="strict",
        help="Default. Exit 1 on quality/contract violations (prose, size, markup, verify punctuation, grammar).",
    )
    strictness.add_argument(
        "--lenient",
        action="store_true",
        dest="lenient",
        help="Exit 1 only on orphans and cross-domain violations; quality violations stay warnings.",
    )
    validate_parser.add_argument(
        "--summary",
        action="store_true",
        help="Also print warning counts per code (JSON always carries summary_by_code).",
    )
    baseline = validate_parser.add_mutually_exclusive_group()
    baseline.add_argument(
        "--save-baseline",
        dest="save_baseline",
        default=None,
        metavar="PATH",
        help="Write the current warnings (line-insensitive) as a baseline JSON file.",
    )
    baseline.add_argument(
        "--baseline",
        default=None,
        metavar="PATH",
        help="Report warnings new/resolved since PATH. Reporting only: the exit code never changes.",
    )

    repo_map_parser = subparsers.add_parser(
        "repo-map",
        help=(
            "Locate layer: build .sac/repo_map.md (or sac-context/.sac/repo_map.md) "
            "(derived symbols/imports, no tags) or query it with --query."
        ),
    )
    repo_map_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    repo_map_mode = repo_map_parser.add_mutually_exclusive_group()
    repo_map_mode.add_argument(
        "--check",
        action="store_true",
        help="Do not write. Exit 0 if the on-disk map equals a fresh build; 1 if missing/stale.",
    )
    repo_map_mode.add_argument(
        "--query",
        default=None,
        help="Case-insensitive substring over file paths and symbol names (no build).",
    )
    repo_map_mode.add_argument(
        "--unrouted",
        action="store_true",
        help="Advisory: files outside every domain imported by a domain file (needs a fresh map; exit 0).",
    )
    repo_map_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Max matched files returned by --query (default 20).",
    )
    repo_map_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON to stdout.",
    )

    domains_parser = subparsers.add_parser(
        "list-domains",
        help=(
            "Route catalog from .sac/domains.md (or SAC_domains.md) (compact modules). "
            "Pass --domain to expand files/anchors for one module."
        ),
    )
    domains_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    domains_parser.add_argument(
        "--domain",
        dest="domain_id",
        default=None,
        help="Expand one domain_id (files + anchors). Omit for compact catalog.",
    )
    domains_parser.add_argument(
        "--status",
        action="store_true",
        help=(
            "One row per domain (or only --domain): directives_status, payload_status, bytes, "
            "error_code, plus a summary. Exit 1 when any domain context errors."
        ),
    )
    domains_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON payload (default for agents; always structured).",
    )

    route_parser = subparsers.add_parser(
        "route",
        help=(
            "File -> domain route: {path: [domain_id...]} from drawer files: "
            "(empty list = no SAC domain)."
        ),
    )
    route_parser.add_argument(
        "--path",
        dest="paths",
        action="append",
        required=True,
        help="Repo-relative or absolute file under --root (repeatable).",
    )
    route_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    route_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON payload (always structured for agents).",
    )

    discover_parser = subparsers.add_parser(
        "discover",
        help=(
            "Discover SAC tags only under one domain's files: "
            "(no full-repo walk)."
        ),
    )
    discover_parser.add_argument(
        "--domain",
        dest="domain_id",
        required=True,
        help="domain_id to discover (required).",
    )
    discover_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    discover_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON payload (always structured for agents).",
    )

    context_parser = subparsers.add_parser(
        "context",
        help="Build a compact domain overlay from anchors and REGR/DEPRECATED tags.",
    )
    context_parser.add_argument(
        "--domain",
        dest="domain_id",
        required=True,
        help="domain_id to assemble (required).",
    )
    context_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    context_parser.add_argument(
        "--include-ui",
        action="store_true",
        dest="include_ui",
        help="Include SAC:UI routes in ui_routes[] outside the rule payload budget.",
    )
    context_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit minified JSON payload (default: compact text).",
    )

    locate_ui_parser = subparsers.add_parser(
        "locate-ui",
        help="Locate UI screens/widgets by visible text, i18n key, ValueKey, Semantics, route, or screen id.",
    )
    locate_ui_mode = locate_ui_parser.add_mutually_exclusive_group(required=True)
    locate_ui_mode.add_argument(
        "--query",
        default=None,
        help="UI text, i18n key, ValueKey, Semantics, route, or screen fragment to locate.",
    )
    locate_ui_mode.add_argument(
        "--check",
        action="store_true",
        help="Strictly read-only check of .sac/ui_map.json (exit 0 fresh | 1 missing/stale).",
    )
    locate_ui_parser.add_argument("--domain", default=None, help="Filter by ui_domain or target domain.")
    locate_ui_parser.add_argument("--screen", default=None, help="Filter by screen prefix (e.g. checkout.shipping).")
    locate_ui_parser.add_argument("--limit", type=int, default=10, help="Max matched cards (default 10).")
    locate_ui_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    locate_ui_parser.add_argument("--json", action="store_true", help="Emit structured JSON to stdout.")

    capillarity_parser = subparsers.add_parser(
        "capillarity",
        help=(
            "On-demand capillarity assessor for one domain "
            "(claims vs physical SAC tags; never part of boot)."
        ),
    )
    capillarity_parser.add_argument(
        "--domain",
        dest="domain_id",
        required=True,
        help="domain_id to assess (required).",
    )
    capillarity_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    capillarity_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON payload (always structured for agents).",
    )

    signals_parser = subparsers.add_parser(
        "signals",
        help=(
            "Risk-signal coverage from the project lexicon (.sac/signals.json or "
            "sac-context/docs/SAC_signals.json): signal symbols per file, coverage, "
            "and uncovered candidates for tagging."
        ),
    )
    signals_scope = signals_parser.add_mutually_exclusive_group(required=True)
    signals_scope.add_argument(
        "--domain",
        dest="domain_id",
        help="Analyze the files: of one registered domain.",
    )
    signals_scope.add_argument(
        "--path",
        dest="paths",
        action="append",
        help="Repo-relative file to analyze (repeatable; for domains not yet registered).",
    )
    signals_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    signals_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON payload.",
    )

    lint_parser = subparsers.add_parser(
        "lint-tag",
        help="Lint candidate SAC lines with the same rules as validate (before writing them).",
    )
    lint_input = lint_parser.add_mutually_exclusive_group(required=True)
    lint_input.add_argument("--line", default=None, help="One candidate SAC line (with its comment marker).")
    lint_input.add_argument("--table", default=None, help="TAG_DELTA table (markdown file); lints ADD/REPLACE rows.")
    lint_parser.add_argument("--sig", default=None, help="With --line: the real signature line (orphan check).")
    lint_parser.add_argument(
        "--spec", default=None,
        help="With --table: one full `## <domain_id>` drawer spec; lint against it (files:, coverage_claims) instead of the current drawer.",
    )
    lint_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    lint_parser.add_argument("--json", action="store_true", help="Emit JSON payload (always structured).")

    drawer_parser = subparsers.add_parser(
        "drawer-apply",
        help=(
            "Write split-v1 drawer + manifest row from an approved spec, or set directives: "
            "from a table. Dry run (diff) unless --write."
        ),
    )
    drawer_input = drawer_parser.add_mutually_exclusive_group(required=True)
    drawer_input.add_argument("--spec", default=None, help="Markdown file with one full `## <domain_id>` drawer block.")
    drawer_input.add_argument("--directives-table", dest="directives_table", default=None, help="Markdown table `| domain_id | D001, D006 |` (`none` removes).")
    drawer_input.add_argument(
        "--field-table", dest="field_table", default=None,
        help=f"Markdown table `| domain_id | field | value |` (`none` removes; fields: {', '.join(FIELD_TABLE_FIELDS)}).",
    )
    drawer_input.add_argument(
        "--meta", action="append", default=None, metavar="KEY=VALUE",
        help=f"Index preamble setting, repeatable (`none` removes; keys: {', '.join(INDEX_META_KEYS)}).",
    )
    drawer_parser.add_argument(
        "--expect", action="append", default=[], metavar="FIELD[=VALUE]",
        help="Repeatable. Every planned drawer must have FIELD (exact VALUE when given; lists as `a, b`), else nothing is written.",
    )
    drawer_parser.add_argument("--write", action="store_true", help="Write the files (default: print the diff only).")
    drawer_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    drawer_parser.add_argument("--json", action="store_true", help="Emit JSON payload (always structured).")

    gate_parser = subparsers.add_parser(
        "gate",
        help="Post-write gates for one domain: validate + discover + context (+ capillarity with claims).",
    )
    gate_parser.add_argument("--domain", dest="domain_id", required=True, help="domain_id to gate (required).")
    gate_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    gate_parser.add_argument("--json", action="store_true", help="Emit JSON payload (always structured).")

    refs_parser = subparsers.add_parser(
        "audit-refs",
        help=(
            "Live references to retired keys, classed history|excepted|skill|code|doc. "
            "Exit 1 when any skill/code/doc hit remains."
        ),
    )
    refs_parser.add_argument("--key", action="append", required=True, help="Literal, case-sensitive key (repeatable).")
    refs_parser.add_argument(
        "--history", action="append", default=[], metavar="GLOB",
        help="Repo-relative POSIX fnmatch glob of historical records, e.g. `.context/archive/**` (repeatable).",
    )
    refs_parser.add_argument(
        "--except", dest="excepted", action="append", default=[], metavar="GLOB",
        help="Repo-relative POSIX fnmatch glob of declared exceptions (repeatable).",
    )
    refs_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    refs_parser.add_argument("--json", action="store_true", help="Emit JSON payload.")

    rename_parser = subparsers.add_parser(
        "rename",
        help=(
            "Propagate a symbol rename across physical SAC comments and domain drawers. "
            "Dry-run by default; pass --write to apply atomically."
        ),
    )
    rename_parser.add_argument("--old", required=True, help="Existing symbol name (bare or Owner.symbol).")
    rename_parser.add_argument("--new", required=True, help="Replacement symbol name.")
    rename_parser.add_argument(
        "--path",
        dest="filepath",
        default=None,
        help="Target file path to disambiguate homonym symbols.",
    )
    rename_parser.add_argument("--write", action="store_true", help="Write changes atomically (default: dry-run).")
    rename_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    rename_parser.add_argument("--json", action="store_true", help="Emit structured JSON payload.")

    lint_directives_parser = subparsers.add_parser(
        "directives-lint",
        help="Lint DIRECTIVES.md and every drawer `rules:` against the v5.1 model; --base REV also checks the write.",
    )
    lint_directives_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    lint_directives_parser.add_argument(
        "--base", default=None, metavar="REV",
        help="Compare with the table and drawers at REV (git show): deletions, new entries, immutable fields.",
    )

    select_parser = subparsers.add_parser(
        "directives-select",
        help="Directives of paths (via route) or domains, in global, shared, domain order (v5.1 model).",
    )
    select_target = select_parser.add_mutually_exclusive_group(required=True)
    select_target.add_argument("--path", dest="paths", action="append", default=None, help="File under --root (repeatable).")
    select_target.add_argument("--domain", dest="domains", action="append", default=None, help="domain_id (repeatable).")
    select_parser.add_argument(
        "--overlay", default=None, metavar="DESIGN",
        help="Apply the design's `## Directive delta` in memory before selecting (nothing is written).",
    )
    select_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    select_parser.add_argument("--json", action="store_true", help="Emit the same data as JSON.")

    convert_parser = subparsers.add_parser(
        "directives-convert",
        help="Migrate a 9-column DIRECTIVES.md and legacy drawer items to v5.1, prove it against a git revision, or print its manifest.",
    )
    convert_mode = convert_parser.add_mutually_exclusive_group(required=True)
    convert_mode.add_argument("--write", action="store_true", help="Rewrite only the table: 9 cells kept + Why GAP:operator + Supersedes -.")
    convert_mode.add_argument(
        "--drawer-specs", dest="drawer_specs", default=None, metavar="DIR",
        help="Write one drawer-apply spec per drawer with legacy items into DIR (never inside .sac/ or sac-context/docs/); needs --date.",
    )
    convert_mode.add_argument("--verify-against", dest="verify_against", default=None, metavar="REV", help="Compare table and drawers with REV (git show).")
    convert_mode.add_argument("--manifest", dest="manifest", default=None, metavar="REV", help="Print the sorted ID and <domain_id>:<ID> sets at REV as one JSON line.")
    convert_parser.add_argument("--date", default=None, metavar="AAAA-MM-DD", help="Date of the migrated items (--drawer-specs only).")
    convert_parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")

    split_parser = subparsers.add_parser(
        "split-domains",
        help=(
            "Migrate a monolith domains.md / SAC_domains.md to split-v1: compact manifest + "
            "domains/<domain_id>.md drawers."
        ),
    )
    split_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    split_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate round-trip and report sizes; write nothing.",
    )
    split_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing domain drawers (otherwise refuse).",
    )

    tag_diff_parser = subparsers.add_parser(
        "tag-diff",
        help="Inspect what a git range does to SAC comment tags (added/removed/changed/sentinel).",
    )
    tag_diff_parser.add_argument(
        "--range",
        dest="rng",
        default=os.environ.get("SAC_TAG_DIFF_RANGE", "").strip(),
        help="Git range: --cached or <base>..<head>.",
    )
    tag_diff_parser.add_argument(
        "--domain",
        default=os.environ.get("SAC_TAG_DIFF_DOMAIN", "").strip(),
        help="Optional domain_id filter.",
    )
    tag_diff_parser.add_argument(
        "--root",
        default=os.getcwd(),
        help="Project root (default: current working directory).",
    )
    tag_diff_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON payload (always JSON; accepted for CLI consistency).",
    )

    return parser


def _render_hop1(hop1: list[dict]) -> list[str]:
    lines: list[str] = []
    for entry in hop1:
        symbol = entry.get("symbol", "?")
        found = entry.get("found", False)
        if not found:
            resolved = entry.get("resolved")
            if resolved is True:
                lines.append(f"    ? {symbol} (untagged; resolves in repo)")
            elif resolved is False:
                lines.append(f"    ! {symbol} (unresolved: names nothing in repo)")
            else:  # entry from a payload that does not resolve targets
                lines.append(f"    ? {symbol} (untagged / not found)")
            continue
        match = entry.get("match", {})
        file_path = match.get("file", "?")
        line_no = match.get("line", 0)
        tag_type = match.get("tag_type", "?")
        constraint = match.get("constraint", "")
        lines.append(
            f"    -> {file_path}:{line_no} [{tag_type}] {symbol}"
        )
        if constraint:
            lines.append(f"       {constraint}")
    return lines


def _render_lookup(result: dict) -> str:
    lines: list[str] = []
    if not result.get("found"):
        lines.append("SAC: symbol not found.")
        lines.append(f"matches: {len(result.get('matches', []))}")
        lines.append(f"truncated: {result.get('truncated', False)}")
        lines.append(f"warnings: {len(result.get('warnings', []))}")
    else:
        lines.append("SAC context:")
        for match in result.get("matches", []):
            file_path = match.get("file", "?")
            line_no = match.get("line", 0)
            tag_type = match.get("tag_type", "?")
            symbol = match.get("symbol", "?")
            trigger = match.get("trigger", "?")
            constraint = match.get("constraint", "")
            verify = match.get("verify", [])
            hop1 = match.get("hop1", [])

            lines.append(
                f"\n{file_path}:{line_no} [{tag_type}/{trigger}] {symbol}"
            )
            if constraint:
                lines.append(f"  constraint: {constraint}")
            if verify:
                lines.append(f"  verify: {', '.join(verify)}")
            if hop1:
                lines.append("  hop1:")
                lines.extend(_render_hop1(hop1))

    incoming_ui = result.get("incoming_ui") or []
    if incoming_ui:
        lines.append("\nincoming_ui:")
        for ui in incoming_ui:
            screens = ",".join(ui.get("screen") or []) or "-"
            dom_label = ui.get("ui_domain")
            if isinstance(dom_label, list):
                dom_label = ",".join(dom_label)
            dom_txt = f" ui_domain={dom_label}" if dom_label else ""
            lines.append(
                f"  <- {ui.get('ui_file', '?')}:{ui.get('ui_line', 0)} "
                f"[{ui.get('trigger', '?')}/{ui.get('ui_symbol', '?')}] screen={screens}{dom_txt}"
            )

    warnings = result.get("warnings", [])
    if warnings:
        lines.append("\nwarnings:")
        for warning in warnings:
            lines.append(f"  - {warning}")

    if result.get("truncated"):
        lines.append("\nnote: hop1 expansion truncated (limit 10).")

    return "\n".join(lines)


def _render_context(payload: dict, *, root: str | None = None) -> str:
    """Render build_domain_context() payload as compact lossless text."""
    lines: list[str] = [
        (
            f"SAC context: {payload.get('domain_id', '?')} "
            f"[status={payload.get('payload_status', '?')} "
            f"directives={payload.get('directives_status', '?')} "
            f"tags={payload.get('selected_count', 0)} "
            f"files={payload.get('files_scanned', 0)}/{payload.get('files_listed', 0)}]"
        )
    ]

    if payload.get("intent"):
        lines.append(f"intent: {payload['intent']}")
    if payload.get("architecture_file"):
        lines.append(f"arch: {payload['architecture_file']}")
    for key in ("missing_files", "missing_anchors", "directives_not_active"):
        vals = payload.get(key) or []
        if vals:
            lines.append(f"{key}: {', '.join(str(v) for v in vals)}")
    if payload.get("known_gaps"):
        lines.append(f"known_gaps: {'; '.join(str(g) for g in payload['known_gaps'])}")
    if payload.get("truncated"):
        lines.append("truncated: hop1 expansion truncated (limit 10).")

    omitted = payload.get("omitted_constraints") or []
    if payload.get("payload_status") == "OVER_BUDGET" or omitted:
        lines.append(
            f"OVER_BUDGET: source_payload_bytes={payload.get('source_payload_bytes', '?')} "
            f"> max_payload_bytes={payload.get('max_payload_bytes', '?')} "
            f"(source={payload.get('max_payload_source', '?')}); "
            f"hop1_compact={str(bool(payload.get('hop1_compact'))).lower()}"
        )
        if payload.get("required_action"):
            lines.append(f"required_action: {payload['required_action']}")
        scan_cli = "sac-context/src/sac_scan.py" if (root and uses_embedded_layout(root)) else "src/sac_scan.py"
        lines.append(f"cli_fallback: python {scan_cli} lookup <symbol> --path <file> --root .")
        if omitted:
            lines.append("OMITTED_CONSTRAINTS:")
            for item in omitted:
                lines.append(
                    f"  - {item.get('file', '?')}:{item.get('line', 0)} "
                    f"[{item.get('tag_type', '?')}] {item.get('symbol', '?')}"
                )

    warnings = payload.get("warnings") or []
    if warnings:
        lines.append("warnings:")
        for w in warnings:
            lines.append(f"  - {w}")

    directives = payload.get("directives") or []
    if directives:
        lines.append("\nDIRECTIVES:")
        known_dir_keys = ("rule", "forbidden", "validation")
        handled_dir_keys = {"id", "scope", *known_dir_keys}
        for d in directives:
            did = d.get("id", "?")
            scope = d.get("scope")
            lines.append(f"[{did}] ({scope})" if scope else f"[{did}]")
            for k in known_dir_keys:
                val = d.get(k)
                if val:
                    lines.append(f"  {k}: {val}")
            for k, val in d.items():
                if k not in handled_dir_keys and val:
                    lines.append(f"  {k}: {val}")

    rules = payload.get("rules") or []
    if rules:
        lines.append("\nRULES:")
        for r in rules:
            if isinstance(r, dict):
                rid = r.get("id")
                rule_txt = r.get("rule", "")
                source = r.get("source")
                prefix = f"[{rid}] " if rid else ""
                suffix = f" (source: {source})" if source else ""
                lines.append(f"  - {prefix}{rule_txt}{suffix}")
                for k, val in r.items():
                    if k not in {"id", "rule", "source"} and val:
                        lines.append(f"    {k}: {val}")
            else:
                lines.append(f"  - {r}")

    constraints = payload.get("constraints") or []
    if constraints:
        lines.append("\nCONSTRAINTS:")
        by_file: dict[str, list[dict]] = {}
        for c in constraints:
            by_file.setdefault(str(c.get("file", "?")), []).append(c)
        for file_path, items in by_file.items():
            lines.append(f"@ {file_path}")
            for c in items:
                lines.append(
                    f"  L{c.get('line', 0)} [{c.get('tag_type', '?')}/{c.get('trigger', '?')}] "
                    f"{c.get('symbol', '?')}: {c.get('constraint', '')}"
                )
                if c.get("verify"):
                    lines.append(f"    verify: {', '.join(str(v) for v in c['verify'])}")
                if c.get("replacement"):
                    lines.append(f"    replacement: {c['replacement']}")

    in_domain_keys = {
        (c.get("file"), c.get("line"), c.get("symbol"))
        for c in constraints
    }
    cross_domain: list[dict] = []
    seen_cross: set[tuple] = set()
    compacted: list[dict] = []
    seen_compacted: set[tuple] = set()
    untagged: list[str] = []
    seen_untagged: set[str] = set()

    for c in constraints:
        for entry in c.get("hop1") or []:
            if entry.get("found"):
                if "match" in entry:
                    m = entry["match"] or {}
                    key = (m.get("file"), m.get("line"), m.get("symbol"))
                    if key not in in_domain_keys and key not in seen_cross:
                        seen_cross.add(key)
                        cross_domain.append(m)
                else:
                    key = (entry.get("file"), entry.get("line"), entry.get("symbol"))
                    if key not in in_domain_keys and key not in seen_compacted:
                        seen_compacted.add(key)
                        compacted.append(entry)
            else:
                sym = str(entry.get("symbol", "?"))
                if sym not in seen_untagged:
                    seen_untagged.add(sym)
                    untagged.append(sym)

    if cross_domain:
        lines.append("\nHOP1 (cross-domain):")
        for m in cross_domain:
            lines.append(
                f"  {m.get('file', '?')}:{m.get('line', 0)} "
                f"[{m.get('tag_type', '?')}/{m.get('trigger', '?')}] "
                f"{m.get('symbol', '?')}: {m.get('constraint', '')}"
            )
            if m.get("verify"):
                lines.append(f"    verify: {', '.join(str(v) for v in m['verify'])}")
            if m.get("replacement"):
                lines.append(f"    replacement: {m['replacement']}")

    if compacted:
        lines.append("\nHOP1 (compacted; lookup if touched):")
        for e in compacted:
            lines.append(f"  {e.get('file', '?')}:{e.get('line', 0)} {e.get('symbol', '?')}")

    if untagged:
        lines.append(f"HOP1 untagged: {', '.join(untagged)}")

    ui_routes = payload.get("ui_routes") or []
    if ui_routes:
        lines.append("\nUI_ROUTES:")
        for route in ui_routes:
            screens = ",".join(route.get("screen") or []) or "-"
            trigs = ",".join(route.get("triggers") or []) or "-"
            doms = ",".join(route.get("domain") or [])
            dom_txt = f" domain={doms}" if doms else ""
            lines.append(
                f"  {route.get('file', '?')}:{route.get('line', 0)} "
                f"[{route.get('trigger', '?')}/{route.get('symbol', '?')}] "
                f"screen={screens} -> triggers: {trigs}{dom_txt}"
            )

    return "\n".join(lines)


def _resolve_trim_cap(explicit: int | None) -> int | None:
    if explicit is not None:
        return explicit
    raw = os.environ.get("SAC_TRIM_WARNINGS", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _cmd_lookup(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2

    filepath = (args.filepath or "").strip() or None
    domain_id = (getattr(args, "domain_id", None) or "").strip() or None
    pre_onboard = bool(getattr(args, "pre_onboard", False))
    if pre_onboard and filepath is None:
        payload = filepath_required_error()
        print(json.dumps(payload, indent=1))
        return 1
    if filepath is None:
        allow = (os.environ.get("SAC_ALLOW_UNSCOPED") or "").strip() == "1"
        if not allow:
            payload = filepath_required_error()
            print(json.dumps(payload, indent=1))
            return 1
    elif pre_onboard:
        if domain_id is not None:
            payload = {
                "error": True,
                "code": "pre_onboard_domain_forbidden",
                "message": "--pre-onboard verifies an explicit path before domain membership; omit --domain.",
            }
            print(json.dumps(payload, indent=1))
            return 1
        root_abs = os.path.abspath(args.root)
        path_abs = os.path.abspath(
            filepath if os.path.isabs(filepath) else os.path.join(root_abs, filepath)
        )
        try:
            inside_root = os.path.commonpath([root_abs, path_abs]) == root_abs
        except ValueError:
            inside_root = False
        if not inside_root:
            payload = {
                "error": True,
                "code": "pre_onboard_path_outside_root",
                "message": "--pre-onboard path must remain inside --root.",
                "filepath": filepath,
            }
            print(json.dumps(payload, indent=1))
            return 1
    else:
        membership = filepath_membership_error(
            args.root, filepath, domain_id=domain_id
        )
        if membership is not None:
            print(json.dumps(membership, indent=1))
            return 1

    if pre_onboard:
        hop1_scope = [relativize_under_root(args.root, filepath)]
        scope_err = None
    else:
        hop1_scope, scope_err = resolve_hop1_scope_rels(
            args.root, filepath=filepath, domain_id=domain_id
        )
    if scope_err is not None:
        print(json.dumps(scope_err, indent=1))
        return 1

    result = lookup(
        symbol=args.symbol,
        root=args.root,
        filepath=filepath,
        trim_warnings_cap=_resolve_trim_cap(args.trim_warnings),
        hop1_scope_rels=hop1_scope,
    )

    if args.json:
        print(json.dumps(result, indent=1))
    else:
        print(_render_lookup(result))

    return 0


def _cmd_list_domains(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    if args.status:
        payload = _domains_status_payload(args.root, args.domain_id)
    else:
        payload = list_sac_domains_payload(args.root, domain_id=args.domain_id)
    print(json.dumps(payload, indent=1))
    return 1 if payload.get("error") else 0


def _domains_status_payload(root: str, domain_id: str | None) -> dict:
    """`context` status of every catalog domain (or one); error when any domain context errors."""
    if domain_id is None:
        catalog = list_sac_domains_payload(root)
        if catalog.get("error"):
            return catalog
        ids = [d["domain_id"] for d in catalog["domains"]]
    else:
        ids = [domain_id]
    rows: list[dict] = []
    for did in ids:
        ctx = build_domain_context(root, did)
        is_err = bool(ctx.get("error"))
        directive_layer_bytes = (
            None
            if is_err
            else len(
                json.dumps(
                    {"directives": ctx.get("directives") or [], "rules": ctx.get("rules") or []},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            )
        )
        total_payload_bytes = (
            None
            if is_err
            else len(json.dumps(ctx, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        )
        rows.append({
            "domain_id": did,
            "directives_status": ctx.get("directives_status"),
            "payload_status": ctx.get("payload_status"),
            "source_payload_bytes": ctx.get("source_payload_bytes"),
            "directive_layer_bytes": directive_layer_bytes,
            "total_payload_bytes": total_payload_bytes,
            "max_payload_bytes": ctx.get("max_payload_bytes"),
            "max_payload_source": ctx.get("max_payload_source"),
            "error_code": ctx.get("code") if is_err else None,
        })
    summary: dict[str, dict[str, int]] = {}
    for key in ("directives_status", "payload_status", "error_code"):
        counts: dict[str, int] = {}
        for row in rows:
            label = str(row[key])
            counts[label] = counts.get(label, 0) + 1
        summary[key] = dict(sorted(counts.items()))
    errors = sum(1 for row in rows if row["error_code"] is not None)
    payload: dict = {"mode": "status", "count": len(rows), "errors": errors, "summary": summary, "domains": rows}
    if errors:
        payload["error"] = True
        payload["code"] = "domain_status_errors"
    return payload


def _cmd_route(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    payload = route_payload(args.root, args.paths)
    print(json.dumps(payload, indent=1))
    return 1 if payload.get("error") else 0


def _cmd_discover(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    payload = discover_domain(args.root, args.domain_id)
    print(json.dumps(payload, indent=1))
    return 1 if payload.get("error") else 0


# SAC:ARCH: RULE - _cmd_context: MUST emit context payloads exactly as built by the engine.
def _cmd_context(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    payload = build_domain_context(args.root, args.domain_id, include_ui=bool(getattr(args, "include_ui", False)))
    if payload.get("error") or args.json:
        print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    else:
        print(_render_context(payload, root=args.root))
    return 1 if payload.get("error") else 0


def _render_locate_ui(result: dict) -> str:
    if result.get("error"):
        return f"locate-ui error [{result.get('code', 'error')}]: {result.get('message', '')}"
    matches = result.get("matches") or []
    if not matches:
        return f"locate-ui: no matches for {result.get('query')!r} (locale={result.get('locale_status', '?')})."
    lines: list[str] = []
    for card in matches:
        lines.append(f"- {card.get('symbol', '?')} @ {card.get('file', '?')}:{card.get('line', 0)}")
        detail_parts: list[str] = []
        sigs = card.get("matched_signals") or []
        if sigs:
            first = sigs[0]
            if first.get("text"):
                detail_parts.append(f'ui_text: "{first["text"]}" (key: {first.get("key", "?")})')
            else:
                detail_parts.append(f'{first.get("kind", "signal")}: "{first.get("value", "")}"')
        screens = card.get("screen") or []
        if screens:
            detail_parts.append(f"screen: {', '.join(screens)}")
        if detail_parts:
            lines.append("  " + " | ".join(detail_parts))
        route_parts: list[str] = []
        ui_dom = card.get("ui_domain")
        if isinstance(ui_dom, list):
            ui_dom = ",".join(ui_dom)
        if ui_dom:
            route_parts.append(f"ui_domain: {ui_dom}")
        trigs = card.get("triggers") or []
        tdoms = card.get("target_domains") or []
        trig_str = ", ".join(trigs)
        if trig_str:
            if tdoms:
                trig_str += f" (domain: {', '.join(tdoms)})"
            route_parts.append(f"triggers: {trig_str}")
        elif tdoms:
            route_parts.append(f"domain: {', '.join(tdoms)}")
        if route_parts:
            lines.append("  " + " -> ".join(route_parts))
    return "\n".join(lines)


def _cmd_locate_ui(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    if args.check:
        result = check_ui_map(args.root)
        if args.json:
            print(json.dumps(result, indent=1, ensure_ascii=False))
        else:
            status = "fresh" if result.get("ok") else result.get("reason", "error")
            print(f"ui map check: {status}\nmap_path: {result.get('map_path', ui_map_path(args.root))}")
        return 0 if result.get("ok") else 1
    result = query_ui_map(
        args.root,
        args.query or "",
        domain=args.domain,
        screen=args.screen,
        limit=args.limit,
    )
    if args.json:
        print(json.dumps(result, indent=1, ensure_ascii=False))
    else:
        print(_render_locate_ui(result))
    return 1 if result.get("error") else 0


def _cmd_capillarity(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    payload = assess_domain_capillarity(args.root, args.domain_id)
    print(json.dumps(payload, indent=1))
    if payload.get("error"):
        return 1
    return 0 if payload.get("quality_status") == "PASS" else 1


def _cmd_signals(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    try:
        lexicon = load_lexicon(args.root)
    except LexiconError as exc:
        print(json.dumps({"error": True, "code": "signals_lexicon_invalid", "reason": str(exc)}, indent=1))
        return 2
    if lexicon is None:
        print(json.dumps({
            "error": True,
            "code": "signals_lexicon_missing",
            "expected": os.path.relpath(lexicon_path(args.root), args.root).replace("\\", "/"),
        }, indent=1))
        return 2
    if args.domain_id:
        domain, error = resolve_domain(args.root, args.domain_id, mode="signals")
        if error:
            print(json.dumps(error, indent=1))
            return 1
        paths = [str(p) for p in (domain.get("files") or [])]
        scope = {"domain_id": domain.get("domain_id")}
    else:
        paths = [relativize_under_root(args.root, p) for p in args.paths]
        scope = {"paths": sorted(dict.fromkeys(p.replace("\\", "/") for p in paths))}
    report = {"scope": scope, **analyze_signals(args.root, paths, lexicon)}
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        print(render_signals_text(report))
    return 0


def _cmd_split_domains(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    try:
        manifest, drawers = plan_split(args.root)
    except DomainIndexError as exc:
        print(json.dumps(exc.payload, indent=1))
        return 1

    index_path = sac_domains_path(args.root)
    drawers_dir = os.path.join(os.path.dirname(index_path), "domains")
    drawers_rel = os.path.relpath(drawers_dir, args.root).replace("\\", "/")
    existing = (
        sorted(f for f in os.listdir(drawers_dir) if f.endswith(".md"))
        if os.path.isdir(drawers_dir)
        else []
    )
    if existing and not args.force and not args.dry_run:
        print(
            json.dumps(
                {
                    "error": True,
                    "code": "split_drawers_exist",
                    "message": f"{drawers_rel}/ already has drawers; rerun with --force to overwrite.",
                    "existing": existing,
                },
                indent=1,
            )
        )
        return 1

    report = {
        "mode": "split-domains",
        "dry_run": bool(args.dry_run),
        "domains": len(drawers),
        "manifest_bytes": len(manifest.encode("utf-8")),
        "drawer_bytes": {k: len(v.encode("utf-8")) for k, v in drawers.items()},
    }
    if not args.dry_run:
        os.makedirs(drawers_dir, exist_ok=True)
        for did, text in drawers.items():
            with open(os.path.join(drawers_dir, f"{did}.md"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        # Manifest last: a partial failure leaves the monolith index intact.
        with open(index_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(manifest)
    print(json.dumps(report, indent=1))
    return 0


# SAC:ARCH: RULE - _cmd_diff_check: MUST surface diff-check violations as a nonzero exit code.
def _cmd_diff_check(args: argparse.Namespace) -> int:
    if args.patch is None and args.base is None:
        print("error: diff-check requires --patch or --base", file=sys.stderr)
        return 2
    if args.patch is not None and args.base is not None:
        print("error: use --patch or --base, not both", file=sys.stderr)
        return 2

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
        return 2

    print(output)
    return exit_code


# SAC:ARCH: RULE - _cmd_validate: MUST propagate validate exit status unchanged to the CLI caller.
def _cmd_validate(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2

    baseline = None
    if args.baseline:
        try:
            baseline = load_baseline(args.baseline)
        except BaselineError as exc:
            print(json.dumps({"error": True, "code": "baseline_invalid", "message": str(exc)}, indent=1))
            return 2

    orphans, warnings = validate(root=args.root)
    violations = find_cross_domain_violations(root=args.root)
    quality_violations = [w for w in warnings if is_blocking(w)]
    summary = summary_by_code(warnings)
    delta = compare_baseline(warnings, baseline) if baseline is not None else None
    if args.save_baseline:
        with open(args.save_baseline, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(baseline_document(warnings), indent=1, sort_keys=True) + "\n")

    if args.json:
        report = {
            "orphans": [o.to_dict() for o in orphans],
            "warnings": warnings,
            "count": len(orphans),
            "cross_domain_violations": violations,
            "quality_violations": quality_violations,
            "summary_by_code": summary,
        }
        if delta is not None:
            report["baseline"] = delta
        if args.save_baseline:
            report["baseline_saved"] = {"path": args.save_baseline, "warnings": len(warnings)}
        print(json.dumps(report, indent=1))
    else:
        _render_validate_text(orphans, warnings, violations, quality_violations, summary, delta, args)

    if args.warning_only:
        return 0
    if not args.lenient and quality_violations:
        return 1
    return 1 if (orphans or violations) else 0


def _render_validate_text(orphans, warnings, violations, quality_violations, summary, delta, args) -> None:
    """Warnings first, then the closing blocks (blocking list right above the FAILED line)."""
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    print(render_orphans(orphans))
    if violations:
        print(render_cross_domain_violations(violations))
    if args.summary:
        print(f"summary ({len(warnings)} warnings):", file=sys.stderr)
        for code, count in summary.items():
            print(f"  {code}: {count}", file=sys.stderr)
    if delta is not None:
        for label in ("new", "resolved"):
            print(f"baseline {label} ({len(delta[label])}):", file=sys.stderr)
            for key in delta[label]:
                print(f"  {key}", file=sys.stderr)
    if args.save_baseline:
        print(f"baseline saved: {args.save_baseline} ({len(warnings)} warnings)", file=sys.stderr)
    if quality_violations:
        print(f"blocking ({len(quality_violations)}):", file=sys.stderr)
        for w in quality_violations:
            print(f"  {w}", file=sys.stderr)
        print(
            f"SAC validate FAILED: {len(quality_violations)} quality/contract violation(s) found (listed above).",
            file=sys.stderr,
        )


def _cmd_lint_tag(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    if args.line is not None:
        rows = [{"row": None, "op": "ADD", "file": None, "sig": args.sig, "new": args.line}]
    else:
        try:
            with open(args.table, "r", encoding="utf-8") as fh:
                rows = parse_tag_table(fh.read())
        except (OSError, ValueError) as exc:
            print(json.dumps({"error": True, "code": "lint_table_invalid", "message": str(exc)}, indent=1))
            return 2
    spec_domain = None
    if args.spec is not None:
        spec_domain, err = _load_lint_spec(args.spec, args.line is not None)
        if err is not None:
            print(json.dumps({"error": True, "code": "lint_spec_invalid", "message": err}, indent=1))
            return 2
    report = lint_tags(args.root, rows, spec_domain=spec_domain)
    print(json.dumps(report, indent=1))
    return 1 if report["status"] == "FAIL" else 0


def _load_lint_spec(path: str, with_line: bool) -> tuple[dict | None, str | None]:
    """The one drawer block of a spec file, or an error message."""
    if with_line:
        return None, "--spec needs --table (a --line row has no file to place in a domain)."
    try:
        with open(path, "r", encoding="utf-8") as fh:
            blocks = _parse_blocks(fh.read().replace("\r\n", "\n").splitlines())
    except OSError as exc:
        return None, str(exc)
    except DomainIndexError as exc:
        return None, exc.payload.get("message", str(exc))
    if len(blocks) != 1:
        return None, "spec must hold exactly one `## <domain_id>` block."
    return blocks[0], None


def _cmd_drawer_apply(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    expect, expect_err = parse_expect(args.expect)
    if expect_err is not None:
        print(json.dumps(expect_err, indent=1))
        return 2
    if args.meta is not None:
        if expect:
            print(json.dumps({"error": True, "code": "drawer_expect_invalid", "mode": "drawer-apply",
                              "message": "--expect checks drawers; --meta plans none (nothing would be checked)."},
                             indent=1))
            return 2
        payload = apply_plan(args.root, plan_meta(args.root, args.meta), write=args.write)
        print(json.dumps(payload, indent=1, ensure_ascii=False))
        return 1 if payload.get("error") else 0
    source = args.spec or args.directives_table or args.field_table
    try:
        with open(source, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        print(json.dumps({"error": True, "code": "drawer_input_unreadable", "message": str(exc)}, indent=1))
        return 2
    if args.spec:
        plan = plan_spec(args.root, text)
    elif args.directives_table:
        plan = plan_directives_table(args.root, text)
    else:
        plan = plan_field_table(args.root, text)
    payload = apply_plan(args.root, plan, write=args.write, expect=expect)
    print(json.dumps(payload, indent=1, ensure_ascii=False))
    return 1 if payload.get("error") else 0


def _cmd_gate(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    root, did = args.root, args.domain_id
    gates: list[dict] = []

    orphans, warnings = validate(root=root)
    violations = find_cross_domain_violations(root=root)
    codes = [f"orphan {o.file}:{o.line} {o.symbol}" for o in orphans]
    codes += [str(v) for v in violations] + [w for w in warnings if is_blocking(w)]
    gates.append({"gate": "validate", "status": "FAIL" if codes else "PASS", "codes": codes})

    for name, payload in (("discover", discover_domain(root, did)), ("context", build_domain_context(root, did))):
        if payload.get("error"):
            gates.append({"gate": name, "status": "FAIL", "codes": [payload.get("code")]})
            continue
        entry = {"gate": name, "status": "FAIL" if payload.get("warnings") else "PASS", "codes": payload.get("warnings") or []}
        if payload.get("payload_warn"):
            entry["payload_warn"] = payload["payload_warn"]
        gates.append(entry)

    cap = assess_domain_capillarity(root, did)
    if cap.get("error"):
        gates.append({"gate": "capillarity", "status": "FAIL", "codes": [cap.get("code")]})
    elif cap.get("status") != "UNRATED":  # UNRATED = no coverage_claims declared
        ok = cap.get("quality_status") == "PASS"
        gates.append({"gate": "capillarity", "status": "PASS" if ok else "FAIL",
                      "codes": [] if ok else [f"status={cap.get('status')} fitness={cap.get('fitness_status')}"]})

    status = "FAIL" if any(g["status"] == "FAIL" for g in gates) else "PASS"
    print(json.dumps({"mode": "gate", "domain_id": did, "status": status, "gates": gates}, indent=1))
    return 0 if status == "PASS" else 1


def _cmd_audit_refs(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    keys = [k for k in args.key if k.strip()]
    if len(keys) != len(args.key):
        print(json.dumps({"error": True, "code": "audit_refs_empty_key", "message": "--key must not be empty."}, indent=1))
        return 2
    report = audit_refs(args.root, keys, args.history, args.excepted)
    print(json.dumps(report, indent=1, ensure_ascii=False) if args.json else render_audit_refs(report))
    return 1 if report["live"] else 0


def _cmd_rename(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    old = (args.old or "").strip()
    new = (args.new or "").strip()
    if not old or not new or old == new:
        print("error: --old and --new must be non-empty and different.", file=sys.stderr)
        return 2
    filepath = (args.filepath or "").strip() or None
    report = rename_symbol(args.root, old, new, filepath=filepath, write=bool(args.write))
    print(json.dumps(report, indent=1, ensure_ascii=False) if args.json else render_rename(report))
    return 1 if report.get("error") else 0


def _cmd_directives_lint(args: argparse.Namespace) -> int:
    """`[X] <code> <ID> <detail>` / `[GAP] <ID> <reason>` lines, then RESULT PASS | GAPS n=<k> | FAIL."""
    if not os.path.isdir(args.root):
        return _render_directives_lint([("READ", "-", f"root is not a directory: {args.root}")], [], None)
    try:
        table_text = read_table_text(args.root)
        domains = parse_sac_domains(args.root)
        current = lint_model(table_text, domains)
        base_note = None
        errors = list(current["errors"])
        if args.base is not None:
            base_table, base_domains = read_base_sources(args.root, args.base)
            base_errors, base_adopted = compare_with_base(
                current, table_text is not None, lint_model(base_table, base_domains)
            )
            errors.extend(base_errors)
            base_note = None if base_adopted else "BASE not_adopted"
    except ModelReadError as exc:
        return _render_directives_lint([(exc.code, "-", str(exc))], [], None)
    except UnicodeDecodeError as exc:
        return _render_directives_lint([("READ", "-", f"domain index or drawer is not UTF-8: {exc}")], [], None)
    except DomainIndexError as exc:
        return _render_directives_lint([(exc.payload["code"], "-", str(exc))], [], None)
    return _render_directives_lint(errors, current["gaps"], base_note)


def _cmd_directives_select(args: argparse.Namespace) -> int:
    """`- <ID> (<level>) | Rule: … | Forbidden: … | Validation: …`, NOT_ACTIVE, UNROUTED, [X], [GAP], RESULT."""
    out = {"status": None, "selection": [], "not_active": [], "unrouted": [], "errors": [], "gaps": []}
    if not os.path.isdir(args.root):
        out["errors"].append(("READ", "-", f"root is not a directory: {args.root}"))
        return _render_directives_select(out, args.json)
    try:
        _directives_select(args, out)
    except ModelReadError as exc:
        out["errors"].append((exc.code, "-", str(exc)))
    except DeltaError as exc:
        out["errors"].append((exc.code, exc.ident, str(exc)))
    except UnicodeDecodeError as exc:
        out["errors"].append(("READ", "-", f"domain index or drawer is not UTF-8: {exc}"))
    except DomainIndexError as exc:
        out["errors"].append((exc.payload["code"], "-", str(exc)))
    return _render_directives_select(out, args.json)


def _directives_select(args: argparse.Namespace, out: dict) -> None:
    table_text = read_table_text(args.root)
    if table_text is None:
        out["status"] = "absent"
    elif not lint_model(table_text, [])["adopted"]:
        out["status"] = "not_adopted"
    selected: set[str] = set()
    if args.paths is not None:
        routed = route_payload(args.root, args.paths)
        if routed.get("error"):
            out["errors"].append((routed["code"], "-", routed["message"]))
            return
        for rel, ids in routed["routes"].items():
            if not ids:
                out["unrouted"].append(rel)
            selected.update(ids)
    if out["status"] is not None:
        return
    domains = parse_sac_domains(args.root)
    known = {str(d.get("domain_id")) for d in domains}
    for did in args.domains or []:
        if did in known:
            selected.add(did)
        else:
            out["errors"].append(("UNKNOWN_DOMAIN", did, "not in list-domains"))
    extra_gaps: dict[str, str] = {}
    if args.overlay is not None:
        table_text, domains, extra_gaps, delta_errors = _overlay(args.root, args.overlay, table_text, domains)
        out["errors"].extend(delta_errors)
    picked = select_directives(table_text, domains, sorted(selected), extra_gaps)
    for key in ("selection", "not_active", "errors", "gaps"):
        out[key].extend(picked[key])


def _overlay(root: str, design: str, table_text: str, domains: list[dict]) -> tuple[str, list[dict], dict, list]:
    try:
        with open(design, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise ModelReadError("READ", f"{design}: {exc}") from exc
    design_abs = os.path.abspath(design)
    feature_dir = os.path.dirname(relativize_under_root(os.path.abspath(root), design_abs)).replace(os.sep, "/")
    delta = parse_delta(text)
    out_table, out_domains, extra, errors = table_text, domains, {}, []
    for change in delta:
        source = f"{feature_dir}/design.md §Directive delta; {change['approved']}"
        out_table, out_domains, gaps, errs = apply_delta(out_table, out_domains, [change], source, date.today().isoformat())
        extra.update(gaps)
        errors.extend(errs)
    return out_table, out_domains, extra, errors


def _render_directives_select(out: dict, as_json: bool) -> int:
    result = "FAIL" if out["errors"] else ("GAPS" if out["gaps"] else "PASS")
    if as_json:
        print(json.dumps({
            "directives_status": out["status"] or "adopted",
            "selection": out["selection"],
            "not_active": out["not_active"],
            "unrouted": out["unrouted"],
            "errors": [{"code": c, "id": i, "detail": d} for c, i, d in out["errors"]],
            "gaps": [{"id": i, "reason": r} for i, r in out["gaps"]],
            "result": result,
        }, ensure_ascii=False, indent=1))
        return 0 if result == "PASS" else 1
    if out["status"] is not None:
        print(f"DIRECTIVES {out['status']}")
    for item in out["selection"]:
        print(f"- {item['id']} ({item['level']}) | Rule: {item['rule']} | Forbidden: {item['forbidden']} | Validation: {item['validation']}")
    for ident in out["not_active"]:
        print(f"- NOT_ACTIVE {ident}")
    for rel in out["unrouted"]:
        print(f"- UNROUTED {rel}")
    for code, ident, detail in out["errors"]:
        print(f"[X] {code} {ident} {detail}".rstrip())
    for ident, reason in out["gaps"]:
        print(f"[GAP] {ident} {reason}")
    print(f"RESULT {result}" + (f" n={len(out['gaps'])}" if result == "GAPS" else ""))
    return 0 if result == "PASS" else 1


def _cmd_directives_convert(args: argparse.Namespace) -> int:
    """Mode lines then RESULT PASS; `[X] <code> <detail>` per failure line then RESULT FAIL (exit 1)."""
    try:
        if not os.path.isdir(args.root):
            raise ConvertError("READ", f"root is not a directory: {args.root}")
        if (args.date is not None) != (args.drawer_specs is not None):
            raise ConvertError("ARG", "--date goes with --drawer-specs and only with it")
        if args.manifest is not None:
            print(directives_manifest(args.root, args.manifest))
            return 0
        if args.write:
            lines = convert_table(args.root)
        elif args.drawer_specs is not None:
            lines = write_drawer_specs(args.root, args.drawer_specs, args.date)
        else:
            lines = verify_against(args.root, args.verify_against)
    except ConvertError as exc:
        return _render_convert_failure(exc.code, str(exc))
    except ModelReadError as exc:
        return _render_convert_failure(exc.code, str(exc))
    except UnicodeDecodeError as exc:
        return _render_convert_failure("READ", f"domain index or drawer is not UTF-8: {exc}")
    except DomainIndexError as exc:
        return _render_convert_failure(exc.payload["code"], str(exc))
    for line in lines:
        print(line)
    print("RESULT PASS")
    return 0


def _render_convert_failure(code: str, detail: str) -> int:
    for line in detail.splitlines() or [""]:
        print(f"[X] {code} {line}".rstrip())
    print("RESULT FAIL")
    return 1


def _render_directives_lint(errors: list[tuple[str, str, str]], gaps: list[tuple[str, str]], base_note: str | None) -> int:
    if base_note:
        print(base_note)
    for code, ident, detail in errors:
        print(f"[X] {code} {ident} {detail}".rstrip())
    for ident, reason in gaps:
        print(f"[GAP] {ident} {reason}")
    if errors:
        print("RESULT FAIL")
        return 1
    if gaps:
        print(f"RESULT GAPS n={len(gaps)}")
        return 1
    print("RESULT PASS")
    return 0


def _cmd_repo_map(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2

    if args.query is not None:
        result = query_repo_map(args.root, args.query, limit=args.limit)
        print(json.dumps(result, indent=1))
        return 1 if result.get("error") else 0

    if args.unrouted:
        result = unrouted_imports(args.root)
        print(json.dumps(result, indent=1))
        return 1 if result.get("error") else 0

    if args.check:
        result = check_repo_map(args.root)
        if args.json:
            print(json.dumps(result, indent=1))
        else:
            print(f"repo map check: {'fresh' if result['ok'] else result['reason']}\nmap_path: {result['map_path']}")
        return 0 if result["ok"] else 1

    summary = write_repo_map(args.root)
    if args.json:
        print(json.dumps(summary, indent=1))
    else:
        print(f"repo map written: {summary.get('map_path', repo_map_path(args.root))}\nfile_count: {summary['file_count']}")
    return 0


def _cmd_tag_diff(args: argparse.Namespace) -> int:
    if not os.path.isdir(args.root):
        print(f"error: root is not a directory: {args.root}", file=sys.stderr)
        return 2
    rng = (args.rng or "").strip()
    if not rng:
        print("error: set --range (or SAC_TAG_DIFF_RANGE) to --cached or <base>..<head>", file=sys.stderr)
        return 2
    try:
        report = diff_tag_range(rng, (args.domain or "").strip(), root=args.root)
    except (RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return int(report.get("exit", 0))


def main(argv: list[str] | None = None) -> int:
    # Windows text stdout would emit \r\n (T18) or cp1252-fail on UTF-8 symbols/accents.
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # argparse exits with 2 on usage errors; stderr is already written.
        return exc.code if isinstance(exc.code, int) else 2

    if args.command == "lookup":
        return _cmd_lookup(args)
    if args.command == "diff-check":
        return _cmd_diff_check(args)
    if args.command == "validate":
        return _cmd_validate(args)
    if args.command == "repo-map":
        return _cmd_repo_map(args)
    if args.command == "locate-ui":
        return _cmd_locate_ui(args)
    if args.command == "list-domains":
        return _cmd_list_domains(args)
    if args.command == "route":
        return _cmd_route(args)
    if args.command == "discover":
        return _cmd_discover(args)
    if args.command == "context":
        return _cmd_context(args)
    if args.command == "capillarity":
        return _cmd_capillarity(args)
    if args.command == "split-domains":
        return _cmd_split_domains(args)
    if args.command == "signals":
        return _cmd_signals(args)
    if args.command == "lint-tag":
        return _cmd_lint_tag(args)
    if args.command == "drawer-apply":
        return _cmd_drawer_apply(args)
    if args.command == "gate":
        return _cmd_gate(args)
    if args.command == "audit-refs":
        return _cmd_audit_refs(args)
    if args.command == "rename":
        return _cmd_rename(args)
    if args.command == "tag-diff":
        return _cmd_tag_diff(args)
    if args.command == "directives-lint":
        return _cmd_directives_lint(args)
    if args.command == "directives-select":
        return _cmd_directives_select(args)
    if args.command == "directives-convert":
        return _cmd_directives_convert(args)

    print(f"error: unknown command: {args.command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
