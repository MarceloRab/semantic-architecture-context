# SAC TAG — atalho (v0.2.0)

## Sem MCP (CLI)

```bash
python3 src/sac_scan.py route --path <arquivo> --root .
python3 src/sac_scan.py context --domain <domain_id> --root .
python3 src/sac_scan.py lookup <symbol> --root . --path <arquivo> --json
python3 src/sac_scan.py repo-map --query <termo> --root . --json
python3 src/sac_scan.py locate-ui --query "<texto_ui>" --root . --json
```

Use `SAC TAG` para consultar a gramática (`SAC:ARCH`, `SAC:REGR`, `SAC:DEPRECATED`, `SAC:UI`): este atalho não autoriza Write. Leia agora o [`SKILL.md`](./SKILL.md) irmão, que contém o contrato e as 8 tools MCP (`route_sac`, `find_sac_location`, `locate_sac_ui`, `list_sac_domains`, `get_sac_context`, `get_sac_constraints`, `discover_sac`, `assess_sac_capillarity`).

## Frase do usuário → contrato derivado

| Frase | Contrato derivado |
|---|---|
| `SAC` | `sac-execution-overlay`; READ/EXECUTE sem autorização de Write |
| `Implementar <mudança>` | Encaminhar para `sac-execution-overlay`, `mode=EXECUTE`; esta skill fornece apenas a gramática |
| `Corrigir bug <descrição>` | Encaminhar para `sac-execution-overlay`, `mode=EXECUTE`; esta skill fornece apenas a gramática |
| `Criar domínio <id> em <escopo>` | Encaminhar para `sac-onboard`, `mode=ONBOARD` |
| `Atualizar domínio <id>` | Encaminhar para `sac-onboard`, `mode=ASSESS` read-only |
| `SAC ONBOARD <id>` | `sac-onboard`, `mode=ONBOARD` (propõe e aguarda `APROVAR SAC ONBOARD <id>`) |
| `SAC TAG` | `sac-context`; consultar gramática, sem autorização de Write |
| `APROVAR SAC REGISTER <id>` | `REGISTER`, somente quando o literal e as pré-condições do contrato existirem |
| `APROVAR SAC TAG_DELTA <id>` | `TAG_DELTA`, somente quando o literal, a tabela e as pré-condições do contrato existirem |

Os atalhos não autorizam Write por si só. Somente as frases literais `APROVAR SAC ...` especificadas no contrato autorizam escrita.
