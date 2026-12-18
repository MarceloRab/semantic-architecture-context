---
name: project-directives
description: "Use primarily from planejamento-contratual-harness during planning, and before sensitive implementation/review when .context/DIRECTIVES.md exists, to qualify decisions that may become project paradigms: remote SSOT, offline-first, ID construction, sync strategy, API contract, persistence authority, permission authority, or repeated architectural rule. Qualify, read, propose, and enforce project directives without writing recorded context automatically."
---

# Project Directives

This skill governs semantic directives. It does not contain project directives.
Real directives live in the target repository at `.context/DIRECTIVES.md`.
Drawer-level rules live in SAC drawers (`rules:`); the model is v5.1.

## Boundary

- Context gate: architecture, known paths, recorded context targets.
- Directive gate: semantic rule that governs future implementation decisions.

Do not update `active_context`, `current_execution`, drawers, or recorded
context from this skill. If a durable memory update is needed, hand off to the
project's recorded-context/update skill with a known context path.

## Invocation Model

Primary invoker: `planejamento-contratual-harness`.

Use this skill during planning when a decision may define reusable semantics for
more than one implementation. Do not run it as a global hook for every edit.

Execution and review may consult this skill only when `.context/DIRECTIVES.md`
exists or when the task touches a sensitive layer covered by a known directive.

## Qualification

A decision is a directive only when it passes at least 2 of 3:

1. Broad scope: affects multiple modules, features, or future tasks.
2. Low reversibility: reverting requires broad refactor or migration.
3. Precedent: creates a pattern for analogous future decisions.

Also require one of these:

- The decision likely affects at least two future implementations.
- The decision protects a critical boundary: identity, persistence, sync,
  permission, validation authority, schema, API contract, or domain rule.

Examples that usually qualify:

- Remote SSOT vs offline-first.
- ID construction format for persisted/synced entities.
- Sync conflict strategy.
- Internal API/data contract authority.
- Validation or permission authority.

Do not register local style, naming, one-file behavior, list ordering, or cheap
reversible choices as directives. Those belong in the plan for that track, not
in `.context/DIRECTIVES.md`.

## Required Read Before Code

Before code implementation, refactor, or review:

1. Check only whether `.context/DIRECTIVES.md` exists at the target repo root.
2. If absent, state: `No project directives registered.`
3. For each known target path run
   `python src/sac_scan.py directives-select --path <repo/rel/path> --root .`
   (or `python sac-context/src/sac_scan.py` in embedded installs, or `context --domain <id>` for a routed SAC domain). Its lines, in the order
   `global` → `shared` → `domain:<domain_id>`, are the whole directive set of
   the task; never read `.context/DIRECTIVES.md` whole or the `rules:` of another
   domain.
4. `DIRECTIVES not_adopted` (table without `Why`/`Supersedes`) or a
   `- UNROUTED <path>` line: follow the kernel directive gate for that path
   (`.context/directives_map.md` → matching `active` rows by ID via `rg`, never
   reading all of `.context/DIRECTIVES.md`), the map being only a transition
   index for paths without a SAC domain.
5. If an active directive conflicts with the task, stop and request explicit
   human decision.

Do not read `active_context`, drawers, or `current_execution` for this skill.
That is context-gate work.

## Directive Model (v5.1)

Format of the table and of the drawer item: `docs/DIRECTIVES.template.md`
(this skill does not repeat it). Contract: `docs/SAC_V2.md`, section
"Camada de diretrizes v5.1".

Three levels, chosen by counting the SAC domains the rule really governs
(evidence: a symbol or file of the domain under the rule):

- 1 domain → item in the drawer `rules:` of that domain;
- 2 or more domains → `shared` row of `.context/DIRECTIVES.md`, cited in the
  `directives:` list of every affected drawer;
- the whole app → `global` row of `.context/DIRECTIVES.md`.

`python src/sac_scan.py directives-lint --root .` proves the model and
the count (`[X]` codes block; `[GAP] <ID> single_domain`, `duplicate_text`,
`legacy`, `why_gap`, `forbidden_gap`, `validation_gap`, `validation_untyped`
are gaps only the operator closes). A field only the operator can fill carries
`GAP:operator`; never invent `Why`, `Forbidden`, or `Validation`.

Neither the 8-column table nor `.context/directives_map.md` is a directive source.
An old table is migrated by `directives-convert --write` (see the contract); the map
never holds `Rule`, `Forbidden`, rationale, or evidence.

## Write Paths

- Table (`global`/`shared`): a direct edit of `.context/DIRECTIVES.md` after
  explicit operator confirmation; the write counts only when
  `python src/sac_scan.py directives-lint --base HEAD --root .` prints
  `RESULT PASS`. `Rule`, `Forbidden`, `Scope`, and a complete `Why` change only
  by supersession (new row with `Supersedes`, old row `superseded`), on operator
  request; never in place.
- Drawer (`directives:` IDs and `rules:` items): only through `sac-onboard`
  (`drawer-apply` dry-run → the literal approval phrase → `--write`); never
  Read + Edit of a drawer.
- Reclassification (a rule changing level): supersession with identical `Rule`,
  `Forbidden`, and `Validation`, table row through this skill and drawer item
  through `sac-onboard`.

## Capture Flow

Never write automatically.

When the user says a decision is a directive, or the planner detects a decision
that appears to create a paradigm:

1. Apply the qualification test.
2. Check the proposed directive does not contradict active directives
   (`directives-select` on the affected paths).
3. Count the affected SAC domains and pick the level.
4. Propose one complete entry in the template format: a table row for
   `global`/`shared` plus the `directives:` change of each affected drawer, or a
   drawer `rules:` item for one domain.
5. Write only after explicit human confirmation, through the write path of its
   level, and cite the `directives-lint --base HEAD` result.

If it fails qualification, say it is not a directive and continue without
recording.

## Planning Integration

During contractual planning:

- Use `planejamento-contratual-harness` as the normal entrypoint for this skill.
- Treat accepted active directives as closed planning decisions.
- If a directive applies to a sensitive track, copy its `Rule` into the track
  requirements.
- Copy its `Forbidden` value into the track forbidden list when it names an
  implementation shortcut.
- Include its `Validation` signal in acceptance criteria or validation
  expectation.
- Put local or one-track-only decisions in the plan only; do not promote them
  to `.context/DIRECTIVES.md`.
- Use `directives-select --path` to locate the directives of each diff target;
  `.context/directives_map.md` only for paths without a SAC domain, never as
  the directive source of truth.

If a new directive also requires durable project memory, use the recorded
context gate after the target path is known. Do not use FastContext to discover
where to write directives or context.

## Output

When this skill is used, report:

```text
Project directives:
- Invoked by: planejamento-contratual-harness|execution|review|manual
- File: present|absent
- Relevant active directives: [IDs or none]
- Conflicts: [none or directive ID + reason]
- Candidate directive: [none or proposed entry + level (global|shared|domain:<id>) awaiting confirmation]
- Lint: [not run or directives-lint --base HEAD result]
- Track promotion: [none or requirement/forbidden item]
```
