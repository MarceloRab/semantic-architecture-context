# Changelog

Todas as alterações notáveis neste projeto serão documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/),
e este projeto adere ao [Semantic Versioning](https://semver.org/lang/pt-BR/).

---

## [0.2.0] - 2026-12-18

Atualização completa para paridade com o motor SAC `0.2.0`, priorizando economia de tokens, ponte estrutural `SAC:UI` e governança determinística de ciclo de vida (sem compatibilidade retroativa com sintaxes pré-canônicas removidas).

### Adicionado
- **Ponte estrutural `SAC:UI` (`SCREEN | FLOW | ACTION`)**: conecta telas, fluxos e ações UI a handlers e domínios sem competir por orçamento (`0` bytes em `OVER_BUDGET`; `--include-ui`), com indexação em `.sac/ui_map.json`, comando `locate-ui` / tool MCP `locate_sac_ui` (com `ui_locale:` e normalização Unicode `NFKD`), `incoming_ui[]` no `lookup` e `affected_ui[]` advisory no `diff-check`.
- **Roteamento L0 e Manifesto `split-v1`**: subcomando `route` / tool `route_sac`, `split-domains`, gavetas individuais sob demanda em `.sac/domains/<id>.md` e preâmbulo configurável (`scan_ignore:`, `context_max_bytes:`, `ui_locale:`).
- **Locate unificado em 9 linguagens (`DeclSpan`)**: `repo-map` / `find_sac_location` com extração léxica unificada para `.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1` e `.go`, mantendo auto-refresh in place em `--query`/`--unrouted` e modo `--check` estritamente read-only.
- **Governança de autoria e manutenção**: `lint-tag` (pré-escrita com bloqueios lint-only), `drawer-apply` (escrita atômica em `split-v1` com aprovação literal), `gate` (check unificado de domínio), `signals` (cobertura de risco via `.sac/signals.json`), `rename` (propagação atômica inclusive em `SAC:UI triggers:`), `audit-refs`, `tag-diff` e `validate --baseline` / `--summary`.
- **Camada de Diretrizes v5.1**: integração de `.context/DIRECTIVES.md` e `rules:` locais com `directives-lint`, `directives-select` e `directives-convert`.
- **Skills expandidas**: atualização de `sac-context`, `sac-onboard` e `sac-execution-overlay`, e inclusão de `sac-delegate` e `project-directives`.

### Alterado
- **Triggers canônicos estritos (sem backfill `0.1.0`)**: `SAC:ARCH` adota `RULE | CONSTRAINT`, `SAC:REGR` e `SAC:DEPRECATED` adotam `WARNING | CRITICAL`, e `SAC:UI` adota `SCREEN | FLOW | ACTION` (ADR-0002).
- **Orçamento elástico (`OVER_BUDGET`)**: `context` realiza compactação progressiva (`hop1_compact` e retenção por prioridade `REGR: CRITICAL > REGR: WARNING > DEPRECATED > ARCH: RULE > ARCH: CONSTRAINT`), listando itens cortados em `omitted_constraints[]`.
- **MCP Node stdio (8 tools)**: `mcp/server.mjs` atualizado com `route_sac`, `locate_sac_ui` e `find_sac_location`, mantendo layout standalone `.sac/` prioritário e fallback automático para `sac-context/`.
- **Co-edit gate estático em 2 passadas (`diff-check`)**: avaliação cross-file com distinção `CRITICAL` (corpo e assinatura) vs `WARNING` (assinatura bloqueante / corpo advisory), atribuição simultânea a método interno e classe envolvente, e cobertura não auto-satisfatória.

## [0.1.0] - 2026-08-20

### Alterado
- **Alvos de `verify:` preservados**: o parsing termina em `;` ou no fim da linha, de modo que alvos depois de pontos ou vírgulas que antes eram perdidos passam a participar do veredicto do gate (Track 01).
- **Veredicto independente da ordenação**: `_is_covered` passa a ser avaliado somente depois da coleta do conjunto completo de símbolos e arquivos alterados; violações antes ocultas pela ordem de caminhos passam a ser reportadas, e alvos coeditados deixam de falhar apenas por aparecerem depois (Track 04).
- **Arquivos antes em `FAIL CLOSED` agora avaliados**: o registro lexical inclui Python, JavaScript/JSX, TypeScript/TSX e Go; arquivos nessas linguagens que antes paravam como linguagem desconhecida agora têm seus símbolos avaliados pelo gate (Track 05).

### Documentação
- Publicada a semântica exata do co-edit gate, a política de vetos do projeto e o enquadramento de `DIAGNOSE` exclusivamente como cenário de benchmark.

## [0.1.0-rc] - 2026-08-19

Release candidate consolidando a conclusão do Bloco 01 (SAC como MCP Público independente e universal).

### Breaking
- **Veredicto do gate `diff-check` independente da ordem dos caminhos**: a cobertura `verify:` agora é avaliada somente após reunir todos os símbolos e arquivos alterados. Esta correção muda o comportamento do gate: PRs que antes passavam porque um alvo ainda não havia sido visto podem agora falhar com a violação real, enquanto alvos coeditados deixam de exigir `SAC-ACK` apenas por aparecerem depois na ordenação do diff.

### Adicionado
- **Repositório Público Independente**: Repositório extraído e auditado (`AUDIT.md`), sob licença permissiva MIT e Código de Conduta Contributor Covenant v2.1.
- **Superfície MCP Única em Node ESM**: Servidor MCP stdio em `mcp/server.mjs` como autoridade única de interface MCP, eliminando o legado Python MCP.
- **Engine e CLI Python stdlib**: CLI e motor de varredura `src/sac_scan.py` e `src/sac_engine.py` compatíveis com Python 3.11+ utilizando 100% biblioteca padrão (zero dependências externas).
- **Separação Estrita de Manifestos**: Manifesto do projeto `owned` em `.sac/domains.md` preservado e template de referência `managed` em `templates/domains.template.md`, com suporte a transição determinística de layouts legados.
- **Atestação de Gates de Segurança**: Campo `gates_bypassed` incluído no payload estruturado quando variáveis de escape (`SAC_ALLOW_*`) estiverem ativas, e terceira classe unificada de erros de ambiente (`sac.environment.*`).
- **Instalador Universal `install.py`**: Script stdlib de setup rápido e validação de pré-requisitos (`--target`), preservando byte a byte manifestos pré-existentes.
- **Skills Públicas Sanitizadas**: Três skills para agentes de IA (`skills/sac-context/`, `skills/sac-onboard/`, `skills/sac-execution-overlay/`) com caminhos 100% relativos e desambiguação estrita de escopo.
- **Governança Aberta**: Documentação de modelo de decisão e contribuição em `GOVERNANCE.md`, `CONTRIBUTING.md` e repositório de ADRs em `docs/adr/`.
- **Pipeline de CI com Matriz de Runtime**: Workflow GitHub Actions (`.github/workflows/ci.yml`) testando PRs de forks em matriz Python (3.11, 3.12, 3.13) × Node (22, 24) com permissões mínimas (`contents: read`) e gates de higiene/versão.
- **Release Gate para Bloco 02**: `RELEASE_GATE.md` estabelecendo os 9 critérios obrigatórios para a liberação da tag final `0.1.0`.
