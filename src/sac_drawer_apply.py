"""drawer-apply: write split-v1 drawers and manifest rows from an approved spec. Stdlib-only.

Four inputs, all approved by the operator before writing:
  spec              one full `## <domain_id>` drawer block (ONBOARD/REGISTER): drawer + manifest row
  directives table  rows `| domain_id | D001, D006 |`: sets (or removes, `none`) `- directives:` per drawer
  field table       rows `| domain_id | field | value |` for FIELD_TABLE_FIELDS (`none` removes; intent
                    cannot be removed); manifest rows follow the new intent
  meta              `key=value` items for the manifest preamble settings (INDEX_META_KEYS; `none` removes),
                    values checked against the index rules before any write

Default is a dry run returning the unified diff; `write=True` writes. Each written file keeps its own
EOL (new drawers follow the manifest). Directive-layer findings the change would add reject it.

Every payload also carries `fields` (per drawer field: add/replace/remove), `eol` (per changed file:
EOL, CR before/after, lines) and `approval_required` (the literal operator phrase; `none` when nothing
changes). `expect` items (`field` = present, `field=value` = exact value) are checked on every planned
drawer before any write; a miss rejects the run. An OSError while writing or index findings after it
restore every touched file and report `rolled_back` (with `restore_failures` when the undo fails).
"""

from __future__ import annotations

import difflib
import os
import re
from typing import Any

from sac_directives import check_directive_layer
from sac_domains import (
    _CSV_FIELDS,
    _DOMAIN_ID_RE,
    _LIST_FIELDS,
    INDEX_META_KEYS,
    files_under,
    normalize_repo_path,
    parse_context_max_bytes,
    parse_ui_locale_path,
    split_scan_ignore,
    DomainIndexError,
    _intent_of,
    _parse_blocks,
    _parse_manifest_text,
    check_domain_index,
    is_split_index,
    parse_sac_domains,
    sac_domains_index_rel_posix,
    sac_domains_path,
    truncate_intent,
)

_DIRECTIVES_LINE_RE = re.compile(r"^- directives:")
_CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
_EXPECT_RE = re.compile(r"^([a-z_]+)(?:=(.*))?$")
FIELD_TABLE_FIELDS = ("intent", "summary", "drawer_file", "drawer_refs", "on_edit")


def parse_expect(items: list[str]) -> tuple[list[tuple[str, str | None]], dict[str, Any] | None]:
    """`field` or `field=value` items, or an error payload for a malformed one."""
    parsed: list[tuple[str, str | None]] = []
    for item in items:
        match = _EXPECT_RE.fullmatch(item.strip())
        value = None if match is None or match.group(2) is None else match.group(2).strip()
        if match is None or value == "":
            return [], _error("drawer_expect_invalid", f"--expect {item!r}: use `field` or `field=value`.")
        parsed.append((match.group(1), value))
    return parsed, None


# SAC:ARCH: RULE - plan_spec: MUST build a complete plan before writing any drawer file.
def plan_spec(root: str, spec_text: str) -> dict[str, Any]:
    """Changes for one drawer spec: {rel: (old_text|None, new_text)} or an error payload."""
    gate = _split_gate(root)
    if gate is not None:
        return gate
    spec = _lf(spec_text).rstrip("\n") + "\n"
    try:
        blocks = _parse_blocks(spec.splitlines())
    except DomainIndexError as exc:
        return {**exc.payload, "mode": "drawer-apply"}
    if len(blocks) != 1:
        return _error("drawer_spec_invalid", "spec must hold exactly one `## <domain_id>` block.")
    block = blocks[0]
    did = block["domain_id"]
    if not _DOMAIN_ID_RE.fullmatch(did):
        return _error("drawer_spec_invalid", f"invalid domain_id {did!r}.")
    if not block["files"]:
        return _error("drawer_spec_invalid", "files: is empty.", domain_id=did)
    missing = [f for f in block["files"] if not os.path.isfile(os.path.join(root, f))]
    if missing:
        return _error("drawer_file_missing", "files: lists paths that do not exist.", domain_id=did, missing=missing)

    try:
        manifest, template, cards = _manifest(root)
    except DomainIndexError as exc:
        return {**exc.payload, "mode": "drawer-apply"}
    clash = next((c["domain_id"] for c in cards if c["domain_id"] != did and c["domain_id"].casefold() == did.casefold()), None)
    if clash is not None:
        return _error("domain_id_case_collision", "domain_id differs from an existing one only by case.",
                      domain_id=did, existing=clash)
    drawer_rel = template.replace("{domain_id}", did)
    row = f"{did} | {truncate_intent(_intent_of(block))} | {len(block['files'])}"
    lines = manifest.splitlines()
    hits = [i for i, line in enumerate(lines) if line.startswith(f"{did} | ")]
    if hits:
        lines[hits[0]] = row
    else:
        lines.append(row)
    new_manifest = "\n".join(lines) + "\n"

    others = [d for d in parse_sac_domains(root) if d["domain_id"] != did]
    rejected = _layer_regressions(root, others + [block])
    if rejected:
        return _error("drawer_apply_rejected", "change adds directive-layer findings.", domain_id=did, problems=rejected)
    crossed = _cross_domain_regressions(root, others + [block])
    if crossed:
        return _error("drawer_apply_rejected", "change leaves tagged symbols in multimember files without "
                      "SAC:REGR verify: (add the REGR via TAG_DELTA first, or keep the file in one domain).",
                      domain_id=did, problems=crossed)
    old_drawer = _read_lf(root, drawer_rel)
    return {
        "changes": {drawer_rel: (old_drawer, spec), sac_domains_index_rel_posix(root): (manifest, new_manifest)},
        "approval_required": f"APROVAR SAC {'ONBOARD' if old_drawer is None else 'REGISTER'} {did}",
    }


# SAC:ARCH: RULE - plan_directives_table: MUST reject malformed directives tables instead of guessing structure.
def plan_directives_table(root: str, table_text: str) -> dict[str, Any]:
    """Changes setting `- directives:` in each listed drawer, or an error payload."""
    gate = _split_gate(root)
    if gate is not None:
        return gate
    rows: dict[str, list[str]] = {}
    for number, raw in enumerate(_lf(table_text).splitlines(), 1):
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("`").strip() for c in _CELL_SPLIT_RE.split(line.strip("|"))]
        if not cells[0] or cells[0] == "domain_id" or set(cells[0]) <= set("-: "):
            continue  # header / separator
        if len(cells) < 2:
            return _error("directives_table_invalid", f"row {number}: expected `| domain_id | ids |`.")
        if cells[0] in rows:
            return _error("directives_table_invalid", f"row {number}: duplicate domain_id {cells[0]}.")
        value = cells[1]
        rows[cells[0]] = [] if value.lower() in {"", "none"} else [i.strip() for i in value.split(",") if i.strip()]
    if not rows:
        return _error("directives_table_invalid", "table has no `| domain_id | ids |` rows.")

    try:
        _manifest_text, template, cards = _manifest(root)
    except DomainIndexError as exc:
        return {**exc.payload, "mode": "drawer-apply"}
    known = {c["domain_id"] for c in cards}
    unknown = sorted(set(rows) - known)
    if unknown:
        return _error("domain_not_found", "table names domains absent from the manifest.", unknown=unknown)

    changes: dict[str, tuple[str | None, str]] = {}
    blocks: dict[str, dict[str, Any]] = {}
    for did, ids in rows.items():
        rel = template.replace("{domain_id}", did)
        old = _read_lf(root, rel)
        if old is None:
            return _error("domain_drawer_missing", f"drawer missing for {did}.", drawer=rel)
        lines = old.splitlines()
        hits = [i for i, line in enumerate(lines) if _DIRECTIVES_LINE_RE.match(line)]
        if len(hits) > 1:
            return _error("drawer_spec_invalid", f"{rel} has more than one `- directives:` line.")
        if hits and ids:
            lines[hits[0]] = f"- directives: {', '.join(ids)}"
        elif hits:
            del lines[hits[0]]
        elif ids:
            header = next((i for i, line in enumerate(lines) if line.startswith(f"## {did}")), None)
            if header is None:
                return _error("drawer_spec_invalid", f"{rel} has no `## {did}` header.")
            lines.insert(header + 1, f"- directives: {', '.join(ids)}")
        new = "\n".join(lines) + "\n"
        changes[rel] = (old, new)
        blocks[did] = _parse_blocks(new.splitlines())[0]

    domains = [blocks.get(d["domain_id"], d) for d in parse_sac_domains(root)]
    rejected = _layer_regressions(root, domains)
    if rejected:
        return _error("drawer_apply_rejected", "change adds directive-layer findings.", problems=rejected)
    return {"changes": changes, "approval_required": f"APROVAR SAC DIRECTIVES {','.join(sorted(rows))}"}


def plan_field_table(root: str, table_text: str) -> dict[str, Any]:
    """Changes setting (or removing, `none`) scalar drawer fields; manifest rows follow intent."""
    gate = _split_gate(root)
    if gate is not None:
        return gate
    rows, err = _parse_field_table(table_text)
    if err is not None:
        return err
    try:
        manifest, template, cards = _manifest(root)
    except DomainIndexError as exc:
        return {**exc.payload, "mode": "drawer-apply"}
    unknown = sorted(set(rows) - {c["domain_id"] for c in cards})
    if unknown:
        return _error("domain_not_found", "table names domains absent from the manifest.", unknown=unknown)

    changes: dict[str, tuple[str | None, str]] = {}
    blocks: dict[str, dict[str, Any]] = {}
    manifest_lines = manifest.splitlines()
    for did, fields in rows.items():
        rel = template.replace("{domain_id}", did)
        old = _read_lf(root, rel)
        if old is None:
            return _error("domain_drawer_missing", f"drawer missing for {did}.", drawer=rel)
        new, err = _set_fields(old, did, rel, fields)
        if err is not None:
            return err
        changes[rel] = (old, new)
        block = blocks[did] = _parse_blocks(new.splitlines())[0]
        row = f"{did} | {truncate_intent(_intent_of(block))} | {len(block['files'])}"
        manifest_lines = [row if line.startswith(f"{did} | ") else line for line in manifest_lines]
    changes[sac_domains_index_rel_posix(root)] = (manifest, "\n".join(manifest_lines) + "\n")

    domains = [blocks.get(d["domain_id"], d) for d in parse_sac_domains(root)]
    rejected = _layer_regressions(root, domains)
    if rejected:
        return _error("drawer_apply_rejected", "change adds directive-layer findings.", problems=rejected)
    return {"changes": changes, "approval_required": f"APROVAR SAC FIELDS {','.join(sorted(rows))}"}


# SAC:ARCH: RULE - plan_meta: MUST validate meta fields against the closed schema before planning edits.
def plan_meta(root: str, items: list[str]) -> dict[str, Any]:
    """Change set/remove (`none`) of index preamble settings (INDEX_META_KEYS), checked before any write."""
    gate = _split_gate(root)
    if gate is not None:
        return gate
    wanted, err = _parse_meta_items(items)
    if err is not None:
        return err
    try:
        manifest, _template, _cards = _manifest(root)
    except DomainIndexError as exc:
        return {**exc.payload, "mode": "drawer-apply"}
    for key, value in wanted.items():
        problem = _meta_value_problem(root, key, value)
        if problem is not None:
            return problem
    lines = manifest.splitlines()
    meta: list[dict[str, Any]] = []
    for key in (k for k in INDEX_META_KEYS if k in wanted):
        hits = [i for i, line in enumerate(lines) if line.startswith(f"{key}:")]
        if len(hits) > 1:
            return _error("meta_duplicate", f"index has {len(hits)} `{key}:` lines; fix the duplicate first.", key=key)
        old = lines[hits[0]][len(key) + 1 :].strip() if hits else None
        new = wanted[key]
        if old == new:
            continue
        if hits and new is not None:
            lines[hits[0]] = f"{key}: {new}"
        elif hits:
            del lines[hits[0]]
        elif new is not None:
            anchors = ("format:", "sac_drawer:", *(f"{k}:" for k in INDEX_META_KEYS[: INDEX_META_KEYS.index(key)]))
            at = max((i for i, line in enumerate(lines) if line.startswith(anchors)), default=None)
            if at is None:
                return _error("drawer_spec_invalid", "split-v1 manifest has no `sac_drawer:` line to anchor settings.")
            lines.insert(at + 1, f"{key}: {new}")
        else:
            continue  # remove of an absent key: nothing to change
        meta.append({"key": key, "op": "add" if old is None else "remove" if new is None else "replace",
                     "old": old, "new": new})
    return {
        "changes": {sac_domains_index_rel_posix(root): (manifest, "\n".join(lines) + "\n")},
        "approval_required": f"APROVAR SAC META {','.join(sorted(wanted))}",
        "meta": meta,
    }


def _parse_meta_items(items: list[str]) -> tuple[dict[str, str | None], dict[str, Any] | None]:
    wanted: dict[str, str | None] = {}
    for item in items:
        key, sep, value = item.partition("=")
        key, value = key.strip(), value.strip()
        if key not in INDEX_META_KEYS:
            return {}, _error("meta_key_unsupported", f"--meta {item!r}: key not in {', '.join(INDEX_META_KEYS)}.",
                              supported=list(INDEX_META_KEYS))
        if not sep or not value or key in wanted:
            return {}, _error("meta_invalid", f"--meta {item!r}: use one `key=value` per key (`none` removes).")
        wanted[key] = None if value.lower() == "none" else value
    return wanted, None


def _meta_value_problem(root: str, key: str, value: str | None) -> dict[str, Any] | None:
    """Explicit refusal for a value the index checks would reject after the write."""
    if value is None:
        return None
    if key == "context_max_bytes" and parse_context_max_bytes(value) is None:
        return _error("meta_value_invalid", f"context_max_bytes={value!r}: integer >= 512 required.", key=key)
    if key == "ui_locale":
        rel = parse_ui_locale_path(value)
        if rel is None:
            return _error(
                "meta_value_invalid",
                f"ui_locale={value!r}: repo-relative path (.json/.arb/.dart/.ts/.js) required.",
                key=key,
            )
        if not os.path.isfile(os.path.join(root, rel)):
            return _error(
                "meta_value_invalid",
                f"ui_locale={rel!r}: file does not exist.",
                key=key,
                not_a_file=rel,
            )
    if key == "scan_ignore":
        valid, invalid = split_scan_ignore(value)
        missing = [rel for rel in valid if not os.path.isdir(os.path.join(root, rel))]
        if invalid or missing or not valid:
            return _error("meta_value_invalid", "scan_ignore entries must be existing repo-relative directories.",
                          key=key, invalid=invalid, not_a_directory=missing)
        hits = files_under(parse_sac_domains(root), frozenset(normalize_repo_path(rel) for rel in valid))
        if hits:
            return _error("meta_files_ignored", "domain files: would fall inside an ignored directory.",
                          key=key, files=[f"{did}:{rel}" for did, rel in hits])
    return None


def _parse_field_table(table_text: str) -> tuple[dict[str, list[tuple[str, str | None]]], dict[str, Any] | None]:
    """Rows `| domain_id | field | value |` grouped per domain in table order (`none` = remove)."""
    rows: dict[str, list[tuple[str, str | None]]] = {}
    for number, raw in enumerate(_lf(table_text).splitlines(), 1):
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("`").strip().replace("\\|", "|") for c in _CELL_SPLIT_RE.split(line.strip("|"))]
        if not cells[0] or cells[0] == "domain_id" or set(cells[0]) <= set("-: "):
            continue  # header / separator
        if len(cells) != 3 or not cells[2]:
            return {}, _error("field_table_invalid", f"row {number}: expected `| domain_id | field | value |`.")
        did, field, value = cells
        if field not in FIELD_TABLE_FIELDS:
            return {}, _error("field_table_field_unsupported", f"row {number}: field {field!r} not settable here.",
                              supported=list(FIELD_TABLE_FIELDS))
        if any(f == field for f, _v in rows.get(did, [])):
            return {}, _error("field_table_invalid", f"row {number}: duplicate {did}.{field}.")
        removal = value.lower() == "none"
        if removal and field == "intent":
            return {}, _error("field_table_invalid", f"row {number}: intent cannot be removed.")
        rows.setdefault(did, []).append((field, None if removal else value))
    if not rows:
        return {}, _error("field_table_invalid", "table has no `| domain_id | field | value |` rows.")
    return rows, None


def _set_fields(old: str, did: str, rel: str, fields: list[tuple[str, str | None]]) -> tuple[str, dict[str, Any] | None]:
    """Drawer text with each field set, removed or inserted right after `## <domain_id>` (table order)."""
    lines = old.splitlines()
    header = next((i for i, line in enumerate(lines) if line.rstrip() == f"## {did}"), None)
    if header is None:
        return "", _error("drawer_spec_invalid", f"{rel} has no `## {did}` header.")
    insert_at = header + 1
    for field, value in fields:
        hits = [i for i, line in enumerate(lines) if line.startswith(f"- {field}:")]
        if len(hits) > 1:
            return "", _error("drawer_spec_invalid", f"{rel} has more than one `- {field}:` line.")
        if hits and value is not None:
            lines[hits[0]] = f"- {field}: {value}"
        elif hits:
            del lines[hits[0]]
            insert_at -= 1 if hits[0] < insert_at else 0
        elif value is not None:
            lines.insert(insert_at, f"- {field}: {value}")
            insert_at += 1
    return "\n".join(lines) + "\n", None


# SAC:ARCH: RULE - apply_plan: MUST apply drawer edits all-or-nothing and abort on any failed expectation.
def apply_plan(
    root: str, plan: dict[str, Any], write: bool, expect: list[tuple[str, str | None]] | None = None
) -> dict[str, Any]:
    """Diff (dry run) or write a plan; manifest is written last; index findings roll the write back."""
    if plan.get("error"):
        return {**plan, "mode": "drawer-apply"}
    manifest_rel = sac_domains_index_rel_posix(root)
    changed = {rel: pair for rel, pair in plan["changes"].items() if pair[0] != pair[1]}
    diff: list[str] = []
    for rel, (old, new) in changed.items():
        diff += difflib.unified_diff(
            (old or "").splitlines(), new.splitlines(), f"a/{rel}", f"b/{rel}", lineterm=""
        )
    texts = _target_texts(root, changed, manifest_rel)
    fields, old_unparsed = _field_changes(changed, manifest_rel)
    payload: dict[str, Any] = {
        "mode": "drawer-apply",
        "write": write,
        "changed": sorted(changed),
        "unchanged": sorted(set(plan["changes"]) - set(changed)),
        "diff": diff,
        "fields": fields,
        "eol": _eol_report(root, texts),
        "approval_required": plan["approval_required"] if changed else "none",
    }
    if old_unparsed:
        payload["fields_old_unparsed"] = old_unparsed
    if "meta" in plan:
        payload["meta"] = plan["meta"]
    failures = _expect_failures(plan["changes"], manifest_rel, expect or [])
    if failures:
        return {**payload, "error": True, "code": "drawer_expect_failed",
                "message": "planned drawers do not satisfy --expect; nothing written.", "failures": failures}
    if not write:
        return payload
    before = set(check_domain_index(root))
    snapshot: list[tuple[str, str | None, list[str]]] = []
    try:
        _write_texts(root, texts, manifest_rel, snapshot)
    except OSError as exc:
        return {**payload, **_restore(root, snapshot), "error": True, "code": "drawer_apply_write_failed",
                "message": str(exc)}
    findings = [f for f in check_domain_index(root) if f not in before]
    if findings:
        return {**payload, **_restore(root, snapshot), "error": True, "code": "drawer_apply_index_invalid",
                "problems": findings}
    return payload


def _field_changes(
    changed: dict[str, tuple[str | None, str]], manifest_rel: str
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Per-field add/replace/remove for each changed drawer; old drawers that no longer parse are listed."""
    out: list[dict[str, Any]] = []
    old_unparsed: dict[str, str] = {}
    for rel in sorted(changed):
        if rel == manifest_rel:
            continue
        old_text, new_text = changed[rel]
        new_block = _parse_blocks(new_text.splitlines())[0]
        old_block = None
        if old_text is not None:
            try:
                old_block = _parse_blocks(old_text.splitlines())[0]
            except DomainIndexError as exc:
                old_unparsed[rel] = exc.payload["code"]
        old_seen = old_block["_fields_seen"] if old_block else set()
        for key in sorted(old_seen | new_block["_fields_seen"]):
            old_value = _field_value(old_block, key) if key in old_seen else None
            new_value = _field_value(new_block, key) if key in new_block["_fields_seen"] else None
            if old_value == new_value:
                continue
            op = "add" if old_value is None else "remove" if new_value is None else "replace"
            out.append({"domain_id": new_block["domain_id"], "field": key, "op": op, "old": old_value, "new": new_value})
    return out, old_unparsed


def _expect_failures(
    changes: dict[str, tuple[str | None, str]], manifest_rel: str, expect: list[tuple[str, str | None]]
) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    if not expect:
        return failures
    for rel in sorted(changes):
        if rel == manifest_rel:
            continue
        block = _parse_blocks(changes[rel][1].splitlines())[0]
        for key, value in expect:
            actual = _field_value(block, key) if key in block["_fields_seen"] else None
            if actual is None or (value is not None and actual != value):
                failures.append({"domain_id": block["domain_id"], "field": key,
                                 "expected": "(present)" if value is None else value, "actual": actual})
    return failures


def _field_value(block: dict[str, Any], key: str) -> str:
    """Field as written (lists joined with `, `); comparable with `--expect field=value`."""
    if key in _LIST_FIELDS:
        return ", ".join(block[_LIST_FIELDS[key]])
    if key in _CSV_FIELDS:
        return ", ".join(block[_CSV_FIELDS[key]])
    if key == "context_scenarios":
        return str(block.get("context_scenarios_raw", ""))
    return str(block.get(key, ""))


def _target_texts(
    root: str, changed: dict[str, tuple[str | None, str]], manifest_rel: str
) -> dict[str, str]:
    """Text to write per changed file, in its own EOL (new files follow the manifest)."""
    default = _eol(root, manifest_rel) or "\n"
    return {rel: new.replace("\n", _eol(root, rel) or default) for rel, (_old, new) in changed.items()}


def _eol_report(root: str, texts: dict[str, str]) -> dict[str, dict[str, Any]]:
    report: dict[str, dict[str, Any]] = {}
    for rel in sorted(texts):
        raw = _read_raw(root, rel)
        text = texts[rel]
        report[rel] = {
            "eol": "CRLF" if "\r\n" in text else "LF",
            "cr_before": None if raw is None else raw.count("\r"),
            "cr_after": text.count("\r"),
            "lines": text.count("\n"),
        }
    return report


def _write_texts(
    root: str, texts: dict[str, str], manifest_rel: str, snapshot: list[tuple[str, str | None, list[str]]]
) -> None:
    """Write drawers then the manifest; `snapshot` gets (rel, old raw | None, dirs created) before each write."""
    for rel in sorted(texts, key=lambda r: r == manifest_rel):
        path = os.path.join(root, rel)
        created: list[str] = []
        parent = os.path.dirname(path)
        while parent and not os.path.isdir(parent):
            created.append(parent)
            parent = os.path.dirname(parent)
        snapshot.append((rel, _read_raw(root, rel), created))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(texts[rel])


def _restore(root: str, snapshot: list[tuple[str, str | None, list[str]]]) -> dict[str, Any]:
    """Undo _write_texts (files already equal to their old state are left alone).

    Returns {"rolled_back": True} or {"rolled_back": False, "restore_failures": [...]}; never silent.
    """
    failures: list[str] = []
    for rel, old_raw, created in reversed(snapshot):
        path = os.path.join(root, rel)
        try:
            if _read_raw(root, rel) != old_raw:
                if old_raw is None:
                    os.remove(path)
                else:
                    with open(path, "w", encoding="utf-8", newline="") as fh:
                        fh.write(old_raw)
            for directory in created:  # deepest first
                os.rmdir(directory)
        except OSError as exc:
            failures.append(f"{rel}: {exc}")
    return {"rolled_back": True} if not failures else {"rolled_back": False, "restore_failures": failures}


def _split_gate(root: str) -> dict[str, Any] | None:
    if is_split_index(root):
        return None
    return _error("drawer_apply_requires_split", "drawer-apply writes split-v1 drawers; run split-domains first.")


def _manifest(root: str) -> tuple[str, str, list[dict[str, Any]]]:
    rel = sac_domains_index_rel_posix(root)
    text = _read_lf(root, rel) or ""
    template, cards = _parse_manifest_text(text, index_rel=rel)
    return text, template, cards


def _cross_domain_regressions(root: str, domains: list[dict[str, Any]]) -> list[str]:
    """`uncontracted_cross_domain_symbol` the proposed domains would add (existing ones stay with validate)."""
    from sac_validate import find_cross_domain_violations

    after = find_cross_domain_violations(root, domains=domains)
    if not after:
        return []
    before = {(v["file"], v["symbol"]) for v in find_cross_domain_violations(root)}
    return [f"uncontracted_cross_domain_symbol file={v['file']} symbol={v['symbol']} domains={','.join(v['domains'])}"
            for v in after if (v["file"], v["symbol"]) not in before]


def _layer_regressions(root: str, domains: list[dict[str, Any]]) -> list[str]:
    before = set(check_directive_layer(root, parse_sac_domains(root)))
    return [p for p in check_directive_layer(root, domains) if p not in before]


def _read_raw(root: str, rel: str) -> str | None:
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def _read_lf(root: str, rel: str) -> str | None:
    raw = _read_raw(root, rel)
    return None if raw is None else _lf(raw)


def _eol(root: str, rel: str) -> str | None:
    """EOL of an existing file, from its first line break; None when absent or single-line."""
    raw = _read_raw(root, rel)
    if raw is None or "\n" not in raw:
        return None
    return "\r\n" if raw[raw.index("\n") - 1 : raw.index("\n")] == "\r" else "\n"


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def _error(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"error": True, "code": code, "message": message, "mode": "drawer-apply", **extra}
