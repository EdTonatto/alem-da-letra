# Contrato Ranking_Projeto.json v1 (Studio)

Objeto JSON UTF-8, sem Markdown, exemplo mínimo:
```json
{
  "format": "alem-da-letra-ranking", "version": 1,
  "title": "Top 3 Lady Gaga", "subtitle": "LADY GAGA / 2008–2009",
  "ranking_basis": "editorial", "intro_seconds": 1.2, "outro_seconds": 2,
  "cta": "Qual música faltou?",
  "tracks": [
    {"rank": 3, "track_id": "M01", "title": "Just Dance", "artist": "Lady Gaga feat. Colby O’Donis", "year": 2008, "album": "The Fame", "duration": 6, "anchor": "Refrão principal; localizar na gravação real", "source_start": null, "clip_start": null, "youtube_url": null, "has_music_video": null, "colors": ["#FF4FBA", "#5337F7", "#C8F8FF"]},
    {"rank": 2, "track_id": "M02", "title": "Poker Face", "artist": "Lady Gaga", "year": 2008, "album": "The Fame", "duration": 6, "anchor": "Gancho do refrão", "source_start": null, "clip_start": null, "youtube_url": null, "has_music_video": null, "colors": ["#73E6FF", "#6649BB", "#F8EDFF"]},
    {"rank": 1, "track_id": "M03", "title": "Bad Romance", "artist": "Lady Gaga", "year": 2009, "album": "The Fame Monster", "duration": 8, "anchor": "Refrão principal", "source_start": null, "clip_start": null, "youtube_url": null, "has_music_video": null, "colors": ["#FF406C", "#921E52", "#FFE4E8"]}
  ]
}
```
Exemplo de estrutura apenas; pesquisar links oficiais na produção real. 1–30 faixas; ranks N..1, IDs M01..MNN, duração 3–20 s; intro 0–3 s, outro 0–5 s; total máximo 720 s. `source_start` e `clip_start` são offsets independentes na mídia, nunca timestamps do vídeo final. Null = pendente no editor. O Studio aceita JSON ou ZIP com Ranking_Projeto.json na raiz. Não incluir mídia comercial no ZIP. Arquivos locais sugeridos: M01.mp3, M01-cover.jpg, M01-clip.mp4, M01-poster.jpg. Se o vídeo contém a própria gravação e não houver MP3, pode servir como fonte de áudio: ajuste ambos offsets para a mesma posição. Capa/clipe são opcionais; se falta clipe, usar imagem alternativa, depois capa e finalmente arte procedural.
