# SAC — entrada para agentes

O Semantic Architecture Context (SAC) existe neste projeto. O manifesto e mapa de fronteiras fica em [`.sac/domains.md`](.sac/domains.md); roteie o arquivo-alvo ou consulte o catálogo antes de ler ou editar código.

```text
SAC:ARCH: RULE|CONSTRAINT - <Symbol>: <MUST|NEVER|ONLY ...>
SAC:REGR: WARNING|CRITICAL - <Symbol>: <obrigação>; MUST verify: <target>[, ...]
SAC:DEPRECATED: WARNING|CRITICAL - <Symbol>: <restrição>; replacement: <symbol|none>
SAC:UI: SCREEN|FLOW|ACTION - <Symbol>: screen=<id>; triggers: <sym1, sym2>; domain: <domain_id>
```

`files:` é **limite de busca, não fila de leitura**: abra somente o alvo e arquivos adicionais ligados por evidência objetiva.

## Fluxo obrigatório (MCP ou CLI)

Com MCP ativo: `route_sac(filepath)` → `get_sac_context(domain_id)` → `get_sac_constraints(symbol, filepath)` (alvo desconhecido: `find_sac_location(query)`, UI reversa: `locate_sac_ui(query)`, catálogo: `list_sac_domains()`).

Sem MCP, obtenha rota, localização e restrições pela CLI:

```bash
# Rotear arquivo conhecido para seu(s) domain_id(s) (L0)
python -m src.sac_scan route --root . --path <repo/rel/path>

# Localizar símbolos/arquivos ou mapear texto/tela de UI sem ler todo o repo
python -m src.sac_scan repo-map --root . --query <termo>
python -m src.sac_scan locate-ui --root . --query "<texto_ui>"

# Listar domínios quando o alvo ainda é desconhecido
sac list-domains --root . --json   # ou: python src/sac_scan.py list-domains --root . --json

# Carregar contexto completo do domínio roteado (L1 + diretrizes v5.1)
python -m src.sac_scan context --root . --domain <domain_id>

# Validar após alterações (Gates)
python -m src.sac_scan diff-check --root . --base HEAD^
python -m src.sac_scan validate --root .
```

Atalhos tool-neutral, estáveis e disjuntos:

- `SAC` → skill `sac-execution-overlay` (`PROMPT.md`: READ/EXECUTE, sem autorizar Write).
- `SAC ONBOARD <id>` → skill `sac-onboard` (`PROMPT.md`: `ONBOARD` propõe e aguarda aprovação; `ASSESS` read-only).
- `SAC TAG` → skill `sac-context` (`PROMPT.md`: consulta gramatical, sem autorizar Write).

Somente aprovações literais (`APROVAR SAC ONBOARD <id>`, `APROVAR SAC REGISTER <id>`, `APROVAR SAC TAG_DELTA <id>`) autorizam escrita em tags/índices.
