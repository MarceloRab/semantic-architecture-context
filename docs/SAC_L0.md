## SAC (Semantic Architecture Context)

Mandatory before editing, reviewing or planning code (use active SAC MCP tools when available; otherwise CLI):

1. Once per session: read `.sac/architecture.md` (or `docs/SAC_architecture.md`, if present).
2. Route target file → domain(s): `python src/sac_scan.py route --path <repo/rel/path> --root .`. Run step 3 for every `domain_id` in `routes[<path>]`. Never open `.sac/domains.md`, `.sac/domains/*.md`, or `SAC_domains.md`.
   - Unknown code target: `python src/sac_scan.py repo-map --query <symbol|path> --root .`.
   - UI vocabulary bug/request (visible text, i18n key, screen): `python src/sac_scan.py locate-ui --query "<text>" --root .`.
   - Empty domain list: run `python src/sac_scan.py directives-select --path <repo/rel/path> --root .` (prints global directives and `- UNROUTED <path>`), then follow the kernel directives gate (`.context/directives_map.md` → `active` rows of `.context/DIRECTIVES.md` by ID via `rg`, never reading all of `.context/DIRECTIVES.md`); `RESULT GAPS` or `RESULT FAIL` → HALT and report the printed IDs to the operator.
3. Per routed domain: `python src/sac_scan.py context --domain <id> --root .`. Returned `directives[]`, `rules[]`, tags and `hop1` are the full directive set (`rule` → requirement, `forbidden` → forbidden shortcut, `validation` → evidence). Do not read all of `.context/DIRECTIVES.md`, `directives_map.md` or unrouted domains.
   - If `OVER_BUDGET`: run `python src/sac_scan.py lookup <symbol> --path <file> --root .` for each `omitted_constraints[]` item (and any compacted `hop1` touched by the edit).
4. Any `route`/`context` error (`domain_directives_invalid`, `domain_contract_violation`, `route_path_outside_root`) → HALT with `code`; never compensate by reading files manually.

Code tags & writes:
- `// SAC:` / `# SAC:` above a signature is binding; never edit, reword or remove it outside `sac-onboard`.
- `SAC:REGR … verify: a, b`: editing the symbol requires checking every listed target in the same change.
- `SAC:DEPRECATED … replacement: X`: no new use; migrate to `X` (`none` = remove).
- Any SAC write (tags, drawers, manifest; symbol renames via `sac_scan.py rename`): only via `sac-onboard` (`skills/sac-onboard/SKILL.md`) with literal operator approval; never improvise.
