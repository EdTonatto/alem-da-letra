# Ranking / Compilado — Studio 4.2.0

Use a skill Além da Letra Ranking para produzir um ZIP com Ranking_Projeto.json ou o JSON avulso. Abra Montar vídeo > Ranking / Compilado > Importar kit. Escolha áudio ou clipe com som por faixa, capa do álbum e, opcionalmente, videoclipe e imagem alternativa. O offset de áudio e clipe são independentes; se usar áudio do clipe, informe o mesmo início. Valores nulos do kit são recortes ainda a confirmar, não números estimados. Ajuste a duração, ouça/veja o recorte e salve. Renderize e marque o MP4 como pronto para publicar. Arquivos reais são fornecidos localmente; não são baixados de links.
 
O Canvas preserva 9:16, disco com capa circular, órbitas, partículas, paleta por faixa, subida de 0,5s a partir de 0,28s, quadro 16:9 e progressos. O clipe é decodificado pelo FFmpeg em quadros sincronizados; se não houver clipe, usa imagem, capa ou arte procedural. O espectro deriva de FFT do áudio selecionado. O MP4 usa 1080×1920, 24 fps, H.264 + AAC, e o renderer Chromium/Playwright já usado no Studio. Não há narração automática nem escolha GPT dos offsets nesta primeira versão; o roteiro orienta os recortes e os controles permitem ajustar. A intro e o encerramento são visuais, sem locução.
 
Testes: python -m unittest discover -s tests -p "test_ranking.py" -v
