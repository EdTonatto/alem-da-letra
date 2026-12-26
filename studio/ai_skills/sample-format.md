# Contrato Sample_Projeto.json (v1)
Objeto JSON UTF-8 com exatamente schema, metadata e script:
```json
{
  "schema": "alem-da-letra-sample/v1",
  "metadata": {
    "a": {"title":"Título do hit","artist":"Artista A","year":2011},
    "b": {"title":"Título da gravação original","artist":"Artista B","year":1967},
    "relationship":"sample",
    "connection":"Motivo de guitarra"
  },
  "script":"ROTEIRO DETALHADO\nPERFIL: ALTA RETENÇÃO\nGANCHO VISUAL: De onde veio este som?\nM01 — SOMENTE MÚSICA A — 0–4 s (planejado)\nOrigem: entrada do motivo (a confirmar).\nN01 — NARRAÇÃO A — 4–10 s\nFala: Escute agora a outra gravação.\nM02 — SOMENTE MÚSICA B — 10–15 s\nOrigem: primeira repetição do motivo (a confirmar).\nM03 — SOMENTE MÚSICA A — 15–19 s\nOrigem: retorno ao motivo (a confirmar)."
}
```
No roteiro integral (script), registrar no cabeçalho YOUTUBE OFICIAL A e YOUTUBE OFICIAL B com URL direta oficial verificada ou status NÃO LOCALIZADO / NÃO VERIFICADO; repetir no mapa de áudios e nas fontes. Não alterar o schema JSON.

A e B: title/artist obrigatórios 1–100 caracteres, year inteiro 1800–2100 ou null. relationship: sample / interpolation / comparison / cover. connection: descrição comprovada, até 160 caracteres (pode ser vazia). script: texto integral até 30.000 caracteres; sem HTML, sem EDL inventada. JSON deve ter até 100 KB. Não usar timestamps estimados como origem=; GPT só planeja após arquivos reais. O app importa JSON como metadados + roteiro, e o usuário adiciona os arquivos de áudio/vídeo. A primeira faixa musical B revela sua identidade no HTML; não é necessário gerar imagens individuais.

PERFIL: ALTA RETENÇÃO e GANCHO VISUAL: texto obrigatório para o perfil padrão, somente dentro de script (não são campos extras do JSON). O gancho tem 1–12 palavras e até 90 caracteres; não é fala/legenda, nem revela B. M01 é música exclusiva A no quadro zero. Antes da primeira música exclusiva B, manter fundo A. Preferir B em até 15 s, retorno A após B, conferindo o motivo real na revisão. O Studio deriva a abertura e revelação dos cortes validados; o tempo planejado não é forçado.
