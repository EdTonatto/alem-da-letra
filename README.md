# Além da Letra Studio — v2.9 (HeyGen + editor de vídeo)

A versão 2.0 mantém a geração de voz da v1.1 e adiciona a montagem de vídeos; veja a seção Studio v2.0 abaixo. A edição de voz reutiliza o layout do Studio local, mas gera narrações e converte gravações pela API oficial HeyGen Voice. A interface e o backend rodam juntos no computador. Não requer CUDA, PyTorch, Qwen nem treinamento local. Requer internet e uma chave de API do workspace onde as vozes foram clonadas.

## Windows 11

1. Extraia o ZIP em uma pasta nova (não substitua seu Studio Qwen).
2. Instale Python 3.11 ou 3.12, 64 bits, pelo site [python.org](https://www.python.org/downloads/windows/). Marque a opção de adicionar Python ao PATH.
3. Clique duas vezes em `instalar.bat` (uma vez). Instala as dependências em um ambiente virtual.
4. No [painel da API HeyGen](https://platform.heygen.com/), crie uma API key do workspace onde está sua voz clonada. A chave precisa ter acesso à listagem de vozes privadas e à geração de fala.
5. Execute `configurar.bat`. Cole a chave no prompt (não aparece na tela). Ela será salva em `.env`, na própria pasta. Não compartilhe esse arquivo, nem publique a chave em GitHub.
6. Execute `iniciar.bat`. O navegador abre em http://127.0.0.1:8767. Mantenha o terminal aberto durante o uso. Se necessário, abra o endereço manualmente.
7. Selecione sua voz privada e ativa. O app tenta pré-selecionar “Eduardo — Além da Letra”, se ela existir no workspace da chave.
8. Cole o roteiro, configure idioma, modelo e velocidade. Confirme o envio/possível consumo de créditos e clique em Gerar narração. Ouça o resultado e baixe MP3 ou WAV.

## Novo: Speech-to-Speech (áudio para voz)

No alto da tela, selecione **Áudio para voz / Speech-to-Speech**. Seu clone precisa ser instantâneo, privado e ativo no mesmo workspace da chave. Clones profissionais não são aceitos neste modo.

1. Envie um arquivo de áudio (WAV, MP3, FLAC, OGG, M4A, AAC ou WebM) ou grave diretamente pelo microfone. O navegador pedirá permissão antes de gravar. A gravação pode ser ouvida antes do envio.
2. Escolha a voz clonada. Se desejar, marque a remoção de ruído de fundo.
3. Confirme o envio, o uso autorizado da gravação/voz e a cobrança. Clique em Converter áudio. O backend utiliza POST /v3/models/audio/sts, com modelo heygen-voice-sts-0 e chave de idempotência por trabalho.
4. Ouça o resultado e exporte em MP3 ou WAV. O HeyGen preserva as palavras, a duração, as pausas e o ritmo da gravação, aplicando o timbre do clone. Não traduz nem gera fala diretamente do texto neste modo.

O aplicativo aceita arquivos locais de até 100 MB e 300 segundos. Antes de chamar a API, converte o áudio para PCM WAV mono a 24 kHz, que cabe no limite de 16 MB do envio base64. Arquivos maiores que 5 minutos são rejeitados, não cortados. O backend remove o arquivo de entrada temporário ao concluir ou falhar; o histórico registra o nome, a duração e o resultado, não uma cópia permanente da gravação original. Encerramentos abruptos podem deixar arquivos temporários na pasta data; o app limpa o input.wav de trabalhos interrompidos ao reiniciar.

O Speech-to-Speech é pago, com preço publicado de US$ 0,12 por minuto de saída, sujeito a mudanças. A interface mostra uma estimativa se o navegador informar a duração; a cobrança final é do HeyGen. O app não repete solicitações automaticamente. Em caso de timeout, confira o consumo antes de uma nova conversão.

## Atualizar da versão 1.0

Feche o Studio, extraia o ZIP em **outra pasta** e execute instalar.bat (nova dependência: python-multipart). Se quiser manter seu histórico e chave local, copie sua pasta data e o arquivo .env da versão anterior para a nova pasta. Não compartilhe o .env. Execute iniciar.bat.

## Modelos e cobrança

- **Turbo Free** (seleção inicial): apenas clones instantâneos, sem cobrança por geração dentro da cota gratuita, sujeito a limite total, capacidade e disponibilidade do HeyGen.
- **Turbo**: modelo pago, apenas clones instantâneos.
- **Voice 1**: modelo pago, funciona com clones instantâneos e profissionais.
- A opção gratuita **nunca aciona automaticamente um modelo pago**. A interface não consulta ou calcula o saldo do HeyGen; verifique o painel oficial antes de usar um modelo pago. Não há retry automático de geração.
- Até 10.000 caracteres por solicitação conforme documentação; velocidade 0,75 a 1,25; expressividade 0–100% para clones instantâneos. Vozes profissionais usam apenas Voice 1 e não recebem o ajuste de expressividade.

## Arquivos

O histórico fica em `data/history.sqlite3` e os áudios em `data/<id>/audio.wav` e `audio.mp3`. Faça backup da pasta data para preservar as narrações, sem incluir a chave .env. O histórico da interface exibe as 200 narrações mais recentes. Uma geração por vez. A conversão é feita localmente sem gerar uma segunda cobrança. O app usa FFmpeg do sistema, quando disponível, ou o binário incluído no pacote imageio-ffmpeg.

O backend escuta apenas em 127.0.0.1. Não exponha a porta à internet; não implementa login para múltiplos usuários. O roteiro e os parâmetros são transmitidos ao HeyGen. Os áudios retornados são baixados por HTTPS sem encaminhar a chave ao CDN. Se houver falha de conexão após o envio, confira o uso da sua conta antes de tentar de novo — a geração pode ter sido processada pelo provedor.

## Solução de problemas

- **Chave não configurada/401**: execute configurar.bat e reinicie o app.
- **Sem vozes**: confira se a chave é do mesmo workspace da sua voz e se o clone está ativo.
- **402**: cota gratuita encerrada ou créditos insuficientes. Escolha um modelo pago apenas se concordar com o consumo.
- **429**: cota, limite de requisições ou capacidade indisponível. Aguarde; não há repetição automática.
- **Erro de conversão**: o áudio original, quando recebido, permanece em data/<id>/source.wav.
- **CUDA**: não se aplica a esta edição.
- Se 8767 estiver ocupada, encerre o outro servidor antes de iniciar.

## API oficial

- Text-to-Speech: https://www.heygen.com/docs/reference/generate-model-speech — POST /v3/models/audio/tts
- Vozes: https://www.heygen.com/docs/reference/list-audio-voices
- Speech-to-Speech: https://www.heygen.com/docs/reference/convert-model-speech — POST /v3/models/audio/sts; converte áudio existente.
- https://www.heygen.com/voice-changer — funcionamento e preço publicado.

## Desenvolvimento

```
python -m venv .venv
# Ative o ambiente virtual
pip install -r requirements.txt
python configurar.py
python run.py
```

Testes locais (TTS e STS, chamadas simuladas, normalização e exportação reais): `python -m unittest discover -s tests -v`. Não fazem requisições pagas nem consomem cotas da API.

# Studio v2.0 — novo editor de vídeo

As funções HeyGen TTS, STS e histórico continuam disponíveis. A aba **Montar vídeo** adiciona a composição local de vídeos em três etapas: transcrição, planejamento e renderização.

## Atualização no Windows

1. Feche a v1.1, extraia esta versão em uma pasta nova e execute `instalar.bat`.
2. Opcionalmente copie somente a pasta `data` e o arquivo `.env` da versão anterior para preservar histórico/chave HeyGen. Não copie o ambiente virtual e nunca compartilhe o .env.
3. Execute `instalar_transcricao.bat` para instalar o faster-whisper (opcional para edição manual). Execute `configurar_openai.bat` para a chave API OpenAI. A configuração preserva a chave HeyGen.
4. Execute `iniciar.bat`. A aba Conexões mostra a presença da chave e das dependências, não o saldo nem a validade da chave.
5. Na aba Montar vídeo, preencha música, artista, roteiro, arquivo de música e narração. Você também pode clicar em **Usar no vídeo** no resultado HeyGen para reaproveitar a narração sem nova geração.
6. Opcionalmente envie uma imagem ou vídeo de fundo. O fundo é recortado para preencher o formato vertical e vídeos de fundo são repetidos até terminar; sem fundo, a tela é escura. O app não gera cenas visuais com IA.
7. Confirme o uso da API e clique em Gerar timeline. A primeira transcrição baixa o modelo Whisper small; precisa de internet, espaço em disco e CPU, e pode demorar. Em seguida os áudios ficam locais: envia-se ao GPT somente roteiro e transcrições com timestamps. A OpenAI cobra os tokens do modelo; não há retry automático.
8. Confira a timeline, notas do GPT, as legendas acumuladas no vídeo inteiro. A montagem mantém os cortes internos e permite editá-los no JSON avançado, ouvir o áudio de origem, ajustar o volume da música de fundo, editar legendas em um campo único, salvar e exportar TXT/JSON. A interface mostra os tokens retornados após o planejamento.
9. Clique em Renderizar MP4. O FFmpeg compõe os cortes, baixa o volume da música durante narração (2,5% por padrão), usa a música em volume normal nos demais trechos, inclui o título e artista nos primeiros 4 segundos e aplica somente as legendas cadastradas no trecho atual. Saída MP4 H.264/AAC 1080×1920, 30 fps, SRT separado.

Modo manual: escolha "Manual · sem API" antes de preparar o projeto. Não é necessário instalar Whisper ou cadastrar chave OpenAI. O app cria um segmento inicial de narração que pode ser dividido e editado manualmente. Também aceita uma timeline JSON previamente gerada. Em caso de falha da análise automática, se os áudios tiverem sido normalizados, a timeline manual permanece disponível. Não há geração automática de imagens. Na versão atual o fundo é único por vídeo; não existe editor de cenas visuais múltiplas.

## Formato da timeline

```json
{
  "segments": [
    {
      "type": "music",
      "start": 15.0,
      "end": 22.0,
      "music_start": 15.0,
      "captions": [
        {"start": 0.0, "end": 3.0, "text": "Legenda fornecida no roteiro"}
      ]
    },
    {
      "type": "narration",
      "start": 0,
      "end": 8,
      "music_start": 22,
      "captions": [
        {"start": 0, "end": 4, "text": "Trecho falado"}
      ]
    }
  ],
  "notes": "Observações para revisão."
}
```

Os campos start/end do segmento se referem ao áudio original do respectivo tipo; os timestamps das legendas são relativos àquele corte. Os segmentos são unidos na ordem indicada. `music_start` indica o ponto inicial da música original durante a narração. O campo é ignorado para segmentos de música, mas deve estar dentro da duração da música. O backend valida limites, duração e legendas antes da renderização. Máximo: 60 segmentos, até 5 minutos de vídeo, 12 minutos por áudio e 300 MB por arquivo. O resultado é guardado em data/videos/<id>.

## Precisão, execução e custos

- O Whisper é uma IA de reconhecimento de fala local; a implementação usa faster-whisper com timestamps por palavra, não WhisperX. A qualidade de letra cantada, palavras sobrepostas e tradução pode variar; forneça a letra/tradução e cortes de referência no roteiro. Revise os resultados antes de publicar.
- Usa-se a Responses API com Structured Outputs, modelo configurável no .env (`OPENAI_MODEL`). O padrão é gpt-6.1-terra; escolha um modelo com Structured Outputs disponível na sua conta. O texto é enviado com store=false, sem envio dos arquivos originais pelo GPT.
- A renderização local não custa tokens. O tempo de processamento depende da CPU, da duração e do fundo. O render precisa de FFmpeg com libass e libx264; o binário imageio-ffmpeg normalmente contém esses filtros, mas, se houver erro de filtro/codec, instale um FFmpeg completo (por exemplo `winget install Gyan.FFmpeg`) e reinicie o Studio.
- Se o primeiro download do Whisper falhar, tente instalar/baixar o modelo com internet. `WHISPER_MODEL=tiny` é mais leve, mas menos preciso; `medium` requer mais recursos.
- As transcrições são escritas em JSON local e os áudios normalizados são retidos para reedição. Faça backup da pasta data. A edição mantém os dados no computador, exceto a chamada explicitamente autorizada de planejamento para OpenAI.
- O histórico de vídeos é independente do histórico de narrações. Nenhuma geração HeyGen é iniciada automaticamente pelo editor de vídeo.
- As credenciais OpenAI e HeyGen são independentes. A assinatura ChatGPT não cobre chamadas de API.


## Correção v2.1 (Windows)

Corrigido o acesso concorrente ao arquivo project.json enquanto a interface consulta o progresso.
A leitura e a substituição atômica agora compartilham um bloqueio e repetem falhas de acesso transitórias.
Se o Windows ainda negar acesso, o aplicativo responde com um erro temporário controlado, e a interface
tenta consultar o mesmo projeto novamente. Não há repetição automática de chamadas de geração OpenAI/HeyGen.
O aviso do Hugging Face sobre HF_TOKEN é separado: o download público do Whisper pode continuar sem token,
mas pode enfrentar limites de velocidade e requisições.

Para aplicar o pacote de atualização v2.1 à instalação v2.0, aguarde o processamento atual terminar,
feche o Studio, extraia os arquivos da atualização diretamente na pasta alem-da-letra-heygen e aceite
substituir os arquivos correspondentes. Não substitua nem apague data, .env ou .venv.
Reabra iniciar.bat e atualize o navegador (Ctrl+F5). Se um trabalho foi interrompido no encerramento,
abra o projeto salvo e confira seu estado antes de solicitar uma nova geração paga.


## v2.2 — Campo único de legendas

A aba Montar vídeo agora exibe todas as legendas no mesmo campo, em segundos acumulados desde o início do vídeo final:

```text
0 | 2.5 | Primeira frase falada
2.5 | 5 | Segunda frase falada
5 | 8 | [MÚSICA] Texto cantado
8 | 11 | Próxima frase falada
```

Use [MÚSICA] apenas para legendas de trechos exclusivamente musicais. Linhas sem marcação são de narração; [NARRAÇÃO] também é aceito. As marcações são metadados, não aparecem na legenda renderizada nem no SRT. O JSON de legendas exportado tem os campos start/end acumulados, type (music/narration) e text; a montagem JSON avançada mantém o formato interno de cortes.

Cole timestamps planejados junto do roteiro completo antes de gerar a timeline automática. Desde a v2.3, o timing fixo é o padrão: respeita as janelas explícitas do roteiro; o modo adaptável mantém o comportamento anterior. A área de edição final usa os tempos efetivos resultantes. O editor verifica tempo máximo, ordem, sobreposição e tipo do trecho. Uma legenda não pode atravessar uma transição entre cortes; divida-a no ponto da transição.

É possível importar legendas TXT e exportar toda a lista sem mexer nos cortes. Se realmente precisar alterar a ordem dos áudios ou os cortes de origem, utilize Montagem de áudio (JSON avançado). Para a edição automática usual não é necessário abrir esse campo.

O patch v2.2 é cumulativo em relação à v2.0/v2.1: extraia na pasta alem-da-letra-heygen com o Studio fechado, substitua os arquivos, preserve data, .env e .venv, reinicie e pressione Ctrl+F5. Não é necessário instalar novas dependências.


## v2.3 — EDL dinâmica e timing fixo

No modo automático, escolha **Fixo · respeitar horários do roteiro** (padrão) ou **Adaptável**.
Cole o roteiro completo e sua lista de timestamps acumulados, por exemplo:

```text
0 | 3 | Primeira frase
3 | 6 | Segunda frase
6 | 10 | [MÚSICA] Letra do trecho
10 | 15 | Outra fala
```

O backend reconhece as linhas início | fim | texto e também intervalos explícitos como 00:06–00:10 | Música.
Janelas do mesmo tipo são reunidas automaticamente, inclusive pausas entre legendas. A partir da v2.9, na lista `início | fim | texto`, somente linhas marcadas com [MUSICA], [MÚSICA] ou [MUSIC] indicam música exclusiva. As lacunas entre narrações permanecem no mesmo bloco, com fundo baixo.
Se o roteiro trouxer somente prosa, o GPT interpreta os horários e o usuário deve revisar a EDL, pois
não há uma lista estruturada independente para confirmar os limites. O tempo da música e da narração
originais nunca é confundido com o tempo de inserção no vídeo.

A API gera dinamicamente uma EDL estruturada. Para cada trecho:

- start/end: recorte no arquivo de origem;
- output_start/output_end: janelas no vídeo final;
- music_start: início da música de fundo na fonte;
- music_volume: null (padrão do Studio) ou volume explícito definido no roteiro;
- captions: texto e tempos relativos à janela de saída.

O backend valida limites, sequência, duração, legendas e a proibição de voz em intervalos musicais.
O comando FFmpeg é gerado localmente a partir desses valores validados; não se executa nenhum código enviado
pelo modelo. O render usa posições e durações de saída, fixando o comprimento do áudio com precisão de amostra.
Se a fala for curta, a música completa o restante da janela; a preferência é que o GPT gere
um trecho musical separado com a letra correspondente. Se não houver letra confiável no preenchimento,
o app sinaliza a necessidade de revisão em notes em vez de inventar texto.
Se a fala for longa, o padrão é avisar e preservar a voz natural; marque **Acelerar falas longas**
para permitir no máximo 1,25× (sem aceitar recortes que omitam palavras). O app recusa uma montagem
que ultrapasse a janela, sem consumir novamente créditos automaticamente.

As legendas continuam em campo único com [MÚSICA] e tempos acumulados, e o JSON avançado permite
exportar a EDL. Se a resposta do GPT for rejeitada, o JSON avançado permite consultar a resposta
salva e corrigir os valores antes de renderizar, sem repetir a API.

A versão v2.3 mantém projetos antigos, o HeyGen TTS/STS e as dependências existentes.
O patch é cumulativo e deve ser extraído dentro da pasta alem-da-letra-heygen com o Studio fechado.
Preserve data, .env e .venv, reabra iniciar.bat e pressione Ctrl+F5.

## v2.4 — Timeline planejada, recuperação e diagnóstico

- A montagem automática reconhece a lista de timestamps acumulados antes de chamar a API. Se existir uma lista válida, os horários são fixos mesmo que um projeto antigo estivesse marcado como adaptável. Espaços sem fala são intervalos musicais.
- Durante uma preparação pendente ou com erro, o painel mostra a **prévia do roteiro** (música em verde, narração em roxo), não uma faixa artificial com a duração do arquivo da voz. A prévia não é uma EDL nem pode ser renderizada.
- A preparação só libera a edição após validar os cortes reais de origem e saída. A faixa final também diferencia preenchimento musical após uma fala curta.
- **Retomar preparação** recupera WAVs e transcrições salvos. Se o roteiro salvo não tiver os horários, use **Revisar roteiro deste projeto** para inserir a lista completa sem reenviar os áudios. Alterar o roteiro invalida um plano GPT anterior. O Studio solicita confirmação antes de uma possível chamada paga; a revalidação de um plano salvo não chama a API. Se o GPT devolver uma EDL inválida, a opção **Corrigir plano GPT rejeitado (JSON)** permite validar e salvar correções localmente.
- Uma falha mostra a etapa e a mensagem específicas e permite baixar **diagnostico.txt**, sem expor as chaves configuradas. Se o único log do Windows for WinError 10054, isso indica encerramento de conexão, não necessariamente a causa da preparação. Consulte o diagnóstico da aplicação. Caso a falha esteja no Whisper, execute verificar_whisper.bat para verificar o cache/baixar seu modelo sem chamar APIs pagas. Nenhuma chamada OpenAI é repetida automaticamente.

Para atualizar uma instalação existente, feche o Studio e extraia o patch cumulativo dentro de alem-da-letra-heygen, substituindo arquivos do código. Não apague data, .env nem .venv. Abra iniciar.bat, pressione Ctrl+F5 e reabra o projeto com falha. O HeyGen TTS e STS continuam disponíveis.


## v2.4.1 — Correção da transcrição (PyAV 19)

O Faster-Whisper 1.2.1 ainda usa um parâmetro removido no PyAV 19, causando
`TypeError: open() got an unexpected keyword argument 'metadata_errors'`.
A dependência agora fica limitada a PyAV < 19. Além disso, o Studio usa seu
FFmpeg local para decodificar o WAV para mono a 16 kHz e entrega as amostras
diretamente ao Faster-Whisper, sem passar pelo decodificador de arquivos PyAV.
Os WAVs de origem usados na renderização permanecem intactos.

Para atualizar, feche o Studio, extraia o patch cumulativo dentro de
alem-da-letra-heygen, preserve data, .env e .venv e execute
instalar_transcricao.bat para aplicar as dependências compatíveis. Opcionalmente,
execute verificar_whisper.bat para testar o modelo e uma amostra de áudio
local antes de retomar o projeto. Nenhuma API paga é usada nesse teste.

Na v2.4 existente, sem instalar o patch, a correção imediata é executar
`.venv\Scripts\python.exe -m pip install "av>=11,<19"` com o Studio fechado.


## v2.5 — Roteiros numerados e montagem por janelas

O Studio reconhece diretamente cabeçalhos como:

```text
N01 | NARRAÇÃO | 00:00–00:19 | 19 s
Texto da fala.
M01 | SOMENTE MÚSICA | 00:19–00:25 | 6 s
Origem: primeiro verso.
```

Não é preciso duplicar os timestamps. Os cabeçalhos numerados têm prioridade
sobre listas de legenda quando ambos aparecem no roteiro. Um plano fixo
solicita ao GPT exatamente uma entrada por janela reconhecida; a aplicação
calcula os horários de saída e gera até dois cortes por janela (fala e eventual
preenchimento musical). As legendas ficam dentro dos cortes. Os limites de
origem e a ordem de saída continuam sendo validados.

Somente música significa reprodução da faixa musical sem a faixa separada
de narração; vocais do cantor são permitidos. Uma transcrição musical
inconclusiva não torna o vídeo impossível: solicite recortes provisórios válidos,
não invente letras e sinalize as legendas/recortes a conferir. O Studio pede
confirmação antes de renderizar se houver música sem legenda. Se os arquivos
realmente forem inadequados, corrija-os antes de continuar.

Um plano vazio agora exibe a explicação real retornada pelo GPT. Em um projeto
com falha, abra **Conferir arquivos originais e transcrição** para ouvir os
áudios salvos e baixar a transcrição. Retome a preparação para reaproveitar WAVs
e transcrições existentes. Se precisar refazer um plano inválido que já está
salvo, use **Gerar novo plano GPT**; uma possível chamada paga exige confirmação.
A atualização mantém o HeyGen e a correção do PyAV da v2.4.1.


## v2.6 — Fade nas mudanças de volume (ducking suave)

A música abaixa suavemente antes da narração começar e retorna ao volume
normal após o final da voz. As transições usam uma curva suave de ganho
por amostra, aplicada pelo FFmpeg à faixa musical, sem alterar a duração
dos cortes, a voz ou a posição das legendas.

No editor do vídeo, ajuste **Fade nas mudanças de volume** de 0 a 2 segundos
(padrão: 0,5 s). O tempo é reduzido automaticamente em janelas curtas para
que as transições não se sobreponham. Em 0 s, a mudança de ganho é imediata.
O valor é salvo no projeto (`music_fade_seconds`), inclusive ao editar projetos
mais antigos. Não é necessário gerar outra EDL nem chamar a API do GPT:
abra o projeto, ajuste o slider e renderize novamente.

O fade suaviza alterações de ganho; não modifica os pontos de origem e
não cria crossfade entre diferentes recortes da música. Todas as correções
e funcionalidades das versões anteriores são mantidas.


## v2.7 — Imagens por trecho, dissolução e zoom sutil

Depois de gerar ou abrir a timeline, use **Imagens por trecho**, logo abaixo da faixa colorida de edição.

1. Cada cartão corresponde a um intervalo real do vídeo (narração ou música). Se uma fala termina antes da janela prevista, o trecho musical de preenchimento também recebe um cartão próprio.
2. Clique em **Escolher imagem** e envie PNG, JPG/JPEG ou WebP (até 20 MB por imagem). A imagem é salva no projeto local e aparece como miniatura. É possível trocar ou remover cada imagem.
3. Trechos sem foto usam o fundo geral importado no começo do projeto; sem fundo geral, usam o fundo escuro.
4. **Transição suave:** padrão 0,6 s, ajustável entre 0 e 2 s. A dissolução ocorre dentro do início do próximo trecho, sem encurtar o MP4 ou alterar os tempos dos áudios e das legendas; é reduzida em trechos curtos.
5. **Zoom-in sutil:** padrão até 3% por imagem, centrado, ajustável de 0 a 8%. O zoom é gradual e reduzido em trechos muito curtos. A imagem seguinte começa com o enquadramento normal. Fundos repetidos contíguos permanecem contínuos; um vídeo de fundo não recebe zoom adicional.
6. Ao alterar horários pelo JSON avançado, salve antes de escolher os fundos para as novas janelas. As associações existentes usam os horários de saída e o tipo de trecho, não a posição na lista. Imagens de janelas alteradas não são aplicadas a outros trechos automaticamente.
7. Clique em **Renderizar MP4**. A animação e as transições são processadas pelo FFmpeg no computador; nenhum novo crédito da OpenAI ou do HeyGen é necessário. O tempo de renderização pode aumentar. Projetos de versões anteriores continuam compatíveis.

**Atualização:** encerre o Studio, extraia o patch cumulativo na pasta do aplicativo substituindo os arquivos de programa, preservando `data/`, `.env` e `.venv/`. Reabra pelo `iniciar.bat` e atualize a página com Ctrl+F5. Não há dependências adicionais.


## v2.8 — Música de fundo contínua

Em **Encaixe da música de fundo**, o modo **Contínuo · conectar aos trechos musicais** é o padrão, inclusive ao abrir projetos antigos.

- Antes do primeiro intervalo musical, o fundo antecipa o ponto correspondente da faixa original. Exemplo: com 19 segundos de fala e um recorte musical iniciando aos 70 segundos do áudio, o fundo começa aos 51 segundos e continua até o trecho cantado.
- Após um intervalo musical, o fundo continua na posição em que a música parou. Se o próximo recorte estiver em outro ponto do áudio, o Studio mistura os dois pontos com uma dissolução de até 0,8 segundo durante a fala. A música mantém o ducking e os fades de volume da v2.6.
- Blocos de fala consecutivos usam um único relógio musical, em vez de reiniciar a música a cada bloco.
- Os recortes music, a narração, as legendas, os horários e as imagens por trecho ficam intactos. Se houver pouco áudio antes do primeiro ou depois do último recorte, a faixa pode precisar repetir, com uma pequena suavização da emenda. É continuidade por posição no áudio, não reconhecimento de batidas ou mudança de andamento.
- **Manual · seguir os music_start da EDL** preserva a seleção de fundo por trecho anterior, para quem deseja controlar esses valores diretamente.

Não há chamada adicional a GPT, HeyGen ou Whisper. Abra o projeto antigo, escolha o modo contínuo e renderize novamente. O Studio cria temporariamente uma faixa de fundo PCM e a remove após renderizar. A atualização não exige novas dependências.

 
## v2.9 — Pausas de narração não são cortes musicais

Para listas acumuladas no formato `início | fim | texto`, as frases de narração consecutivas pertencem à mesma janela, mesmo quando seus timestamps têm pequenas ou grandes lacunas:

```text
0 | 1.66 | E se o problema não for a mudança,
1.82 | 3.16 | mas a sua tentativa de impedi-la?
3.62 | 6.24 | É sobre isso que fala a música.
6.24 | 9 | [MUSICA] Trecho selecionado
9 | 11 | Próxima fala
```

O resultado são três janelas: narração 0–6,24; música 6,24–9; narração 9–11. A pausa entre frases é preservada no recorte contínuo da voz, com a mesma imagem, zoom e volume baixo de fundo. Caso a voz de origem termine antes do fim da janela de narração, a pausa restante também mantém o fundo baixo: não é criada música exclusiva nem outro cartão de imagem. Legendas continuam sincronizadas com o áudio real.

As linhas [MUSICA]/[MÚSICA]/[MUSIC] consecutivas formam uma única janela musical, inclusive pausas entre suas legendas; nas lacunas entre tipos diferentes, a narração ocupa a parte não marcada. Caso a lista comece após zero, o início segue o tipo da primeira linha. Para um instrumental exclusivo, marque uma janela com [MÚSICA] e deixe as legendas correspondentes vazias. O formato legado de cabeçalhos N01/M01 e intervalos explicitamente rotulados continua disponível, com suas regras anteriores.

Projetos já preparados com a regra anterior não são alterados silenciosamente. Abra um projeto compatível e clique em **Atualizar timeline** para reinterpretar o roteiro. O Studio reutiliza os áudios e as transcrições disponíveis, somente após sua confirmação de uma nova chamada ao GPT. Revise as imagens e legendas da nova montagem; se os horários dos trechos mudarem, suas associações de imagem precisam ser revistas. Projetos novos usam a regra automaticamente.
