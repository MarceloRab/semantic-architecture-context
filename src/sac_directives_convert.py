"""directives-convert: migrate a 9-column SAC directive table and legacy drawer items to v5.1. Stdlib-only.

Four exclusive modes (MUST-14..MUST-17):
  --write                      rewrite only the table of .context/DIRECTIVES.md: header and separator gain
                               Why/Supersedes, each row keeps its 9 cells byte for byte + GAP:operator + -
  --drawer-specs DIR --date D  one drawer-apply spec per drawer with legacy items, written to DIR only
  --verify-against REV         prove the working tree against REV (git show): table and drawer sets
  --manifest REV               one JSON line with the sorted ID and <domain_id>:<ID> sets at REV

Drawers change only through `drawer-apply --spec`; the directives map is never read or written; no cell
or item text is ever executed. Every failure is `[X] <code> <detail>` + `RESULT FAIL` (exit 1).
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from sac_directives import (
    DIRECTIVES_REL,
    GAP_MARK,
    ITEM_FIELDS,
    LEGACY_FIELDS,
    MODEL_COLUMNS,
    _cells,
    _join_cells,
    read_base_sources,
)
from sac_domains import (
    _FIELD_RE,
    _FILE_ITEM_RE,
    _HEADER_RE,
    DomainIndexError,
    _parse_blocks,
    _parse_manifest_text,
    is_split_index,
    parse_sac_domains,
    sac_domains_index_rel_posix,
)

BASE_COLUMNS = MODEL_COLUMNS[:9]
NEW_COLUMNS = ("Why", "Supersedes")
SPEC_FORBIDDEN_REL = ".sac/domains"
SPEC_FORBIDDEN_RELS = (".sac/domains", "sac-context/docs")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EOL_RE = re.compile(r"(\r\n|\n|\r)$")


class ConvertError(Exception):
    """A refusal or read failure; rendered as `[X] <code> <detail>` (detail may hold several lines)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


# --- API: one function per mode, each returns the output lines (raises ConvertError) ----


def convert_table(root: str) -> list[str]:
    """MUST-14: every refusal runs before the write; only the table lines change."""
    raw = _read_bytes(root, DIRECTIVES_REL)
    if raw is None:
        raise ConvertError("READ", f"{DIRECTIVES_REL} absent")
    new_text, rows = convert_table_text(_decode(raw, DIRECTIVES_REL))
    _write_path(os.path.join(root, DIRECTIVES_REL), new_text.encode("utf-8"))
    return [f"CONVERTED {DIRECTIVES_REL} rows={rows}"]


def write_drawer_specs(root: str, out_dir: str, date: str) -> list[str]:
    """MUST-15: one spec per drawer holding legacy items, written only under out_dir."""
    if not _DATE_RE.match(date):
        raise ConvertError("ARG", f"--date {date!r}: use AAAA-MM-DD")
    target = os.path.abspath(out_dir)
    for rel_forbidden in SPEC_FORBIDDEN_RELS:
        forbidden = os.path.normcase(os.path.abspath(os.path.join(root, rel_forbidden)))
        if os.path.normcase(target) == forbidden or os.path.normcase(target).startswith(forbidden + os.sep):
            raise ConvertError("SPEC_DIR", f"{out_dir} is under {rel_forbidden}")
    specs: list[tuple[str, str, bytes, int]] = []
    for domain_id, rel in _drawers(root):
        raw = _read_bytes(root, rel)
        if raw is None:
            raise ConvertError("READ", f"drawer {rel} absent for domain_id={domain_id}")
        spec, count = drawer_spec_text(_decode(raw, rel), domain_id, date)
        if count:
            specs.append((domain_id, os.path.join(target, f"{domain_id}.md"), spec.encode("utf-8"), count))
    if not specs:
        raise ConvertError("EMPTY_SET", "no drawer has legacy items")
    existing = [path for _did, path, _data, _count in specs if os.path.exists(path)]
    if existing:
        raise ConvertError("SPEC_EXISTS", ", ".join(existing))
    try:
        os.makedirs(target, exist_ok=True)
    except OSError as exc:
        raise ConvertError("WRITE", f"{target}: {exc}") from exc
    lines = []
    for domain_id, path, data, count in specs:
        _write_path(path, data)
        lines.append(f"SPEC {domain_id} items={count} {path}")
    lines.append(f"SPECS {len(specs)} ITEMS {sum(s[3] for s in specs)}")
    return lines


def verify_against(root: str, rev: str) -> list[str]:
    """MUST-16: working-tree table and drawers against REV; every divergence is listed."""
    base_text, base_domains = read_base_sources(root, rev)
    base_rows = _base_rows(base_text)
    base_items = _drawer_items(base_domains)
    if not base_rows and not base_items:
        raise ConvertError("EMPTY_SET", f"no table ID and no drawer item at {rev}")
    current_raw = _read_bytes(root, DIRECTIVES_REL)
    if current_raw is None and base_rows:
        raise ConvertError("VERIFY_MISMATCH", f"- table ({DIRECTIVES_REL} absent)")
    current_rows = {} if current_raw is None else _table_rows(_decode(current_raw, DIRECTIVES_REL), MODEL_COLUMNS, "current")
    mismatches = table_mismatches(base_rows, current_rows) + drawer_mismatches(
        base_items, _drawer_items(parse_sac_domains(root))
    )
    if mismatches:
        raise ConvertError("VERIFY_MISMATCH", "\n".join(mismatches))
    ids_count = (
        sum(1 for cells in base_rows.values() if cells[1] != "retired")
        if any(len(cells) == len(MODEL_COLUMNS) for cells in base_rows.values())
        else len(base_rows)
    )
    return [f"IDS {ids_count}", f"RULES {len(base_items)}"]


def manifest(root: str, rev: str) -> str:
    """MUST-17: one sorted JSON line read from REV."""
    base_text, base_domains = read_base_sources(root, rev)
    ids = sorted(_any_table_ids(base_text))
    rules = sorted(f"{did}:{iid}" for did, iid in _drawer_items(base_domains))
    return json.dumps({"sets": {"ids": ids, "rules": rules}, "derived": ["domain_payloads"]},
                      ensure_ascii=False, separators=(",", ":"))


# --- domain: pure text transforms and comparisons ------------------------------------


def convert_table_text(text: str) -> tuple[str, int]:
    """(new text, row count); only header, separator and row lines change, each keeping its EOL."""
    lines = text.splitlines(keepends=True)
    header_at = _header_index(lines)
    if header_at is None:
        raise ConvertError("TABLE_INVALID", f"{DIRECTIVES_REL} has no '| ID |' header")
    columns = tuple(_cells(_body(lines[header_at])))
    if any(c in columns for c in NEW_COLUMNS):
        raise ConvertError("ALREADY_ADOPTED", "header already has " + "/".join(c for c in NEW_COLUMNS if c in columns))
    if columns != BASE_COLUMNS:
        raise ConvertError("BASE_HEADER", "header=" + " | ".join(columns))
    sep_at = header_at + 1
    if sep_at >= len(lines) or not _is_separator(_body(lines[sep_at]), len(BASE_COLUMNS)):
        raise ConvertError("TABLE_INVALID", "line after the header is not a 9-column separator")
    end = sep_at + 1
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    if end == sep_at + 1:
        raise ConvertError("EMPTY_SET", f"{DIRECTIVES_REL} table has no rows")
    seen: set[str] = set()
    for number in range(sep_at + 1, end):
        body = _body(lines[number])
        cells = _cells(body)
        if len(cells) != len(BASE_COLUMNS) or not body.rstrip().endswith("|"):
            raise ConvertError("TABLE_INVALID", f"line {number + 1}: {len(cells)} cells, expected {len(BASE_COLUMNS)}")
        if cells[0] in seen:
            raise ConvertError("TABLE_INVALID", f"line {number + 1}: duplicate ID {cells[0]}")
        seen.add(cells[0])
    out = list(lines)
    out[header_at] = _extend(lines[header_at], " Why | Supersedes |")
    out[sep_at] = _extend(lines[sep_at], " --- | --- |")
    for number in range(sep_at + 1, end):
        out[number] = _extend(lines[number], f" {GAP_MARK} | - |")
    return "".join(out), end - sep_at - 1


def drawer_spec_text(text: str, domain_id: str, date: str) -> tuple[str, int]:
    """(spec text, legacy items converted): the drawer byte for byte except each legacy rules item."""
    lines = text.splitlines(keepends=True)
    out = list(lines)
    count = 0
    in_rules = False
    for number, line in enumerate(lines):
        body = _body(line)
        if _HEADER_RE.match(body):
            in_rules = False
            continue
        field = _FIELD_RE.match(body)
        if field:
            in_rules = field.group(1) == "rules" and not field.group(2).strip()
            if field.group(1) == "rules" and field.group(2).strip():
                out[number], hit = _convert_item(line, field.start(2), date)
                count += hit
            continue
        if in_rules:
            item = _FILE_ITEM_RE.match(body)
            if item:
                out[number], hit = _convert_item(line, item.start(1), date)
                count += hit
            elif not body.startswith("  - "):
                in_rules = False
    spec = "".join(out)
    _check_spec(text, spec, domain_id, count)
    return spec, count


def table_mismatches(base: dict[str, list[str]], current: dict[str, list[str]]) -> list[str]:
    """IDs of REV present with 9 equal cells, Why GAP:operator, Supersedes - (or 11 equal cells when REV is v5.1); new IDs only retired."""
    out: list[str] = []
    for iid, cells in base.items():
        now = current.get(iid)
        if now is None:
            out.append(f"{iid} ID")
            continue
        if len(cells) == len(MODEL_COLUMNS):
            out += [f"{iid} {name}" for k, name in enumerate(MODEL_COLUMNS) if now[k] != cells[k]]
        else:
            out += [f"{iid} {name}" for k, name in enumerate(BASE_COLUMNS) if now[k] != cells[k]]
            if now[9] != GAP_MARK:
                out.append(f"{iid} Why")
            if now[10] != "-":
                out.append(f"{iid} Supersedes")
    out += [f"{iid} Status" for iid, now in current.items() if iid not in base and now[1] != "retired"]
    return out


def drawer_mismatches(base: dict[tuple[str, str], str], current: dict[tuple[str, str], str]) -> list[str]:
    """(domain_id, ID) sets equal; a migrated legacy item keeps Rule and Source and is active."""
    out = [f"{iid} domain_id={did}" for did, iid in sorted(set(base) ^ set(current))]
    for key in sorted(set(base) & set(current)):
        old, new = _cells(base[key]), _cells(current[key])
        if len(old) == len(LEGACY_FIELDS) and len(new) == len(ITEM_FIELDS):
            fields = dict(zip(ITEM_FIELDS, new))
            out += [f"{key[1]} {name}" for name, k in (("Rule", 1), ("Source", 2)) if fields[name] != old[k]]
            if fields["Status"] != "active":
                out.append(f"{key[1]} Status")
        elif old != new:
            out.append(f"{key[1]} item")
    return out


# --- helpers -------------------------------------------------------------------------


def _convert_item(line: str, start: int, date: str) -> tuple[str, int]:
    """Legacy `ID | regra | source` at body[start:] -> 9-field item; other items unchanged."""
    body = _body(line)
    value = body[start:].rstrip()
    cells = _cells(value)
    if len(cells) != len(LEGACY_FIELDS):
        return line, 0
    rule_id, rule, source = cells
    new = _join_cells([rule_id, "active", date, rule, GAP_MARK, GAP_MARK, source, GAP_MARK, "-"])
    return body[:start] + new + body[start + len(value):] + line[len(body):], 1


def _check_spec(drawer: str, spec: str, domain_id: str, count: int) -> None:
    """The spec parses as the drawer's single block with the same items, one legacy item converted per hit."""
    try:
        old_blocks = _parse_blocks(drawer.splitlines())
        new_blocks = _parse_blocks(spec.splitlines())
    except DomainIndexError as exc:
        raise ConvertError("DRAWER_INVALID", f"{domain_id}: {exc}") from exc
    if len(old_blocks) != 1 or len(new_blocks) != 1 or new_blocks[0].get("domain_id") != domain_id:
        raise ConvertError("DRAWER_INVALID", f"{domain_id}: drawer must hold exactly one '## {domain_id}' block")
    old_rules, new_rules = old_blocks[0]["rules_raw"], new_blocks[0]["rules_raw"]
    legacy = sum(1 for r in old_rules if len(_cells(r)) == len(LEGACY_FIELDS))
    if [_cells(r)[0] for r in old_rules] != [_cells(r)[0] for r in new_rules] or legacy != count:
        raise ConvertError("DRAWER_INVALID", f"{domain_id}: rules items not converted one to one")


def _base_rows(text: str | None) -> dict[str, list[str]]:
    if text is None:
        return {}
    lines = text.splitlines()
    header_at = _header_index(lines)
    if header_at is None:
        raise ConvertError("TABLE_INVALID", "base table has no '| ID |' header")
    columns = tuple(_cells(lines[header_at]))
    if columns not in (BASE_COLUMNS, MODEL_COLUMNS):
        raise ConvertError("BASE_HEADER", "base header=" + " | ".join(columns))
    return _table_rows(text, columns, "base")


def _table_rows(text: str, columns: tuple[str, ...], label: str) -> dict[str, list[str]]:
    lines = text.splitlines()
    header_at = _header_index(lines)
    if header_at is None or tuple(_cells(lines[header_at])) != columns:
        raise ConvertError("TABLE_INVALID", f"{label} header is not the {len(columns)}-column table")
    rows: dict[str, list[str]] = {}
    for line in lines[header_at + 2:]:
        if not line.startswith("|"):
            break
        cells = _cells(line)
        if len(cells) != len(columns) or cells[0] in rows:
            raise ConvertError("TABLE_INVALID", f"{label} row {cells[0] or '-'}: cells={len(cells)} or duplicate ID")
        rows[cells[0]] = cells
    return rows


def _any_table_ids(text: str | None) -> list[str]:
    if text is None:
        return []
    lines = text.splitlines()
    header_at = _header_index(lines)
    if header_at is None:
        raise ConvertError("TABLE_INVALID", "table has no '| ID |' header")
    return list(_table_rows(text, tuple(_cells(lines[header_at])), "manifest"))


def _drawer_items(domains: list[dict[str, Any]]) -> dict[tuple[str, str], str]:
    items: dict[tuple[str, str], str] = {}
    for domain in domains:
        did = str(domain.get("domain_id"))
        for raw in domain.get("rules_raw") or []:
            key = (did, _cells(raw)[0])
            if key in items:
                raise ConvertError("DRAWER_INVALID", f"duplicate item {key[1]} in domain_id={did}")
            items[key] = raw
    return items


def _header_index(lines: list[str]) -> int | None:
    return next((i for i, line in enumerate(lines) if _cells(_body(line))[:1] == ["ID"]), None)


def _is_separator(body: str, width: int) -> bool:
    cells = _cells(body)
    return len(cells) == width and all(c and set(c) <= set("-: ") for c in cells)


def _extend(line: str, suffix: str) -> str:
    """Append suffix after the closing pipe, keeping the line's EOL."""
    body = _body(line)
    return body.rstrip() + suffix + line[len(body):]


def _body(line: str) -> str:
    return _EOL_RE.sub("", line)


def _drawers(root: str) -> list[tuple[str, str]]:
    if not is_split_index(root):
        raise ConvertError("SPLIT_REQUIRED", "drawer specs need a split-v1 index; run split-domains first")
    rel = sac_domains_index_rel_posix(root)
    raw = _read_bytes(root, rel)
    if raw is None:
        raise ConvertError("READ", f"{rel} absent")
    try:
        _template, cards = _parse_manifest_text(_decode(raw, rel).replace("\r\n", "\n"), index_rel=rel)
    except DomainIndexError as exc:
        raise ConvertError(exc.payload["code"], str(exc)) from exc
    return [(c["domain_id"], c["sac_drawer"]) for c in cards]


# --- infrastructure: bytes in and out -------------------------------------------------


def _decode(raw: bytes, rel: str) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConvertError("READ", f"{rel}: not UTF-8 ({exc})") from exc


def _read_bytes(root: str, rel: str) -> bytes | None:
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError as exc:
        raise ConvertError("READ", f"{rel}: {exc}") from exc


def _write_path(path: str, data: bytes) -> None:
    try:
        with open(path, "wb") as fh:
            fh.write(data)
    except OSError as exc:
        raise ConvertError("WRITE", f"{path}: {exc}") from exc
