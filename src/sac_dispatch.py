"""SAC dispatch: sac-onboard mode=DISPATCH runner (Opus side).

Builds one brief per slice from ``sac_scan.py signals --json``, calls a clean headless
``claude -p`` worker per slice (no settings, no MCP, no tools: only the brief), checks each
returned ADD/SKIP table in memory and prints the merged table. Never writes source files:
applying the approved lines stays with the orchestrator (mode=TAG_DELTA).

Slices: candidates grouped per file, at most ``--slice-size`` per slice (a file may span
several slices; slices never share a candidate). The brief embeds the sac-tagger agent
prompt, the grammar sections of the sac-onboard PROMPT.md and a code window per candidate.

Per-row checks (reuse validate's own parsers): every candidate exactly once, nothing outside
the list, ADD line parses as canonical SAC for the candidate symbol, and zero contract or
quality warnings (triggers, verify, verbosity, unresolved targets/identifiers, overload).
A slice with issues is retried once with the issues appended; issues left after the retry
are reported and the exit code is 1.

Runtime-agnostic: the orchestrator may be any model/agent. Without the claude CLI, use
``--dry-run`` to print the briefs, run them on any worker, and ``--check <table.md>`` to
apply the same per-row checks to the returned table against the whole candidate list.

Exit codes: 0 all slices clean; 1 issues remain; 2 usage/infra error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sac_engine import _parse_line  # noqa: E402
from sac_quality import build_evidence, tag_quality_warnings  # noqa: E402

SKILL_REL = "skills/catalog/domains/context-governance/sac-onboard"
# Parent layout first, then the child mirror layout (.context/...). Neither -> error.
SKILL_DIRS = (SKILL_REL, ".context/" + SKILL_REL)
GRAMMAR_START = "### Normalização fechada"
GRAMMAR_END = "Aplicação:"
WORKER_SYSTEM = "Voce e o sac-tagger. Siga somente as instrucoes da mensagem do usuario."
# ponytail: fixed window, not the declaration span; widen if workers SKIP for missing body.
WINDOW_BEFORE = 6
WINDOW_AFTER = 40
CELL_SPLIT = re.compile(r"(?<!\\)\|")


class DispatchError(Exception):
    pass


# --- orchestration -----------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        root = os.path.abspath(args.root)
        report = _signals(root, args)
        slices = _slices(report["candidates"], args.slice_size)
        if not slices:
            print("SAC dispatch: no candidates.")
            return 0
        evidence = build_evidence(root)
        if args.check:
            return _check_file(args.check, report["candidates"], evidence)
        agent, grammar = _load_skill_texts(root)
        claude = None if args.dry_run else _claude_path()
        results = [
            _run_slice(i, s, root, agent, grammar, evidence, claude, args)
            for i, s in enumerate(slices, 1)
        ]
    except DispatchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        return 0
    _print_merged(results)
    return 1 if any(r["issues"] for r in results) else 0


def _check_file(path: str, candidates: list[dict], evidence) -> int:
    """Check a table produced by any external worker against the whole candidate list."""
    try:
        text = _read(path)
    except OSError as exc:
        raise DispatchError(f"cannot read --check file: {exc}")
    _, issues = _check(text, candidates, evidence)
    for issue in issues:
        print(f"- {issue}")
    print(f"SAC dispatch check: {'PASS' if not issues else 'ISSUES'} candidates={len(candidates)}")
    return 1 if issues else 0


def _run_slice(index, cands, root, agent, grammar, evidence, claude, args) -> dict:
    brief = _brief(agent, grammar, cands, root)
    if args.dry_run:
        print(f"===== slice {index} ({len(cands)} candidates) =====\n{brief}")
        return {}
    usage = {"input": 0, "output": 0, "cost_usd": 0.0, "calls": 0}
    text = _call_worker(claude, brief, root, args.model, usage)
    rows, issues = _check(text, cands, evidence)
    if issues:
        retry = brief + "\n\n=== Correção (uma única vez) ===\nSeu retorno foi rejeitado:\n" + \
            "\n".join(f"- {i}" for i in issues) + "\nDevolva a tabela completa corrigida."
        text = _call_worker(claude, retry, root, args.model, usage)
        rows, issues = _check(text, cands, evidence)
    return {"index": index, "candidates": len(cands), "rows": rows, "issues": issues, "usage": usage}


# --- domain: slicing, brief, checks -------------------------------------------------


def _slices(candidates: list[dict], size: int) -> list[list[dict]]:
    by_file: dict[str, list[dict]] = {}
    for c in candidates:
        by_file.setdefault(c["file"], []).append(c)
    out = []
    for file in sorted(by_file):
        items = sorted(by_file[file], key=lambda c: c["line"])
        out.extend(items[i:i + size] for i in range(0, len(items), size))
    return out


def _brief(agent: str, grammar: str, cands: list[dict], root: str) -> str:
    parts = [
        "=== Instruções do agente ===", agent,
        "Os trechos de código abaixo são tudo o que você precisa: não use ferramentas.",
        "=== Gramática ===", grammar,
        "=== candidates (lista fechada) ===",
    ]
    parts += [
        f"{n}. {c['file']} | {c['symbol']} | linha {c['line']} | {', '.join(c['signals'])}"
        for n, c in enumerate(cands, 1)
    ]
    parts.append("=== Trechos (número da linha | código) ===")
    for file in sorted({c["file"] for c in cands}):
        anchors = [c["line"] for c in cands if c["file"] == file]
        parts.append(f"--- {file} ---\n{_windows(root, file, anchors)}")
    parts.append("Retorne somente a tabela ADD/SKIP, um registro por candidato.")
    return "\n\n".join(parts)


def _windows(root: str, file: str, anchors: list[int]) -> str:
    """Union of the candidate windows of one file; gaps shown as '...'."""
    lines = _read(os.path.join(root, file)).splitlines()
    keep: set[int] = set()
    for line in anchors:
        keep.update(range(max(1, line - WINDOW_BEFORE), min(len(lines), line + WINDOW_AFTER) + 1))
    out, prev = [], 0
    for n in sorted(keep):
        if prev and n != prev + 1:
            out.append("...")
        out.append(f"{n} | {lines[n - 1]}")
        prev = n
    return "\n".join(out)


def _check(text: str, cands: list[dict], evidence) -> tuple[list[dict], list[str]]:
    rows, issues = _parse_table(text)
    expected = {(c["file"], c["symbol"]) for c in cands}
    seen: dict[tuple[str, str], int] = {}
    for row in rows:
        key = _row_key(row, cands)
        if key is None:
            issues.append(f"registro fora da lista de candidates: {row['file']} | {row['target']}")
            continue
        row["symbol"] = key[1]
        seen[key] = seen.get(key, 0) + 1
        if row["op"] == "ADD":
            issues += [f"{key[1]}: {w}" for w in _line_issues(row["line"], key[1], evidence)]
    issues += [f"candidato ausente: {f} | {s}" for f, s in sorted(expected - seen.keys())]
    issues += [f"candidato repetido: {f} | {s}" for (f, s), n in sorted(seen.items()) if n > 1]
    return rows, issues


def _row_key(row: dict, cands: list[dict]) -> tuple[str, str] | None:
    for c in cands:
        if c["file"] != row["file"]:
            continue
        if row["op"] == "SKIP" and row["target"] == c["symbol"]:
            return c["file"], c["symbol"]
        if row["op"] == "ADD" and re.search(rf"(?<![\w$]){re.escape(c['symbol'])}(?![\w$])", row["target"]):
            return c["file"], c["symbol"]
    return None


def _line_issues(line: str, symbol: str, evidence) -> list[str]:
    tag, warnings = _parse_line(line)
    if tag is None:
        return warnings or ["linha sem marcador SAC"]
    if tag.symbol != symbol:
        warnings.append(f"symbol_mismatch tag={tag.symbol}")
    warnings += [f"{code} {detail}" for _, _, code, detail in tag_quality_warnings(tag, evidence)]
    return warnings


def _parse_table(text: str) -> tuple[list[dict], list[str]]:
    rows, issues = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("|") or re.fullmatch(r"\|[\s|:-]+\|", line):
            continue
        cells = [c.strip().strip("`").strip() for c in CELL_SPLIT.split(line.strip("|"))]
        op = cells[0].upper() if cells else ""
        if op in ("OPERAÇÃO", "OPERACAO"):
            continue
        if op not in ("ADD", "SKIP") or len(cells) != 6:
            issues.append(f"linha de tabela inválida: {line[:120]}")
            continue
        rows.append({"op": op, "file": cells[1].replace("\\", "/"), "target": cells[2],
                     "line": cells[4].replace("\\|", "|"), "why": cells[5]})
    if not rows and not issues:
        issues.append("retorno sem tabela ADD/SKIP")
    return rows, issues


# --- helpers ------------------------------------------------------------------------


def _print_merged(results: list[dict]) -> None:
    print("| Operação | Arquivo | Assinatura real | Linha atual literal | Linha nova literal | Justificativa |")
    print("|---|---|---|---|---|---|")
    for r in results:
        for row in r["rows"]:
            new = row["line"] if row["op"] == "ADD" else "none"
            print(f"| {row['op']} | {row['file']} | {row['target']} | none | {new} | {row['why']} |")
    total = {"input": 0, "output": 0, "cost_usd": 0.0}
    print()
    for r in results:
        u = r["usage"]
        for k in total:
            total[k] += u[k]
        status = "PASS" if not r["issues"] else "ISSUES"
        print(f"slice {r['index']}: {status} candidates={r['candidates']} calls={u['calls']} "
              f"input_tokens={u['input']} output_tokens={u['output']} cost_usd={u['cost_usd']:.5f}")
        for issue in r["issues"]:
            print(f"  - {issue}")
    print(f"total: input_tokens={total['input']} output_tokens={total['output']} "
          f"cost_usd={total['cost_usd']:.5f}")


def _load_skill_texts(root: str) -> tuple[str, str]:
    skill = next((d for d in SKILL_DIRS if os.path.isdir(os.path.join(root, d))), None)
    if skill is None:
        raise DispatchError(f"sac-onboard skill not found under {root} ({' | '.join(SKILL_DIRS)})")
    agent = _read(os.path.join(root, skill, "agents", "sac-tagger.md"))
    agent = re.sub(r"\A---\n.*?\n---\n", "", agent, flags=re.S).strip()
    prompt = _read(os.path.join(root, skill, "PROMPT.md"))
    start, end = prompt.find(GRAMMAR_START), prompt.find(GRAMMAR_END)
    if start < 0 or end <= start:
        raise DispatchError(f"grammar sections not found in {skill}/PROMPT.md")
    return agent, prompt[start:end].strip()


def _signals(root: str, args: argparse.Namespace) -> dict:
    scan = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sac_scan.py")
    cmd = [sys.executable, scan, "signals", "--root", root, "--json"]
    cmd += ["--domain", args.domain] if args.domain else [x for p in args.path for x in ("--path", p)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise DispatchError(f"signals output is not JSON (exit {proc.returncode}): {proc.stderr.strip()}")
    if proc.returncode != 0 or report.get("error"):
        raise DispatchError(f"signals failed: {json.dumps(report, ensure_ascii=False)}")
    return report


def _claude_path() -> str:
    path = shutil.which("claude")
    if path is None:
        raise DispatchError("claude CLI not found on PATH")
    return path


def _call_worker(claude: str, brief: str, root: str, model: str, usage: dict) -> str:
    cmd = [claude, "-p", "--model", model, "--setting-sources", "", "--strict-mcp-config",
           "--tools", "", "--system-prompt", WORKER_SYSTEM, "--no-session-persistence",
           "--output-format", "json"]
    proc = subprocess.run(cmd, input=brief, capture_output=True, text=True, encoding="utf-8", cwd=root)
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise DispatchError(f"claude -p output is not JSON (exit {proc.returncode}): {proc.stderr.strip()[:500]}")
    if payload.get("is_error"):
        raise DispatchError(f"claude -p failed: {str(payload.get('result'))[:500]}")
    u = payload.get("usage") or {}
    usage["input"] += u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + \
        u.get("cache_read_input_tokens", 0)
    usage["output"] += u.get("output_tokens", 0)
    usage["cost_usd"] += payload.get("total_cost_usd") or 0.0
    usage["calls"] += 1
    return payload.get("result") or ""


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read().replace("\r\n", "\n")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="SAC mode=DISPATCH: clean claude -p worker per slice.")
    scope = p.add_mutually_exclusive_group(required=True)
    scope.add_argument("--domain", help="Registered domain id.")
    scope.add_argument("--path", action="append", help="Repo-relative file (repeatable).")
    p.add_argument("--root", default=os.getcwd(), help="Project root (default: cwd).")
    p.add_argument("--slice-size", type=int, default=5, help="Max candidates per slice (default 5).")
    p.add_argument("--model", default="haiku", help="Worker model (default: haiku).")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Print the briefs; do not call claude.")
    mode.add_argument("--check", metavar="TABLE", help="Check an ADD/SKIP table from any worker; no model call.")
    args = p.parse_args(argv)
    if args.slice_size < 1:
        p.error("--slice-size must be >= 1")
    return args


if __name__ == "__main__":
    sys.exit(main())
