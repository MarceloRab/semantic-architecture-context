# SAC Domain Index

> Registro compacto de **módulos/redes de escopo** com cobertura SAC física. Atualizado somente por `sac-onboard mode=REGISTER` ou após `mode=TAG_DELTA` com gate PASS.
>
> **Route L0 (catalog):** `list_sac_domains()` → `domain_id` + `intent` + `files_count` (sem dump de files).
> **Locate UI:** `locate_sac_ui({query})` → relato de tela/i18n/ValueKey/rota → widget + `screen` + `ui_domain` + `triggers:` (via `ui_locale:` opcional no preâmbulo).
> **Context fast path:** `get_sac_context({domain_id})` → anchors + todas `REGR`/`DEPRECATED` + hop1 em um overlay de um único domínio (`SAC:UI` não consome budget de regras).
> **Discover L1:** `discover_sac({domain_id})` → inventário slim (`file/line/type/symbol` [+ `verify`/`replacement`]); sem constraint.
> **Verify:** `get_sac_constraints` — `filepath` explícito ∈ `files:` (+ `domain_id` opcional).
> **Capillarity (on-demand):** `context_scenarios` + `coverage_claims` no domain; ausentes ⇒ `UNRATED`. Nunca entram no catalog L0 nem no expand. Assessor: `capillarity --domain` / `assess_sac_capillarity` (T2/T3). Três eixos: (A) `status` claims vs tags; (B) `fitness_status` papéis estruturais + seleção Context (`ARCH` ∈ `anchor_symbols`); (C) `payload_status` + `payload_warn`. `quality_status=PASS` com `SUFFICIENT`+`FIT`+(`OK`\|`OVER_BUDGET`); `OVER_BUDGET` é WARN — **MUST NOT** thin `files:`/tags/claims.

## Como usar

1. **Toda intenção de código/arquitetura:** `list_sac_domains()` antes de ler código.
2. **Route:** exatamente um `intent` compatível → auto-selecionar; zero → bounded-unmapped; múltiplos → perguntar / NO-GO.
3. **Contexto:** `get_sac_context({domain_id})` monta anchors + `REGR`/`DEPRECATED` + hop1 em uma chamada; nunca carregar todos os domínios.
4. **Alvo concreto:** `get_sac_constraints(<symbol>, filepath=<path ∈ files:>, domain_id)`.
5. **Inspeção detalhada:** `files:` é limite de busca, não fila de leitura; abrir o alvo primário e somente dependências objetivas da task. `discover_sac({domain_id})`; fallback `rg` scoped.
6. **Novo domínio:** `sac-onboard mode=ASSESS`; `REGISTER` só indexa tags existentes; `TAG_DELTA` é o único modo que altera tags.
7. **Capilaridade:** opcional; base `SUMMARY, EXTEND, REGRESSION`; claims = `claim_id|scenario|tag_type|symbol|filepath` (5 colunas). Papéis estruturais: `SUMMARY`→ARCH, `EXTEND`→ARCH, `REGRESSION`→REGR; `ARCH` para Context deve constar em `anchor_symbols`. Sem claims ⇒ não declarar suficiência.
8. **Saída:** handoff somente no chat; não criar relatório persistente. Registrar `sac_scope`, limite real, warnings e `domain_index_status`.

### COR-3 — resolução de domínio (fechada)

| Overlap diff/intent ↔ `files:` | Ação |
|--------------------------------|------|
| **Exatamente 1** domínio por intent ou overlap | Auto-selecionar e montar contexto |
| **0** domínios compatíveis | `sac_scope: unmapped`; busca bounded com `fd`/`rg`/`bat`; sem diretório objetivo → HALT |
| **N>1** | Perguntar / NO-GO — **proibido** chutar |

---

## _template

<!-- Copie este bloco somente após REGISTER ou TAG_DELTA com gate PASS; remova comentários HTML. Não adicione tag_count. Capillarity opcional: declare context_scenarios + coverage_claims juntos, ou omita ambos. -->

## example_domain
- intent: One-line semantic summary of this module / context network
- onboarded: YYYY-MM-DD
- drawer_file: .context/docs/architecture_drawers/02_engines_mechanisms.md
- drawer_refs: MECH-XXX, CriticalFlowExample
- anchor_symbols: PrimaryOrchestrator, SecondaryFacade
- directives: D001, D006
- files:
  - path/to/backend.ts
  - path/to/frontend.dart
- context_scenarios: SUMMARY, EXTEND, REGRESSION
- coverage_claims:
  - EX_SUMMARY_ORCH | SUMMARY | ARCH | PrimaryOrchestrator | path/to/backend.ts
  - EX_EXTEND_ORCH | EXTEND | ARCH | PrimaryOrchestrator | path/to/backend.ts
  - EX_REGR_FACADE | REGRESSION | REGR | SecondaryFacade | path/to/frontend.dart
- rules:
  - EX-R01 | PrimaryOrchestrator NEVER retries a remote write after ACK timeout | design.md D4
- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints
- known_gaps:

<!-- directives: só IDs Scope=shared de .context/DIRECTIVES.md (global já entra sempre). rules: regra local fora do código, `RULE_ID | regra | source`, `|` literal = `\|`. Contrato: SAC_V2.md "Camada de diretivas". -->

---

<!-- Domínios reais do projeto residem em .sac/domains.md (ou sac-context/docs/SAC_domains.md). Este arquivo documenta o schema + _template. -->
