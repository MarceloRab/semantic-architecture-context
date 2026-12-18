# SAC Architecture (global)

<!-- Modelo. Copie para .sac/architecture.md (ou docs/SAC_architecture.md / sac-context/docs/SAC_architecture.md) e remova os comentários. -->

> Lido uma vez por sessão, antes do primeiro `context --domain`. Só o que vale para mais de um domínio.
> Não entra aqui: diretiva (`.context/DIRECTIVES.md`), regra de um domínio (`rules:` da gaveta), regra de símbolo (`// SAC:` no código).

## Definições

<!-- Termos que o código usa e não define. Uma linha por termo. -->
- **<Termo>**: <definição> (source: <doc/decisão>)

## Fronteiras globais

<!-- Quem é autoridade de quê: SSOT remoto/local, camada de escrita única, classificador único. -->
- <fronteira> (source: <doc/decisão>; diretiva: <Dxxx ou none>)

## Identidade

<!-- Chaves estáveis por entidade; nunca rótulo editável nem ordem implícita. -->
- <entidade>: <chave canônica> (source: <doc/decisão>)

## Governança de mudança

<!-- Regras de processo que valem para todo diff (autorização, EOL, ferramentas proibidas). -->
- <regra> (source: <doc/decisão>)
