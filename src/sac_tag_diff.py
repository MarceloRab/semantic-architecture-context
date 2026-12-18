"""SAC tag-set diff (deterministic, stdlib-only): what a git range does to `SAC:` lines themselves.

Run from the repo root:
  python src/sac_scan.py tag-diff --range --cached|<base>..<head> [--domain <domain_id>] --root .
or via env vars:
  SAC_TAG_DIFF_RANGE=--cached|<base>..<head> [SAC_TAG_DIFF_DOMAIN=<domain_id>] python -m src.sac_tag_diff

The tag lines in the source are the SSOT. Per touched file the tool parses every `SAC:` line on the
BASE and HEAD side (HEAD = the range head, or the index for --cached; BASE = the range base, or HEAD
for --cached) and compares the sets of keys (file, symbol, tag_type):
  removed  key on BASE, absent on HEAD; `symbol_present` = the symbol name still appears in HEAD outside SAC lines
  added    key on HEAD, absent on BASE
  changed  same key, different trigger / constraint / verify / replacement (or different multiplicity)
  unparsed files whose count of `SAC:` lines that did not parse differs between BASE and HEAD
Only the sentinel gates the exit code: a tag removed while its symbol is still present in the file.
A removal whose symbol name is gone from the file is reported, not blocked.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from sac_engine import _DEFAULT_EXTS, _parse_line  # noqa: E402

_TAG_TYPES = frozenset({"ARCH", "REGR", "DEPRECATED", "UI"})


def _git(*args: str, root: str | None = None) -> str:
    done = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=root or None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def _content_ref(rng: str) -> str:
    """Revision prefix for `git show <ref>:path` on the new side of the range."""
    if rng == "--cached":
        return ""
    base, sep, head = rng.partition("..")
    if not (base and sep and head) or head.startswith("."):
        raise ValueError(f"unsupported range {rng!r}: use --cached or <base>..<head>")
    return head


def _domain_files(domain_id: str, root: str) -> set[str]:
    from sac_domains import resolve_domain

    domain, err = resolve_domain(root, domain_id, mode="tag_diff")
    if err is not None:
        raise ValueError(err.get("message") or err.get("code") or f"domain_not_found: {domain_id}")
    return {str(f).replace("\\", "/") for f in (domain or {}).get("files") or []}


def _tags(text: str) -> tuple[dict[tuple[str, str], list[tuple]], int]:
    """({(symbol, tag_type): sorted tag bodies}, count of SAC lines that did not parse into a known tag)."""
    found: dict[tuple[str, str], list[tuple]] = {}
    unparsed = 0
    for raw in text.splitlines():
        if "SAC:" not in raw:
            continue
        tag, _ = _parse_line(raw)
        if tag is None or tag.tag_type not in _TAG_TYPES:
            unparsed += 1
            continue
        if tag.tag_type == "UI":
            body = (
                tag.trigger,
                tag.constraint,
                tuple(tag.ui_screens),
                tuple(tag.ui_triggers),
                tuple(tag.ui_domains),
                tuple(tag.ui_keys),
            )
        else:
            body = (tag.trigger, tag.constraint, tuple(tag.verify), tag.replacement or "")
        found.setdefault((tag.symbol, tag.tag_type), []).append(body)
    for bodies in found.values():
        bodies.sort()
    return found, unparsed


def _symbol_present(symbol: str, head_text: str) -> bool:
    name = re.escape(symbol.rsplit(".", 1)[-1])
    return any(re.search(rf"\b{name}\b", line) for line in head_text.splitlines() if "SAC:" not in line)


def _touched(rng: str, root: str) -> dict[str, str]:
    """path -> git status letter (A/C/D/M/T) of the range; renames are reported as delete + add."""
    out = _git("diff", "--name-status", "--no-renames", "--no-color", "--no-ext-diff", rng, "--", root=root)
    files = {}
    for line in out.splitlines():
        status, _, path = line.partition("\t")
        if status and path:
            files[path] = status[0]
    return files


def _show(ref: str, path: str, root: str) -> str:
    return _git("show", f"{ref}:{path}", root=root)


def _domain_files_at(ref: str, domain_id: str, root: str) -> set[str]:
    """Resolve domain files from git at a given ref (handles files deleted at HEAD)."""
    from sac_domains import (
        _EMBEDDED_DOMAINS_REL,
        _STANDALONE_DOMAINS_REL,
        _SPLIT_MARKER_RE,
        _drawer_template,
        _parse_blocks,
    )

    manifest_text = None
    for rel_path in (_STANDALONE_DOMAINS_REL.replace("\\", "/"), _EMBEDDED_DOMAINS_REL.replace("\\", "/")):
        try:
            manifest_text = _git("show", f"{ref}:{rel_path}", root=root)
            break
        except RuntimeError:
            continue
    if not manifest_text:
        return set()

    if _SPLIT_MARKER_RE.search(manifest_text):
        try:
            template = _drawer_template(manifest_text)
            drawer_path = template.replace("{domain_id}", domain_id).replace("\\", "/")
            drawer_text = _git("show", f"{ref}:{drawer_path}", root=root)
            blocks = _parse_blocks(drawer_text.splitlines())
        except Exception:
            return set()
    else:
        blocks = _parse_blocks(manifest_text.splitlines())

    domain_id_clean = domain_id.strip().lower()
    for block in blocks:
        if str(block.get("domain_id", "")).strip().lower() == domain_id_clean:
            return {str(f).replace("\\", "/") for f in block.get("files") or []}
    return set()


def diff_range(rng: str, domain: str = "", root: str | None = None) -> dict:
    repo_root = os.path.abspath(root or os.getcwd())
    head_ref = _content_ref(rng)
    base_ref = "HEAD" if rng == "--cached" else rng.partition("..")[0]
    touched = _touched(rng, repo_root)
    if domain:
        wanted: set[str] = set()
        head_err = None
        try:
            wanted.update(_domain_files(domain, repo_root))
        except Exception as exc:
            head_err = exc
        if base_ref:
            wanted.update(_domain_files_at(base_ref, domain, repo_root))
        if head_ref:
            wanted.update(_domain_files_at(head_ref, domain, repo_root))
        if not wanted and head_err:
            raise head_err
        touched = {p: s for p, s in touched.items() if p in wanted}
    report = {"range": rng, "domain": domain or None, "files": [], "removed": [], "added": [], "changed": [], "unparsed": []}
    for path in sorted(touched):
        if os.path.splitext(path)[1] not in _DEFAULT_EXTS:
            continue
        status = touched[path]
        base_text = "" if status == "A" else _show(base_ref, path, repo_root)
        head_text = "" if status == "D" else _show(head_ref, path, repo_root)
        base, base_bad = _tags(base_text)
        head, head_bad = _tags(head_text)
        report["files"].append(path)
        for symbol, tag_type in sorted(base.keys() - head.keys()):
            report["removed"].append({
                "file": path,
                "symbol": symbol,
                "tag_type": tag_type,
                "symbol_present": _symbol_present(symbol, head_text),
            })
        for symbol, tag_type in sorted(head.keys() - base.keys()):
            report["added"].append({"file": path, "symbol": symbol, "tag_type": tag_type})
        for symbol, tag_type in sorted(base.keys() & head.keys()):
            if base[(symbol, tag_type)] != head[(symbol, tag_type)]:
                report["changed"].append({"file": path, "symbol": symbol, "tag_type": tag_type})
        if base_bad != head_bad:
            report["unparsed"].append({"file": path, "base": base_bad, "head": head_bad})
    report["sentinel"] = [r for r in report["removed"] if r["symbol_present"]]
    report["exit"] = 1 if report["sentinel"] else 0
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SAC tag-set diff sentinel.")
    parser.add_argument("--range", dest="rng", default=os.environ.get("SAC_TAG_DIFF_RANGE", "").strip(), help="Git range: --cached or <base>..<head>.")
    parser.add_argument("--domain", default=os.environ.get("SAC_TAG_DIFF_DOMAIN", "").strip(), help="Optional domain_id filter.")
    parser.add_argument("--root", default=os.getcwd(), help="Project root (default: current working directory).")
    args = parser.parse_args(argv)
    rng = (args.rng or "").strip()
    if not rng:
        print("error: set --range (or SAC_TAG_DIFF_RANGE) to --cached or <base>..<head>", file=sys.stderr)
        return 2
    try:
        report = diff_range(rng, (args.domain or "").strip(), root=args.root)
    except (RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return report["exit"]


if __name__ == "__main__":
    sys.exit(main())
