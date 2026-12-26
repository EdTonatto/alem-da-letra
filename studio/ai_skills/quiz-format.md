# Formato de planejamento e montagem

Criar JSON em UTF-8 a partir do prompt. O gerador usa dados exatamente como fornecidos, valida gabarito, registra estados visuais HTML, sem gerar imagens, e calcula a timeline. Os tempos são previstos salvo áudio medido. correct_index é zero-based (A=0, B=1, C=2, D=3). Escolha automática de alternativas erradas e validação factual são trabalho editorial obrigatório anterior ao script. O usuário pode passar só o tema e as respostas corretas; a skill completa perguntas, opções (por padrão uma correta + três erradas) e músicas e calcula correct_index. Não pedir distratores nem JSON ao usuário. Usar opções reais pesquisadas quando se trata de entidades musicais e variar a posição da correta. O exemplo estruturado abaixo é o manifesto interno produzido pela skill, não a entrada que Eduardo precisa digitar.

Exemplo fictício (não é um quiz sobre artistas reais):

    {
      "title": "Você reconhece o som?",
      "retention_profile": "high",
      "outro": "Quantas você acertou? Siga o Além da Letra e encaminhe esse desafio para seus amigos!",
      "outro_seconds": 6.5,
      "questions": [
        {
          "question": "Qual é o nome desta faixa?",
          "options": ["Estrelas", "Maré Alta", "Horizonte", "Noite Azul"],
          "correct_index": 1,
          "difficulty": "Fácil",
          "music": {
            "title": "Maré Alta",
            "artist": "Artista fictício",
            "version": "Gravação a confirmar",
            "youtube_url": null,
            "file": null,
            "section": "Início do primeiro refrão, do ataque da guitarra até o fim da frase melódica",
            "source_start": null,
            "source_status": "A CONFIRMAR",
            "seconds": 5
          },
          "answer_voice": "A resposta é Maré Alta!",
          "answer_seconds": 3.0
        }
      ]
    }

- retention_profile: "high" (padrão editorial: abre com pista musical, sem INTRO/pergunta narrada, timer nos 3 s finais da pista) ou "classic" (legado: INTRO, fala da pergunta, pista, timer separado). O script mantém compatibilidade com planos que não possuam o campo, interpretados como classic.
- intro e question_voice apenas no clássico; outro e answer_voice são texto efetivamente a gravar, PT-BR. Se segundos não informados, script estima a 145 palavras/minuto, com folga. Resposta reserva 0.25 s no começo para SFX, depois entra fala. Encerramento pede seguir e encaminhar desafio.
- music: cada pergunta tem sua própria gravação/recorte, mesmo se faixa se repetir. Usar source_start em segundos do arquivo musical somente se verificado na gravação correta, junto a file (identificador/nome do arquivo real), version, source_status VERIFIED e section. Fim calculado como início + segundos de pista. Sem gravação, usar null e A CONFIRMAR, descrever âncora auditiva de início/fim, nunca inventar timestamps de origem. Posições de origem são diferentes dos tempos cumulativos do vídeo.
- music.youtube_url: URL canônica do vídeo oficial verificado da gravação (`https://www.youtube.com/watch?v=VIDEO_ID`) ou null se não localizado/verificado. Repetir a mesma URL para uma gravação repetida; o gerador valida o formato, não a oficialidade. O roteiro e o mapa de áudios exibem o link ou o status explícito de indisponibilidade.
- question_seconds, music.seconds, answer_seconds: duração positiva; música sugerida 4–7 s, revelação 2.5–4 s. Ajustar voz e duração ao texto real. Timer sempre 3 s, repartido em três estados de tela de um segundo. No high, question_start=music_start, timer_start=reveal_start-3, a pista dura até reveal_start (mínimo 3 s). Não acrescentar janela separada. No classic o timer começa depois da música. Efeito de acerto começa no frame da revelação.
- Gerador agenda pergunta neutra a todo bloco de pista (e fala da pergunta, no clássico), preserva alternativas neutras durante timer e revela correta somente depois. O Studio renderiza estados visuais em HTML, sem PNGs. Não mostrar nome/artista da música no card neutro se estragar desafio. Música não é materializada; kit referencia trecho a inserir.
- Para duração real depois de gravar voz e obter áudio, atualizar segundos de fala e recortes; gerar cronograma novamente antes de editar. Não acelerar voz sem autorização.

Executar com Python 3 (sem Pillow):

    python3 /caminho/da/skill/scripts/build_quiz_kit.py quiz.json --out-dir ./quiz_saida

Script exige diretório de saída novo/vazio para evitar misturar arquivos de projetos anteriores.

JSON de timeline usa tempos absolutos em segundos, inclui eventos que podem se sobrepor (estado visual e áudio, por exemplo) e campos de recorte referentes ao arquivo musical original. Quiz_Narracao_Timestamps.txt tem apenas falas com tempos cumulativos, não linhas de música. Quiz_Narracao_Limpa.txt contém as mesmas falas sem tempos, uma por parágrafo e sem cabeçalho ou qualquer metadado. TXT detalhado descreve execução de cada fase, inclusive onde pista começa/termina no vídeo e tempo de origem quando conhecido. WAVs são efeitos originais sintetizados localmente, sem áudio de terceiros.


## Identificação para o Studio

O gerador atribui automaticamente M01, M02 etc. por gravação distinta (artista, título e versão), preservando o mesmo código ao repetir uma música. Cada evento music inclui `track_id` e `expected_file`, e cada evento de narração indica NARRACAO e o ID da fala. O JSON inclui `music_tracks` e o ZIP inclui `Quiz_Mapa_Audios.txt`. `expected_file` é só um nome sugerido sem extensão: não substitui `file` nem confirma timestamps. O Studio usa esses IDs, a transcrição e o roteiro para montar os recortes com GPT; solicitar revisão de recortes provisórios.

Os eventos visuais preservam type image, com file null, render_mode html e visual_state (question, countdown, answer, outro; intro apenas no clássico). Não criar nem referenciar PNGs de montagem; a informação da pergunta, alternativas e gabarito em questions permite ao Studio gerar seus cards.

No high, o evento image question cobre toda a pista; os três countdown sobrepõem seus últimos três segundos. O Studio usa uma única fase music com timer_over_music=3, recalculado sobre os recortes reais, e nunca duplica a pista ou o timer em segmentos separados.
