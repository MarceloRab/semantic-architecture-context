# SAC MCP Node — runbook

Primary stdio MCP entry for SAC. Tags in source code are the single source of truth (SSOT); this thin Node adapter delegates parsing, indexing, UI lookup, and context assembly to the Python CLI (`src/sac_scan.py`).

## Requirements

- Node >= 22
- Python 3.11+ on `PATH` (or set `SAC_PYTHON`)

## Install

```bash
cd mcp
npm ci
```

## Run (stdio MCP)

```bash
export SAC_ROOT="/path/to/project"
# optional: export SAC_PYTHON="/path/to/python3"
node server.mjs
```

Default `SAC_ROOT` when unset: repository root above `mcp/` in standalone checkouts (`..`), or two levels above when embedded inside `sac-context/mcp` (`../..`).

## Host MCP snippet

```json
{
  "mcpServers": {
    "sac": {
      "command": "node",
      "args": ["/path/to/semantic-architecture-context/mcp/server.mjs"],
      "env": {
        "SAC_ROOT": "${workspaceFolder}"
      }
    }
  }
}
```

## Tools (8)

1. `route_sac(filepath)` — Route a known file to its `domain_id[]` from drawer `files:` (empty list = unrouted).
2. `find_sac_location(query, limit?)` — Case-insensitive substring locate over `.sac/repo_map.md` (auto-refreshes if missing/stale; CLI `repo-map --check` remains read-only).
3. `locate_sac_ui(query, domain?, screen?, limit?)` — Reverse UI lookup across `.sac/ui_map.json` (visible text, i18n keys via `ui_locale`, widget/action symbols, `screen=`).
4. `list_sac_domains(domain_id?)` — Compact L0 catalog from `.sac/domains.md` (or expand one domain).
5. `get_sac_context(domain_id, include_ui?)` — Assemble domain `ARCH`, `REGR`, and `DEPRECATED` constraints, scoped/cross-domain `hop1`, directives, and optional `ui_routes[]`.
6. `get_sac_constraints(symbol_name, filepath?, domain_id?)` — Verify exact target constraints (`incoming_ui[]` when targeted by `SAC:UI`; omitting `filepath` yields `filepath_required`).
7. `discover_sac(domain_id)` — Physical tag inventory scoped to domain `files:`.
8. `assess_sac_capillarity(domain_id)` — On-demand claims vs physical tags & fitness assessment (never part of boot/L0).

## Runtime contracts

- `SAC_CONTEXT_MAX_BYTES` defaults to **12288** (configurable via `.sac/domains.md` `context_max_bytes:`). Overflow emits elastic `OVER_BUDGET` partial context sorted by retention priority (`REGR: CRITICAL` > `REGR: WARNING` > `DEPRECATED` > anchor `ARCH: RULE` > anchor `ARCH: CONSTRAINT` > supplemental `ARCH: RULE` > supplemental `ARCH: CONSTRAINT`), placing dropped entries in `omitted_constraints[]`.
- `diff-check` is a static lexical co-edit gate supporting `.dart`, `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.py`, `.ps1`, and `.go` across `+`/`-` hunks (blocking `REGR: CRITICAL` and signature edits on `REGR: WARNING`, honoring explicit `SAC-ACK: <symbol>`, and listing `affected_ui[]` as advisory).
- `sac_scan.py rename --old <old> --new <new> [--path <file>] [--write]` propagates renames atomically across code tags, `verify:`, `SAC:UI triggers:`, and domain drawers.

## Smoke

```bash
node mcp/smoke.mjs
```

Verifies Node-to-CLI JSON parity, strict/idempotent conformance corpus, `split-v1` + `repo-map`, UI bridge (`SAC:UI` + `locate-ui` + `incoming_ui[]` + `affected_ui[]` + `rename`), standalone `.sac/` layout, and missing-Python error handling.
