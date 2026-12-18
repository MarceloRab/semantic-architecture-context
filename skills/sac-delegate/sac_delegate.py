"""SAC delegate: manual architect/mason switch, hook guard and diff check.

Standalone on purpose: never imported by sac_scan.py, never part of validate or any default flow.

  on | off | status   install/remove the sac-mason agent (.claude/agents), the --settings launch file
                      and their .git/info/exclude entries
  freeze --table F    lint the table (sac_scan.py lint-tag), then freeze it plus a byte-exact baseline
                      (inside the git dir, never versioned)
  brief               mason brief from the frozen table: exact old/new strings, line, read window, EOL
  apply               architect-side write of the frozen table (no mason): every table file must equal its
                      baseline (written) or baseline+table (left as is), else nothing is written; then check
  guard               PreToolUse hook of sac-mason: JSON on stdin; exit 2 blocks; fails closed
  check               certify: working tree == baseline with the table applied (bytes, EOL included),
                      nothing else changed

Table = the sac-onboard TAG_DELTA table: | Operacao | Arquivo | Assinatura real | Linha atual | Linha nova | Justificativa |
Operations: ADD (insert the line directly above the signature), REPLACE and REMOVE (only SAC tag lines).
Domain index/drawer writes are NOT covered: they stay with the architect.

Exit codes: 0 ok; 1 not ready / check failed; 2 usage, infra or guard block.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_SRC = os.path.join(HERE, "agents", "sac-mason.md")
MARK = "# managed-by: sac_delegate.py"
LAUNCH_REL = ".claude/sac-delegate.settings.json"
AGENT_REL = ".claude/agents/sac-mason.md"
CELL_SPLIT = re.compile(r"(?<!\\)\|")
OPS = ("ADD", "REPLACE", "REMOVE")
ENV_NEEDED = {"CLAUDE_CODE_SUBAGENT_MODEL": "haiku", "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1"}
EXCLUDED = (AGENT_REL, LAUNCH_REL)
STATE_VERSION = 2  # v2: byte-exact baseline (EOL kept); v1 states are refused
# Split so this source never holds the literal marker: sac_scan validate reads it as a tag.
SAC_MARK = "SAC" + ":"


class DelegateError(Exception):
    pass


class Deny(Exception):
    pass


# --- orchestration -----------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("on", "off", "status", "guard", "check", "brief", "apply"):
        sub.add_parser(name)
    freeze = sub.add_parser("freeze")
    freeze.add_argument("--table", required=True, help="Approved TAG_DELTA table (markdown file).")
    freeze.add_argument("--spec", default=None, help="Approved drawer spec the table needs (claims/files:); passed to lint-tag.")
    handlers = {"on": cmd_on, "off": cmd_off, "status": cmd_status, "freeze": cmd_freeze, "guard": cmd_guard,
                "check": cmd_check, "brief": cmd_brief, "apply": cmd_apply}
    args = ap.parse_args(argv)
    try:
        return handlers[args.cmd](args)
    except (DelegateError, OSError, UnicodeDecodeError) as exc:
        print(f"sac-delegate: {exc}", file=sys.stderr)
        return 2


# --- commands ----------------------------------------------------------------------


def cmd_on(_args) -> int:
    root = _root()
    script = _script_rel(root)
    dest = os.path.join(root, AGENT_REL)
    if os.path.isfile(dest) and MARK not in _read(dest):
        raise DelegateError(f"{AGENT_REL} exists and is not managed by sac_delegate.py; refusing to overwrite")
    _write(dest, _read(AGENT_SRC).replace("{{SCRIPT}}", script))
    launch = os.path.join(root, LAUNCH_REL)
    kept = os.path.isfile(launch)
    if not kept:
        _write(launch, json.dumps(_launch_settings(script), indent=2) + "\n")
    _sync_excluded(root)
    print(f"agent: installed {AGENT_REL}")
    print(f"git exclude: {', '.join(EXCLUDED)}")
    print(f"launch file: {LAUNCH_REL} ({'kept' if kept else 'created'}; add PORT or other keys of yours there)")
    print(f"next: restart as  claude --settings {LAUNCH_REL}   then  python {script} status")
    return 0


def cmd_off(_args) -> int:
    root = _root()
    dest = os.path.join(root, AGENT_REL)
    if os.path.isfile(dest):
        if MARK not in _read(dest):
            raise DelegateError(f"{AGENT_REL} is not managed by sac_delegate.py; left untouched")
        os.remove(dest)
        print(f"agent: removed {AGENT_REL}")
    else:
        print("agent: absent")
    shutil.rmtree(_state_dir(root), ignore_errors=True)
    print("frozen state: cleared")
    _sync_excluded(root)
    print(f"git exclude: {LAUNCH_REL} kept while the launch file exists")
    print(f"launch file kept (inert without --settings): {LAUNCH_REL}")
    return 0


def cmd_status(_args) -> int:
    root = _root()
    dest = os.path.join(root, AGENT_REL)
    if not os.path.isfile(dest):
        agent = "absent"
    else:
        agent = "installed" if MARK in _read(dest) else "FOREIGN (not managed)"
    env_ok = all(os.environ.get(k) == v for k, v in ENV_NEEDED.items())
    st = _state_dir(root)
    frozen = "no"
    if os.path.isfile(os.path.join(st, "state.json")):
        ops = _load_ops(root)
        frozen = f"yes ({len(ops)} rows, {len({o['file'] for o in ops})} files)"
    print(f"agent: {agent}")
    print(f"launch file: {'present' if os.path.isfile(os.path.join(root, LAUNCH_REL)) else 'absent'}")
    print("env FORCE+haiku: " + ("active" if env_ok else f"INACTIVE (restart with: claude --settings {LAUNCH_REL})"))
    print(f"frozen table: {frozen}")
    ready = agent == "installed" and env_ok
    print(f"ready: {'yes' if ready else 'no'}")
    return 0 if ready else 1


def cmd_freeze(args) -> int:
    root = _root()
    ops = parse_table(_read(args.table))
    files = sorted({o["file"] for o in ops})
    for f in files:  # dry apply: every row must resolve to exactly one line today
        apply_ops(_read_raw(os.path.join(root, f)), [o for o in ops if o["file"] == f])
    _lint_table(root, os.path.abspath(args.table), os.path.abspath(args.spec) if args.spec else None)
    st = _state_dir(root)
    shutil.rmtree(st, ignore_errors=True)
    for f in files:
        _write(os.path.join(st, "base", f), _read_raw(os.path.join(root, f)))
    _write(os.path.join(st, "table.md"), _read(args.table))
    others = {p: _sha(root, p) for p in _dirty(root) if _key(p) not in {_key(f) for f in files}}
    state = {"version": STATE_VERSION, "files": files, "others": others}
    _write(os.path.join(st, "state.json"), json.dumps(state, indent=2))
    table = os.path.join(st, "table.md").replace("\\", "/")
    print(f"frozen: {len(ops)} rows, {len(files)} files")
    print(f"table: {table}")
    return 0


def cmd_guard(_args) -> int:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        _guard(payload)
    except (Deny, DelegateError) as exc:
        print(f"sac-delegate guard: BLOCKED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # fail closed: an unreadable hook input must never allow a write
        print(f"sac-delegate guard: BLOCKED (fail-closed, {type(exc).__name__}: {exc})", file=sys.stderr)
        return 2
    return 0


def cmd_check(_args) -> int:
    root = _root()
    ops = _load_ops(root)
    st = _state_dir(root)
    state = _load_state(root)
    problems: list[str] = []
    for f in state["files"]:
        expected = apply_ops(_read_raw(os.path.join(st, "base", f)), [o for o in ops if o["file"] == f])
        path = os.path.join(root, f)
        current = _read_raw(path) if os.path.isfile(path) else None
        if current == expected:
            continue
        if current is not None and _norm(current) == _norm(expected):
            problems.append(f"{f}: eol_mismatch (a written line does not keep the file's EOL)")
            continue
        problems.append(f"{f}: differs from baseline+table")
        if current is not None:
            diff = list(difflib.unified_diff(_norm(expected).split("\n"), _norm(current).split("\n"), "expected", "current", lineterm="", n=0))
            problems += ["    " + d for d in diff[:14]]
    tfiles = {_key(f) for f in state["files"]}
    now = {p: _sha(root, p) for p in _dirty(root) if _key(p) not in tfiles}
    for p in sorted(set(now) | set(state["others"])):
        if now.get(p) != state["others"].get(p):
            kind = "new" if p not in state["others"] else "reverted" if p not in now else "changed"
            problems.append(f"{p}: {kind} outside the frozen table")
    counts = {op: sum(1 for o in ops if o["op"] == op) for op in OPS}
    print(f"ops: add={counts['ADD']} replace={counts['REPLACE']} remove={counts['REMOVE']}")
    if problems:
        print("check: FAIL")
        print("\n".join(problems))
        return 1
    print("check: PASS")
    return 0


def cmd_apply(args) -> int:
    """Write baseline+table into every table file still at its baseline, then certify with check."""
    root = _root()
    ops = _load_ops(root)
    st = _state_dir(root)
    state = _load_state(root)
    pending: dict[str, tuple[str, str]] = {}
    drift: list[str] = []
    for f in state["files"]:
        base = _read_raw(os.path.join(st, "base", f))
        expected = apply_ops(base, [o for o in ops if o["file"] == f])
        path = os.path.join(root, f)
        current = _read_raw(path) if os.path.isfile(path) else None
        if current == expected:
            continue
        if current != base:
            drift.append(f)
            continue
        pending[f] = (base, expected)
    if drift:
        print("apply: REFUSED (nothing written)")
        print("\n".join(f"{f}: apply_base_drift (neither the frozen baseline nor baseline+table)" for f in drift))
        return 1
    written: list[str] = []
    try:
        for f in sorted(pending):
            written.append(f)
            _write(os.path.join(root, f), pending[f][1])
    except OSError as exc:
        print(f"apply: FAILED ({exc})")
        print(_restore_baseline(root, pending, written))
        return 2
    print(f"apply: wrote {len(pending)} file(s), already applied {len(state['files']) - len(pending)}")
    return cmd_check(args)


def _restore_baseline(root: str, pending: dict[str, tuple[str, str]], written: list[str]) -> str:
    """Put every file apply touched back to its baseline bytes; report what could not be restored."""
    failed: list[str] = []
    for f in reversed(written):
        path = os.path.join(root, f)
        try:
            if not os.path.isfile(path) or _read_raw(path) != pending[f][0]:
                _write(path, pending[f][0])
        except OSError as exc:
            failed.append(f"{f}: {exc}")
    return "restored: baseline" if not failed else "restore FAILED:\n" + "\n".join(failed)


# --- domain: table, apply, guard rules ---------------------------------------------


def parse_table(text: str) -> list[dict]:
    ops: list[dict] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [_cell(c) for c in CELL_SPLIT.split(line.strip("|"))]
        if cells[0] == "SKIP" or cells[0] not in OPS:
            continue  # header, separator, SKIP rows
        if len(cells) < 5:
            raise DelegateError(f"table row {n}: expected 6 columns")
        op, f, sig, cur, new = cells[:5]
        cur, new = (None if c.lower() == "none" else c for c in (cur, new))
        o = {"row": n, "op": op, "file": re.sub(r"^\./", "", f.replace("\\", "/")), "sig": sig, "cur": cur, "new": new}
        _validate_row(o)
        ops.append(o)
    if not ops:
        raise DelegateError("table has no ADD/REPLACE/REMOVE rows")
    return ops


def _validate_row(o: dict) -> None:
    need = {"ADD": (False, True), "REPLACE": (True, True), "REMOVE": (True, False)}[o["op"]]
    if (o["cur"] is not None) != need[0] or (o["new"] is not None) != need[1]:
        raise DelegateError(f"table row {o['row']}: {o['op']} has wrong current/new line cells")
    if o["op"] == "ADD" and (not o["sig"] or o["sig"].lower() == "none"):
        raise DelegateError(f"table row {o['row']}: ADD needs a signature")
    for line in (o["cur"], o["new"]):
        if line is not None and SAC_MARK not in line:
            raise DelegateError(f"table row {o['row']}: only SAC tag lines may be touched")
        if line is not None and "\n" in line:
            raise DelegateError(f"table row {o['row']}: one line per cell")


def apply_ops(text: str, ops: list[dict]) -> str:
    """Apply rows to raw text; a written line takes the EOL (\\r\\n or \\n) of its target line."""
    lines = text.split("\n")
    for o in ops:
        label = f"row {o['row']} ({o['op']} {o['file']})"
        idx = _find(lines, o["sig"] if o["op"] == "ADD" else o["cur"], label)
        ind = _lead(lines[idx])
        cr = "\r" if lines[idx].endswith("\r") else ""
        if o["op"] == "ADD":
            lines.insert(idx, ind + o["new"].strip() + cr)
        elif o["op"] == "REPLACE":
            lines[idx] = ind + o["new"].strip() + cr
        else:
            del lines[idx]
    return "\n".join(lines)


def cmd_brief(_args) -> int:
    """Mason brief: one item per row, in table order, against the frozen baseline."""
    root = _root()
    ops = _load_ops(root)
    st = _state_dir(root)
    state = _load_state(root)
    sim = {f: _read_raw(os.path.join(st, "base", f)) for f in state["files"]}
    items: list[dict] = []
    for o in sorted(ops, key=lambda o: o["row"]):
        lines = sim[o["file"]].split("\n")
        idx = _find(lines, o["sig"] if o["op"] == "ADD" else o["cur"], f"row {o['row']}")
        target = lines[idx].rstrip("\r")
        ind = _lead(target)
        if o["op"] == "ADD":
            old, new = target, f"{ind}{o['new'].strip()}\n{target}"
        elif o["op"] == "REPLACE":
            old, new = target, ind + o["new"].strip()
        else:
            old, new = target + "\n", ""
        items.append({
            "row": o["row"],
            "op": o["op"],
            "file_path": os.path.join(root, o["file"]).replace("\\", "/"),
            "line": idx + 1,
            "read": {"offset": max(1, idx), "limit": 3},
            "old_string": old,
            "new_string": new,
        })
        sim[o["file"]] = apply_ops(sim[o["file"]], [o])
    eol = {f: _eol_style(_read_raw(os.path.join(st, "base", f))) for f in state["files"]}
    print(json.dumps({"order": "apply items in this order; each line number assumes the previous items applied",
                      "eol": eol, "items": items}, indent=1, ensure_ascii=False))
    return 0


def _guard(payload: dict) -> None:
    if payload.get("tool_name") != "Edit":
        raise Deny(f"tool {payload.get('tool_name')} not allowed; only Edit on frozen rows")
    ti = payload.get("tool_input") or {}
    if ti.get("replace_all"):
        raise Deny("replace_all not allowed")
    root = _root(payload.get("cwd"))
    ops = _load_ops(root)
    rel = _rel(root, ti.get("file_path", ""))
    fops = [o for o in ops if _key(o["file"]) == _key(rel)]
    if not fops:
        raise Deny(f"{rel} is not in the frozen table")
    old, new = _norm(ti.get("old_string", "")), _norm(ti.get("new_string", ""))
    target = old.strip()
    if not target or "\n" in target:
        raise Deny("old_string must be exactly one non-empty line")
    lines = _read(os.path.join(root, rel)).split("\n")
    ind = _lead(lines[_find(lines, target, f"old_string in {rel}")])
    if _lead(old) != ind:
        raise Deny("old_string must carry the exact indentation of the file line")
    for o in fops:
        if o["op"] == "REMOVE" and o["cur"].strip() == target and new.strip() == "":
            return
        if o["op"] == "REPLACE" and o["cur"].strip() == target and new.strip() == o["new"].strip() and "\n" not in new.strip() and _lead(new) == ind:
            return
    adds = [o["new"].strip() for o in fops if o["op"] == "ADD" and o["sig"].strip() == target]
    if adds and new.endswith(old) and len(new) > len(old) and new[: -len(old)].endswith("\n"):
        got = new[: -len(old)][:-1].split("\n")
        stripped = [g.strip() for g in got]
        if all(s in adds for s in stripped) and all(_lead(g) == ind for g in got) and len(set(stripped)) == len(stripped):
            return
    raise Deny("edit does not match any frozen row (ADD: indented SAC line(s) above the signature; REPLACE/REMOVE: the exact current line)")


# --- helpers -----------------------------------------------------------------------


def _launch_settings(script: str) -> dict:
    return {
        "model": "opus",
        "env": {**ENV_NEEDED, "CLAUDE_CODE_FORK_SUBAGENT": "0"},
        "permissions": {
            "allow": [
                "Bash(sac *)",
                f"Bash(python {script} *)",
                "Bash(python src/sac_scan.py *)",
                "Bash(python src/sac_dispatch.py *)",
                "Bash(python sac-context/src/sac_scan.py *)",
                "Bash(python sac-context/src/sac_dispatch.py *)",
            ],
            "deny": ["Agent(fork)"],
        },
    }


def _git(*args: str, root: str | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise DelegateError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def _root(cwd: str | None = None) -> str:
    return os.path.normpath(_git("rev-parse", "--show-toplevel", root=cwd).strip())


def _state_dir(root: str) -> str:
    return os.path.join(root, _git("rev-parse", "--git-path", "sac-delegate", root=root).strip())


def _load_state(root: str) -> dict:
    path = os.path.join(_state_dir(root), "state.json")
    if not os.path.isfile(path):
        raise DelegateError("no frozen table; architect must run: freeze --table <file>")
    state = json.loads(_read(path))
    if state.get("version") != STATE_VERSION:
        raise DelegateError("frozen_state_outdated: baseline predates the EOL-exact format; run freeze --table <file> again")
    return state


def _resolve_sac_scan(root: str) -> str:
    for rel in (os.path.join("src", "sac_scan.py"), os.path.join("sac-context", "src", "sac_scan.py")):
        candidate = os.path.join(root, rel)
        if os.path.isfile(candidate):
            return candidate
    raise DelegateError("lint_unavailable: src/sac_scan.py (or sac-context/src/sac_scan.py) not found")


def _lint_table(root: str, table: str, spec: str | None = None) -> None:
    """Refuse the table when sac_scan.py lint-tag fails (validate rules + claim/multimember blocks)."""
    cli = _resolve_sac_scan(root)
    cmd = [sys.executable, cli, "lint-tag", "--table", table, "--root", root] + (["--spec", spec] if spec else [])
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if r.returncode == 0:
        return
    if r.returncode == 1:
        print(r.stdout)
        raise DelegateError("lint_failed: table refused; fix the FAIL rows and freeze again")
    raise DelegateError(f"lint_unavailable: lint-tag exit {r.returncode}: {(r.stderr or r.stdout).strip()[:300]}")


def _sync_excluded(root: str) -> None:
    """Idempotent: .git/info/exclude lists exactly the EXCLUDED files that exist (the launch file outlives off)."""
    path = os.path.join(root, _git("rev-parse", "--git-path", "info/exclude", root=root).strip())
    text = _read(path) if os.path.isfile(path) else ""
    lines = [line for line in text.split("\n") if line not in EXCLUDED]
    while lines and lines[-1] == "":
        lines.pop()
    lines += [rel for rel in EXCLUDED if os.path.isfile(os.path.join(root, rel))]
    _write(path, "\n".join(lines) + "\n" if lines else "")


def _load_ops(root: str) -> list[dict]:
    _load_state(root)
    return parse_table(_read(os.path.join(_state_dir(root), "table.md")))


def _script_rel(root: str) -> str:
    return os.path.relpath(os.path.abspath(__file__), root).replace("\\", "/")


def _rel(root: str, file_path: str) -> str:
    if not file_path:
        raise Deny("missing file_path")
    rel = os.path.relpath(os.path.abspath(os.path.join(root, file_path)), root).replace("\\", "/")
    if rel.startswith(".."):
        raise Deny("path outside the repository")
    return rel


def _dirty(root: str) -> list[str]:
    out = _git("ls-files", "-z", "-m", "-o", "--exclude-standard", root=root)
    return sorted({p for p in out.split("\0") if p and not p.startswith(".claude/")})


def _sha(root: str, rel: str) -> str:
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        return "deleted"
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _find(lines: list[str], target: str, label: str) -> int:
    hits = [i for i, line in enumerate(lines) if line.strip() == target.strip()]
    if len(hits) != 1:
        raise DelegateError(f"{label}: {len(hits)} matches for '{target.strip()[:60]}', expected exactly 1")
    return hits[0]


def _cell(c: str) -> str:
    c = c.strip()
    if len(c) >= 2 and c[0] == "`" and c[-1] == "`":
        c = c[1:-1]
    return c.replace("\\|", "|").strip()


def _lead(s: str) -> str:
    return s[: len(s) - len(s.lstrip())]


def _key(path: str) -> str:
    return os.path.normcase(path.replace("\\", "/"))


def _norm(s: str) -> str:
    return s.replace("\r\n", "\n")


def _read(path: str) -> str:
    return _norm(_read_raw(path))


def _read_raw(path: str) -> str:
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8")


def _eol_style(raw: str) -> str:
    crlf, lf = raw.count("\r\n"), raw.count("\n")
    return "crlf" if crlf and crlf == lf else "lf" if not crlf else "mixed"


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


if __name__ == "__main__":
    raise SystemExit(main())
