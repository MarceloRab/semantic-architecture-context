# SAC Domain Index

> Registro compacto de **domínios de contexto** com cobertura SAC física. Atualizado via `drawer-apply` (`sac-onboard`), nunca editado manualmente de forma ad-hoc.
>
> **Preâmbulo configurável (opcional antes do primeiro `## ` ou tabela):**
> - `scan_ignore: build, dist` — diretórios ignorados no scan.
> - `context_max_bytes: 12288` — teto de payload do `context` (degrada graciosamente para `OVER_BUDGET`).
> - `ui_locale: assets/locales/en.json` — arquivo de traduções para `locate_sac_ui` / `locate-ui`.
>
> **Pipeline (MCP / CLI):**
> 1. `route_sac(filepath)` (`route --path <arquivo>`) — roteia arquivo conhecido para `domain_id[]`.
> 2. `find_sac_location(query)` (`repo-map --query`) / `locate_sac_ui(query)` (`locate-ui --query`) — localização léxica ou por UI sem scan global.
> 3. `list_sac_domains()` (`list-domains`) — catálogo L0 compacto quando o alvo for desconhecido.
> 4. `get_sac_context(domain_id)` (`context --domain <id>`) — carrega `ARCH`, `REGR`, `DEPRECATED`, `hop1` e diretrizes v5.1 do domínio (`--include-ui` inclui `SAC:UI`).
> 5. `get_sac_constraints(symbol, filepath, domain_id?)` (`lookup <sym> --path <file>`) — verificação cirúrgica de um símbolo + `incoming_ui[]`.
> 6. `assess_sac_capillarity(domain_id)` (`capillarity --domain <id>`) — auditoria on-demand de claims vs tags e fitness.

## Como usar

1. **Toda intenção de código/arquitetura:** `route_sac(filepath)` (ou `list_sac_domains()` se caminho desconhecido) antes de ler código.
2. **Contexto:** carregar `get_sac_context(domain_id)` apenas para os domínios roteados (nunca abrir todos os domínios).
3. **`files:` é limite de busca, não fila de leitura:** abrir o alvo primário e somente dependências objetivas (`verify:` / `hop1`).
4. **Escalabilidade (`split-v1`):** quando o índice crescer, execute `sac split-domains --root .` para migrar para manifesto L0 + gavetas `.sac/domains/<domain_id>.md`.
5. **Co-edit gate e validação:** após editar, rodar `diff-check` + `validate` (ambos bloqueiam tags órfãs, verbosidade >25 palavras, pontuação em `verify:` e `REGR: CRITICAL` descoberto).

---

## _template

<!-- Copie este bloco via `drawer-apply --spec` após REGISTER ou ONBOARD aprovado; remova comentários HTML. Não adicione tag_count. -->

## example_domain
- intent: One-line semantic summary of this module / context network
- onboarded: YYYY-MM-DD
- drawer_file: .context/docs/architecture_drawers/example.md
- drawer_refs: EX-01, CriticalFlowExample
- anchor_symbols: PrimaryOrchestrator, SecondaryFacade
- files:
  - path/to/backend.ts
  - path/to/frontend.dart
- context_scenarios: SUMMARY, EXTEND, REGRESSION
- coverage_claims:
  - EX_SUMMARY_ORCH | SUMMARY | ARCH | PrimaryOrchestrator | path/to/backend.ts
  - EX_EXTEND_ORCH | EXTEND | ARCH | PrimaryOrchestrator | path/to/backend.ts
  - EX_REGR_FACADE | REGRESSION | REGR | SecondaryFacade | path/to/frontend.dart
- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints
- known_gaps:
