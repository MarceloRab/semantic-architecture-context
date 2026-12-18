# SAC Domain Index
scan_ignore: tests

## sac_core
- intent: SAC scanner CLI, parser, repo-map, ui-map, directives and validation engine
- onboarded: 2026-12-18
- drawer_file:
- drawer_refs:
- anchor_symbols: lookup, parse_sac_domains, validate
- files:
  - install.py
  - src/sac_diff.py
  - src/sac_directives.py
  - src/sac_directives_convert.py
  - src/sac_dispatch.py
  - src/sac_domains.py
  - src/sac_drawer_apply.py
  - src/sac_engine.py
  - src/sac_quality.py
  - src/sac_refs.py
  - src/sac_repo_map.py
  - src/sac_scan.py
  - src/sac_signals.py
  - src/sac_tag_diff.py
  - src/sac_ui_map.py
  - src/sac_validate.py
- on_edit: sac-execution-overlay + route_sac + get_sac_constraints
- known_gaps:
