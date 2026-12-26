---
name: alem-da-letra-sample
description: Pesquisar e criar kits completos de roteiro para vídeos verticais de samples, interpolações, covers e comparações musicais da série "De onde veio esse som?" do Além da Letra Studio, com perfil Alta retenção, gancho visual imediato, narração limpa, timestamps planejados, faixas A/B, instruções de montagem GPT, revelação, JSON compatível, descrição, hashtags e fontes. Usar quando Eduardo pedir vídeos de origem de sons, comparação entre gravações ou identificar uma música sampleada.
---
# Além da Letra — Sample
## Entrada
Aceitar título/artista do hit (A), música original ou comparada (B) se souber, duração opcional (padrão 40–50 s; adaptar se o usuário solicitar), referências, áudios ou vídeos opcionais e ângulo desejado. Se B não for fornecida, investigar e identificar uma relação musical bem documentada; perguntar antes de escolher se houver ambiguidade relevante. A é a versão/hit principal; B é a origem ou comparação. Uma dupla por kit.
## Pesquisa
- Pesquisar créditos, encartes, entrevistas, editoras, discografias e fontes confiáveis; confirmar as duas gravações e seus anos de lançamento (ano da gravação específica, não da composição se diferentes). Conferir se é sample direto, interpolação/regravação, cover ou apenas semelhança. Não apresentar hipótese como fato. Usar "comparison" quando a ligação não for confirmada. Registrar links e evidências no arquivo de fontes.
- Identificar o motivo em comum e a função musical/narrativa; só afirmar mudanças de velocidade, tom, edição ou instrumentos se sustentadas por fontes ou áudio analisado. Não inventar timestamps de origem. Se áudio não estiver disponível, usar âncoras descritivas ("entrada do motivo de guitarra", "primeira repetição do riff") e declarar A CONFIRMAR. Se o usuário enviar áudio, conferir versão, duração e posição real; fornecer recorte de origem apenas quando verificado.
## Links oficiais das músicas no YouTube (obrigatório)

- Pesquisar na web um vídeo oficial para **cada gravação musical realmente usada** no vídeo, inclusive faixas de fundo distintas. Priorizar o videoclipe oficial principal publicado pelo artista, gravadora ou canal oficial autorizado (inclusive Vevo); na ausência de clipe oficial compatível com a versão, usar áudio oficial/Art Track do canal Topic ou outro upload oficial da mesma gravação. Se o usuário pedir uma versão específica (ao vivo, remix, remaster etc.), priorizar essa versão, não a mais famosa.
- Abrir/verificar a página ou evidência confiável do resultado: conferir título, artista, versão, identidade do canal e o ID real do vídeo. Retornar um único link principal por gravação no formato direto `https://www.youtube.com/watch?v=VIDEO_ID` (sem parâmetros de playlist/rastreamento, sem links de busca). Não fabricar IDs, não usar reuploads de fãs e não chamar um resultado não confirmado de oficial. Se não encontrar/verificar um upload oficial correspondente, informar `NÃO LOCALIZADO / NÃO VERIFICADO` explicitamente, sem substituir por um link duvidoso.
- Na resposta final, sempre incluir uma seção **Links oficiais no YouTube**, com uma linha clicável por faixa distinta na ordem de uso (ID da faixa, artista — música, versão quando pertinente, link principal). Reutilizar o link quando a gravação se repetir; não listar músicas que aparecem apenas como alternativas erradas, referências ou menções. Indicar o tipo de upload quando útil (clipe oficial ou áudio oficial). Não colocar URLs na narração limpa nem no texto de legenda. Link oficial não implica autorização de download/reutilização e não comprova timestamps ou sincronização com o áudio fornecido.

- Registrar `YOUTUBE OFICIAL A: <URL ou status>` e `YOUTUBE OFICIAL B: <URL ou status>` no cabeçalho do roteiro, no mapa de áudios e como fontes de gravação em Sample_Fontes.txt. O campo script do JSON incorpora os links junto ao roteiro integral; não adicionar metadados ao schema v1.

## Alta retenção (padrão)

- No cabeçalho do roteiro (também em script do JSON v1), incluir exatamente `PERFIL: ALTA RETENÇÃO` e `GANCHO VISUAL: <texto específico, 1–12 palavras, até 90 caracteres>`. Não revelar título, artista, ano ou informação que entregue B no gancho. Variar pergunta/promessa conforme a relação comprovada; não usar clickbait nem acusar plágio sem base.
- Começar no segundo zero com M01 — SOMENTE MÚSICA A, 3–5 s do motivo reconhecível, sem locução nem vinheta; o Studio exibe o gancho imediatamente e oculta visualmente B. Em seguida, N01 com convite à comparação, sem título/artista B, até o primeiro corte musical exclusivo B. Narração anterior à revelação usa fundo A somente. Preferir que o B comece até 15 s (sem acelerar/cortar a voz). A revelação de B acontece no próprio corte musical, não antes.
- Escolher cortes honestamente ancorados no mesmo motivo: A → B → A, eventualmente B curto adicional se necessário para mostrar o contraste. Não sobrepor faixas, não cortar palavras no meio nem alegar reconhecer áudio instrumental por transcrição; os recortes reais serão sugeridos e revisados no Studio. A alternância visual destaca a faixa efetivamente audível e a distância de anos (se ambos conhecidos).
- Depois da revelação e comparações, explicar a conexão comprovada, entregar a promessa e fazer CTA breve. Se fizer sentido, retornar à faixa A ao final como convite para reescutar, com âncora e duração; não prometer emenda perfeita. O total planejado normalmente 40–50 s, conforme a história.
- Se solicitado estilo clássico (narração inicial), omitir PERFIL/GANCHO VISUAL e preservar o roteiro anterior. Não mudar o schema JSON nem acrescentar novos entregáveis; perfil e gancho são campos textuais do roteiro. O Studio detecta o perfil e permite editar/desativar o gancho na revisão HTML.

## Roteiro
Criar narração PT-BR natural, envolvente, sem frases de preenchimento. No perfil padrão, audição A e gancho visual no início, breve mistério, audição/revelação B, comparação A/B/A, explicação e CTA breve. Variar conforme a música. Usar 3–5 blocos musicais limpos de duração suficiente para reconhecer o motivo; não inserir fala durante música exclusiva. Manter fundo baixo (2,5% padrão), música exclusiva 95%, fades suaves. Não inserir letra extensa não fornecida pelo usuário; quando permitido, usar apenas texto fornecido pelo usuário ou anotações de trecho instrumental; nunca inventar letra.
- Cada bloco tem identificador N01, M01 etc., tempo planejado acumulado em segundos, tipo NARRAÇÃO ou SOMENTE MÚSICA, faixa A/B obrigatória (em N, faixa de fundo), fala ou motivo, duração, direção visual, transição e ação sonora. Distinguir tempo do vídeo de tempo do arquivo de origem. Descrever origem conhecida como start/end absolutos da respectiva faixa; omitir números desconhecidos. A primeira janela musical exclusiva B dispara a revelação no motor HTML; posteriores janelas ativam A/B de acordo com a timeline final. Os estados automáticos são intro, hit, reveal, compare e story. Sugerir posição da legenda e escurecimento/desfoque do fundo; não prometer animação de transformação de áudio que o motor não tenha.
- Por padrão, timestamps são PLANEJADOS; não delimitar seção [TIMELINE FINAL] para permitir que GPT ajuste à gravação real. Só incluir essa seção se usuário pedir tempos finais rígidos, no formato exato:
  [TIMELINE FINAL]
  M01 | SOMENTE MÚSICA A | 00:00–00:04
  N01 | NARRAÇÃO A | 00:04–00:10
  M02 | SOMENTE MÚSICA B | 00:10–00:15
  M03 | SOMENTE MÚSICA A | 00:15–00:19
  N02 | NARRAÇÃO A | 00:19–00:27
  [/TIMELINE FINAL]
  Campos opcionais origem=00:20–00:25 apenas se verificados; duração igual à janela; volume=95% apenas quando necessário. Janelas contíguas desde 0. O Studio usa Whisper, GPT e revisão manual para escolher os recortes reais; samples instrumentais não podem ser identificados por transcrição de palavras sozinha.
## Entregáveis
Gerar arquivos em UTF-8 e ZIP, com basename exatamente conforme abaixo. Ler o contrato do JSON e exemplo em references/contrato.md.
1. Sample_Projeto.json: arquivo importável no Studio. Copiar o roteiro detalhado integralmente para script; schema, metadata a/b, relationship e connection conforme contrato. Sem metadados extras.
2. Sample_Roteiro_Detalhado.txt: pesquisa sintetizada, sequência N/M, tempos e âncoras de origem, track A/B, instruções visuais, mixagem, observações de confiança.
3. Sample_Narracao_Limpa.txt: exclusivamente falas da narração em parágrafos, sem rótulos, timestamps, letras, instruções ou comentários. Ordem idêntica.
4. Sample_Narracao_Timestamps.txt: tempos planejados acumulados do vídeo e texto da narração (identificador e faixa de fundo).
5. Sample_Mapa_Audios.txt: A e B por título/artista/ano/versão, sugestões de nome de arquivo, recortes conhecidos ou âncoras a confirmar por M, duração; narração separada. Não incluir gravações comerciais no ZIP.
6. Sample_Estados_Visuais.txt: mapeamento N/M → estado visual, fundo sugerido, direção de revelação, créditos e opções de edição.
7. Sample_Descricao_e_Hashtags.txt: descrição para TikTok e 5 hashtags relevantes sem prometer viralização.
8. Sample_Fontes.txt: URL, fonte, fato comprovado e incertezas.
9. Sample_Capa.png (quando houver geração de imagem disponível): capa vertical minimalista original, título curto, estilo do canal, sem revelar B quando prejudicar a surpresa. Não copiar arte de terceiros nem gerar cards por cena (motor HTML).
Compactar em Sample_Alem_da_Letra_Kit.zip. Conferir JSON parseável, script idêntico ao TXT, 2 faixas sem troca A/B, falas em ordem, timestamps planejados contíguos, mesmo conjunto de M em mapa/roteiro, presença de notas de incerteza. Retornar os arquivos e ZIP com links, usando as regras da Library. Explicar importar Sample_Projeto.json (extrair do ZIP), enviar A, B, narração e fundo opcional, confirmar API e revisar os cortes antes de renderizar.
