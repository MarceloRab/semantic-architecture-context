"""audit-refs: live references to retired keys, by class. Stdlib-only, deterministic.

A key is a literal, case-sensitive string (a path, a skill or a symbol being archived). Every text
file under root is searched, `.context/` and docs included. Each hit gets exactly one class, first
match wins:

  history   path matches a --history glob (e.g. `.context/archive/**`): allowed, kept for the record
  excepted  path matches an --except glob: declared exception
  skill     a path segment is `skills` or the file is `SKILL.md`
  code      extension scanned by the engine for SAC tags
  doc       anything else

`code`, `skill` and `doc` hits are live references (exit 1). Globs are fnmatch over repo-relative
POSIX paths (`*` crosses `/`). Skipped files are reported, never dropped silently.
"""

from __future__ import annotations

import fnmatch
import os
import re
import tempfile
from typing import Any

from sac_engine import (
    _DEFAULT_EXTS,
    TOK,
    _cached_file_declarations,
    _tag_matches_owner,
    scan,
)

LIVE_CLASSES = ("code", "skill", "doc")
CLASSES = ("history", "excepted", *LIVE_CLASSES)
_SKIP_DIRS = frozenset(
    {".git", "node_modules", "__pycache__", ".dart_tool", ".venv", ".pub-cache", "Pods", ".gradle",
     "build", "dist", "coverage", "vendor", ".sac"}
)
_MAX_FILE_BYTES = 2 * 1024 * 1024


# SAC:ARCH: RULE - audit_refs: MUST report references read-only and never modify files while auditing.
def audit_refs(root: str, keys: list[str], history: list[str], excepted: list[str]) -> dict[str, Any]:
    """Hits per class (`<file>:<line>: <key>`), live count and skipped files."""
    from sac_domains import is_scan_ignored, scan_ignore_keys

    ignored = scan_ignore_keys(root)
    hits: dict[str, list[str]] = {name: [] for name in CLASSES}
    skipped: dict[str, list[str]] = {"binary": [], "too_large": [], "undecodable": [], "unreadable": []}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in _SKIP_DIRS and not is_scan_ignored(root, os.path.join(dirpath, d), ignored)
        )
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            text, reason = _read_text(path)
            if reason is not None:
                skipped[reason].append(rel)
                continue
            found = [(n, key) for n, line in enumerate(text.splitlines(), 1) for key in keys if key in line]
            if found:
                hits[_classify(rel, history, excepted)] += [f"{rel}:{n}: {key}" for n, key in found]
    live = sum(len(hits[c]) for c in LIVE_CLASSES)
    return {"mode": "audit-refs", "keys": keys, "live": live, "classes": hits,
            "skipped": {k: v for k, v in skipped.items() if v}}


# SAC:ARCH: RULE - render_audit_refs: MUST keep audit rendering deterministic and free of environment data.
def render_audit_refs(report: dict[str, Any]) -> str:
    lines: list[str] = []
    for name in CLASSES:
        entries = report["classes"][name]
        lines.append(f"{name} ({len(entries)}):")
        lines += [f"  {entry}" for entry in entries]
    for reason, files in report["skipped"].items():
        lines.append(f"skipped {reason} ({len(files)}):")
        lines += [f"  {f}" for f in files]
    lines.append(f"live: {report['live']}")
    return "\n".join(lines)


def _classify(rel: str, history: list[str], excepted: list[str]) -> str:
    if any(fnmatch.fnmatchcase(rel, g) for g in history):
        return "history"
    if any(fnmatch.fnmatchcase(rel, g) for g in excepted):
        return "excepted"
    if "skills" in rel.split("/")[:-1] or os.path.basename(rel) == "SKILL.md":
        return "skill"
    if os.path.splitext(rel)[1].lower() in _DEFAULT_EXTS:
        return "code"
    return "doc"


def _read_text(path: str) -> tuple[str, str | None]:
    """(text, None) or ("", reason) with reason in binary | too_large | undecodable | unreadable."""
    try:
        if os.path.getsize(path) > _MAX_FILE_BYTES:
            return "", "too_large"
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return "", "unreadable"
    if b"\0" in raw[:8192]:
        return "", "binary"
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        return "", "undecodable"


_CANONICAL_HEADER_RE = re.compile(
    r"^(\s*(?://|#)\s*SAC:(?:ARCH|REGR|DEPRECATED|UI):\s+\S+\s+-\s+)([^:]+)(:\s*.*)$"
)
_LEGACY_HEADER_RE = re.compile(
    r"^(\s*(?://|#)\s*SAC:REGR:\s+\S+\s+-\s+If modifying\s+)([^,]+)(,.*)$",
    re.IGNORECASE,
)
_VERIFY_CLAUSE_RE = re.compile(
    r"(\bverify:\s*)(" + TOK + r"(?:\s*,\s*" + TOK + r")*)(\s*[.;]*\s*)$",
    re.IGNORECASE,
)
_UI_TRIGGERS_CLAUSE_RE = re.compile(
    r"(\btriggers:\s*)(" + TOK + r"(?:\s*,\s*" + TOK + r")*)",
    re.IGNORECASE,
)
_REPLACEMENT_CLAUSE_RE = re.compile(
    r"(\breplacement:\s*)([A-Za-z0-9_.$:/-]*[A-Za-z0-9_$/-])(\.?\s*)$",
    re.IGNORECASE,
)
_DRAWER_HEADER_RE = re.compile(r"^##\s+(.+?)\s*$")
_DRAWER_ANCHORS_RE = re.compile(r"^(- anchor_symbols:\s*)(.+)$")
_DRAWER_CLAIM_RE = re.compile(r"^(\s*-\s*)([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|(.*)$")


def _split_eol(raw_line: str) -> tuple[str, str]:
    if raw_line.endswith("\r\n"):
        return raw_line[:-2], "\r\n"
    if raw_line.endswith("\n"):
        return raw_line[:-1], "\n"
    return raw_line, ""


def _atomic_write_text(path: str, content: str) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(prefix=".sac_tmp_", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
            fh.write(content)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _matches_declared_header(tag: Any, old: str) -> bool:
    if "." in old:
        owner_old, member_old = old.rsplit(".", 1)
        return tag.symbol == old or (
            tag.symbol == member_old and _tag_matches_owner(tag, owner_old)
        )
    return tag.symbol == old or (
        "." in tag.symbol and tag.symbol.rsplit(".", 1)[-1] == old
    )


def _rewrite_header_symbol(tag_symbol: str, old: str, new: str) -> str:
    if "." in tag_symbol and "." not in new:
        return f"{tag_symbol.rsplit('.', 1)[0]}.{new}"
    if "." not in tag_symbol and "." in old and "." in new:
        return new.rsplit(".", 1)[-1]
    return new


def _rewrite_ref_token(
    token: str,
    old: str,
    new: str,
    *,
    target_norm: str | None,
    target_owners: set[str],
    in_target_file: bool,
    is_homonym_bare: bool = False,
) -> tuple[str, bool]:
    if token == old:
        if "." not in old and is_homonym_bare and not in_target_file:
            return token, True
        return new, False
    if "." not in old and "." in token:
        owner, member = token.rsplit(".", 1)
        if member == old and (target_norm is None or owner in target_owners):
            return f"{owner}.{new.rsplit('.', 1)[-1]}", False
    if "." in old and "." not in token:
        if token == old.rsplit(".", 1)[-1] and (target_norm is None or in_target_file):
            return new.rsplit(".", 1)[-1], False
    return token, False


def _rewrite_drawer_symbol(
    token: str,
    old: str,
    new: str,
    *,
    target_norm: str | None,
    target_owners: set[str],
) -> str:
    if token == old:
        if "." in old and "." not in new:
            return f"{old.rsplit('.', 1)[0]}.{new}"
        return new
    if "." not in old and "." in token:
        owner, member = token.rsplit(".", 1)
        if member == old and (target_norm is None or owner in target_owners):
            return f"{owner}.{new.rsplit('.', 1)[-1]}"
    if "." in old and "." not in token:
        if token == old.rsplit(".", 1)[-1]:
            return new.rsplit(".", 1)[-1]
    return token


def _collect_target_owners(
    all_tags: list[Any],
    *,
    root: str,
    old: str,
    target_rel: str | None,
    target_norm: str | None,
) -> set[str]:
    from sac_domains import normalize_repo_path, relativize_under_root

    owners: set[str] = set()
    if "." in old:
        owners.add(old.rsplit(".", 1)[0])
    if target_norm is None or target_rel is None:
        return owners
    owners.add(os.path.splitext(os.path.basename(target_rel))[0])
    for tag in all_tags:
        rel = relativize_under_root(root, tag.file)
        if normalize_repo_path(rel) != target_norm:
            continue
        if not _matches_declared_header(tag, old):
            continue
        if "." in tag.symbol:
            owners.add(tag.symbol.rsplit(".", 1)[0])
        for span in _cached_file_declarations(tag.file):
            if span.kind == "class-like" and span.start_line <= tag.line <= span.end_line:
                owners.add(span.name)
            elif (
                span.start_line >= tag.line
                and span.name == tag.symbol
                and "." in span.qualified_name
            ):
                owners.add(span.qualified_name.rsplit(".", 1)[0])
    return owners


def _rewrite_tag_line(
    raw_line: str,
    tag: Any,
    *,
    old: str,
    new: str,
    in_target_file: bool,
    target_norm: str | None,
    target_owners: set[str],
    is_homonym_bare: bool = False,
) -> tuple[str, list[str], list[dict[str, Any]]]:
    body, eol = _split_eol(raw_line)
    kinds: list[str] = []
    ambiguous: list[dict[str, Any]] = []

    if (target_norm is None or in_target_file) and _matches_declared_header(tag, old):
        new_header_sym = _rewrite_header_symbol(tag.symbol, old, new)
        if new_header_sym != tag.symbol:
            hdr = _CANONICAL_HEADER_RE.match(body) or _LEGACY_HEADER_RE.match(body)
            if hdr and hdr.group(2).strip() == tag.symbol:
                updated_cell = hdr.group(2).replace(tag.symbol, new_header_sym, 1)
                body = hdr.group(1) + updated_cell + hdr.group(3)
                kinds.append("tag_header")

    if tag.tag_type == "REGR" and tag.verify:
        vm = _VERIFY_CLAUSE_RE.search(body)
        if vm:
            parts = re.split(r"(\s*,\s*)", vm.group(2))
            changed_verify = False
            for idx in range(0, len(parts), 2):
                tok = parts[idx].strip()
                if not tok:
                    continue
                rewritten, is_ambiguous = _rewrite_ref_token(
                    tok,
                    old,
                    new,
                    target_norm=target_norm,
                    target_owners=target_owners,
                    in_target_file=in_target_file,
                    is_homonym_bare=is_homonym_bare,
                )
                if is_ambiguous:
                    ambiguous.append({"kind": "verify", "token": tok})
                elif rewritten != tok:
                    parts[idx] = parts[idx].replace(tok, rewritten, 1)
                    changed_verify = True
            if changed_verify:
                body = body[: vm.start(2)] + "".join(parts) + body[vm.end(2) :]
                kinds.append("tag_verify")

    if tag.tag_type == "UI" and tag.ui_triggers:
        tm = _UI_TRIGGERS_CLAUSE_RE.search(body)
        if tm:
            parts = re.split(r"(\s*,\s*)", tm.group(2))
            changed_triggers = False
            for idx in range(0, len(parts), 2):
                tok = parts[idx].strip()
                if not tok:
                    continue
                rewritten, is_ambiguous = _rewrite_ref_token(
                    tok,
                    old,
                    new,
                    target_norm=target_norm,
                    target_owners=target_owners,
                    in_target_file=in_target_file,
                    is_homonym_bare=is_homonym_bare,
                )
                if is_ambiguous:
                    ambiguous.append({"kind": "ui_trigger", "token": tok})
                elif rewritten != tok:
                    parts[idx] = parts[idx].replace(tok, rewritten, 1)
                    changed_triggers = True
            if changed_triggers:
                body = body[: tm.start(2)] + "".join(parts) + body[tm.end(2) :]
                kinds.append("ui_trigger")

    if tag.tag_type == "DEPRECATED" and tag.replacement is not None:
        rm = _REPLACEMENT_CLAUSE_RE.search(body)
        if rm:
            tok = rm.group(2)
            rewritten, is_ambiguous = _rewrite_ref_token(
                tok,
                old,
                new,
                target_norm=target_norm,
                target_owners=target_owners,
                in_target_file=in_target_file,
                is_homonym_bare=is_homonym_bare,
            )
            if is_ambiguous:
                ambiguous.append({"kind": "replacement", "token": tok})
            elif rewritten != tok:
                body = body[: rm.start(2)] + rewritten + body[rm.end(2) :]
                kinds.append("tag_replacement")

    return body + eol, kinds, ambiguous


# SAC:ARCH: RULE - rename_symbol: MUST propagate renames atomically through tags and SAC:UI triggers or abort untouched.
def rename_symbol(
    root: str,
    old: str,
    new: str,
    filepath: str | None = None,
    write: bool = False,
) -> dict[str, Any]:
    """Propagate a symbol rename across physical SAC comments and domain drawers."""
    from sac_domains import (
        domains_covering_filepath,
        drawer_abs_path,
        is_split_index,
        normalize_repo_path,
        parse_sac_domains,
        parse_sac_manifest,
        relativize_under_root,
        sac_domains_path,
    )

    old = (old or "").strip()
    new = (new or "").strip()
    all_tags = scan(root)

    declaring_files = sorted(
        {
            relativize_under_root(root, t.file)
            for t in all_tags
            if _matches_declared_header(t, old)
        }
    )
    if filepath is None and len(declaring_files) > 1:
        return {
            "error": True,
            "code": "ambiguous_rename_symbol",
            "old": old,
            "new": new,
            "candidates": declaring_files,
            "message": (
                f"Symbol '{old}' is declared in {len(declaring_files)} files; "
                "pass --path to disambiguate."
            ),
        }

    if filepath is not None:
        target_rel: str | None = relativize_under_root(root, filepath)
        target_norm: str | None = normalize_repo_path(target_rel)
    else:
        target_rel = declaring_files[0] if len(declaring_files) == 1 else None
        target_norm = normalize_repo_path(target_rel) if target_rel else None

    bare_member = old.rsplit(".", 1)[-1]
    bare_declaring_files = (
        declaring_files
        if "." not in old
        else sorted(
            {
                relativize_under_root(root, t.file)
                for t in all_tags
                if _matches_declared_header(t, bare_member)
            }
        )
    )
    is_homonym_bare = len(bare_declaring_files) > 1

    target_owners = _collect_target_owners(
        all_tags,
        root=root,
        old=old,
        target_rel=target_rel,
        target_norm=target_norm,
    )

    tags_by_file: dict[str, list[Any]] = {}
    for tag in all_tags:
        tags_by_file.setdefault(tag.file, []).append(tag)

    tag_updates = 0
    drawer_updates = 0
    files_changed: set[str] = set()
    changes: list[dict[str, Any]] = []
    ambiguous_refs: list[dict[str, Any]] = []

    for abs_path in sorted(tags_by_file):
        rel = relativize_under_root(root, abs_path)
        in_target_file = target_norm is not None and normalize_repo_path(rel) == target_norm
        try:
            with open(abs_path, "r", encoding="utf-8", errors="surrogateescape", newline="") as fh:
                lines = fh.read().splitlines(keepends=True)
        except OSError:
            continue

        file_changed = False
        seen_lines: set[int] = set()
        for tag in tags_by_file[abs_path]:
            idx = tag.line - 1
            if idx < 0 or idx >= len(lines) or idx in seen_lines:
                continue
            seen_lines.add(idx)
            before = lines[idx]
            after, kinds, line_ambiguous = _rewrite_tag_line(
                before,
                tag,
                old=old,
                new=new,
                in_target_file=in_target_file,
                target_norm=target_norm,
                target_owners=target_owners,
                is_homonym_bare=is_homonym_bare,
            )
            for ref in line_ambiguous:
                ambiguous_refs.append(
                    {
                        "file": rel,
                        "line": tag.line,
                        "symbol": tag.symbol,
                        "kind": ref["kind"],
                        "token": ref["token"],
                    }
                )
            if after != before:
                lines[idx] = after
                file_changed = True
                tag_updates += 1
                changes.append(
                    {
                        "file": rel,
                        "line": tag.line,
                        "kinds": kinds,
                        "before": before.rstrip("\r\n"),
                        "after": after.rstrip("\r\n"),
                    }
                )

        if file_changed:
            files_changed.add(rel)
            if write:
                _atomic_write_text(abs_path, "".join(lines))

    domains = parse_sac_domains(root, tolerant=True)
    if filepath is not None and target_rel is not None:
        in_scope_ids = set(domains_covering_filepath(domains, target_rel))
    else:
        in_scope_ids = {str(d.get("domain_id") or "") for d in domains if d.get("domain_id")}

    drawer_files: list[str] = []
    seen_drawer_paths: set[str] = set()
    index_path = sac_domains_path(root)
    if os.path.isfile(index_path):
        norm_idx = os.path.normcase(os.path.normpath(index_path))
        seen_drawer_paths.add(norm_idx)
        drawer_files.append(index_path)
    if is_split_index(root):
        for card in parse_sac_manifest(root):
            if card.get("domain_id") not in in_scope_ids or "sac_drawer" not in card:
                continue
            dpath = drawer_abs_path(root, card)
            norm_dp = os.path.normcase(os.path.normpath(dpath))
            if norm_dp not in seen_drawer_paths and os.path.isfile(dpath):
                seen_drawer_paths.add(norm_dp)
                drawer_files.append(dpath)

    for dpath in drawer_files:
        rel = relativize_under_root(root, dpath)
        try:
            with open(dpath, "r", encoding="utf-8", errors="surrogateescape", newline="") as fh:
                lines = fh.read().splitlines(keepends=True)
        except OSError:
            continue

        current_did: str | None = None
        in_claims = False
        file_changed = False
        for idx, raw_line in enumerate(lines):
            body, eol = _split_eol(raw_line)
            hdr = _DRAWER_HEADER_RE.match(body)
            if hdr:
                current_did = hdr.group(1).strip()
                in_claims = False
                continue
            if current_did not in in_scope_ids:
                continue

            anch = _DRAWER_ANCHORS_RE.match(body)
            if anch:
                in_claims = False
                parts = re.split(r"(\s*,\s*)", anch.group(2))
                changed_anchors = False
                for p_idx in range(0, len(parts), 2):
                    tok = parts[p_idx].strip()
                    if not tok:
                        continue
                    rewritten = _rewrite_drawer_symbol(
                        tok,
                        old,
                        new,
                        target_norm=target_norm,
                        target_owners=target_owners,
                    )
                    if rewritten != tok:
                        parts[p_idx] = parts[p_idx].replace(tok, rewritten, 1)
                        changed_anchors = True
                        drawer_updates += 1
                if changed_anchors:
                    new_line = anch.group(1) + "".join(parts) + eol
                    lines[idx] = new_line
                    file_changed = True
                    changes.append(
                        {
                            "file": rel,
                            "line": idx + 1,
                            "kinds": ["anchor_symbols"],
                            "before": body,
                            "after": new_line.rstrip("\r\n"),
                        }
                    )
                continue

            if re.match(r"^- coverage_claims:\s*$", body):
                in_claims = True
                continue
            if re.match(r"^- [a-z_]+:", body):
                in_claims = False
                continue

            if in_claims:
                cm = _DRAWER_CLAIM_RE.match(body)
                if not cm:
                    continue
                claim_fp = cm.group(6).strip().replace("\\", "/")
                if filepath is not None and normalize_repo_path(claim_fp) != target_norm:
                    continue
                sym_cell = cm.group(5)
                claim_sym = sym_cell.strip()
                rewritten = _rewrite_drawer_symbol(
                    claim_sym,
                    old,
                    new,
                    target_norm=target_norm,
                    target_owners=target_owners,
                )
                if rewritten != claim_sym:
                    new_sym_cell = sym_cell.replace(claim_sym, rewritten, 1)
                    new_body = (
                        f"{cm.group(1)}{cm.group(2)}|{cm.group(3)}|{cm.group(4)}|{new_sym_cell}|{cm.group(6)}"
                    )
                    lines[idx] = new_body + eol
                    file_changed = True
                    drawer_updates += 1
                    changes.append(
                        {
                            "file": rel,
                            "line": idx + 1,
                            "kinds": ["coverage_claims"],
                            "before": body,
                            "after": new_body,
                        }
                    )

        if file_changed:
            files_changed.add(rel)
            if write:
                _atomic_write_text(dpath, "".join(lines))

    return {
        "mode": "rename",
        "old": old,
        "new": new,
        "filepath": target_rel if filepath is not None else None,
        "write": bool(write),
        "tag_updates": tag_updates,
        "drawer_updates": drawer_updates,
        "files_changed": sorted(files_changed),
        "changes": changes,
        "ambiguous_refs": ambiguous_refs,
    }


# SAC:ARCH: RULE - render_rename: MUST show every planned edit before any rename is applied.
def render_rename(report: dict[str, Any]) -> str:
    if report.get("error"):
        lines = [f"error ({report.get('code')}): {report.get('message')}"]
        for cand in report.get("candidates") or []:
            lines.append(f"  candidate: {cand}")
        return "\n".join(lines)
    mode = "WRITE" if report.get("write") else "DRY-RUN"
    lines = [
        f"SAC rename [{mode}]: {report['old']} -> {report['new']} "
        f"(tags={report['tag_updates']}, drawers={report['drawer_updates']}, "
        f"files={len(report['files_changed'])})"
    ]
    for c in report.get("changes") or []:
        lines.append(f"  {c['file']}:{c['line']} [{','.join(c['kinds'])}]")
        lines.append(f"    - {c['before']}")
        lines.append(f"    + {c['after']}")
    if report.get("ambiguous_refs"):
        lines.append(
            f"  ambiguous refs skipped ({len(report['ambiguous_refs'])}; qualify as Owner.symbol or update manually):"
        )
        for ref in report["ambiguous_refs"]:
            lines.append(
                f"    ? {ref['file']}:{ref['line']} [{ref['kind']}] {ref['symbol']} -> {ref['token']}"
            )
    return "\n".join(lines)
