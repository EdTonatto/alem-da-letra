# Roteiro detalhado — contrato com Studio (Significado)

UTF-8, texto simples, no máximo 30.000 caracteres, sem cercas Markdown. Importar em Roteiro detalhado · direção livre (GPT). Um bloco por trecho contínuo, não por legenda. A montagem normal usa Timing adaptável.

## Estrutura estável

Exemplo fictício, reduzir ou expandir para a duração solicitada. Os períodos de fala do exemplo são ilustrativos. Não copiar exemplos nem campos vazios para um kit real.

```text
ALÉM DA LETRA — SIGNIFICADO
TÍTULO / ARTISTA: Canção fictícia — Artista fictício
DURAÇÃO ALVO: 26 s (ESTIMADA)
PERFIL: ALTA RETENÇÃO
GANCHO VISUAL: E se a melodia escondesse outra história?
FAIXA A: Canção fictícia — versão de estúdio, arquivo ainda não fornecido.
YOUTUBE OFICIAL A: NÃO LOCALIZADO / NÃO VERIFICADO
DIREÇÃO: 9:16; gancho visual no quadro zero e título/artista no cabeçalho; voz PT-BR; cortes naturais; legenda da voz sincronizada por palavra. Fundo de clipe sincronizado opcional, escurecido/desfocado conforme controles do Studio.
SINCRONIZAÇÃO: durações abaixo estimadas, não são janelas obrigatórias. Alinhar às gravações reais, sem acelerar a voz; usar as âncoras para encontrar o trecho musical.
INTERPRETAÇÃO: [ideia central específica]

M01 — SOMENTE MÚSICA A
FUNÇÃO: GANCHO MUSICAL
DURAÇÃO ESTIMADA: 4 s
ORIGEM NA MÚSICA: A CONFIRMAR
ÂNCORAS: [refrão mais reconhecível; ocorrência e sinais sonoros concretos]
LETRA ORIGINAL: A CONFIRMAR PELA TRANSCRIÇÃO DO ÁUDIO
DIREÇÃO: música a 100%, sem locução; clipe A sincronizado se enviado; legendar o canto confirmado.

N01 — NARRAÇÃO A
DURAÇÃO ESTIMADA: 8 s
FALA: Uma canção pode mudar de sentido quando a gente percebe o contraste entre a melodia e a história.
DESTAQUE VISUAL: contraste entre a melodia e a história
MÚSICA DE FUNDO: faixa A após o gancho; continuidade a 2,5%, inclusive nas pausas.
DIREÇÃO: introduzir o tema e passar à música após a última palavra.

M02 — SOMENTE MÚSICA A
DURAÇÃO ESTIMADA: 5 s
ORIGEM NA MÚSICA: A CONFIRMAR
ÂNCORAS: [seção e ocorrência; motivo sonoro de início e de fim, específicos da gravação]
LETRA ORIGINAL: [MUSICA] A fictional line from a fictional song
TRADUÇÃO PT-BR: Uma frase fictícia de uma canção fictícia
DIREÇÃO: música a 100%, sem voz do narrador; legendar apenas palavras efetivamente cantadas; voltar à fala após o corte.

N02 — NARRAÇÃO A
DURAÇÃO ESTIMADA: 9 s
FALA: E essa diferença é justamente o que transforma um refrão simples numa história que fica na cabeça. Você já tinha reparado?
MÚSICA DE FUNDO: faixa A contínua, a 2,5%.
DIREÇÃO: retorno suave à voz; encerramento.

FONTES: [URLs verificadas e contexto factual, se houver]
```

## Campos, faixas e legendas

- Rótulos exatos dos cabeçalhos: `N01 — NARRAÇÃO A` ou `M01 — SOMENTE MÚSICA A`. Numeração independente por tipo, sempre crescente; começar com M01 — SOMENTE MÚSICA A, seguido de N01. Incluir FUNÇÃO: GANCHO MUSICAL somente no primeiro M01; duração de 3–6 s, refrão ou assinatura sonora, sem locução, videoclipe A sincronizado quando disponível. Roteiros legados sem marcador iniciados por N01 continuam importáveis. A–D são os arquivos musicais e não a locução. Declarar cada faixa adicional no cabeçalho e sua versão quando relevante.
- PERFIL: ALTA RETENÇÃO e GANCHO VISUAL: texto de 1–12 palavras, máximo 90 caracteres, somente no cabeçalho. O Studio ativa o motor HTML em novos projetos e mostra o texto desde o primeiro quadro, sem locução ou alteração de áudio. O usuário pode editar/desativar. Para formato clássico solicitado, omitir ambos.
- DESTAQUE VISUAL: opcional, uma frase de 2–7 palavras consecutivas copiadas da FALA daquele N (máx. 55 caracteres). Usar expressões únicas para busca na legenda sincronizada. Não incluir na narração limpa. Não usar em M.
- FUNÇÃO: LOOP MUSICAL: opcional, apenas no último M, com âncoras concretas à música e relação com o início. É orientação de montagem, não promessa de loop perfeito.
- YOUTUBE OFICIAL A (B–D se usadas): uma linha por gravação no cabeçalho, URL direta e verificada do vídeo oficial correspondente ou `NÃO LOCALIZADO / NÃO VERIFICADO`. Não incluir no texto falado.
- DURAÇÃO ESTIMADA: número positivo com unidade s. É sugestão de ritmo, não início/fim na timeline. Total estimado corresponde à soma. Para N, estimar pela quantidade de palavras; para M, pelo trecho selecionado. Não escrever horários absolutos do vídeo no modo adaptável.
- FALA: exatamente um campo, numa linha, sem instruções entre parênteses; não existir em M. O arquivo de narração limpa é formado exclusivamente pelos campos FALA, unidos por uma linha em branco.
- MÚSICA DE FUNDO: usar continuidade musical e volume baixo; especificar seção diferente apenas se essencial e identificável. Não cortar a música a cada frase. O Studio faz a mixagem/fades.
- ORIGEM NA MÚSICA: `A CONFIRMAR` quando não analisada, ou `VERIFICADA — 00:40–00:45 (versão ...)` somente quando aferida na fonte exata. Em ambos os casos, ÂNCORAS deve indicar seção (verso/refrão/ponte ou instrumental), ocorrência (primeira/segunda etc.) e sinais auditivos concretos. Nunca confundir o início/fim do arquivo com o do vídeo.
- Para canto com letra utilizável: `LETRA ORIGINAL: [MUSICA] ...` e `TRADUÇÃO PT-BR: ...` para língua estrangeira. Para português, omitir tradução. Não colocar marcador em qualquer outro campo. Quando não puder fornecer a letra, escrever `LETRA ORIGINAL: A CONFIRMAR PELA TRANSCRIÇÃO DO ÁUDIO` e orientar extrair apenas o canto correspondente e traduzir fielmente no app; não inventar. Instrumental: `LETRA ORIGINAL: INSTRUMENTAL — SEM LEGENDA`, sem tradução. Se a transcrição for incerta, manter sem legenda e sinalizar na revisão.
- DIREÇÃO: uma nota curta de ritmo, propósito do corte, volume e visual quando específico. Os campos GANCHO VISUAL e DESTAQUE VISUAL são executados pelo renderer HTML do perfil Alta retenção; outras notas de DIREÇÃO são apenas sugestões. Não repetir genéricos, criar nomes de imagens fictícios ou prescrever comandos. O app tem motor HTML e controles próprios.
- FONTES: breves e separadas dos N/M, não são texto falado. URLs reais; distinguir leitura editorial e informação factual.

## Exceção: horários finais rígidos a pedido

Apenas quando o usuário expressamente quiser janelas obrigatórias, acrescentar ao fim uma única seção delimitada, com linhas contíguas desde zero, IDs e faixas iguais aos blocos da narrativa, sem lacunas. Exemplo fictício:

```text
[TIMELINE FINAL]
M01 | SOMENTE MÚSICA A | 00:00–00:04 | volume=100%
N01 | NARRAÇÃO A | 00:04–00:12 | volume=2,5%
M02 | SOMENTE MÚSICA A | 00:12–00:17 | origem=00:40–00:45 | volume=100%
N02 | NARRAÇÃO A | 00:17–00:26 | volume=2,5%
[/TIMELINE FINAL]
```

O Studio interpreta esta seção localmente e impõe timing fixo, inclusive em projetos inicialmente adaptáveis. `origem=` é opcional e deve ser omitido se desconhecido; sua duração deve coincidir com o intervalo final quando especificada para M. Não colocar um intervalo de origem sem confirmação. Se a duração real da voz for incompatível, orientar revisão da timeline; não ordenar aceleração automática. Nunca incluir a seção acima como mero exemplo no roteiro entregue.
