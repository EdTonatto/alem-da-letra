# Além da Letra Studio

[English](README.md) | **Português (Brasil)**

Um estúdio local para produzir vídeos verticais curtos sobre música. Gere ou converta narrações com o HeyGen, monte um vídeo a partir de um roteiro e arquivos de áudio, personalize o visual e as legendas e exporte um MP4 pronto para revisão.

O aplicativo funciona no seu computador, com interface desktop Electron ou no navegador e backend em Python. A interface está em português.

## Samples e comparações (4.1)
Em **Montar vídeo → Samples e comparações**, importe `Sample_Projeto.json` da skill `alem-da-letra-sample` (extraia o ZIP), ou informe título/artista da faixa A e B, anos e relação. Envie A como música principal, B como adicional, narração e fundo em vídeo opcional. Confirme a montagem GPT. O GPT usa a transcrição e o roteiro para propor a EDL; não reconhece por si só um sample instrumental pela transcrição. Revise os recortes, ouça isoladamente clicando na timeline, ajuste início de origem de música, corte/remova segmentos e salve. A animação A/B usa os horários revisados, revela B na primeira audição exclusiva e destaca a faixa ativa. Escurecimento/desfoque e prévia HTML estão nas mesmas etapas do motor cinematográfico. A prévia não chama GPT; o render é MP4 1080×1920. Para modificar origem rígida do roteiro, revise os horários prescritos; os kits usam horários adaptáveis por padrão.

## Funcionalidades

- **Narração:** geração de fala a partir de texto com o HeyGen, incluindo vozes clonadas compatíveis, e conversão de voz a partir de arquivos ou gravações via speech-to-speech. Exportação em WAV ou MP3.
- **Edição automática de vídeo:** transcrição local da narração e da música com Whisper e planejamento da timeline pela API da OpenAI, de acordo com o roteiro e os timestamps dos áudios.
- **Edição manual:** montagem e ajuste da timeline sem chamadas a APIs de IA.
- **Mixagem de áudio:** música de fundo baixa durante a narração, transições suaves de volume e conexão contínua entre os trechos musicais.
- **Legendas:** edição em uma lista única com timestamps, importação/exportação de TXT ou JSON e exportação de SRT separado.
- **Visual:** imagem ou vídeo de fundo geral, ou imagens individuais para cada trecho de narração/música, com dissolução suave e zoom sutil.
- **Motor HTML cinematográfico (Significado):** escolha o motor HTML na etapa 2 (Imagens e transições), selecione o tema e ajuste escurecimento, desfoque e visualizador. Na etapa 3, escolha a animação de legendas por palavra; na etapa 4, ajuste os volumes durante narração e música. A etapa 5 prepara a prévia sincronizada em 360 × 640, com áudio mixado e camadas HTML, e exporta o MP4 em 1080 × 1920. Projetos existentes mantêm o motor clássico até a troca. Cortes do videoclipe, áudio isolado por trecho, enquadramento, imagens individuais e cortes manuais usam a timeline já existente. O Chromium e FFmpeg trabalham localmente, sem chamadas extras ao GPT. A prévia pode levar algum tempo para ser preparada, e a renderização mostra o progresso real dos quadros HTML.
- **Exportação local:** vídeos verticais MP4 em 1080 × 1920, 30 fps, com vídeo H.264 e áudio AAC via FFmpeg.
- **Painel de consumo:** histórico local de uso das APIs, custos oficiais opcionais da organização e saldo da conta HeyGen.
- **Histórico de projetos:** reabertura de narrações e projetos salvos para renderizar sem gerar novamente os áudios ou a timeline.

## Studio Mobile (4.0) — iPhone, Android e Windows no mesmo projeto

O instalador Windows continua sendo o aplicativo principal. O celular instala uma PWA servida pelo **mesmo PC**, sem hospedagem externa. O backend, arquivos, banco, chaves, Whisper, FFmpeg e Chromium continuam locais. As duas interfaces têm acesso ao mesmo Kanban, narrações, editor de significado e quiz (inclusive os motores HTML), mídias, Usage e vídeos prontos.

### Configuração inicial

1. Instale a nova versão desktop do Studio e abra **Conexões → Acesso mobile**. O acesso vem desativado por padrão.
2. Instale o [Tailscale](https://tailscale.com/download) no Windows e no celular. Entre na mesma rede privada (tailnet) e limite o acesso aos seus próprios dispositivos. Não use Funnel, encaminhamento de portas ou URL pública.
3. No PowerShell do PC, verifique primeiro `tailscale serve status`. Se a porta HTTPS padrão não estiver ocupada por outro app, execute:

   ```powershell
   tailscale serve --bg http://127.0.0.1:8768
   ```

   Siga a confirmação de certificados HTTPS do Tailscale, se solicitada. Se o Serve já tiver um serviço na porta HTTPS padrão, não sobrescreva essa configuração: reserve outro PC para o Studio ou ajuste sua configuração conscientemente antes de continuar. Consulte [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve).
4. Copie o endereço HTTPS `https://<pc>.<tailnet>.ts.net` exibido pelo Serve para **Acesso mobile**, clique em **Salvar e ativar** e gere o pareamento. O QR Code e o código de uso único expiram em cinco minutos.
5. No iPhone, mantenha o Tailscale conectado e abra o endereço no Safari. Use **Compartilhar → Adicionar à Tela de Início → Abrir como App Web**. Abra o ícone instalado e informe o código temporário (Safari e a PWA podem usar sessões separadas). Também pode escanear o QR Code para conectar diretamente pelo navegador. No Android, instale pelo menu do navegador compatível.
6. Para encerrar o acesso de um dispositivo, revogue-o em **Conexões** ou use **Desconectar dispositivo** no celular. Desativar o acesso no PC revoga todos os dispositivos. Sessões expiram em 30 dias.

O PC precisa permanecer ligado, sem suspensão, com o Tailscale conectado. Marque **Manter o Studio na bandeja ao fechar a janela** para preservar a renderização e o acesso quando fechar a janela; **Iniciar com o Windows em segundo plano** é opcional na versão instalada. Para encerrar de verdade, use **Sair (encerrar backend)** na bandeja.

### Uso

- Abra a PWA e navegue por Ideias, Narração, Montar vídeo (Significado/Quiz), Vídeos prontos, Biblioteca de mídia, Usage, Conexões e Atividade no menu inferior.
- Importação de arquivos exibe o progresso dos bytes enviados. O celular precisa permanecer conectado até a confirmação do upload; se cair, confira os projetos antes de repetir. Os jobs aceitos continuam no PC mesmo com a PWA fechada.
- Em Atividade, acompanhe os estágios reais de processamento e os quadros renderizados quando o motor HTML informa essa métrica. O MP4 e a capa continuam disponíveis para download. Em navegadores compatíveis, Vídeos prontos também permite preparar e compartilhar o MP4 (até 100 MB no compartilhamento em memória).
- Salve a edição antes de mudar de dispositivo. O editor de timeline, render de significado e edição/render de quiz verificam a revisão do projeto para evitar sobrescrever alterações feitas em outro dispositivo. O Kanban já possui revisão própria. Rascunhos ainda não salvos ficam na janela atual.
- Quando o PC estiver offline, a PWA mostra uma tela de reconexão; não armazena projetos ou arquivos em cache. A renderização ativa não pode ser cancelada com segurança nesta versão; acompanhe até concluir. Push em segundo plano e upload retomável por chunks não fazem parte desta versão inicial.

### Segurança e arquitetura

O Electron mantém seu token de sessão e a porta desktop dinâmica. Um segundo listener **exclusivamente em 127.0.0.1:8768** usa a mesma aplicação e os mesmos workers. O Tailscale Serve termina HTTPS e injeta a identidade do usuário; acesso sem essa identidade é recusado. A PWA requer adicionalmente um cookie HttpOnly/Secure de sessão vinculada à identidade, mantido por 30 dias; somente hashes de tokens são armazenados localmente em `data/mobile.sqlite3`. Endereço permitido, origem dos POSTs e rotas administrativas são verificados; o mobile não recebe privilégios do Electron nem chaves das APIs. O service worker guarda apenas uma tela offline genérica. A porta mobile ocupada não impede o desktop de iniciar.

A instalação manual por código-fonte permanece apenas local no navegador; para configurar o acesso mobile, utilize a edição Electron. A configuração da rede privada Tailscale depende da conta e dos dois dispositivos do usuário, e não é feita silenciosamente pelo Studio.

## Instalação (Windows)

### Aplicativo desktop (Windows x64)

Baixe `Alem-da-Letra-Studio-Setup-v4.0.1.exe` nos [Releases do GitHub](https://github.com/EdTonatto/alem-da-letra/releases) após a compilação Windows concluir com sucesso. O Electron inicia automaticamente o backend Python. Python, bibliotecas Whisper, FFmpeg/FFprobe, Deno e yt-dlp vêm incluídos; o modelo Whisper baixa no primeiro uso. Na versão desktop não é necessário executar arquivos BAT.

Configure as chaves em **Conexões**; elas são criptografadas pelo armazenamento seguro do Windows. Para migrar da versão ZIP, feche o Studio antigo, escolha **Importar Studio anterior** e selecione sua pasta. A biblioteca desktop deve estar vazia. Os dados serão copiados e os originais preservados. Use **Abrir pasta de dados** para fazer backup. Atualizações vêm dos Releases e exigem confirmação. O instalador não possui assinatura digital; confira o SHA-256 publicado.

### Instalação pelo código-fonte/navegador (opcional)


### Requisitos

- Windows e [Python 3.11 ou 3.12 (64 bits)](https://www.python.org/downloads/windows/), com o Python Launcher e a opção de adicionar ao PATH habilitados.
- Internet para instalação de dependências, download do modelo Whisper e chamadas de API, quando necessárias.
- FFmpeg com suporte a H.264 e legendas. O instalador fornece um binário pelo pacote `imageio-ffmpeg`; uma instalação compatível no sistema também pode ser utilizada.

Não é necessária uma placa de vídeo dedicada. A transcrição e a renderização podem demorar mais em computadores menos potentes.

### Configuração

1. Clone o repositório ou baixe e extraia seu ZIP pelo GitHub.

   ```bash
   git clone https://github.com/EdTonatto/alem-da-letra.git
   cd alem-da-letra
   ```

2. Execute `instalar.bat` para criar o ambiente virtual Python e instalar as dependências.
3. Configure apenas as funcionalidades que pretende utilizar:

   | Funcionalidade | Configuração |
   | --- | --- |
   | Narração e conversão de voz pelo HeyGen | Execute `configurar.bat` e informe sua [chave de API do HeyGen](https://platform.heygen.com/). |
   | Timeline automática de vídeo | Execute `instalar_transcricao.bat` e depois `configurar_openai.bat`, com sua [chave de API da OpenAI](https://platform.openai.com/api-keys). |
   | Edição manual de vídeo com áudios prontos | Não precisa de chave de API nem de instalar o Whisper. |

4. Execute `iniciar.bat`. O Studio abrirá em [http://127.0.0.1:8767](http://127.0.0.1:8767). Mantenha o terminal aberto durante o uso.

Os scripts de configuração salvam as credenciais em um arquivo local `.env`. Consulte [`.env.example`](.env.example) para ver as opções disponíveis. O modelo OpenAI deve ser compatível com Structured Outputs e estar disponível na sua conta de API. A primeira transcrição automática fará o download do modelo Whisper configurado.

## Como utilizar

### Vídeos de quiz musical

Em **Montar vídeo → Quiz musical**, importe `Quiz_Alem_da_Letra_Kit.zip` gerado pela skill Além da Letra Quiz. Também é possível importar diretamente `Quiz_Timeline.json`. Os PNGs são opcionais no modo HTML; o JSON avulso gera efeitos originais padrão de tick e acerto. Selecione os arquivos reais de narração e música; a importação é automática, com feedback por arquivo; videoclipes importados nessa etapa são usados somente como fonte de som. Identifique cada arquivo como narração ou M01/M02/etc., ou deixe a identificação automática. Clique em **Gerar montagem automática com GPT** para transcrever localmente com Whisper e solicitar um plano de cortes ao modelo OpenAI configurado. O roteiro detalhado importado e as instruções adicionais orientam a montagem. Revise os recortes identificados, provisórios e pendentes, edite manualmente se necessário e renderize apenas quando todos tiverem origem válida. É possível reutilizar o mesmo áudio. Nomeie falas separadas como INTRO, Q01_PERGUNTA, Q01_RESPOSTA, OUTRO etc. para vínculo automático, ou solicite sugestões de alinhamento do Whisper local para uma narração completa. Revise os cortes sugeridos, especialmente as pistas sem origem verificada; somente a transcrição não permite localizar com confiança todo trecho instrumental. Ajuste o tempo mínimo de leitura, os volumes e os ticks opcionais. O timer dura exatamente três segundos, seguido do card de resposta, som de acerto e fala após 0,25 s. Renderize localmente em MP4 1080×1920, salve o projeto e marque como pronto para publicar com uma tag compartilhada. A montagem GPT exige confirmação e consome créditos da API, registrados em Usage. A edição manual e a renderização local não consomem créditos. Limites: 30 perguntas e 15 minutos por quiz; 12 minutos por áudio de origem.

**Timeline de quiz (4.0.1):** importe kits com estados HTML sem nenhum PNG. Clique em um segmento colorido para localizar seus controles e ouvir o recorte vinculado. Ajuste início na origem, duração do corte e tempo mínimo de leitura; os horários seguintes são recalculados automaticamente. A contagem e a ordem de revelação são preservadas.

**Motor de quiz animado HTML (3.7):** na etapa Visual, o modo padrão é HTML animado. Escolha Rock/Emo, Neon/Arcade ou Minimalista. Envie fundo geral, fundo por pergunta ou imagem de capa na revelação. As alternativas entram em sequência; timer, indicador de amplitude da música, revelação, progresso e classificação final são animados quadro a quadro. As falas podem ser exibidas em karaokê palavra a palavra, logo abaixo da barra. A prévia informa falas com sincronização aproximada; use o botão Sincronizar palavras com Whisper local para transcrever fontes vinculadas manualmente. A montagem GPT reutiliza a transcrição já salva. As fontes Outfit e Barlow Condensed são distribuídas com as licenças OFL. Gere a prévia após vincular todos os recortes; a mixagem é a mesma da exportação. Salve o visual junto com os cortes. O motor antigo de Cards continua disponível para kits ZIP com todos os PNGs.

**Vídeo de fundo (3.7.2):** em Visual do quiz → Vídeo de fundo, importe um MP4, MOV, M4V, MKV ou WebM (até 300 MB e 12 minutos). Ele é normalizado localmente sem áudio e passa continuamente atrás das animações. Ajuste escurecimento, desfoque, enquadramento, posição, início e repetição (ou congelamento do último quadro), além de clareamento opcional durante a pista musical. Salve junto com os cortes; gere a prévia para conferir. O vídeo substitui os fundos estáticos somente quando ativado e não oculta as capas de resposta. Disponível no motor HTML animado; não requer GPT.

O novo modo usa Playwright/Chromium e FFmpeg localmente, sem nova chamada ao GPT. O instalador Windows inclui o Chromium headless. Em instalações manuais já existentes, execute `.venv\Scripts\python.exe -m pip install -r requirements.txt` e `.venv\Scripts\python.exe -m playwright install chromium --only-shell`. Também é possível apontar `STUDIO_CHROMIUM` para um navegador Chrome/Chromium/Edge instalado. O tempo de renderização depende do processador e da duração do vídeo. O teste real do navegador usa `STUDIO_TEST_HTML=1`.


### Ideias de vídeos (Kanban)

Abra **Ideias de vídeos** para planejar conteúdos futuros. Crie, renomeie e reordene colunas, adicione ideias com título e anotações, busque e arraste cartões entre colunas ou altere a coluna no editor. Use as setas para reordenar cartões; esvazie uma coluna antes de excluí-la. Crie, renomeie ou exclua tags no quadro, atribua uma a cada ideia e filtre por categoria. As mesmas tags estão disponíveis na revisão final e em Vídeos prontos. Excluir uma tag não exclui as ideias nem os vídeos. As alterações são salvas localmente em `data/kanban.sqlite3` e nos metadados dos projetos, sem chamadas de API pagas ou créditos.


### 1. Criar uma narração

Abra **Gerar narração** e escolha como deseja trabalhar:

- **Text-to-speech:** cole o roteiro, escolha uma voz compatível do HeyGen, ajuste as configurações disponíveis e gere a narração.
- **Speech-to-speech:** envie ou grave um áudio, selecione um clone instantâneo elegível e converta a gravação. Clones profissionais não são aceitos nesse modo.

Revise o resultado e baixe em WAV/MP3, ou reutilize-o no editor com **Usar no vídeo**. Também é possível importar uma narração criada fora do Studio.

### Biblioteca de mídia (downloads opcionais)

Abra **Biblioteca de mídia** para baixar um vídeo individual autorizado do YouTube em **MP4** (até 480p, 720p ou 1080p, conforme disponibilidade) ou **MP3** (192 kbps). Baixe apenas quando expressamente permitido pelo YouTube e pelos titulares de direitos aplicáveis. Sem playlists, transmissões ao vivo, cookies de login ou contorno de restrições; limite de 12 minutos e 300 MB por arquivo. Um download por vez, com progresso, cancelamento e histórico local.

No Windows, execute `instalar_downloads.bat` após instalar o Studio. Se faltarem dependências, instale FFmpeg/FFprobe completos e Deno com `winget install --id Gyan.FFmpeg -e` e `winget install --id DenoLand.Deno -e`. Feche e reabra os terminais e o Studio. O script instala/atualiza yt-dlp e seus componentes padrão no ambiente virtual local. O downloader pode falhar quando a plataforma de origem muda; execute o instalador novamente para atualizar. Não há garantia de disponibilidade. Não consome créditos das APIs.

Clique em **Usar no vídeo** para reaproveitar o arquivo concluído como faixa A, sem novo upload. O projeto recebe uma cópia própria; excluir o download não afeta projetos existentes. Os downloads são guardados em `data/media/`.

### 2. Preparar o vídeo

Abra **Montar vídeo**, informe música, artista e roteiro. Envie os arquivos de música e narração ou escolha uma narração gerada anteriormente. Opcionalmente, envie uma imagem ou vídeo de fundo geral.

Escolha a análise automática para uma timeline assistida por IA ou a edição manual para definir seus próprios cortes. Na análise automática, confirme a chamada de API e aguarde a transcrição local e o planejamento pela OpenAI.

#### Usar videoclipe como fundo sincronizado

Na etapa **Arquivos**, selecione um áudio ou videoclipe local (MP4, MOV, WebM, MKV, M4V; até 300 MB e 12 minutos de áudio) em qualquer faixa A–D. Marque **Usar os videoclipes como fundo sincronizado** (ativado por padrão ao selecionar vídeo). FFmpeg extrai o áudio localmente, Whisper transcreve na montagem automática, e o Studio preserva o vídeo original e recorta a imagem para 9:16. O GPT recebe apenas roteiro, tempos, transcrição e disponibilidade de vídeo, sem analisar os quadros. Os tempos de origem da música na EDL controlam a imagem, inclusive no fundo contínuo durante a narração. Em um crossfade entre pontos da música, a imagem troca no meio da transição sonora. A montagem preserva os tempos absolutos da saída mesmo quando o decodificador muda de parâmetros. Cada trecho e o MP4 final são conferidos para detectar quadros ausentes e divergência de duração entre áudio e vídeo; recortes sem imagem suficiente são rejeitados em vez de congelar o último quadro. Renderize novamente os projetos antigos para aplicar a correção. Imagens individuais por trecho têm prioridade, seguidas da imagem geral enviada, que sempre substitui todos os videoclipes. Sem imagem, o videoclipe da faixa é utilizado se habilitado; faixas apenas de áudio usam o vídeo geral ou fundo escuro. O seletor de prioridade só afeta fundos gerais em vídeo. É possível alterar a opção na etapa **Imagens**, salvar e renderizar novamente sem chamar o GPT.

#### Comparar várias músicas

Envie a música principal como **Música A** e, opcionalmente, até três arquivos adicionais (B–D). A interface mostra o vínculo entre a letra de cada faixa e o nome do arquivo. Cada música é transcrita separadamente. No roteiro detalhado, informe qual faixa tocar e os horários de origem, por exemplo:

```text
M01 — SOMENTE MÚSICA
Música A, origem 00:30–00:36.

M02 — SOMENTE MÚSICA
Música B, origem 00:15–00:21.
```

Para janelas de saída exatas, utilize blocos numerados como `M01 | SOMENTE MÚSICA A | 00:00–00:06` e `M02 | SOMENTE MÚSICA B | 00:06–00:12` na seção de timeline final opcional. A EDL usa `music_track` (A–D) para selecionar a faixa nos cortes e no fundo da narração. Letras, traduções e tempos de origem são específicos de cada música. Revise pelo seletor de faixa ou clique no intervalo da timeline para ouvir a origem. As trocas de faixa usam fades curtos sem mudar os horários solicitados. Uma música toca por vez; mashups simultâneos não são suportados. Mais transcrições podem aumentar o tempo de processamento local e os tokens de entrada, mas o planejamento continua em uma chamada ao GPT.

#### Formato do roteiro

Selecione **Roteiro detalhado · direção livre (GPT)** para colar um roteiro de direção completo sem montar a lista de legendas manualmente. Inclua falas, trechos da música e traduções, ordem desejada, recortes dos áudios de origem, duração alvo e instruções de edição. Por exemplo:

```text
N01 — NARRAÇÃO
Fala: Imagine ouvir uma música pela primeira vez.
Direção: música de fundo a 2,5%; utilizar imagem N01.

M01 — SOMENTE MÚSICA
Origem na música: 00:40–00:47.
Letra: (informe os versos correspondentes).
Legendar em português; sem narração.
```

Na mesma chamada de planejamento à API, o GPT interpreta o documento, sincroniza os áudios reais e gera as legendas editáveis. Direções e rótulos não são legendas. Os horários de origem e de saída são separados. Para validar localmente horários finais obrigatórios, inclua uma única seção `[TIMELINE FINAL]` / `[/TIMELINE FINAL]` contendo a lista de timestamps acumulados ou blocos N/M abaixo. Sem essa seção, o GPT interpreta os tempos solicitados; revise o resultado. Direções visuais e efeitos não suportados ficam nas notas da timeline para revisão manual; imagens e efeitos globais continuam nos controles existentes.

Para comparar músicas, identifique os arquivos A–D na ordem de envio e use blocos numerados explícitos, por exemplo:

```text
[TIMELINE FINAL]
N01 | NARRAÇÃO A | 00:00–00:06 | volume=2,5%
M01 | SOMENTE MÚSICA B | 00:06–00:11 | origem=00:30–00:35 | volume=100%
N02 | NARRAÇÃO B | 00:11–00:18 | volume=2,5%
[/TIMELINE FINAL]
```

A letra da faixa em N seleciona a música de fundo da narração. O campo opcional `origem=` fixa o recorte no arquivo da voz (N) ou da faixa musical (M); cortes musicais precisam ter a mesma duração da janela final. O campo opcional `volume=` fixa o ganho da música, não da voz, mantendo os fades configurados. Omita os horários de origem se desconhecidos e descreva o trecho desejado separadamente. O validador local rejeita divergências em vez de alterar esses campos silenciosamente.

Alternativamente, selecione **Legendas com timestamps / blocos N e M** para usar o formato original.


Utilize timestamps acumulados em segundos, seguidos do texto. Marque os trechos exclusivamente musicais com `[MUSIC]`, `[MUSICA]` ou `[MÚSICA]`.

```text
0 | 1.8 | E se o problema não for a mudança?
2.1 | 4.5 | E se for a tentativa de impedi-la?
4.5 | 8 | [MUSICA] Insira a letra do trecho selecionado aqui.
8 | 11 | Continue a narração.
```

As duas primeiras linhas pertencem a um único trecho de narração, incluindo a pausa de 1,8 a 2,1 segundos. O intervalo exclusivamente musical começa aos 4,5 segundos. Linhas musicais consecutivas marcadas pertencem ao mesmo trecho, e as tags não aparecem nas legendas exportadas.

Para legendas musicais bilíngues, a lista editável também aceita `5 | 8 | [MÚSICA] Verso original || Tradução em português`. O GPT recebe instruções para gerar a letra original e a tradução em português brasileiro nos trechos cantados; a narração mantém uma legenda simples. O renderizador centraliza ambas as linhas horizontalmente, com a tradução menor embaixo; o SRT inclui as duas linhas no mesmo intervalo. Se o GPT omitir um recorte musical, palavras com timestamps do Whisper poderão ser recuperadas como letra provisória (confira as notas e complete a tradução). Sem referência confiável, o intervalo permanece sinalizado para revisão. Não há chamada adicional à API.

O roteiro indica os tempos desejados do vídeo; os trechos da música e da narração são associados aos áudios reais de origem. Revise a sincronização antes de exportar. Trechos instrumentais podem ficar sem legenda.

### 3. Revisar e personalizar

- Confira a timeline colorida e escute os áudios de origem. O modo fixo respeita as janelas explícitas do roteiro; o modo adaptável está disponível para roteiros sem timestamps.
- Edite as legendas diretamente ou use o editor JSON avançado para alterar cortes de origem e tempos de saída.
- Escolha imagens em **Imagens por trecho**. São aceitos PNG, JPEG e WebP, com até 20 MB por imagem. Trechos sem imagem individual utilizam o fundo geral.
- Ajuste a duração das transições, a intensidade do zoom, o volume da música de fundo e os fades.
- Selecione o encaixe contínuo ou manual da música. O modo contínuo conecta os trechos pela posição no áudio e suaviza saltos inevitáveis durante a fala; não faz detecção de batidas.

Pausas em narrações com timestamps permanecem no mesmo trecho, com a mesma imagem e fundo baixo. Caso a voz seja mais curta que a janela, a pausa restante é preservada. Confira letras, cortes e legendas incertos antes de publicar.

Na área **Montar vídeo**, abra a aba **Projetos salvos** para retomar uma edição. O wizard de criação à esquerda tem quatro etapas (projeto, roteiro, arquivos e revisão/montagem); ao avançar, os campos obrigatórios são validados e os arquivos selecionados são preservados. O painel direito tem cinco etapas: timeline e cortes, imagens, legendas, áudio e renderização. Use **Voltar / Avançar** ou selecione uma etapa diretamente; os ajustes permanecem no rascunho até salvar. **Salvar edição** está disponível em todas as etapas.

Na etapa de legendas, selecione a animação da narração (clássica, karaokê, destaque por contorno, pop ou palavra por palavra), fonte, tamanho, posição, cor e palavras por grupo. Os tempos das palavras vêm do Whisper local e acompanham os cortes reais e a aceleração. Palavras sem correspondência usam tempos disponíveis e estimativas dentro da legenda; a animação permanece ativa, com aviso de revisão. A letra original pode seguir a animação da narração ou usar um efeito independente; a tradução fica branca abaixo. Cada música usa os próprios tempos de palavras locais; o SRT permanece por frase. A narração centralizada fica abaixo do título durante a abertura. Projetos manuais podem transcrever o áudio localmente na renderização, sem GPT.

#### Cortar ou remover um trecho da timeline

Clique em um trecho colorido na timeline validada para selecioná-lo e ouvir seu áudio de origem. No editor do trecho, informe os segundos relativos que deseja manter (**Manter a partir de / Manter até**) e clique em **Aplicar corte**, ou clique em **Remover trecho** para excluir o corte inteiro. Ao selecionar um preenchimento musical após uma fala curta, é possível remover apenas esse preenchimento. Os horários seguintes e as legendas são recalculados, e os fundos dos trechos preservados são reposicionados ao salvar.

Use **Desfazer** antes de salvar para reverter os cortes visuais. **Salvar edição** confirma o rascunho; isso libera intencionalmente o timing fixo do roteiro, mantendo o roteiro e os áudios de origem. Revise as legendas que foram atravessadas pelo corte. Renderize novamente localmente sem nova chamada ao GPT.

### 4. Exportar o vídeo

Salve a timeline e clique em **Renderizar MP4**. O FFmpeg monta localmente os áudios, as imagens ou vídeo de fundo, as transições e as legendas. Ao concluir, baixe os arquivos MP4 e SRT.

Alterações no visual, na mixagem ou em uma timeline já validada podem ser renderizadas novamente sem novas chamadas às APIs do HeyGen ou da OpenAI.

## Usage (consumo)

Abra **Usage** na barra lateral para consultar os últimos 7, 30 ou 90 dias (UTC).

- **OpenAI:** chamadas e tokens de planejamento de timeline registrados localmente. Para consultar o uso oficial de modelos (completions) e custos da API de toda a organização, crie opcionalmente uma [chave administrativa](https://platform.openai.com/settings/organization/admin-keys), execute `configurar_usage.bat` e reinicie o Studio. A chave comum de projeto não consulta esses totais. Não corresponde à franquia da assinatura ChatGPT nem ao saldo pré-pago; consulte o [painel da OpenAI](https://platform.openai.com/usage).
- **HeyGen:** saldo atual da carteira ou créditos/gastos disponíveis (conforme o tipo de cobrança), consultados na API da conta com a chave HeyGen já configurada. O histórico local também mostra as gerações TTS/STS concluídas e a duração registrada. O saldo da conta independe do período selecionado.

As consultas são somente de leitura. Os registros locais não são a fatura: projetos apagados, chamadas malsucedidas e usos antigos sobrescritos podem estar ausentes. Mantenha a chave administrativa opcional em sigilo: ela tem permissões de organização e fica apenas no backend local, sem chegar ao navegador. Para cobrança oficial, consulte os painéis dos provedores.

## Dados, privacidade e custos

- Projetos e áudios gerados são armazenados em `data/`. Faça backup dessa pasta para preservar seu trabalho.
- A geração de voz pelo HeyGen e o planejamento de timeline pela OpenAI exigem credenciais independentes e podem gerar cobranças. A assinatura ChatGPT não inclui o uso da API OpenAI.
- A transcrição local e a renderização pelo FFmpeg não consomem créditos de API. O planejamento automático envia somente o roteiro e as transcrições com timestamps à OpenAI; os arquivos de áudio e vídeo de origem não são enviados à OpenAI nessa etapa.
- A geração e conversão de voz enviam os dados necessários ao HeyGen. Use apenas vozes e áudios que você tenha autorização para utilizar.
- O servidor escuta somente no localhost e é destinado ao uso local individual. Não o exponha diretamente à internet nem publique seu arquivo `.env` no Git.

## Solução de problemas

- **Chave ou voz indisponível:** execute o script de configuração correspondente, reinicie o Studio e confira o workspace da voz no HeyGen.
- **Whisper não inicializa:** execute `instalar_transcricao.bat` novamente ou use `verificar_whisper.bat` para conferir o modelo instalado.
- **Falha na timeline:** consulte a mensagem de diagnóstico, corrija o plano rejeitado se disponível ou retome a preparação com os áudios e transcrições salvos. Uma nova chamada paga exige confirmação.
- **Erro de FFmpeg ou filtro de legenda:** instale uma distribuição completa do FFmpeg, adicione-a ao PATH e reinicie o Studio.
- **Limite ou erro de conexão do provedor:** confira o consumo da conta antes de repetir; uma falha na conexão não significa necessariamente que a chamada não foi cobrada.

## Desenvolvimento

O backend utiliza Python, FastAPI, Uvicorn, Faster-Whisper e FFmpeg. O frontend utiliza HTML, CSS e JavaScript.

Com o ambiente virtual ativado:

```bash
python -m pip install -r requirements.txt
python -m pip install -r requirements-transcricao.txt
python run.py
```

Execute os testes locais:

```bash
python -m unittest discover -s tests -v
node --test tests/test_captions.js
```

Alguns testes precisam do FFmpeg e os testes JavaScript requerem Node.js. Os testes simulam chamadas a APIs externas e não consomem créditos dos provedores.


## Publicação nas redes sociais (opcional)

Em **Vídeos prontos**, salve descrição e hashtags, selecione YouTube Shorts, Instagram Reels e/ou TikTok, confirme que tem autorização de uso e clique em **Publicar agora / enviar rascunho**. Não há agendamento nem chamada ao GPT/HeyGen. YouTube usa a visibilidade e a classificação de público selecionadas; Instagram publica um Reel; TikTok envia um rascunho para você finalizar pelo próprio aplicativo. A capa salva permanece disponível para baixar separadamente (a integração não envia capas personalizadas). Processamento e verificações de direitos autorais continuam sob responsabilidade das plataformas.

### Configurar credenciais

Use **Conexões → Credenciais de publicação nas redes** na versão Electron instalada (armazenamento criptografado do Windows), salve e reinicie. Na versão web local, use as variáveis correspondentes no seu `.env` (nunca faça commit desse arquivo). A indicação de credenciais configuradas significa apenas que os campos necessários estão preenchidos, não que o token foi validado pela plataforma.

- **YouTube:** habilite a [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com), configure consentimento OAuth e um cliente OAuth, e autorize seu canal com o escopo `https://www.googleapis.com/auth/youtube.upload`. Um access token temporário funciona em `YOUTUBE_ACCESS_TOKEN`. Para renovação automática, informe `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` e `YOUTUBE_REFRESH_TOKEN` juntos (têm prioridade sobre o token temporário). Por exemplo, crie um cliente OAuth web próprio com `https://developers.google.com/oauthplayground` como URI de redirecionamento autorizado, selecione suas credenciais no [OAuth Playground](https://developers.google.com/oauthplayground/), autorize o escopo e troque o código de autorização. Valem os requisitos de consentimento e verificação do Google. Consulte a [documentação de upload](https://developers.google.com/youtube/data/v3/docs/videos/insert).
- **Instagram:** crie um [aplicativo Meta](https://developers.facebook.com/apps/) com **Facebook Login for Business**, conta profissional (Criador ou Empresa) do Instagram vinculada a uma Página do Facebook. Obtenha o ID numérico da conta profissional e um token autorizado com permissões de publicação, incluindo `instagram_basic`, `instagram_content_publish` e permissões de Página conforme necessário. Informe `INSTAGRAM_USER_ID` e `INSTAGRAM_ACCESS_TOKEN`. O envio usa o protocolo de upload local recuperável do Instagram Graph API, sem hospedagem pública nesse modo. Consulte [publicação de conteúdo](https://developers.facebook.com/docs/instagram-platform/content-publishing/). A versão padrão é v26.0, configurável com `INSTAGRAM_GRAPH_VERSION` no ambiente.
- **TikTok:** registre um app no [TikTok for Developers](https://developers.tiktok.com/), habilite Content Posting API e obtenha aprovação do escopo `video.upload`. Autorize sua conta e informe o token de usuário em `TIKTOK_ACCESS_TOKEN`. A integração usa exclusivamente o [fluxo de envio de rascunho](https://developers.tiktok.com/docs/en/content-posting-api-get-started-upload-content). A autorização da API depende da plataforma; não há garantia de aprovação.

A obtenção das credenciais e autorização das contas ocorre nas ferramentas de desenvolvedor de cada rede, não dentro do Studio. Renove tokens expirados de Instagram/TikTok em Conexões; essas duas redes não têm renovação automática nesta versão. Não informe senhas de contas. Nenhuma credencial de publicação acompanha o instalador.

Mantenha o Studio aberto durante as transferências. O envio usa uma cópia local imutável do MP4 aprovado e registra o resultado de cada rede independentemente. Se a conexão cair, o resultado é marcado como incerto, sem tentativa automática que possa duplicar a publicação. Use **Consultar TikTok** para conferir o rascunho. Confira o YouTube Studio/Instagram para processamento, moderação e reivindicações; o recebimento do upload não garante disponibilidade pública.

### Gancho musical (Significado)

No roteiro detalhado, comece com `M01 — SOMENTE MÚSICA A` e o campo `FUNÇÃO: GANCHO MUSICAL`, com duração de 3–6 s, âncoras de refrão/ocorrência e origem verificada ou a confirmar. Em seguida vem N01. A montagem GPT usa a transcrição existente para localizar o refrão; a validação local exige música exclusiva antes da primeira fala. Com videoclipe A habilitado, o trecho inicial usa os mesmos tempos de origem do áudio, inclusive se houver fundo geral (uma imagem escolhida para o trecho ou desabilitar clipes tem prioridade). Reveja o corte e as legendas na timeline: Whisper não identifica refrões instrumentais de forma confiável. Roteiros sem o marcador continuam funcionando como antes.

### Alta retenção (Significado / HTML)

A skill pode importar um TXT detalhado com `PERFIL: ALTA RETENÇÃO` e
`GANCHO VISUAL: ...` no cabeçalho (até 90 caracteres, 12 palavras). É um
texto gráfico, não uma locução ou legenda. Projetos novos com esse perfil
selecionam automaticamente o motor HTML e mostram o gancho desde o quadro
zero, sobre o refrão inicial M01, com texto contrastante e legendas
bilíngues independentes. Em **Imagens e transições → Estilo cinematográfico**,
é possível editar o texto ou desativar Alta retenção.

Nos blocos N, `DESTAQUE VISUAL: ...` pode repetir 2–7 palavras consecutivas
da FALA, até 55 caracteres. O HTML procura essa frase na legenda real
sincronizada e a exibe brevemente; se a frase não for encontrada de forma
inequívoca após ajustes de timeline, omite o destaque. A prévia e a
exportação compartilham o mesmo relógio. Não são necessárias imagens extras.
Esse perfil de Significado não afeta os outros formatos nem projetos antigos sem o marcador;
a escolha manual do motor clássico desativa a camada HTML. O recorte final
opcional `FUNÇÃO: LOOP MUSICAL` é uma direção editorial para a montagem
GPT, não uma garantia de emenda sonora perfeita.

### Alta retenção (Quiz e Samples / 4.1.4)

- **Quiz:** novos kits com `retention_profile: "high"` começam com a pergunta,
  alternativas neutras e pista musical no quadro zero. A contagem regressiva
  ocupa os últimos três segundos do próprio corte (mínimo de 3 s), com ticks
  opcionais discretos. A resposta é revelada imediatamente depois; a locução
  fica nas respostas e encerramento. A classificação final permite que o
  espectador conte seus próprios acertos, sem rastrear respostas individuais.
  O modo exige o motor HTML. Kits antigos ou com perfil `classic` preservam
  a estrutura anterior.
- **Samples:** o roteiro de `Sample_Projeto.json` pode começar com
  `PERFIL: ALTA RETENÇÃO` e `GANCHO VISUAL: ...` (até 12 palavras/90 caracteres).
  O primeiro segmento é uma audição exclusiva de A; B fica oculta e sem áudio
  até sua primeira audição exclusiva. A montagem sugere revelar B até 15 s
  e retornar a A; a revisão pode ajustar os recortes, e atrasos são sinalizados.
  O gancho é editável e o perfil pode ser desativado nos controles cinematográficos.
  O HTML usa a EDL real, inclusive depois de alterações manuais.

Os perfis são estratégias editoriais para testar retenção; não garantem resultados.

## Criar com IA (Studio 5.0)

Abra **Criar com IA** (no celular, em **Mais**), escolha Significado, Sample, Quiz ou Ranking e descreva a ideia. Confirme a pesquisa e o consumo da API OpenAI configurada em Conexão. O Studio envia as instruções da skill e seu contrato de montagem à Responses API, com pesquisa web. O modelo configurado precisa aceitar pesquisa web e saída JSON; não há tentativa automática em caso de falha.

- A skill prepara um projeto assistido e guarda o plano em `data/ai-workflows`. As versões das skills ficam em `studio/ai_skills` e são empacotadas no instalador; atualizações nesta versão são por release, não por sincronização automática com o ChatGPT.
- Revise e salve roteiro e seleção de mídia; em Quiz/Ranking o roteiro é derivado do plano importável e é somente leitura no Wizard. O editor mantém seus próprios controles e cortes.
- A pesquisa apresenta referências do YouTube quando localizadas. A confirmação de uma URL não comprova direitos nem tempos de origem. O Wizard **não baixa gravações externas**: escolha itens autorizados já presentes na Biblioteca ou arquivos locais no editor. O vínculo de mídias requer aprovação.
- **Preencher narração** abre o formulário HeyGen, seleciona a voz preferida existente e deixa a confirmação de consumo desmarcada. Depois de gerar, volte a Criar com IA e atualize a lista. Rankings não exigem narração.
- **Abrir montagem pré-preenchida** importa Quiz/Ranking diretamente (sem ZIP manual), associa as mídias locais escolhidas e abre seu editor; Significado/Sample preenche os campos e usa o fluxo de montagem GPT existente. Ainda é necessário confirmar montagem, revisar recortes e renderizar. URLs não substituem arquivos.
- Sem MCP nesta versão. O ChatGPT Plus não cobre o consumo da API OpenAI. O histórico local de uso inclui o planejamento bem-sucedido.

### Diagnóstico da IA (5.0.1)

O Wizard separa pesquisa web e geração de JSON estruturado em duas chamadas, sem retry automático. Em **Log de diagnóstico da IA**, consulte ou copie o modelo, etapa, código HTTP, mensagem, parâmetro e Request ID do provedor. O histórico local contém até 60 eventos sanitizados em `data/ai-diagnostics.json`, sem dumps de prompts, credenciais ou respostas.

### Integração privada com ChatGPT (MCP)

O Worker Cloudflare recebe solicitações do GPT mesmo com o PC offline. Instale a versão atualizada do Studio, abra Configurações e salve o token de sincronização MCP (o Secret `STUDIO_SYNC_TOKEN` do Worker). Reinicie o Studio. O token fica protegido pelo armazenamento de credenciais do desktop. Em instalação por código, defina a variável de ambiente de mesmo nome.

No ChatGPT, conecte `https://alem-da-letra-mcp.edtonatto.workers.dev/mcp` por OAuth e autorize com a senha `OWNER_PASSWORD` no site do Worker. O Wizard apresenta os rascunhos recebidos e as tarefas pendentes. O Studio envia metadados e roteiros à nuvem a cada 30 segundos quando ativo, sem enviar áudio, vídeo, chaves ou caminhos de arquivos. A sincronização pode ser pausada no Wizard; dados já sincronizados permanecem na nuvem.

O GPT pode consultar metadados, importar planos de significado, sample, quiz e ranking, solicitar revisão de roteiro, adicionar ideias, pedir narração, montagem e renderização. Operações locais que alteram projetos ou consomem créditos exigem confirmação individual, exceto a importação de rascunhos. A montagem depende de mídias locais e narração quando exigida. O briefing de capa é salvo no rascunho; a arte permanece uma etapa separada. Nenhum download externo, envio de mídia ou postagem pública é automatizado pelo MCP.

#### Produção guiada

O Studio abre em **Criar com IA**. Selecione um rascunho MCP ou gere um novo plano. Confira o roteiro e avance para a Biblioteca de mídia, com referências agrupadas por faixa. Selecione mídia local ou importe MP3/MP4 autorizados (até 300 MB e 12 minutos). A fila de downloads é opcional, exige confirmação individual de gravação própria ou domínio público e permissão da plataforma, e usa o downloader serial existente. Não baixa automaticamente as músicas encontradas pelo GPT. Depois de conferir todas as faixas, avance para Narração: o texto já estará preenchido e a narração concluída pode ser selecionada. Rankings pulam esta etapa. A montagem abre com os campos e mídias preenchidos, sem iniciar chamadas pagas automaticamente. Use Retomar no projeto para continuar a etapa salva. As áreas independentes continuam disponíveis.

#### Metadados e capa da publicação

O texto do rascunho contém a descrição e hashtags em um único campo editável. O Studio recebe capas originais do MCP ou pelo seletor local (PNG/JPG/WebP); elas ficam armazenadas no rascunho. Ao marcar a montagem vinculada como pronta para publicação, texto e capa são copiados apenas como valores iniciais, sem apagar edições manuais ou capas removidas. O MCP aceita imagens de até 1,5 MB em partes autenticadas, verifica SHA-256 e remove o conteúdo da fila após a confirmação de recebimento. Se já houver capa local, o Studio solicita aprovação para trocar. O arquivo de vídeo nunca é enviado pelo MCP.

### Cloud Core — fase 1

Com o MCP habilitado, o Studio sincroniza incrementalmente metadados de
rascunhos, projetos, mídias concluídas, narrações, ideias, tags, quadro e uso
para o D1 do Worker. Os arquivos continuam no PC; não há exclusão automática
nem envio de áudio, vídeo ou credenciais nesta fase. Projetos recebidos pelo
GPT ficam registrados na nuvem mesmo com o Studio desligado. Edições cloud
de texto/descrição exigem aprovação local e verificam a revisão para detectar
conflitos. A versão anterior do Worker continua compatível.
A sincronização roda a cada 30 segundos em lotes de até 25 registros;
o catálogo inicial pode levar diversas rodadas. Para reenviar metadados
após uma restauração do banco cloud, feche o Studio e remova somente
`cloud-core-ledger.json` da pasta de dados do aplicativo.
O Wizard, FFmpeg e demais processamentos continuam locais.

### Fases 2–5 — Studio Web, R2 e worker local

- O Studio Web privado fica em https://alem-da-letra-mcp.edtonatto.workers.dev/studio .
  Entre com a senha do proprietário do MCP. O catálogo está disponível offline
  em relação ao PC; edição do roteiro e seleção, importações, geração de
  narração e pedidos de montagem/render passam pela fila de revisão local.
- Com R2 conectado: use **Integração ChatGPT / MCP > Enviar arquivo ao R2**
  para escolher um arquivo existente e confirmar autorização. A cópia local
  não é apagada. O navegador também permite upload/download e exclusão da
  cópia cloud. Capas vinculadas e arquivos MP3/MP4 podem ser solicitados para
  importação no PC com aprovação. Até 300 MiB por arquivo.
- O backend local agora protege a pasta de dados com um lock de processo.
  Não execute o Studio e o worker independente sobre a mesma pasta.
  Para instalações pelo código-fonte, `python run.py --worker` ou
  `iniciar_worker.bat` inicia o motor sem abrir uma janela; abra
  http://127.0.0.1:8767 para revisar tarefas. Desktop Electron/Tauri mantém
  seu motor integrado e as proteções locais. O computador deve estar
  ligado para executar tarefas; nenhum serviço remoto renderiza vídeo.
- Nenhum download externo de música é executado pelo servidor cloud; utilize
  o Wizard local e arquivos ou fontes com autorização.
- O editor de segmentos/preview e a publicação final continuam no aplicativo
  local nesta versão. A interface web é um painel de orquestração, não uma
  substituição integral dos editores de vídeo.

### Visualizar e baixar arquivos locais pelo Studio Web

Na nova versão, entre em **Criar com IA > Integração ChatGPT / MCP** e ative a
sincronização. Clique em **Ativar acesso remoto a arquivos**, confirme a opção
e aguarde a conexão privada. Abra o Studio Web e selecione **Arquivos do PC**.
Vídeos finais/base, narrações e capas registradas podem ser visualizados e
baixados enquanto o aplicativo/worker estiver ligado. O acesso remoto é
desativado por padrão, pode ser desligado a qualquer momento e não abre
portas nem disponibiliza caminhos arbitrários. Os arquivos ficam na pasta de
dados local; as transferências são por streaming autenticado via Cloudflare,
sem persistir mídia no R2/D1. O limite individual é 1 GiB. Se o PC estiver
offline, os metadados, rascunhos e filas continuam disponíveis.

### Controle pelo Studio Web (modo pessoal)
Na aba Criar com IA, abra Integração ChatGPT/MCP. Ative a sincronização, habilite acesso remoto aos arquivos e, opcionalmente, salve o **Modo pessoal** com a voz/modelo HeyGen desejados. O modo padrão permanece supervisionado; solicitações anteriormente aguardando aprovação ainda exigem decisão local. O modo pessoal executa novas ordens autenticadas sem a segunda aprovação no PC. A geração de narração exige voz configurada e pode consumir créditos; a preparação pode consumir créditos GPT.
No Studio Web, selecione mídias autorizadas, baixe-as no PC, confira as associações, salve a etapa de narração, gere a voz, confira e avance para a montagem. Os cortes de significado, sample, quiz e ranking podem ser revisados remotamente. A prévia completa usa os mesmos motores, em pasta temporária no PC, e não substitui o vídeo final. A fila informa andamento, término e erros; downloads ativos podem ser cancelados. Renderize e marque como pronto para publicar (sem postagem automática); a descrição e capa vinculadas acompanham o projeto. R2 não é necessário. O PC e o worker devem estar ligados para executar ordens e servir arquivos.

### Ouvir cortes e editar legendas no Studio Web
Com o acesso remoto a arquivos habilitado, o editor Web usa os WAVs já vinculados ao projeto (ou o clipe local do ranking quando é sua fonte de áudio), por meio do canal privado de leitura por intervalos. Não envia o áudio para R2. Cada segmento pode ser ouvido e repetido, e os cortes de significado/sample têm atalhos de ajuste de origem. O fundo musical pode ser ouvido separadamente. A precisão do player é a do navegador; a renderização continua usando a timeline validada no PC.
Os estilos de significado/sample correspondem ao motor local: clássico, karaokê, destaque, pop e palavra por palavra, separados para narração e música, com fonte, tamanho, posição, cor de destaque e palavras por grupo. Quiz mantém os controles próprios de seu motor HTML. Ranking não tem um motor de legendas equivalente. A prévia de estilo no navegador é ilustrativa, não uma renderização final. Salve cortes e legendas antes de renderizar. Requer Studio 5.0.8/6.0.7 ou superior e MCP 0.8.0.

### Corrigir referência de mídia no Studio Web
Na seção Mídias a conferir, cole um link do YouTube quando a faixa não possui referência ou quando o endereço anterior não funciona. O Studio valida o formato, normaliza links curtos e Shorts e habilita a seleção. É possível salvar apenas o link ou baixar a mídia selecionada mediante autorização. A referência manual permanece não verificada até sua conferência. Não são removidos arquivos locais ou vínculos já selecionados; para trocar uma mídia vinculada, remova primeiro a seleção no Wizard. Ordens novas de correção exigem protocolo core=5.
