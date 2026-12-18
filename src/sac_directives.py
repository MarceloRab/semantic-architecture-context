"""Directive layer of a SAC domain. Stdlib-only.

Reading set for one domain = `Scope=global` rows of `.context/DIRECTIVES.md`
+ the rows the drawer lists in `directives:` + the drawer's own `rules:`.
Each text lives once: directive rows only in DIRECTIVES.md (SSOT), local
rules only in their drawer, global definitions only in SAC_architecture.md.

Adoption is explicit: a `Scope` column in DIRECTIVES.md or any drawer with
`directives:`/`rules:`. Without either the layer reports `not_adopted`.
"""

from __future__ import annotations

import os
import re
import subprocess
from typing import Any

DIRECTIVES_REL = ".context/DIRECTIVES.md"
ARCHITECTURE_RELS = (
    ".sac/architecture.md",
    "docs/SAC_architecture.md",
    "sac-context/docs/SAC_architecture.md",
)
ARCHITECTURE_REL = ARCHITECTURE_RELS[0]
SCOPES = ("global", "shared")

_REQUIRED_COLUMNS = ("ID", "Status", "Rule", "Forbidden", "Validation")
_RULE_ID_RE = re.compile(r"^[A-Z][A-Z0-9_-]{2,63}$")
_ESCAPED_PIPE = "\x00"


class DirectivesTableError(Exception):
    """DIRECTIVES.md exists but its table cannot be read deterministically."""


def _cells(line: str) -> list[str]:
    body = line.strip().replace("\\|", _ESCAPED_PIPE).strip("|")
    return [c.strip().replace(_ESCAPED_PIPE, "|") for c in body.split("|")]


# SAC:ARCH: RULE - parse_directives_table: MUST parse only the closed directives table grammar and reject unknown shapes.
def parse_directives_table(text: str) -> dict[str, Any]:
    """{'has_scope': bool, 'rows': {ID: {column: value}}}; raises on a broken table.

    Without a `| ID |` header carrying `Scope` the file is not a SAC directive
    table: `has_scope=False`, no rows. Adoption by drawer then fails closed with
    DIRECTIVES_SCOPE_COLUMN_MISSING.
    """
    lines = text.splitlines()
    header_at = next(
        (i for i, line in enumerate(lines) if _cells(line)[:1] == ["ID"]), None
    )
    if header_at is None or "Scope" not in _cells(lines[header_at]):
        return {"has_scope": False, "rows": {}}
    columns = _cells(lines[header_at])
    missing = [c for c in _REQUIRED_COLUMNS if c not in columns]
    if missing:
        raise DirectivesTableError(f"missing column(s): {', '.join(missing)}")
    rows: dict[str, dict[str, str]] = {}
    for line in lines[header_at + 2 :]:
        if not line.startswith("|"):
            break
        cells = _cells(line)
        if len(cells) != len(columns):
            raise DirectivesTableError(
                f"row has {len(cells)} cells, header has {len(columns)}: {line[:40]}"
            )
        row = dict(zip(columns, cells))
        if row["ID"] in rows:
            raise DirectivesTableError(f"duplicate directive ID {row['ID']}")
        rows[row["ID"]] = row
    return {"has_scope": True, "rows": rows}


def load_directives(root: str) -> dict[str, Any] | None:
    """Parsed table, or None when DIRECTIVES.md is absent."""
    path = os.path.join(root, DIRECTIVES_REL)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return parse_directives_table(fh.read())


def parse_rule_item(raw: str) -> dict[str, str] | None:
    """`<RULE_ID> | <rule> | <source>`; a literal `|` inside a field is `\\|`."""
    parts = _cells(raw)
    if len(parts) != 3:
        return None
    rule_id, rule, source = parts
    if not (_RULE_ID_RE.match(rule_id) and rule and source):
        return None
    return {"id": rule_id, "rule": rule, "source": source}


def _adopted(table: dict[str, Any] | None, domains: list[dict[str, Any]]) -> bool:
    if table is not None and table["has_scope"]:
        return True
    return any(d.get("directive_ids") or d.get("rules_raw") for d in domains)


def domain_layer_problems(
    table: dict[str, Any] | None, domain: dict[str, Any], *, model_items: bool = False
) -> list[str]:
    """Closed problem codes for one drawer's `directives:`/`rules:`.

    `model_items=True` (validate) leaves 9-field v5.1 items to `lint_model`.
    """
    did = domain.get("domain_id")
    problems: list[str] = []
    refs = list(domain.get("directive_ids") or [])
    if table is not None and not table["has_scope"]:
        return [f"DIRECTIVES_SCOPE_COLUMN_MISSING path={DIRECTIVES_REL}"]
    if refs and table is None:
        return [f"DIRECTIVES_FILE_MISSING domain={did} path={DIRECTIVES_REL}"]
    for ref in refs:
        row = table["rows"].get(ref)
        if row is None:
            problems.append(f"DIRECTIVES_UNKNOWN_ID domain={did} id={ref}")
        elif row.get("Scope") == "global":
            problems.append(f"DIRECTIVES_GLOBAL_REFERENCED domain={did} id={ref}")
    if len(set(refs)) != len(refs):
        problems.append(f"DIRECTIVES_DUPLICATE_REF domain={did}")
    for raw in domain.get("rules_raw") or []:
        if model_items and len(_cells(raw)) == len(ITEM_FIELDS):
            continue
        if parse_rule_item(raw) is None:
            problems.append(f"RULES_ITEM_INVALID domain={did} item={raw[:60]}")
    return problems


def check_directive_layer(root: str, domains: list[dict[str, Any]]) -> list[str]:
    """Validate findings (blocking codes DIRECTIVES_*/RULES_*). [] when sound or not adopted."""
    where = f"{DIRECTIVES_REL}:0:"
    try:
        table = load_directives(root)
    except DirectivesTableError as exc:
        return [f"{where} DIRECTIVES_TABLE_INVALID {exc}"]
    if not _adopted(table, domains):
        return []
    if table is not None and not table["has_scope"]:
        return [f"{where} DIRECTIVES_SCOPE_COLUMN_MISSING path={DIRECTIVES_REL}"]

    problems: list[str] = []
    referenced: set[str] = set()
    rule_owner: dict[str, str] = {}
    for d in domains:
        problems.extend(f"{where} {p}" for p in domain_layer_problems(table, d, model_items=True))
        referenced.update(d.get("directive_ids") or [])
        for raw in d.get("rules_raw") or []:
            item = parse_rule_item(raw)
            if item is None:
                continue
            owner = rule_owner.setdefault(item["id"], d["domain_id"])
            if owner != d["domain_id"]:
                problems.append(
                    f"{where} RULES_DUPLICATE_ID id={item['id']} domains={owner},{d['domain_id']}"
                )
    for did, row in (table["rows"] if table else {}).items():
        scope = row.get("Scope", "")
        if scope not in SCOPES:
            problems.append(f"{where} DIRECTIVES_SCOPE_INVALID id={did} scope={scope or '<empty>'}")
        elif scope == "shared" and row["Status"] == "active" and did not in referenced:
            problems.append(f"{where} DIRECTIVES_UNREFERENCED id={did}")
    return problems


def _row_payload(row: dict[str, str]) -> dict[str, str]:
    payload = {
        "id": row["ID"],
        "scope": row.get("Scope", ""),
        "rule": row["Rule"],
        "forbidden": row["Forbidden"],
        "validation": row["Validation"],
    }
    if "Why" in row:
        payload["why"] = row["Why"]
    return payload


def domain_layer(root: str, domain: dict[str, Any]) -> dict[str, Any]:
    """Context block for one domain, or an explicit error payload (fail closed)."""
    did = domain.get("domain_id")
    try:
        table = load_directives(root)
    except DirectivesTableError as exc:
        return {"error": True, "code": "directives_table_invalid", "domain_id": did, "message": str(exc)}
    arch = next((rel for rel in ARCHITECTURE_RELS if os.path.isfile(os.path.join(root, rel))), "")
    return layer_payload(table, domain, arch)


def layer_payload(table: dict[str, Any] | None, domain: dict[str, Any], arch: str) -> dict[str, Any]:
    """Pure layer of one domain over a parsed table (disk or --overlay)."""
    did = domain.get("domain_id")
    if not _adopted(table, [domain]):
        return {"directives_status": "not_adopted", "architecture_file": arch}
    problems = domain_layer_problems(table, domain, model_items=True) + _model_item_problems(domain)
    if problems:
        return {
            "error": True,
            "code": "domain_directives_invalid",
            "domain_id": did,
            "problems": problems,
            "message": "Directive layer of this domain is broken; fix the drawer or DIRECTIVES.md before editing code.",
            "pause_hint": "Run `sac_scan.py validate` and fix the DIRECTIVES_*/RULES_* findings.",
        }
    rows = table["rows"] if table else {}
    refs = set(domain.get("directive_ids") or [])
    wanted = [r for r in rows.values() if r.get("Scope") == "global" or r["ID"] in refs]
    rules, rules_not_active = _drawer_rules(domain)
    return {
        "directives_status": "adopted",
        "architecture_file": arch,
        "directives": [_row_payload(r) for r in wanted if r["Status"] == "active"],
        "directives_not_active": sorted(r["ID"] for r in wanted if r["Status"] != "active"),
        "rules": rules,
        "rules_not_active": rules_not_active,
    }


def _drawer_rules(domain: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """MUST-11: active v5.1 items and legacy items in drawer order; other drawer IDs sorted apart."""
    rules: list[dict[str, Any]] = []
    not_active: list[str] = []
    for raw in domain.get("rules_raw") or []:
        cells = _cells(raw)
        if len(cells) != len(ITEM_FIELDS):
            rules.append({**parse_rule_item(raw), "legacy": True})
            continue
        item = dict(zip(ITEM_FIELDS, cells))
        if item["Status"] != "active":
            not_active.append(item["ID"])
            continue
        rules.append({
            "id": item["ID"],
            "rule": item["Rule"],
            "source": item["Source"],
            "forbidden": item["Forbidden"],
            "validation": item["Validation"],
            "why": item["Why"],
        })
    return rules, sorted(not_active)


def _model_item_problems(domain: dict[str, Any]) -> list[str]:
    """A 9-field item the payload cannot place (bad ID or Status) fails the layer closed."""
    did = domain.get("domain_id")
    problems = []
    for raw in domain.get("rules_raw") or []:
        cells = _cells(raw)
        if len(cells) == len(ITEM_FIELDS) and not (_RULE_ID_RE.match(cells[0]) and cells[1] in STATUSES):
            problems.append(f"RULES_ITEM_INVALID domain={did} item={raw[:60]}")
    return problems


# --- selection and --overlay (MUST-12, MUST-38, MUST-39, MUST-41) -------------------


# SAC:ARCH: RULE - select_directives: MUST select active directives deterministically for the given domain and target.
def select_directives(
    table_text: str, domains: list[dict[str, Any]], selected: list[str], extra_gaps: dict[str, str] | None = None
) -> dict[str, Any]:
    """Union of the layers of `selected` domains in global, shared, domain order.

    {'selection': [{id, level, rule, forbidden, validation}], 'not_active', 'errors', 'gaps'}.
    `extra_gaps` = {ID: reason} added by the overlay (shared delta with < 2 domains).
    """
    state = lint_model(table_text, domains)
    errors = [e for e in state["errors"] if not (extra_gaps and e[0] == "DIRECTIVES_UNREFERENCED" and e[1] in extra_gaps)]
    try:
        table = parse_directives_table(table_text)
    except DirectivesTableError as exc:
        return {"selection": [], "not_active": [], "errors": [*errors, ("DIRECTIVES_TABLE_INVALID", "-", str(exc))], "gaps": []}
    by_id = {str(d.get("domain_id")): d for d in domains}
    table_ids: set[str] = (
        {r["ID"] for r in table["rows"].values() if r.get("Scope") == "global" and r.get("Status") == "active"}
        if table["has_scope"]
        else set()
    )
    cited_inactive: set[str] = set()
    domain_rules: list[tuple[str, dict[str, Any]]] = []
    for did in sorted(selected):
        layer = layer_payload(table, by_id[did], "")
        if layer.get("error"):
            errors.append((layer["code"], did, "; ".join(layer["problems"])))
            continue
        table_ids.update(r["id"] for r in layer["directives"])
        refs = set(by_id[did].get("directive_ids") or [])
        cited_inactive.update(i for i in layer["directives_not_active"] if i in refs)
        domain_rules.extend((did, r) for r in layer["rules"])
    rows = list(table["rows"].values())
    selection = [
        _selected(r["ID"], scope, r["Rule"], r["Forbidden"], r["Validation"])
        for scope in SCOPES
        for r in rows
        if r["ID"] in table_ids and r["Scope"] == scope
    ]
    selection += [
        _selected(r["id"], f"domain:{did}", r["rule"], r.get("forbidden", ""), r.get("validation", ""))
        for did, r in domain_rules
    ]
    gaps = []
    for item in selection:
        entry = state["entries"].get(item["id"])
        reasons = list(entry["gaps"]) if entry else []
        extra = (extra_gaps or {}).get(item["id"])
        if extra and extra not in reasons:
            reasons.append(extra)
        gaps.extend((item["id"], reason) for reason in reasons)
    not_active = [r["ID"] for r in rows if r["ID"] in cited_inactive]
    return {"selection": selection, "not_active": not_active, "errors": errors, "gaps": gaps}


# SAC:ARCH: RULE - apply_delta: MUST apply directive deltas only after validation and never mutate silently.
def apply_delta(
    table_text: str, domains: list[dict[str, Any]], delta: list[dict[str, Any]], source: str, date: str
) -> tuple[str, list[dict[str, Any]], dict[str, str], list[tuple[str, str, str]]]:
    """In-memory delta: (table text, domains, extra gaps, errors); nothing is written.

    Each new entry is `active` at the end of its level, in delta order; a superseded
    entry stays where it is with Status `superseded`.
    """
    lines = table_text.splitlines()
    domains = [{**d, "rules_raw": list(d.get("rules_raw") or []), "directive_ids": list(d.get("directive_ids") or [])} for d in domains]
    by_id = {str(d.get("domain_id")): d for d in domains}
    extra_gaps: dict[str, str] = {}
    errors: list[tuple[str, str, str]] = []
    for change in delta:
        level, new_id = change["level"], change["id"]
        for old_id in change["supersedes"]:
            _mark_superseded(lines, domains, old_id)
        targets = _delta_domains(change, by_id, errors)
        if targets is None:
            continue
        supersedes = "; ".join(change["supersedes"]) or "-"
        f = change["fields"]
        if level.startswith("domain:"):
            did = level.split(":", 1)[1]
            if did not in by_id:
                errors.append(("UNKNOWN_DOMAIN", did, f"delta {new_id}"))
                continue
            by_id[did]["rules_raw"].append(
                _join_cells([new_id, "active", date, f["Rule"], f["Forbidden"], f["Validation"], source, f["Why"], supersedes])
            )
            continue
        row = [new_id, "active", level, date, "-", f["Rule"], f["Forbidden"], f["Validation"], source, f["Why"], supersedes]
        lines.insert(_table_end(lines), "| " + _join_cells(row) + " |")
        for did in targets:
            if new_id not in by_id[did]["directive_ids"]:
                by_id[did]["directive_ids"].append(new_id)
        if level == "shared" and len(targets) < 2:
            extra_gaps[new_id] = "single_domain"
    return "\n".join(lines) + "\n", domains, extra_gaps, errors


def parse_delta(design_text: str) -> list[dict[str, Any]]:
    """Lines of `## Directive delta` (MUST-26 grammar); raises DeltaError."""
    body = _section(design_text, "Directive delta")
    if body is None:
        raise DeltaError("DELTA_FORMAT", "-", "design has no `## Directive delta` section")
    if body == ["none"]:
        return []
    return [_delta_line(line) for line in body]


class DeltaError(Exception):
    """A `## Directive delta` line the overlay cannot apply deterministically."""

    def __init__(self, code: str, ident: str, detail: str) -> None:
        super().__init__(detail)
        self.code, self.ident = code, ident


_DELTA_ADD_RE = re.compile(r"^ADD (global|shared|domain:\S+) (\S+)$")
_DELTA_SUPERSEDE_RE = re.compile(r"^SUPERSEDE (\S+(?:; \S+)*) BY (\S+) (global|shared|domain:\S+)$")
_DELTA_LABELS = ("Rule", "Forbidden", "Validation", "Why")


def _delta_line(line: str) -> dict[str, Any]:
    if not line.startswith("- "):
        raise DeltaError("DELTA_FORMAT", "-", f"not a delta line: {line[:60]}")
    parts = _cells(line[2:])
    head = parts[0]
    add, sup = _DELTA_ADD_RE.match(head), _DELTA_SUPERSEDE_RE.match(head)
    if add:
        level, new_id, supersedes = add.group(1), add.group(2), []
    elif sup:
        level, new_id, supersedes = sup.group(3), sup.group(2), sup.group(1).split("; ")
    else:
        raise DeltaError("DELTA_FORMAT", "-", f"head is not ADD/SUPERSEDE: {head[:60]}")
    labeled = parts[1:]
    if not labeled or not labeled[-1].startswith("Approved: ") or not labeled[-1][len("Approved: "):].strip():
        raise DeltaError("DELTA_UNAPPROVED", new_id, "line has no `| Approved: <reference>` at the end")
    fields: dict[str, str] = {}
    for label, part in zip(_DELTA_LABELS, labeled):
        if not part.startswith(f"{label}: ") and part != f"{label}:":
            raise DeltaError("DELTA_FORMAT", new_id, f"expected `{label}: `, got {part[:40]}")
        fields[label] = part[len(label) + 1 :].strip()
    rest = labeled[len(_DELTA_LABELS) : -1]
    if len(fields) != len(_DELTA_LABELS) or len(rest) > 1 or (rest and not rest[0].startswith("Domains: ")):
        raise DeltaError("DELTA_FORMAT", new_id, "fields must be Rule, Forbidden, Validation, Why[, Domains], Approved")
    domains = [d.strip() for d in rest[0][len("Domains: "):].split(",")] if rest else None
    return {"level": level, "id": new_id, "supersedes": supersedes, "fields": fields, "domains": domains,
            "approved": labeled[-1][len("Approved: "):].strip()}


def _delta_domains(
    change: dict[str, Any], by_id: dict[str, dict[str, Any]], errors: list[tuple[str, str, str]]
) -> list[str] | None:
    """Drawers that cite a shared delta entry (MUST-38); None after an error."""
    listed = change["domains"]
    if change["level"] != "shared":
        if listed is not None:
            errors.append(("DELTA_DOMAINS", change["id"], f"level {change['level']} takes no Domains:"))
            return None
        return []
    listed = listed or []
    if len(set(listed)) != len(listed):
        errors.append(("DELTA_DOMAINS", change["id"], "repeated domain_id in Domains:"))
        return None
    unknown = [d for d in listed if d not in by_id]
    if unknown:
        errors.extend(("UNKNOWN_DOMAIN", d, f"delta {change['id']} Domains:") for d in unknown)
        return None
    return listed


def _mark_superseded(lines: list[str], domains: list[dict[str, Any]], old_id: str) -> None:
    """Status → superseded in place; a missing or legacy target is left for lint (SUPERSEDES_REF)."""
    for i, line in enumerate(lines):
        cells = _cells(line) if line.startswith("|") else []
        if len(cells) == len(MODEL_COLUMNS) and cells[0] == old_id:
            cells[1] = "superseded"
            lines[i] = "| " + _join_cells(cells) + " |"
            return
    for domain in domains:
        for k, raw in enumerate(domain["rules_raw"]):
            cells = _cells(raw)
            if len(cells) == len(ITEM_FIELDS) and cells[0] == old_id:
                cells[1] = "superseded"
                domain["rules_raw"][k] = _join_cells(cells)
                return


def _selected(eid: str, level: str, rule: str, forbidden: str, validation: str) -> dict[str, str]:
    return {"id": eid, "level": level, "rule": rule, "forbidden": forbidden, "validation": validation}


def _table_end(lines: list[str]) -> int:
    """Index right after the last row of the first `| ID |` table."""
    header_at = next(i for i, line in enumerate(lines) if _cells(line)[:1] == ["ID"])
    end = header_at + 2
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    return end


def _join_cells(cells: list[str]) -> str:
    return " | ".join(c.replace("|", "\\|") for c in cells)


def _section(text: str, title: str) -> list[str] | None:
    """Non-empty stripped lines of `## <title>` up to the next `## `; None when absent."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == f"## {title}"), None)
    if start is None:
        return None
    body: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if line.strip():
            body.append(line.strip())
    return body

# --- v5.1 model: field rules, classification, gaps, --base comparison -----------
# Pure domain over texts already read; I/O lives in the infrastructure block at
# the end. Errors are (code, id, detail) triples, gaps (id, reason) pairs; the
# CLI (`directives-lint`) and `validate` only render them.

MODEL_COLUMNS = (
    "ID", "Status", "Scope", "Date", "Applies_to", "Rule",
    "Forbidden", "Validation", "Source", "Why", "Supersedes",
)
ITEM_FIELDS = ("ID", "Status", "Date", "Rule", "Forbidden", "Validation", "Source", "Why", "Supersedes")
LEGACY_FIELDS = ("ID", "Rule", "Source")
STATUSES = ("active", "planned", "superseded", "retired")
GAP_MARK = "GAP:operator"
CHECK_PREFIXES = ("proof: ", "proxy: ", "manual: ")
STATUS_TRANSITIONS = frozenset(
    {("planned", "active"), ("planned", "retired"), ("active", "superseded"), ("active", "retired")}
)
TABLE_ORIGIN = "table"
_COUNTED_STATUSES = ("active", "planned")
_TABLE_ID_RE = re.compile(r"^D\d{3,}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EVIDENCE_RE = re.compile(r"Evidence: \S")
_COMMAND_RE = re.compile(r"`[^`]+`")


# SAC:ARCH: RULE - lint_model: MUST report every directive model violation explicitly without auto-correcting.
def lint_model(table_text: str | None, domains: list[dict[str, Any]]) -> dict[str, Any]:
    """Model state of table + drawers: {'adopted', 'entries', 'errors', 'gaps'}.

    'adopted' = DIRECTIVES.md carries a header with Why and Supersedes (MUST-01);
    a table without them is not linted (today's validate) but drawers always are.
    """
    errors: list[tuple[str, str, str]] = []
    adopted, rows = (False, []) if table_text is None else _model_table(table_text, errors)
    candidates = [_entry(TABLE_ORIGIN, "v5.1", row) for row in rows]
    for domain in domains:
        for raw in domain.get("rules_raw") or []:
            entry = _drawer_entry(str(domain.get("domain_id")), raw, errors)
            if entry is not None:
                candidates.append(entry)

    entries: dict[str, dict[str, Any]] = {}
    for entry in candidates:
        _field_errors(entry, errors)
        first = entries.get(entry["id"])
        if first is not None:
            errors.append(("ID_DUP", entry["id"], f"origins={first['origin']},{entry['origin']}"))
            continue
        entries[entry["id"]] = entry
    _supersedes_errors(entries, errors)
    _classification(entries, domains, errors)
    gaps = [(e["id"], reason) for e in entries.values() for reason in e["gaps"]]
    return {"adopted": adopted, "entries": entries, "errors": errors, "gaps": gaps}


def compare_with_base(
    current: dict[str, Any], current_file: bool, base: dict[str, Any]
) -> tuple[list[tuple[str, str, str]], bool]:
    """(errors, base_adopted) for MUST-09; base not adopted → format only."""
    if not base["adopted"]:
        return [], False
    if not current_file:
        return [("ADOPTION_LOST", "-", f"{DIRECTIVES_REL} absent")], True
    if not current["adopted"]:
        return [("ADOPTION_LOST", "-", f"{DIRECTIVES_REL} has no v5.1 header")], True
    errors: list[tuple[str, str, str]] = []
    for eid, old in base["entries"].items():
        if eid not in current["entries"]:
            errors.append(("ROW_DELETED", eid, f"origin={old['origin']}"))
    for eid, new in current["entries"].items():
        old = base["entries"].get(eid)
        if old is None:
            errors.extend(_new_entry_errors(new, base))
        elif (old["origin"], old["kind"], old["fields"]) != (new["origin"], new["kind"], new["fields"]):
            errors.extend(_changed_entry_errors(old, new))
    return errors, True


def validation_checks(entry: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(key 'ID#k', type, text) per typed Validation entry; [] when untyped or a gap."""
    value = entry["fields"].get("Validation", "")
    if _validation_kind(value) != "typed":
        return []
    out = []
    for k, part in enumerate(value.split(" ; "), 1):
        prefix = next(p for p in CHECK_PREFIXES if part.startswith(p))
        out.append((f"{entry['id']}#{k}", prefix[:-2], part[len(prefix):]))
    return out


# --- model domain rules ----------------------------------------------------------


def _field_errors(entry: dict[str, Any], errors: list[tuple[str, str, str]]) -> None:
    """MUST-03/MUST-04/MUST-06 for one entry; fills entry['gaps'] (field gaps only)."""
    eid, f, origin = entry["id"], entry["fields"], entry["origin"]
    table = origin == TABLE_ORIGIN
    id_ok = bool(_TABLE_ID_RE.match(eid)) if table else bool(_RULE_ID_RE.match(eid) and not _TABLE_ID_RE.match(eid))
    if not id_ok:
        errors.append(("ID_FORMAT", eid or "-", f"origin={origin}"))
    if entry["kind"] == "legacy":
        for name in ("Rule", "Source"):
            if not f[name]:
                errors.append(("EMPTY_FIELD", eid or "-", name))
        entry["gaps"].append("legacy")
        return
    status = f["Status"]
    if status not in STATUSES:
        errors.append(("STATUS_VALUE", eid, f"status={status or '<empty>'}"))
    if table and f["Scope"] not in SCOPES:
        errors.append(("SCOPE_VALUE", eid, f"scope={f['Scope'] or '<empty>'}"))
    if not _DATE_RE.match(f["Date"]):
        errors.append(("DATE_FORMAT", eid, f"date={f['Date'] or '<empty>'}"))
    for name in ("Rule", "Forbidden", "Source"):
        if not f[name]:
            errors.append(("EMPTY_FIELD", eid, name))
    counted = status in _COUNTED_STATUSES
    inactive = status in ("superseded", "retired")
    why = f["Why"]
    if GAP_MARK in why:
        _gap(entry, counted, "why_gap")
    elif not (inactive and why == "-") and not _EVIDENCE_RE.search(why):
        errors.append(("WHY_FORMAT", eid, "Why needs 'Evidence: <text>'"))
    if GAP_MARK in f["Forbidden"]:
        _gap(entry, counted, "forbidden_gap")
    kind = _validation_kind(f["Validation"])
    if kind == "gap":
        _gap(entry, counted, "validation_gap")
    elif kind == "untyped":
        _gap(entry, counted, "validation_untyped")
    elif kind == "invalid":
        errors.append(("CHECK_FORMAT", eid, "entries need 'proof: '|'proxy: '|'manual: ', proof/proxy with a command in backticks"))
    if f["Supersedes"] != "-" and not all(_supersedes_refs(f["Supersedes"])):
        errors.append(("SUPERSEDES_REF", eid, f"supersedes={f['Supersedes'] or '<empty>'}"))


def _supersedes_errors(entries: dict[str, dict[str, Any]], errors: list[tuple[str, str, str]]) -> None:
    """MUST-07: every reference exists and is superseded; each superseded entry has exactly one active|planned successor."""
    citations: dict[str, int] = {}
    for entry in entries.values():
        value = entry["fields"].get("Supersedes", "-")
        if value == "-":
            continue
        refs = _supersedes_refs(value)
        for ref in refs:
            target = entries.get(ref)
            if ref and (target is None or target["fields"].get("Status") != "superseded"):
                errors.append(("SUPERSEDES_REF", entry["id"], f"ref={ref}"))
        if entry["fields"].get("Status") in _COUNTED_STATUSES:
            for ref in dict.fromkeys(refs):
                citations[ref] = citations.get(ref, 0) + 1
    for eid, entry in entries.items():
        if entry["fields"].get("Status") == "superseded" and citations.get(eid, 0) != 1:
            errors.append(("SUPERSEDED_ORPHAN", eid, f"citations={citations.get(eid, 0)}"))


def _classification(
    entries: dict[str, dict[str, Any]], domains: list[dict[str, Any]], errors: list[tuple[str, str, str]]
) -> None:
    """MUST-05: shared cited by one drawer → single_domain; same Rule in two drawers → duplicate_text."""
    cited: dict[str, int] = {}
    for domain in domains:
        for ref in dict.fromkeys(domain.get("directive_ids") or []):
            cited[ref] = cited.get(ref, 0) + 1
    for entry in entries.values():
        f = entry["fields"]
        if entry["origin"] == TABLE_ORIGIN and f["Scope"] == "shared" and f["Status"] == "active":
            count = cited.get(entry["id"], 0)
            if count == 0:
                errors.append(("DIRECTIVES_UNREFERENCED", entry["id"], "shared active cited by 0 drawers"))
            elif count == 1:
                entry["gaps"].append("single_domain")
    by_rule: dict[str, list[dict[str, Any]]] = {}
    for entry in entries.values():
        if entry["origin"] != TABLE_ORIGIN and (entry["kind"] == "legacy" or entry["fields"]["Status"] == "active"):
            by_rule.setdefault(entry["fields"]["Rule"], []).append(entry)
    for group in by_rule.values():
        if len({e["origin"] for e in group}) > 1:
            for entry in group:
                entry["gaps"].append("duplicate_text")


def _new_entry_errors(new: dict[str, Any], base: dict[str, Any]) -> list[tuple[str, str, str]]:
    if new["kind"] == "legacy":
        return [("NEW_ROW", new["id"], "legacy item")]
    status = new["fields"]["Status"]
    if status not in _COUNTED_STATUSES:
        return [("NEW_ROW", new["id"], f"status={status}")]
    if not new["gaps"] or _is_reclassification(new, base):
        return []
    return [("NEW_ROW", new["id"], f"gaps={','.join(new['gaps'])}")]


def _is_reclassification(new: dict[str, Any], base: dict[str, Any]) -> bool:
    """New entry superseding base entries with identical Rule/Forbidden/Validation; gaps only where each had them."""
    value = new["fields"]["Supersedes"]
    if value == "-":
        return False
    for ref in _supersedes_refs(value):
        old = base["entries"].get(ref)
        if old is None or old["kind"] != "v5.1":
            return False
        if any(old["fields"][k] != new["fields"][k] for k in ("Rule", "Forbidden", "Validation")):
            return False
        if not set(new["gaps"]) <= set(old["gaps"]):
            return False
    return True


def _changed_entry_errors(old: dict[str, Any], new: dict[str, Any]) -> list[tuple[str, str, str]]:
    eid = new["id"]
    if old["origin"] != new["origin"]:
        return [("IMMUTABLE_FIELD", eid, f"domain {old['origin']}->{new['origin']}")]
    if old["kind"] == "legacy" and new["kind"] == "v5.1":
        return _migration_errors(old, new)
    if old["kind"] != new["kind"]:
        return [("IMMUTABLE_FIELD", eid, "model v5.1->legacy")]
    errors: list[tuple[str, str, str]] = []
    if new["gaps"]:
        errors.append(("CHANGED_ROW_GAP", eid, f"gaps={','.join(new['gaps'])}"))
    for name, before in old["fields"].items():
        after = new["fields"][name]
        if before != after and not _change_allowed(name, before, after):
            errors.append(("IMMUTABLE_FIELD", eid, name))
    return errors


def _migration_errors(old: dict[str, Any], new: dict[str, Any]) -> list[tuple[str, str, str]]:
    """legacy → v5.1 keeps Rule and Source and opens Forbidden, Validation and Why as GAP:operator."""
    eid, f = new["id"], new["fields"]
    errors = [("IMMUTABLE_FIELD", eid, n) for n in ("Rule", "Source") if old["fields"][n] != f[n]]
    errors += [("IMMUTABLE_FIELD", eid, n) for n in ("Forbidden", "Validation", "Why") if f[n] != GAP_MARK]
    return errors


def _change_allowed(name: str, before: str, after: str) -> bool:
    if name == "Status":
        return (before, after) in STATUS_TRANSITIONS
    if name in ("Applies_to", "Source"):
        return True
    if name in ("Why", "Forbidden"):
        return GAP_MARK in before and GAP_MARK not in after
    if name == "Validation":
        return _validation_kind(before) in ("gap", "untyped") and _validation_kind(after) == "typed"
    return False


# --- model helpers -----------------------------------------------------------------


def _model_table(text: str, errors: list[tuple[str, str, str]]) -> tuple[bool, list[list[str]]]:
    """(adopted, rows of 11 cells). A header without Why/Supersedes is not the v5.1 model."""
    lines = text.splitlines()
    header_at = next((i for i, line in enumerate(lines) if _cells(line)[:1] == ["ID"]), None)
    if header_at is None:
        return False, []
    columns = _cells(lines[header_at])
    if "Why" not in columns or "Supersedes" not in columns:
        return False, []
    if tuple(columns) != MODEL_COLUMNS:
        errors.append(("MODEL_HEADER", "-", "header=" + " | ".join(columns)))
        return True, []
    rows: list[list[str]] = []
    for line in lines[header_at + 2 :]:
        if not line.startswith("|"):
            break
        cells = _cells(line)
        if len(cells) != len(MODEL_COLUMNS):
            errors.append(("CELL_COUNT", cells[0] or "-", f"cells={len(cells)} expected={len(MODEL_COLUMNS)}"))
            continue
        rows.append(cells)
    return True, rows


def _drawer_entry(domain_id: str, raw: str, errors: list[tuple[str, str, str]]) -> dict[str, Any] | None:
    cells = _cells(raw)
    if len(cells) == len(ITEM_FIELDS):
        return _entry(domain_id, "v5.1", cells, ITEM_FIELDS)
    if len(cells) == len(LEGACY_FIELDS):
        return _entry(domain_id, "legacy", cells, LEGACY_FIELDS)
    errors.append(("RULES_ITEM_INVALID", cells[0] or "-", f"domain={domain_id} fields={len(cells)}"))
    return None


def _entry(origin: str, kind: str, cells: list[str], names: tuple[str, ...] = MODEL_COLUMNS) -> dict[str, Any]:
    fields = dict(zip(names, cells))
    return {"id": fields.pop("ID"), "origin": origin, "kind": kind, "fields": fields, "gaps": []}


def _gap(entry: dict[str, Any], counted: bool, reason: str) -> None:
    if counted:
        entry["gaps"].append(reason)


def _supersedes_refs(value: str) -> list[str]:
    return [part.strip() for part in value.split("; ")]


def _validation_kind(value: str) -> str:
    """gap | untyped | typed | invalid (MUST-04)."""
    if GAP_MARK in value:
        return "gap"
    parts = value.split(" ; ")
    typed = [any(p.startswith(prefix) for prefix in CHECK_PREFIXES) for p in parts]
    if not any(typed):
        return "untyped"
    if not all(typed):
        return "invalid"
    for part in parts:
        if part.startswith(("proof: ", "proxy: ")) and not _COMMAND_RE.search(part):
            return "invalid"
    return "typed"


# --- model infrastructure: current file and git base --------------------------------


class ModelReadError(Exception):
    """A source of the model cannot be read; .code is READ or GIT."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


def read_table_text(root: str) -> str | None:
    """DIRECTIVES.md text (strict UTF-8) or None when absent; raises ModelReadError(READ)."""
    path = os.path.join(root, DIRECTIVES_REL)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise ModelReadError("READ", f"{DIRECTIVES_REL}: {exc}") from exc


def read_base_sources(root: str, rev: str) -> tuple[str | None, list[dict[str, Any]]]:
    """(table text, drawer blocks) at REV via `git show`, parsed by the same block parser as the disk index.

    Raises ModelReadError(GIT) for an invalid REV, (READ) for a non-UTF-8 file,
    and lets DomainIndexError through for a broken index or drawer at REV.
    """
    from sac_domains import (
        _DOMAINS_REL,
        _LEGACY_DOMAINS_REL,
        _SPLIT_MARKER_RE,
        DomainIndexError,
        _parse_blocks,
        _parse_manifest_text,
    )

    _git(root, ["rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], f"invalid revision {rev}")
    table = _git_text(root, rev, DIRECTIVES_REL)
    canonical = _git_text(root, rev, _DOMAINS_REL.replace(os.sep, "/"))
    index = canonical if canonical is not None else _git_text(root, rev, _LEGACY_DOMAINS_REL.replace(os.sep, "/"))
    if index is None:
        return table, []
    if not _SPLIT_MARKER_RE.search(index):
        return table, _parse_blocks(index.splitlines())
    domains: list[dict[str, Any]] = []
    for card in _parse_manifest_text(index)[1]:
        text = _git_text(root, rev, card["sac_drawer"])
        if text is None:
            raise DomainIndexError(
                "domain_drawer_missing",
                f"drawer missing at {rev} for domain_id={card['domain_id']}.",
                domain_id=card["domain_id"],
                drawer=card["sac_drawer"],
            )
        blocks = _parse_blocks(text.splitlines())
        if len(blocks) != 1 or blocks[0].get("domain_id") != card["domain_id"]:
            raise DomainIndexError(
                "domain_drawer_invalid",
                f"drawer at {rev} must hold exactly one `## {card['domain_id']}` block.",
                domain_id=card["domain_id"],
                drawer=card["sac_drawer"],
            )
        domains.append(blocks[0])
    return table, domains


def _git_text(root: str, rev: str, rel: str) -> str | None:
    """File text at REV; None when REV has no such path."""
    probe = subprocess.run(
        ["git", "-C", root, "cat-file", "-e", f"{rev}:{rel}"], capture_output=True, check=False
    )
    if probe.returncode != 0:
        return None
    data = _git(root, ["show", f"{rev}:{rel}"], f"cannot read {rev}:{rel}")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ModelReadError("READ", f"{rev}:{rel}: {exc}") from exc


def _git(root: str, args: list[str], failure: str) -> bytes:
    try:
        done = subprocess.run(["git", "-C", root, *args], capture_output=True, check=False)
    except OSError as exc:
        raise ModelReadError("GIT", f"{failure}: {exc}") from exc
    if done.returncode != 0:
        raise ModelReadError("GIT", failure)
    return done.stdout
