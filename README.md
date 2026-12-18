# Semantic Architecture Context (SAC) `0.2.0`

**Machine-verifiable architectural invariants, UI-to-domain bridges, and co-edit contracts directly in source code — built for both AI coding agents (with or without MCP) and human engineers.**

SAC keeps architectural rules one line above the symbols they govern (`// SAC:` or `# SAC:`), pairs them with a partitioned `split-v1` domain manifest (`.sac/domains.md` + `.sac/domains/*.md`), and exposes deterministic **MCP (Node `>= 22`)** tools, a **stdlib-only Python CLI**, **CI co-edit gates**, and **portable LLM skills**.

> **Zero dependencies in the Python engine.** Stdlib Python `>= 3.11` for scanning, validation, repo mapping, UI indexing, directives, and co-edit checks; Node `>= 22` only for the stdio MCP adapter (`mcp/server.mjs`).

---

## Why SAC 0.2.0? Key Features & Concrete Benefits

1. **20–30%+ Token Economy by Construction (`split-v1` + `route_sac` + `repo-map` + Elastic `OVER_BUDGET`)**
   - **Targeted L0 routing (`route_sac`):** Maps a target filepath directly to its domain(s) before reading any code — eliminating speculative repo-wide `grep`/`find` scans.
   - **Partitioned drawers (`split-v1`):** `.sac/domains.md` holds compact `domain_id | intent | files_count` cards (~2–3 KB even at 25+ domains), lazy-loading per-domain drawers (`.sac/domains/<domain_id>.md`) on demand.
   - **Unified lexical `repo-map` (`DeclSpan`):** Derives symbol locations and local imports across **9 languages** (`.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1`, `.go`) into `.sac/repo_map.md` with automatic in-place refresh on `find_sac_location` / `--query` (`--check` remains strictly read-only).
   - **Graceful `OVER_BUDGET` fallback:** When a large domain exceeds the payload cap (`SAC_CONTEXT_MAX_BYTES`, preamble `context_max_bytes:`, or default `12288` bytes), `get_sac_context` compacts `hop1` edges, retains rules by priority (`REGR: CRITICAL` > `REGR: WARNING` > `DEPRECATED` > `ARCH: RULE` > `ARCH: CONSTRAINT`), and lists `omitted_constraints[]` for exact verification instead of failing abruptly.

2. **Structural `SAC:UI` Bridge (`SCREEN` | `FLOW` | `ACTION`)**
   - Links screens, wizard steps, and UI widgets directly to backend/state handlers and domains without consuming `ARCH`/`REGR` context budget or skewing capillarity claims (`0` budget bytes; use `context --include-ui` when needed).
   - **`locate_sac_ui` / `locate-ui`:** Searches `.sac/ui_map.json` across `SAC:UI` tags, i18n keys (joined against `ui_locale:` translation files), UI keys/semantics, and route definitions using Unicode `NFKD` accent folding (`"padrao"` matches `"Janela Padrão"`).
   - **Reverse traceability:** `lookup` / `get_sac_constraints` attaches `incoming_ui[]` for referenced domain symbols, and `diff-check` reports non-blocking advisory `affected_ui[]`.

3. **Deterministic Quality, Risk Signals, Refactoring Safety & Directives v5.1**
   - **Configurable index preamble:** Declare project-scoped `scan_ignore:`, `context_max_bytes:`, and `ui_locale:` directly at the top of `.sac/domains.md` (edited safely via `drawer-apply --meta`).
   - **Lifecycle commands:** Pre-write candidate linting (`lint-tag`), atomic `split-v1` drawer updates with literal approval tokens (`drawer-apply`), unified domain checks (`gate`), risk lexicon coverage via `.sac/signals.json` (`signals`), AST-free symbol rename propagation including `SAC:UI triggers:` (`rename`), and baseline diffing (`validate --baseline` / `--save-baseline`).
   - **Project Directives v5.1:** Unify cross-cutting rules from `.context/DIRECTIVES.md` (`global`/`shared`) and domain-local `rules:` into domain payloads with `directives-lint`, `directives-select`, and `directives-convert`.

4. **Static Co-Edit Gate & Technical Honesty**
   - **Dual consumer safety:** A "blind" LLM reading raw files still sees every rule right above the declaration, while an MCP-enabled agent loads only the exact domain slice and measures `_perf.elapsed_ms` / `_perf.payload_bytes`.
   - **`diff-check` is a static lexical co-edit gate, not a test runner:** By design, it compares git/patch hunks statically to block untouched co-edit targets on `SAC:REGR` (`CRITICAL` on body or signature; `WARNING` on signature changes, advisory warning on body-only edits) and emits advisory `affected_ui[]`. It does **not** run unit/integration suites or serve as test proof; explicit human overrides use per-symbol `SAC-ACK: <symbol>` (`all` is rejected).

---

## Quickstart (5 Steps)

Run these commands from a clone of `https://github.com/MarceloRab/semantic-architecture-context`:

### Step 1: Clone & install Node MCP dependencies (Node `>= 22`)

```bash
git clone https://github.com/MarceloRab/semantic-architecture-context.git
cd semantic-architecture-context
cd mcp && npm ci && cd ..
npm --prefix mcp run smoke
```

Optional: `pip install -e .` if you also want the `sac` console script on your `PATH`.

### Step 2: Initialize SAC in your target project

```bash
python install.py --target /path/to/your-project
```

The stdlib installer checks Python `>= 3.11` and Node `>= 22`, initializes `/path/to/your-project/.sac/domains.md` from `templates/domains.template.md` (**preserving existing `.sac/domains.md` byte-for-byte**), creates/updates `AGENTS.md`, idempotently injects boot hooks into existing `.cursorrules`/`CLAUDE.md`/`.github/copilot-instructions.md` (without creating ghost files), verifies `list-domains`, and prints the ready-to-paste `mcpServers` JSON block.

### Step 3: Register the MCP server in your AI client

Paste the printed `"sac"` block into your MCP client config (for example Cursor, Claude Desktop, OpenCode, or Codex), pointing `args` to this repository's `mcp/server.mjs` and `SAC_ROOT` to your project:

```json
{
  "mcpServers": {
    "sac": {
      "command": "node",
      "args": ["/path/to/semantic-architecture-context/mcp/server.mjs"],
      "env": {
        "SAC_ROOT": "/path/to/your-project",
        "SAC_PYTHON": "python3"
      }
    }
  }
}
```

### Step 4: Index domains, tag symbols, and query context

Verify the domain index and build/inspect maps for your project:

```bash
python src/sac_scan.py list-domains --root /path/to/your-project
python src/sac_scan.py repo-map --root /path/to/your-project
python src/sac_scan.py validate --root /path/to/your-project
```

To onboard a module with any LLM, copy [`skills/`](skills/) (or point the agent) to [`skills/sac-onboard/SKILL.md`](skills/sac-onboard/SKILL.md) (human-approved `ASSESS` -> `TAG_DELTA` -> `REGISTER`). For everyday coding tasks, point it to [`skills/sac-execution-overlay/SKILL.md`](skills/sac-execution-overlay/SKILL.md).

### Step 5: Enforce in GitHub Actions CI

Copy [`ci/sac_guard.yml`](ci/sac_guard.yml) into your project (`.github/workflows/sac_guard.yml`, alongside `src/` if vendoring into your repo) so every pull request automatically runs:
- `python src/sac_scan.py diff-check --base origin/${{ github.base_ref }}` (co-edit gate + advisory `affected_ui[]`)
- `python src/sac_scan.py validate --root .` (strict orphan, grammar, UI slot, quality, cross-domain, and manifest checks)

---

## Tag Grammar (`ARCH`, `REGR`, `DEPRECATED`, `UI`)

Place tags in contiguous single-line comment blocks (`//` or `#`, skipping contiguous doc/annotation lines such as `@...` or `#[...]`) directly above the target symbol:

```dart
// SAC:ARCH: RULE - AuthRepository: MUST NOT access UI state directly
// SAC:REGR: CRITICAL - AuthRepository.refreshToken: MUST verify: SessionStore, TokenCache
class AuthRepository { ... }

// SAC:DEPRECATED: WARNING - LegacyAuthClient: MUST NOT be used; replacement: AuthRepository
class LegacyAuthClient { ... }

// SAC:UI: SCREEN - LoginScreenWidget: screen=auth.login.step1; triggers: AuthRepository.refreshToken; domain: auth_core; keys: login_submit_btn
class LoginScreenWidget { ... }
```

| Tag | Triggers | Required Constraint Structure |
|---|---|---|
| `ARCH` | `RULE`, `CONSTRAINT` | Imperative rule containing `MUST`, `NEVER`, or `ONLY` |
| `REGR` | `WARNING`, `CRITICAL` | Co-edit obligation ending with `verify: <sym1, sym2>` (no self-reference; checked statically by `diff-check` co-edit gate) |
| `DEPRECATED` | `WARNING`, `CRITICAL` | Deprecation obligation ending with `replacement: <symbol\|none>` |
| `UI` | `SCREEN`, `FLOW`, `ACTION` | Semicolon-separated slots: `screen=`, `triggers:`, `domain:`, optional `keys:` |

Canonical grammar spec: [`docs/SAC_V2.md`](docs/SAC_V2.md) and [`docs/adr/0002-canonical-triggers-and-ui-tags.md`](docs/adr/0002-canonical-triggers-and-ui-tags.md).

---

## 8 MCP Tools & Unified CLI

Every MCP tool delegates strictly to `src/sac_scan.py` (parity guaranteed across CLI and Node stdio MCP, with `_perf` timing/size telemetry added in MCP responses):

| MCP Tool | CLI Command | Layer | Purpose |
|---|---|---|---|
| `route_sac` | `route --path <f>` | L0 Route | **Call first when file is known.** Maps filepath -> `domain_id[]` from drawer `files:` lists. |
| `locate_sac_ui` | `locate-ui --query <q>` | Locate UI | Finds UI components by visible label, i18n key (`ui_locale:`), `ValueKey`, route, or `screen=` (`NFKD` search; auto-refreshes `.sac/ui_map.json`). |
| `find_sac_location` | `repo-map --query <q>` | Locate | Searches paths/symbols across 9 languages (`.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1`, `.go`; auto-refreshes `.sac/repo_map.md`). |
| `list_sac_domains` | `list-domains` | Catalog | Returns slim L0 domain cards (`domain_id`, summary, `files_count`) or expands one `--domain`. |
| `get_sac_context` | `context --domain <d>` | L1 Context | Loads `ARCH`, `REGR`, `DEPRECATED`, `hop1`, and active directives in one scoped scan (`--include-ui` adds `ui_routes[]`). |
| `get_sac_constraints` | `lookup <sym> --path <f>` | L2 Verify | Exact contract lookup, `hop1` co-edit targets, `incoming_ui[]`, or `filepath_required` pause gate. |
| `discover_sac` | `discover --domain <d>` | L3 Discover | Slim symbol/line inventory inside a domain's `files:`. |
| `assess_sac_capillarity` | `capillarity --domain <d>` | Audit | On-demand claim-vs-tag coverage, context fitness, and payload checks (never on session boot). |

Additional CLI governance commands: `signals`, `lint-tag`, `drawer-apply`, `gate`, `validate`, `diff-check`, `rename`, `audit-refs`, `split-domains`, `tag-diff`, `directives-lint`, `directives-select`, `directives-convert`.

---

## 5 Portable LLM Skills (`skills/`)

Copy `skills/*` into your agent platform's skills folder (`.cursor/skills/`, `.claude/skills/`, `.agents/skills/`, etc.) so any LLM operates SAC consistently:

| Skill | Role | Entrypoint |
|---|---|---|
| `sac-context` | Reference grammar, contracts, and tool guide | [`skills/sac-context/SKILL.md`](skills/sac-context/SKILL.md) |
| `sac-execution-overlay` | Mandatory workflow for code changes & Q&A (`Route -> Context -> Verify`) | [`skills/sac-execution-overlay/SKILL.md`](skills/sac-execution-overlay/SKILL.md) |
| `sac-onboard` | Human-approved onboarding (`ASSESS` -> `TAG_DELTA` -> `REGISTER`) | [`skills/sac-onboard/SKILL.md`](skills/sac-onboard/SKILL.md) |
| `sac-delegate` | High-scale batch onboarding orchestrator (`scan -> plan -> finalize`) | [`skills/sac-delegate/SKILL.md`](skills/sac-delegate/SKILL.md) |
| `project-directives` | Governance table (`.context/DIRECTIVES.md`) & v5.1 drawer rules | [`skills/project-directives/SKILL.md`](skills/project-directives/SKILL.md) |

---

## Supported Languages

- **Comment & orphan validation (`validate`):** 18+ code extensions supporting `//` or `#` headers (`.dart`, `.py`, `.ps1`, `.js`, `.mjs`, `.jsx`, `.ts`, `.tsx`, `.kt`, `.swift`, `.java`, `.go`, `.rs`, `.cs`, `.c`, `.cc`, `.cpp`, `.h`, `.hpp`).
- **Lexical `DeclSpan` declarations (`repo-map`, `signals`, `diff-check`):** 9 extensions (`.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1`, `.go`) — zero external tree-sitter runtime required.

---

## Documentation & Governance

- [Architecture Overview (`docs/README.md`)](docs/README.md)
- [SAC V2 Specification (`docs/SAC_V2.md`)](docs/SAC_V2.md)
- [Domain Index & Split-v1 Drawers (`docs/SAC_domains.md`)](docs/SAC_domains.md)
- [Validation, Signals & Preamble Settings (`docs/SAC_validate.md`)](docs/SAC_validate.md)
- [Bootstrap & MCP Setup (`docs/SAC_BOOTSTRAP.md`)](docs/SAC_BOOTSTRAP.md)
- [L0 Boot Snippet (`docs/SAC_L0.md`)](docs/SAC_L0.md)
- [Install Guide (`docs/INSTALL.md`)](docs/INSTALL.md)
- [Changelog (`CHANGELOG.md`)](CHANGELOG.md) | [Release Gate (`RELEASE_GATE.md`)](RELEASE_GATE.md) | [Project Policy (`docs/PROJECT_POLICY.md`)](docs/PROJECT_POLICY.md)
- [Governance (`GOVERNANCE.md`)](GOVERNANCE.md) | [Contributing (`CONTRIBUTING.md`)](CONTRIBUTING.md)

## Repository Layout

```text
.sac/                 # Standalone domain manifest (split-v1 or monolith)
src/                  # 15 stdlib Python SAC engine modules + package init
mcp/                  # Node (>= 22) stdio MCP adapter (8 tools) + conformance smoke suite
skills/               # 5 portable LLM skills (context, overlay, onboard, delegate, directives)
templates/            # Project boot & domain manifest templates
docs/                 # Full specifications, examples, L0 boot contract, ADRs
ci/                   # GitHub Actions guard workflow, PS1 wrapper, DoD verifiers
tests/                # Stdlib unittest suite
install.py            # Non-destructive project installer & MCP config generator
pyproject.toml        # Python packaging & `sac` CLI entrypoint
```
