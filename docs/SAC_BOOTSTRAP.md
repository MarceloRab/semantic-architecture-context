# SAC Bootstrap — Como ativar SAC em um projeto

> Guia operacional para ativar SAC em um projeto alvo usando este repositório (`semantic-architecture-context`) e [`install.py`](../install.py). Não substitui [`SAC_V2.md`](SAC_V2.md); é o ponto de partida prático.

---

## 1. Instale os deps do MCP e inicialize o projeto alvo

No clone de `semantic-architecture-context`:

```bash
cd mcp && npm ci && cd ..
python install.py --target /caminho/do/seu-projeto
```

O instalador `install.py` valida Python `>= 3.11` e Node `>= 22`, e no projeto alvo:
- **Cria `.sac/domains.md`** a partir de `templates/domains.template.md` (**preservando 100% byte-a-byte** `.sac/domains.md` e eventuais `.sac/domains/*.md` caso já existam).
- **Cria ou atualiza `AGENTS.md`** com as entradas de linha de comando SAC e regras L0.
- **Injeta hooks idempotentes** apenas em arquivos de harness já existentes (`.cursorrules`, `CLAUDE.md`, `.github/copilot-instructions.md`, sem criar arquivos fantasma).
- **Valida `list-domains`** contra o projeto alvo e **imprime o bloco JSON `mcpServers`** sem alterar arquivos globais do host.

> Se preferir embutir cópia local do workflow/skills no projeto alvo, copie também `ci/sac_guard.yml` (ver seção 2) e `skills/` (seção 5).

---

## 2. Ativar o CI guard (GitHub Actions)

1. Copie `ci/sac_guard.yml` para `.github/workflows/sac_guard.yml` no projeto alvo (ou aponte o workflow para o checkout do SAC se optar por repo central).
2. Ajuste a branch alvo se necessário (padrão: `main`).
3. O workflow roda `diff-check` e `validate` em modo **strict** (padrão). Um projeto adotando SAC gradualmente pode usar `--lenient` / `--warning-only` temporariamente (ver seção 6).

```bash
mkdir -p .github/workflows
cp ci/sac_guard.yml .github/workflows/sac_guard.yml
```

---

## 3. Registrar o MCP SAC (Node stdio)

Entrypoint MCP = **Node** (`mcp/server.mjs`, requer Node `>= 22`). Tags no código = SSOT; Python CLI (`src/sac_scan.py`) = implementação canônica de leitura.

Antes do primeiro uso: `cd mcp && npm ci`. Se a IDE não encontrar `python3`/`python` no `PATH`, defina `SAC_PYTHON` no `env` do servidor (o bloco gerado por `install.py` já preenche `SAC_ROOT` e `SAC_PYTHON`).

### Cursor / Claude Desktop

```json
{
  "mcpServers": {
    "sac": {
      "command": "node",
      "args": ["/caminho/absoluto/para/semantic-architecture-context/mcp/server.mjs"],
      "env": {
        "SAC_ROOT": "/caminho/absoluto/para/seu-projeto",
        "SAC_PYTHON": "python3"
      }
    }
  }
}
```

Pipeline de execução recomendado: **session boot** `route_sac(filepath)` → `get_sac_context(domain_id)` para cada domínio devolvido (lista vazia → gate de diretivas do projeto) → `get_sac_constraints(symbol, filepath, domain_id)` quando houver alvo preciso. Relato de UI/tela sem path → `locate_sac_ui(query)`. Símbolo/arquivo desconhecido → `find_sac_location(query)` ou `list_sac_domains()`. `discover_sac` serve como inventário opcional.

### OpenCode

Arquivo `.opencode.json` (projeto) ou `~/.opencode.json` (`cwd` = raiz do projeto):

```json
{
  "mcpServers": {
    "sac": {
      "type": "stdio",
      "command": "node",
      "args": ["./mcp/server.mjs"],
      "env": {
        "SAC_ROOT": "."
      }
    }
  }
}
```

### Codex (OpenAI)

Arquivo `~/.codex/config.toml` (user) ou `.codex/config.toml` (projeto trusted):

```toml
[mcp_servers.sac]
command = "node"
args = ["./mcp/server.mjs"]
env = { SAC_ROOT = "." }
```

---

## 4. Ordem de degradação para consulta SAC (READ only)

Os MCPs SAC **só leem** constraints; não pedem alteração no projeto e **não autorizam** criar tags. As tags no código permanecem SSOT; o MCP apenas monta o contexto.

**Session boot (qualquer intenção de código/arquitetura):** chamar `route_sac(filepath)` com o arquivo alvo antes do primeiro Read; relato de UI sem path → `locate_sac_ui(query)`; alvo desconhecido → `find_sac_location(query)` (`repo-map --query`), e só então `list_sac_domains()`. Falha MCP → anunciar CLI; **não** rodar `rg` global.

**Modo READ (pergunta):** Route → Context → Verify preciso; resposta compacta ≤15 linhas; citar `sac_perf: <ms>, <bytes>B` se `_perf` presente.

Se o MCP não estiver disponível, siga esta ordem e anuncie cada nível ao usuário:

1. **Route / Locate:** `route_sac(filepath)` (nunca abrir `.sac/domains.md` nem `.sac/domains/*` diretamente; formato `split-v1` em `SAC_V2.md`); UI → `locate_sac_ui(query)`; alvo desconhecido → `find_sac_location(query)` / `list_sac_domains` (bounded-unmapped).
2. **Context:** `get_sac_context({domain_id})` — anchors + todas `REGR`/`DEPRECATED` + hop1 em uma varredura de um único domínio; `payload_status=OVER_BUDGET` → overlay parcial; `get_sac_constraints(symbol, file)` para cada `omitted_constraints[]`.
3. **MCP Verify:** `get_sac_constraints(symbol, filepath?, domain_id?)` — omitido → PAUSE `filepath_required` (≡ CLI), inclui `incoming_ui[]`.
4. **Discover opcional:** `discover_sac({domain_id})` quando o overlay não localizar o alvo.
5. **CLI:** `route --path`; `locate-ui --query`; `repo-map --query`; `list-domains`; `context --domain`; `lookup --path`; `discover --domain` — mesmo JSON que MCP.
6. **Fallback manual:** `rg "SAC:" -n <file>` somente nos `files:` do domínio e somente para tags existentes.

**Anti-inventário:**

| Situação | Ação |
| --- | --- |
| Alvo sem `SAC:` | **Não faça nada** sobre tags |
| Path tagueado + MCP e CLI indisponíveis | **NO-GO / STOP** |
| MCP ausente | **Não** invente `// SAC:`; **não** dispare `sac-onboard` automaticamente |

WRITE de tags = skill `sac-onboard` (ou pedido humano explícito) apenas. Ver [`SAC_V2.md`](SAC_V2.md) § READ vs WRITE.

### 4.1 Smoke MCP (aceite operacional pós-registro — obrigatório)

Após registrar o servidor Node, na sessão do agente confirme:

1. Servidor `sac` = **Ready** nas configurações de MCP do cliente.
2. Boot probe: `list_sac_domains()` retorna catalog em **&lt; 5s**.
3. As 8 tools estão listadas: `route_sac`, `locate_sac_ui`, `find_sac_location`, `list_sac_domains`, `get_sac_context`, `discover_sac`, `get_sac_constraints`, `assess_sac_capillarity`.
4. Em domínio resolvido: `get_sac_context(domain_id)` retorna anchors + `REGR`/`DEPRECATED` + hop1 em **&lt; 5s**; `files:` permanece limite de busca, não fila de leitura.
5. Em símbolo tagueado: `get_sac_constraints(symbol, filepath=<file>)` → `found=true` em **&lt; 5s**.
6. Respostas MCP incluem `_perf.elapsed_ms` e `_perf.payload_bytes` — citar 1 linha no report; não dump JSON.
7. Smoke local: `cd mcp && npm run smoke`.

Sem smoke verde no host → **BLOQUEIO** documentado; use CLI anunciado; **não** declare feature MCP cumprida.

### 4.2 DoD operacional

| # | Gate |
|---|---|
| D1 | MCP Ready |
| D2 | Boot probe OK |
| D3 | Q&A ou edit via Route→Context→Verify sem `rg` global |
| D4 | `_perf.elapsed_ms` + `_perf.payload_bytes` citados quando presentes |
| D5 | `npm run smoke` exit 0 |

Falhas comuns se a tool não listar:

- `npm ci` não rodado em `mcp/`.
- `args` apontando para `server.mjs` de outro projeto ou `SAC_ROOT` incorreto.
- Lookup MCP sem `filepath` → rejeição de schema Zod (`filepath` required).
- `python` / `SAC_PYTHON` fora do `PATH` da IDE (adapter spawna CLI Python).
- Servidor `sac` desabilitado na UI MCP.

Ausência de MCP na sessão ≠ inventar comentários; autoriza só degradação anunciada → CLI/`rg` **ou** `NO-GO` conforme a tabela acima. MCP “opcional por desenho” = **proibido**.

---

## 5. Skills SAC incluídas

As 5 skills SAC ficam em `skills/` (e podem ser copiadas para `.cursor/skills/`, `.claude/skills/`, `.agents/skills/` ou equivalente da sua IDE):

```text
skills/
  sac-context/SKILL.md
  sac-onboard/SKILL.md
  sac-execution-overlay/SKILL.md
  sac-delegate/SKILL.md
  project-directives/SKILL.md
```

---

## 6. Validate — fases de adoção

`validate` é stdlib: sem `tree-sitter`, sem dependência por linguagem. Detalhes: [`SAC_validate.md`](SAC_validate.md).

### Fase 1 — dry-run (obrigatório antes de ativar o strict no CI)

```powershell
python src/sac_scan.py validate --root . --json
```

Conte `orphans` e `quality_violations`. Use `--save-baseline` / `--baseline` para acompanhar dívida existente vs nova sem mascarar falhas.

### Fase 2 — migração temporária (com prazo registrado)

Ajuste o `sac_guard.yml` para `validate --root . --lenient` (qualidade vira warning) ou `--warning-only` (exit 0 sempre) até zerar a dívida.

### Fase 3 — strict

Volte ao `validate --root .` (padrão). O CI passa a falhar em orphans, multimembership descontratada e violações de qualidade.

---

## 7. Primeiro onboard

Para adicionar o primeiro domínio SAC ao projeto, siga a skill `sac-onboard`:

```text
Use a skill sac-onboard (skills/sac-onboard/SKILL.md) para avaliar a funcionalidade [NOME] e criar as linhas SAC necessárias.
```

A skill exige aprovação do usuário antes de injetar tags (Etapa 1 → Etapa 2).

---

## 8. Edições futuras

Para qualquer pergunta, plano, review ou implementação de código/arquitetura em projeto SAC-enabled, ative `sac-execution-overlay` antes da primeira leitura de código:

```text
Use a skill sac-execution-overlay (skills/sac-execution-overlay/SKILL.md) antes de editar [ARQUIVO].
```

Se o contexto revelar lacuna de tags, não invente nem grave automaticamente: use `sac-onboard delta` para propor o mínimo necessário e aguarde aprovação humana.

---

## Referências

- [`SAC_V2.md`](SAC_V2.md) — gramática, CLI, MCP, CI, contrato READ vs WRITE.
- [`SAC_domains.md`](SAC_domains.md) — formato de índice/manifesto `split-v1` e gavetas.
- [`SAC_validate.md`](SAC_validate.md) — critérios de adoção do `validate`.
- [`INSTALL.md`](INSTALL.md) — instalação via `install.py`.
