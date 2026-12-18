# SAC — Semantic Architecture Context (Visão Funcional e Arquitetura)

> Guia arquitetural e operacional do **Semantic Architecture Context (SAC)**.  
> Contrato detalhado da API e esquemas: [`SAC_V2.md`](SAC_V2.md).  
> Índice de domínios e schema das gavetas: [`SAC_domains.md`](SAC_domains.md).  
> Regras de validação, baseline e léxico de sinais: [`SAC_validate.md`](SAC_validate.md).  
> Ativação e configuração MCP: [`SAC_BOOTSTRAP.md`](SAC_BOOTSTRAP.md).

---

## 1. O que é o SAC

O **SAC (Semantic Architecture Context)** é um sistema determinístico de governança que acopla restrições arquiteturais, regras estáticas de co-edição (`REGR`) e diretrizes de projeto diretamente no código-fonte e em gavetas modulares (`drawers`), expondo-as de forma cirúrgica para Agentes de IA (LLMs) via **MCP (Model Context Protocol)** e **CLI**, com validação estrita no **CI**.

### O problema que o SAC resolve

1. **Alucinação arquitetural e amnésia de contexto**: Agentes de IA frequentemente violam fronteiras de arquitetura, recriam funções legadas ou contornam regras do projeto porque o contexto reside em arquivos de documentação distantes e desconectados do ponto de edição.
2. **Desperdício massivo de tokens**: Sem um mapa delimitado, LLMs executam varreduras cegas (`rg`, `find`, `Get-ChildItem -Recurse`), estourando janelas de contexto e degradando a qualidade do raciocínio.
3. **Fragilidade de governança**: Textos genéricos em prompts não impedem edições desacompanhadas em funções críticas nem bloqueiam o uso de componentes depreciados.

---

## 2. A Dualidade do SAC: Agente Instrumentado vs. Agente Cego

O design do SAC atende com igual rigor a dois tipos de consumidores:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        CÓDIGO FONTE DO PROJETO                         │
│                                                                        │
│   // SAC:ARCH: Boundary - PaymentService: must use IdempotencyKey      │
│   void processPayment(PaymentRequest req) { ... }                     │
└───────────────────▲────────────────────────────────▲───────────────────┘
                    │                                │
         (Consumo Passivo / Local)         (Consumo Ativo / Estruturado)
                    │                                │
     ┌──────────────┴──────────────┐  ┌──────────────┴──────────────┐
     │         AGENTE CEGO         │  │     AGENTE INSTRUMENTADO    │
     │     (Sem MCP ou skills)     │  │    (Com MCP e/ou Skills)    │
     ├─────────────────────────────┤  ├─────────────────────────────┤
     │ • Lê o arquivo diretamente  │  │ • Roteamento: route_sac     │
     │ • A regra está na linha     │  │ • Contexto: get_sac_context │
     │   imediatamente anterior à  │  │ • Verificação: constraints  │
     │   assinatura do método      │  │ • Tokens mínimos e cirúrgicos│
     │ • Zero dependência externa  │  │ • Métricas de performance   │
     └─────────────────────────────┘  └─────────────────────────────┘
```

### O Agente Cego (sem MCP)
- **Como opera:** Ao receber uma tarefa para editar ou inspecionar um arquivo, o agente abre o código e encontra comentários de uma linha imediatamente acima das assinaturas (`// SAC:` ou `# SAC:`).
- **Independência total:** Não requer servidor MCP em execução, plugins ou scripts locais para entender as regras daquele símbolo.
- **Regras inegociáveis para proteção do agente cego:**
  - As tags **nunca** usam abreviações opacas, hashes ou códigos que exijam consultar um índice externo.
  - É expressamente proibido remover ou encurtar tags sob o falso pretexto de "economizar tokens".

### O Agente Instrumentado (com MCP)
- **Como opera:** Utiliza as ferramentas do servidor Node (`route_sac`, `get_sac_context`, `get_sac_constraints`, etc.) para obter o pacote exato de restrições antes mesmo de tocar no arquivo.
- **Eficiência extrema:** Elimina leituras desnecessárias de arquivos vizinhos, entregando contexto compacto e validado em milissegundos (`_perf.elapsed_ms`).
- **Idempotência:** A resposta JSON retornada pelo MCP é rigorosamente idêntica à retornada pelo CLI (`sac_scan.py`).

---

## 3. Arquitetura para Projetos de Grande Porte e Monorepos

Em repositórios extensos (com centenas de arquivos e múltiplos submódulos de domínio), o modelo do SAC adota salvaguardas essenciais de escalabilidade:

### A. Gavetas Particionadas (`split-v1`) e Manifesto (`.sac/domains.md`)
- **Manifesto L0 (`.sac/domains.md`):** Com `format: split-v1` e `sac_drawer: .sac/domains/{domain_id}.md`, o índice central mantém apenas linhas compactas `domain_id | intent | files_count` para roteamento L0 barato (~2–3 KB para 25 domínios). Layouts embarcados legados (`sac-context/docs/SAC_domains.md`) continuam reconhecidos como fallback quando `.sac/domains.md` não existir, e índices monolíticos podem ser migrados via `sac_scan.py split-domains`.
- **Gavetas individuais:** Cada domínio reside em `.sac/domains/<domain_id>.md`, carregado sob demanda (lazy load). O campo `files:` atua como **barreira de contenção de busca**, e **nunca como fila de leitura em massa**.
- **Configuração de projeto no preâmbulo do índice:** Antes do primeiro `## `, o manifesto aceita chaves `chave: valor` exclusivas do projeto (preservadas por `install.py`; chave repetida falha com `DOMAIN_INDEX_META_DUPLICATE`):
  - `scan_ignore: <dir>, <dir>`: diretórios relativos à raiz (build/código gerado) excluídos de todas as varreduras (`validate`, `repo-map`, `diff-check`, `lookup` sem `--path` e evidência de `verify:`/`replacement:`).
  - `context_max_bytes: <int>`: teto do payload de `context` (≥ 512). Precedência: `SAC_CONTEXT_MAX_BYTES` (env) > `context_max_bytes:` (`manifest`) > `12288` (`default`), reportada em `max_payload_source`.
  - `ui_locale: <path>`: arquivo base de traduções (`.json`, `.arb`, `.dart`, `.ts`, `.js`) relativo à raiz usado por `locate-ui` para cruzar chaves i18n com texto visível na tela.
- **Gerenciamento programático (`sac_drawer_apply.py` / `drawer-apply`):** Única escrita segura em `split-v1`. Opera em dry-run por padrão (exibindo diff e a frase literal `approval_required` antes de `--write`) e suporta `--spec` (gaveta + linha no manifesto), `--directives-table`, `--field-table`, `--meta KEY=VALUE` (para `scan_ignore`, `context_max_bytes`, `ui_locale`) e `--expect FIELD[=VALUE]`.

### B. Gestão Elástica de Budget (`OVER_BUDGET`)
- Cada requisição de contexto respeita o teto efetivo de payload (`env` > `manifest` > `12288` bytes).
- **Degradação Graciosa em vez de Falha Rígida:**
  1. Versões anteriores abortavam com erro `context_payload_too_large` quando um domínio excedia o budget.
  2. A arquitetura atual gera um overlay parcial com `payload_status: OVER_BUDGET`:
     - O grafo `hop1` é compactado para referências `symbol:file:line` (`hop1_compact: true`).
     - Constraints são descartadas na ordem inversa da prioridade de retenção (`REGR: CRITICAL` > `REGR: WARNING` > `DEPRECATED` > anchor `ARCH: RULE` > anchor `ARCH: CONSTRAINT` > non-anchor `ARCH: RULE` > non-anchor `ARCH: CONSTRAINT`, priorizando `RULE > CONSTRAINT`) e movidas para `omitted_constraints[]`.
     - A **Camada de Diretrizes** e as rotas **`SAC:UI`** ficam fora desse orçamento (0 bytes de impacto em `OVER_BUDGET`; use `context --include-ui` para receber `ui_routes[]`).
     - O agente realiza consultas pontuais sob demanda (`get_sac_constraints`) apenas para os símbolos omitidos que forem estritamente tocados pela tarefa.
  3. **Proibição:** Nunca é permitido "afinar" ou remover arquivos, tags ou claims aprovados de uma gaveta apenas para fazê-la caber no budget padrão.

---

## 4. O Pipeline Operacional (L0 a L4)

O ciclo de vida de uma operação de código sob o SAC obedece a um roteamento determinístico:

```text
               [Início da Tarefa de Código / Arquitetura]
                                   │
                         O arquivo alvo é conhecido?
                                   │
                 ┌─────────────────┴─────────────────┐
                SIM                                 NÃO
                 │                                   │
      route_sac(filepath)            ┌───────────────┴───────────────┐
                 │             Relato de UI/Tela?              Busca por código
        O arquivo pertence a         │                               │
         um domínio SAC?      locate_sac_ui(query)        find_sac_location(query)
          ┌──────┴──────┐     (screen, triggers:, domain)     │
         SIM           NÃO           │                    list_sac_domains()
          │             │            │                     (Catálogo geral)
          │      [Fallback Seguro]   │                               │
          │   1. directives-select   └──────────────┬────────────────┘
          │   2. Kernel (.context/directives_map.md)│
          │                                         ▼
          ▼                                  Identificou alvo?
   get_sac_context(domain_id) ◄─────────────────────┘
   (Carrega ARCH, REGR, DEPRECATED, hop1, Diretrizes; --include-ui opcional)
          │
   Status: OVER_BUDGET?
    ├── SIM ──► Chama get_sac_constraints() para os itens em omitted_constraints[]
    └── NÃO ──► Prossegue com overlay completo
          │
          ▼
   [Edição ou Revisão sob Gate: incoming_ui[], diff-check, validate, gate]
```

### Papel de cada Tool no MCP / CLI (8 tools MCP)

| Tool MCP | Comando CLI | Camada | Propósito Principal |
|---|---|---|---|
| `route_sac` | `sac_scan.py route --path <f>` | L0 (Route) | **Primeira chamada obrigatória** quando o arquivo é conhecido. Mapeia arquivo → `domain_id[]`. |
| `locate_sac_ui` | `sac_scan.py locate-ui --query <q>` | Locate UI | Localiza telas/widgets por texto visível, i18n (cruzado com `ui_locale:`), `ValueKey`, `Semantics`, rota ou `screen` via `.sac/ui_map.json` (auto-refresh in place; `--check` read-only; filtros `--domain`/`--screen`). |
| `find_sac_location` | `sac_scan.py repo-map --query <q>` | Locate | Localiza caminhos/símbolos por código e auto-atualiza `repo_map.md` ausente/stale in place (`--check` read-only). |
| `list_sac_domains` | `sac_scan.py list-domains` | L0 (Catalog) | Catálogo compacto (`domain_id` + resumo + `files_count`). Usado apenas quando o alvo é **desconhecido**. |
| `get_sac_context` | `sac_scan.py context --domain <d>` | L1 (Context) | Monta o overlay completo do domínio (`ARCH`, `REGR`, `DEPRECATED`, diretrizes ativas e `hop1` com `Class.method` ↔ `method` e cross-domain; `--include-ui` retorna `ui_routes[]` fora do budget). |
| `get_sac_constraints` | `sac_scan.py lookup --path <f>` | L2 (Verify) | Confirma o contrato exato de um símbolo específico (incluindo `incoming_ui[]` do grafo reverso e uso em `OVER_BUDGET`). |
| `discover_sac` | `sac_scan.py discover --domain <d>` | L3 (Discover) | Inventário cirúrgico (símbolos e linhas, sem o texto das constraints) para descoberta rápida. |
| `assess_sac_capillarity` | `sac_scan.py capillarity --domain <d>` | Audit | Avalia a capilaridade e consistência das tags em relação às reivindicações da gaveta (on-demand; nunca no boot). |

### Comandos CLI de Governança e Ciclo de Vida (fora do MCP)

Além dos equivalentes CLI acima, `sac_scan.py` oferece comandos de autoria, validação e manutenção:

- **Pré e pós-escrita de tags/gavetas:** `lint-tag` (valida tags candidatas antes de gravar, via `--line`/`--sig` ou `--table`/`--spec`), `drawer-apply` (escrita atômica em `split-v1` com `--spec`, `--directives-table`, `--field-table`, `--meta`, `--expect`) e `gate --domain <id>` (executa `validate` + `discover` + `context` + `capillarity`).
- **CI, regressão e baseline:** `validate` (`--strict` padrão, `--lenient`, `--warning-only`, `--summary`, `--save-baseline` / `--baseline`) e `diff-check` (`--patch` / `--base`, bloqueia `REGR` e emite `affected_ui[]` advisory).
- **Sinais de risco e manutenção:** `signals` (cobertura contra `SAC_signals.json`), `rename` (propaga renomeação em `<Symbol>`, `verify:`, `replacement:`, `SAC:UI triggers:` e gavetas), `split-domains` (migra índice monolítico para `split-v1`), `audit-refs` e família `directives-lint` / `directives-select` / `directives-convert`.

---

## 5. A Camada de Diretrizes (Directives Layer v5.1)

Nem toda regra de um projeto é aplicável a um único método ou classe. Para evitar que os agentes precisem ler arquivos de governança extensos em cada tarefa, o SAC unifica diretrizes no payload do domínio:

- **Fonte Semântica (`.context/DIRECTIVES.md` — modelo v5.1):** Tabela de 11 colunas (`ID | Status | Scope | Date | Applies_to | Rule | Forbidden | Validation | Source | Why | Supersedes`, modelo em [`DIRECTIVES.template.md`](DIRECTIVES.template.md)). O motor injeta apenas entradas `active` (`Scope=global` em todo domínio; `Scope=shared` quando citado em `directives:` da gaveta), enquanto `planned` sai apenas como ID em `directives_not_active[]`. `Validation` usa entradas tipadas (`proof:`, `proxy:`, `manual:`).
- **Regras Locais da Gaveta (`rules:`):** Regras exclusivas de um único domínio vivem na própria gaveta no formato v5.1 de 9 campos (`ID | Status | Date | Rule | Forbidden | Validation | Source | Why | Supersedes`), mantendo compatibilidade de leitura com o formato `legacy` de 3 campos (`ID | regra | source`, sinalizado como lacuna).
- **Lacunas, Linting e Seleção:**
  - `directives-lint` (`--root`, `--base REV` para prova de escrita) separa erros bloqueantes `[X]` (ex.: `MODEL_HEADER`, `IMMUTABLE_FIELD`, `SUPERSEDED_ORPHAN`) de lacunas não bloqueantes `[GAP]` (ex.: `why_gap`, `forbidden_gap`, `validation_gap`, `validation_untyped`, `legacy`, `single_domain`, `duplicate_text`).
  - `directives-select` (`--path` / `--domain` / `--overlay <design.md>`) resolve diretrizes na ordem `global → shared → domain:<domain_id>` (e serve de fallback para arquivos sem domínio SAC).
  - `directives-convert` (`--write`, `--drawer-specs`, `--verify-against REV`, `--manifest REV`) migra tabelas de 9 colunas e itens `legacy` de gavetas para v5.1.
- **Macro-Arquitetura (`SAC_architecture.md`):** Lido **uma única vez por sessão**, estabelece o modelo mental geral do sistema (caminho entregue em `architecture_file`).

---

## 6. Gramática das Tags no Código (SSOT)

As tags de código constituem a única Fonte da Verdade (SSOT) das restrições:

```text
// SAC:<TIPO>: <GATILHO> - <Símbolo>: <restrição> [verificações/substitutos/slots]
```

**Regra espacial e de bloco:** cada tag ocupa uma linha física imediatamente acima da assinatura. Múltiplas tags do mesmo símbolo formam um bloco contíguo sem linha em branco (ordem `ARCH` → `REGR` → `DEPRECATED` / `SAC:UI`). O validador pula comentários contíguos, blocos `/* ... */` e anotações/decorators (`@...`, `#[...]`) multilinha com delimitadores balanceados; linha em branco quebra o bloco.

### Tipos Canônicos de Tags

1. **`ARCH` (Invariante Arquitetural — triggers `RULE` | `CONSTRAINT`)**  
   Define fronteiras de camada, acoplamento, imutabilidade ou tipagem obrigatória (exige `MUST`, `NEVER` ou `ONLY`). Todas as tags `ARCH` do domínio entram no `get_sac_context` (`enters_context=yes requires_claim=yes|no`); `ARCH` suplementar fora de `anchor_symbols` recebe `requires_claim=no` (não dispara `OVER_SELECT` nem bloqueia `lint-tag`), e em `OVER_BUDGET` aplica-se retenção `RULE > CONSTRAINT`.  
   *Exemplo:* `// SAC:ARCH: RULE - AuthRepository: MUST NOT access UI state directly`

2. **`REGR` (Co-edição — triggers `WARNING` | `CRITICAL`)**  
   Exige que qualquer modificação no símbolo verifique obrigatoriamente os alvos não auto-referenciais (`regr_verify_self_reference` se igual ao próprio símbolo) listados após `verify:`. No `diff-check` (`.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1`, `.go`; hunks `+`/`-`; atribuição de método interno + classe envolvente; `verify:` não auto-satisfatório), `REGR: CRITICAL` bloqueia qualquer edição descoberta e `REGR: WARNING` bloqueia edição descoberta de assinatura (emite warning com exit 0 em edição apenas de corpo); override requer `SAC-ACK: <symbol>` explícito (rejeita `all`).  
   *Exemplo:* `// SAC:REGR: WARNING - calculateDose: MUST verify: pediatric_module, ui_graph`

3. **`DEPRECATED` (Obsolescência e Bloqueio — triggers `WARNING` | `CRITICAL`)**  
   Sinaliza substituição obrigatória com `replacement: <símbolo|none>`. **Bloqueia qualquer novo uso ou dependência** e indica o substituto canônico.  
   *Exemplo:* `// SAC:DEPRECATED: WARNING - OldApiClient: MUST NOT be used; replacement: ModernHttpGateway`

4. **`UI` (Ponte Estrutural UI ↔ Domínio — triggers `SCREEN` | `FLOW` | `ACTION`)**  
   Conecta telas, steps de wizard e widgets críticos aos handlers/domínios de negócio sem disputar orçamento de regras nem exigir `coverage_claims`:
   - **Slots fechados (separados por `;` para não colidir com `|` de `TAG_DELTA`):** `screen=<id.hierarquico>` (obrigatório em `SCREEN` e `FLOW`; opcional em `ACTION`), `triggers: <sym1, sym2>` (obrigatório em `SCREEN` e `ACTION`; validado no repo como `verify:` e atualizado por `rename`), `domain: <domain_id>` (validado contra `.sac/domains.md`; em `FLOW`, exige `triggers:` ou `domain:`) e `keys: <i18n_or_key>` (opcional).
   - **Isolamento de orçamento e capillarity:** `SAC:UI` **não** entra em `constraints[]` do `context` (0 bytes em `OVER_BUDGET`; `--include-ui` devolve `ui_routes[]`) e **não** participa de `coverage_claims`, `tag_without_claim`, `coarse_coverage_lazy_domain` nem `uncontracted_cross_domain_symbol`.
   - **Grafo reverso:** `lookup` / `get_sac_constraints` injeta `incoming_ui[]` para símbolos referenciados por `SAC:UI`, e `diff-check` reporta `affected_ui[]` em modo **advisory** (não bloqueante).  
   *Exemplo:* `// SAC:UI: SCREEN - CheckoutStepWidget: screen=checkout.shipping.step4; triggers: applyShippingWindowSelection, toggleExpressDelivery; domain: checkout_flow; keys: window_label`

### Qualidade de Tags, Pré-validação e Sinais de Risco

- **Qualidade determinística:** O validador bloqueia constraints com mais de 25 palavras excluindo `verify:`/`replacement:` (`constraint_too_verbose`), termos narrativos (`verbose_narrative_constraint`), markup proibido `` ` `` / `[]` / `{}` (`forbidden_markup_in_constraint`), pontuação final em `verify:`, alvos não resolvidos (`verify_target_unresolved`, `replacement_target_unresolved`, `ui_trigger_unresolved`, `ui_domain_unresolved`), slots inválidos (`ui_slot_invalid`) e auto-referência em `lint-tag` (`regr_verify_self_reference`, `ui_trigger_self_reference`). Como warnings, sinaliza `tag_obligation_overload` (>2 modais), `constraint_unresolved_identifier` e `tag_without_claim`.
- **Pré-escrita (`lint-tag`) e pós-escrita (`gate`):** `lint-tag` aplica as mesmas regras do `validate` (mais bloqueios lint-only) antes de gravar tags novas ou tabelas `TAG_DELTA`; `gate --domain <id>` consolida `validate` + `discover` + `context` + `capillarity`.
- **Léxico de sinais (`.sac/signals.json` / `signals`):** Quando o projeto declara `.sac/signals.json` (modelo em [`SAC_signals.example.json`](SAC_signals.example.json)), `signals` lista símbolos com padrão de risco sem tag (`candidates`), `tagged_without_signal` e `coverage`, e `validate` emite `untagged_signal_symbol` no lugar de `coarse_coverage_lazy_domain`.

---

## 7. Scripts do Engine

Os scripts residentes em `src/` fornecem a infraestrutura que abastece o MCP e o CI:

- [`sac_scan.py`](../src/sac_scan.py): Ponto de entrada CLI unificado (`route`, `locate-ui`, `repo-map`, `list-domains`, `context`, `lookup`, `discover`, `capillarity`, `signals`, `lint-tag`, `drawer-apply`, `gate`, `validate`, `diff-check`, `rename`, `audit-refs`, `split-domains`, `directives-*`, `tag-diff`).
- [`sac_ui_map.py`](../src/sac_ui_map.py): Extrator de sinais de UI (`SAC:UI`, chaves i18n, `ValueKey`, `Semantics`, `data-testid`/`aria-label`, rotas e cruzamento com `ui_locale:`) e motor de `locate-ui` sobre `.sac/ui_map.json`.
- [`sac_repo_map.py`](../src/sac_repo_map.py): Extrator léxico unificado `DeclSpan` (`.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1`, `.go`) e camada Locate com auto-refresh in place em `--query`/`--unrouted` (`--check` read-only).
- [`sac_engine.py`](../src/sac_engine.py) / [`sac_domains.py`](../src/sac_domains.py): Parsing, manifesto `split-v1` + metadados (`scan_ignore`, `context_max_bytes`, `ui_locale`), inclusão completa de `ARCH`, prioridade `RULE > CONSTRAINT` em `OVER_BUDGET`, `hop1` (`Class.method` ↔ `method` + cross-domain), `incoming_ui[]` e capilaridade.
- [`sac_directives.py`](../src/sac_directives.py) / [`sac_directives_convert.py`](../src/sac_directives_convert.py): Resolução, linting (`directives-lint`), seleção (`directives-select`) e migração para o modelo v5.1 (`directives-convert`).
- [`sac_drawer_apply.py`](../src/sac_drawer_apply.py): Aplicação atômica em `split-v1` (`--spec`, `--directives-table`, `--field-table`, `--meta`, `--expect`) e fluxo dry-run + aprovação literal.
- [`sac_validate.py`](../src/sac_validate.py) / [`sac_quality.py`](../src/sac_quality.py): Guardião strict de CI/pre-commit (`--summary`, `--save-baseline`/`--baseline`, `--lenient`, `--warning-only`), validação de bloco/anotações, `SAC-ACK`, `SAC:UI` e qualidade de constraints.
- [`sac_signals.py`](../src/sac_signals.py): Avaliação de cobertura de risco baseada em `.sac/signals.json` (`signals` e `untagged_signal_symbol`).
- [`sac_diff.py`](../src/sac_diff.py): Guard `diff-check` em 2 passadas sobre hunks `+`/`-`, atribuição método interno + classe envolvente, `REGR: CRITICAL` vs `REGR: WARNING`, `verify:` não auto-satisfatório, `SAC-ACK: <symbol>` e `affected_ui[]` advisory.
- [`sac_refs.py`](../src/sac_refs.py): `audit-refs` (referências vivas por classe `history`/`excepted`/`skill`/`code`/`doc`) e `rename` (propaga `<Symbol>`, `verify:`, `replacement:`, `SAC:UI triggers:` e gavetas/manifesto, com `--path` e `ambiguous_refs[]`).

---

## 8. Ecossistema de Skills Especializadas

| Skill | Quando Ativar | Responsabilidade |
|---|---|---|
| `sac-context` | Consulta de referência | Documentação e gramática formal dos contratos SAC. |
| `sac-execution-overlay` | **Toda tarefa de código** | Disciplina mandatória de execução: orquestra a rota, monta o overlay e impede edições fora do gate. |
| `sac-onboard` | Onboarding e auditoria | Avalia capilaridade (`ASSESS`), propõe tags (`TAG_DELTA`) e cria gavetas (`REGISTER`) sob **aprovação humana literal**. |
| `sac-delegate` | Grandes lotes / migrações | Delega onboarding em massa por fatias em repositórios grandes sem saturar contexto. |
| `project-directives` | Governança v5.1 | Criação e manutenção do `.context/DIRECTIVES.md` e regras em gavetas v5.1. |

---

## 9. Evidências Mensuradas e Melhores Práticas

### Resultados de Referência (aferidos em um projeto consumidor de grande porte)
- **Economia de Tokens:** Tags no código reduziram o consumo de tokens em **21%** mesmo para agentes sem MCP (cegos), eliminando reads especulativos.
- **Precisão de Governança:** Agentes com SAC alcançaram **15/16** acertos em decisões arquiteturais restritas contra apenas **9/16** em execuções baseadas em documentação livre.

### O que NUNCA fazer (Anti-Patterns)
1. ❌ **Fazer varredura ampla (`rg "SAC:"` ou `Get-ChildItem`)**: Use sempre o MCP (`route_sac` / `get_sac_context`) ou CLI delimitado.
2. ❌ **Ler todos os arquivos de `files:`**: `files:` é um perímetro de busca, não uma lista de leitura.
3. ❌ **Comprimir tags em siglas enigmáticas**: Tags devem ser claras para modelos de qualquer porte.
4. ❌ **Reduzir gavetas aprovadas para caber no budget**: Deixe a mecânica de `OVER_BUDGET` e `omitted_constraints[]` atuar; nunca mutile a arquitetura por conveniência de métrica.
5. ❌ **Adicionar ou alterar tags manualmente sem passar pelo ciclo de `sac-onboard`**: Modificações de tags exigem aprovação explícita do operador.

---

## 10. Referências

- [`SAC_V2.md`](SAC_V2.md) — Especificação técnica completa (CLI, MCP, CI, gramática formal, `SAC:UI` e diretrizes v5.1).
- [`SAC_domains.md`](SAC_domains.md) — Índice dos domínios arquiteturais e especificação das gavetas.
- [`SAC_validate.md`](SAC_validate.md) — Regras de bloqueio/warning do `validate`, configuração do preâmbulo do índice, baseline e léxico de sinais.
- [`SAC_BOOTSTRAP.md`](SAC_BOOTSTRAP.md) — Guia de instalação, testes de sanidade (`smoke.mjs`) e configuração do servidor MCP.
- [`SAC_L0.md`](SAC_L0.md) — Contrato ultracompacto injetado no boot de agentes (ex.: `AGENTS.md`).
- [`DIRECTIVES.template.md`](DIRECTIVES.template.md) e [`SAC_signals.example.json`](SAC_signals.example.json) — Templates de diretrizes v5.1 e léxico de sinais de risco.
