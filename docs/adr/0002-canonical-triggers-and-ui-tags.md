# ADR-0002: Canonical Triggers (`0.2.0`), Unified `SAC:UI` Bridge, and Drop of Legacy `on=`

- **Status:** Accepted
- **Date:** 2026-12-18
- **Authors:** Marcelo Rabelo / Maintainers
- **Supersedes:** [ADR-0001](0001-sac-on-condition.md)

## Context & Problem Statement

In `0.1.0`, SAC mixed `on=<snake_case_condition>` (for `ARCH`) with severity triggers (`WARNING` / `CRITICAL`). Meanwhile, the canonical SAC engine evolved to:
1. Closed semantic triggers across every tag family (`ARCH`, `REGR`, `DEPRECATED`, `UI`).
2. Strict deterministic quality validation (`<= 25` words, no narrative prose, no markdown/bracket markup, resolved `verify:`/`replacement:` targets, no trailing period on `verify:`).
3. A dedicated **`SAC:UI`** tag family (`SCREEN` | `FLOW` | `ACTION`) connecting UI screens, widgets, and i18n keys to domain handlers without consuming the domain rule payload budget (`OVER_BUDGET`).

Because `0.2.0` targets clean canonical alignment across engine, CLI, MCP, docs, and skills, keeping `0.1.0` `on=<condition>` backfill adds unnecessary parser complexity and token overhead.

## Decision Outcome

Adopt the **pure canonical `0.2.0` grammar** in `src/sac_engine.py`:

```text
<marker> SAC:ARCH: RULE|CONSTRAINT - <Symbol>: <Imperative Constraint (MUST|NEVER|ONLY)>
<marker> SAC:REGR: WARNING|CRITICAL - <Symbol>: <Constraint>; MUST verify: <target1>[, <target2>]
<marker> SAC:DEPRECATED: WARNING|CRITICAL - <Symbol>: <Constraint>; replacement: <symbol|none>
<marker> SAC:UI: SCREEN|FLOW|ACTION - <Symbol>: screen=<id>; triggers: <sym1, sym2>; domain: <domain_id>; keys: <k1>
```

No `0.1.0` `on=<condition>` backfill is retained in `0.2.0`; legacy `on=` tags emit `invalid_trigger` under strict validation.

### Key Consequence: `SAC:UI` Budget Isolation

- `SAC:UI` entries never enter `constraints[]` by default (`--include-ui` exposes `ui_routes[]`), ensuring zero token inflation in `OVER_BUDGET`.
- Reverse impact is surfaced automatically via `incoming_ui[]` in `lookup` / `get_sac_constraints`, `affected_ui[]` (advisory) in `diff-check`, and `locate-ui` / `locate_sac_ui` over `.sac/ui_map.json`.
- Symbol renames via `sac_scan.py rename` propagate atomically to `SAC:UI triggers:`.

## Verification

- `node mcp/smoke.mjs` executes the 53-case `conformance.json` corpus plus UI bridge parity tests (`incoming_ui[]`, `affected_ui[]`, `locate-ui`, `rename`).
- `python3 -m unittest discover -s tests -v` validates canonical trigger parsing, trailing punctuation checks, marker/imperative rules, and fitness semantics.
