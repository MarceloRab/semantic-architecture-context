# SAC — entrada para agentes

O Semantic Architecture Context (SAC) existe neste projeto. O manifesto e mapa de fronteiras fica em [`.sac/domains.md`](.sac/domains.md); roteie o arquivo-alvo ou consulte o catálogo antes de ler ou editar código.

```text
SAC:ARCH: RULE|CONSTRAINT - <Symbol>: <MUST|NEVER|ONLY ...>
SAC:REGR: WARNING|CRITICAL - <Symbol>: <obrigação>; MUST verify: <target>[, ...]
SAC:DEPRECATED: WARNING|CRITICAL - <Symbol>: <restrição>; replacement: <symbol|none>
SAC:UI: SCREEN|FLOW|ACTION - <Symbol>: screen=<id>; triggers: <sym1, sym2>; domain: <domain_id>
```

`files:` é **limite de busca, não fila de leitura**: abra somente o alvo e arquivos adicionais ligados por evidência objetiva.

Sem MCP, obtenha rota, catálogo e restrições pela CLI:

```bash
# Rotear arquivo conhecido (L0)
python src/sac_scan.py route --root . --path <repo/rel/path>

# Localizar símbolos/UI ou listar domínios (Catálogo L0)
python src/sac_scan.py repo-map --root . --query <termo>
python src/sac_scan.py list-domains --root . --json

# Carregar constraints e dependências do domínio (Context L1)
python src/sac_scan.py context --root . --domain <domain_id>

# Validar co-edição e integridade após alterações (Gates)
python src/sac_scan.py diff-check --root . --base HEAD^
python src/sac_scan.py validate --root .
```

Atalhos tool-neutral, estáveis e disjuntos:

- `SAC` → [`skills/sac-execution-overlay/PROMPT.md`](skills/sac-execution-overlay/PROMPT.md) (READ/EXECUTE, sem autorizar Write).
- `SAC ONBOARD <id>` → [`skills/sac-onboard/PROMPT.md`](skills/sac-onboard/PROMPT.md) (`ONBOARD` / `ASSESS`).
- `SAC TAG` → [`skills/sac-context/PROMPT.md`](skills/sac-context/PROMPT.md) (consultar a gramática, sem autorizar Write).

Somente `APROVAR SAC ONBOARD <id>`, `APROVAR SAC REGISTER <id>` e `APROVAR SAC TAG_DELTA <id>` autorizam escritas em tags e índices definidas pelo contrato de `sac-onboard`.
