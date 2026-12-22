# Além da Letra Studio

**English** | [Português (Brasil)](README_PT.md)

A local production studio for music commentary and short-form vertical videos. Generate or convert narration with HeyGen, assemble a video from a script and audio files, customize the visuals and subtitles, and export a ready-to-review MP4.

The application runs on your own computer, with an Electron desktop or browser interface and a Python backend. The interface is currently in Portuguese.

## Samples and comparisons (4.1)
Select **Montar vídeo → Samples e comparações**. Import `Sample_Projeto.json` from the sample skill kit (extract the ZIP first), upload the hit A, source B, narration and optional background video, then confirm GPT planning. The same reviewable timeline, isolated segment audio, source repositioning, trims and HTML/MP4 renderer are reused. The A/B artwork reveals B when its first music-only segment plays and highlights the actual active track. The engine does not identify instrumental samples acoustically from text; verify provisional cuts manually.

## Features

- **Narration:** text-to-speech with HeyGen, including compatible cloned voices, and speech-to-speech conversion from a recording or uploaded audio file. Export WAV or MP3.
- **File cleanup:** delete old narration audio and script from the narration history without affecting existing video projects. In Ready videos, **Excluir MP4** removes the rendered file and keeps the editable project, cover, description and hashtags; **Retirar de vídeos prontos** only removes the list entry. Published social posts and API usage records are unaffected.
- **Automatic video editing:** transcribe the narration and music locally using Whisper, then use OpenAI's API to plan the timeline based on the script and audio timestamps.
- **Manual editing:** assemble and adjust a timeline without calling an AI API.
- **Audio mixing:** keep background music quiet during narration, make smooth volume transitions, and connect musical excerpts with continuous background playback.
- **Subtitles:** edit a single timestamped caption list, import/export TXT or JSON, and export a separate SRT file.
- **Visuals:** use an overall image or video background, or assign an individual image to each narration/music segment, with smooth crossfades and subtle zoom.
- **Cinematic HTML engine (music explanations):** choose the HTML engine in step 2 (Images and transitions), select a theme, adjust dimming, blur and audio visualization, and choose word-level subtitle styles in step 3. Step 4 exposes independent narration/music volumes, and step 5 prepares a synchronized 360 × 640 preview with the actual mix and HTML layers before exporting the 1080 × 1920 MP4. Existing projects retain the classic engine until changed. Music-video cuts, per-segment audio preview, framing, image overrides and manual trims use the existing timeline. Rendering is local (Chromium + FFmpeg), without additional GPT requests. Preparing the preview can take time, and the final render reports its actual HTML frames.
- **Local export:** render vertical 1080 × 1920 MP4 videos at 30 fps with H.264 video and AAC audio using FFmpeg.
- **Usage dashboard:** local API usage records and optional official organization costs and HeyGen account balance.
- **Project history:** reopen saved narration jobs and video projects and render again without regenerating the audio or timeline.

## Studio Mobile (4.0) — one desktop and mobile workspace

The Windows installer remains the main application. The phone installs a PWA served by the same computer; no separate hosting or cloud storage is required. The same local backend, projects, media, Kanban, HeyGen narration, music explanation/quiz editors, HTML engines, FFmpeg and Whisper are reused.

1. In the Windows app, open **Conexões → Acesso mobile**. Mobile access is off by default.
2. Install [Tailscale](https://tailscale.com/download) on Windows and your phone, sign in to the same private tailnet, and restrict access to your devices. Do not use Funnel or public port forwarding.
3. Check `tailscale serve status` before configuring Serve. If its default HTTPS port is available, run `tailscale serve --bg http://127.0.0.1:8768` in PowerShell and authorize HTTPS certificates if prompted. Do not overwrite other existing Serve services. See [Tailscale Serve documentation](https://tailscale.com/docs/features/tailscale-serve).
4. Copy the HTTPS .ts.net address shown by Serve into the Studio settings, enable access and generate a pairing code. The QR/manual code is single use and expires in five minutes.
5. Open the HTTPS address on your phone. On iOS, use Safari's Share → Add to Home Screen → Open as Web App, then enter the code in the installed PWA (a separate pairing from Safari may be necessary). Android supports installation through the browser.
6. Revoke devices on the PC or disconnect on mobile at any time. Disabling mobile revokes every session. Paired sessions expire after 30 days.

Keep the PC powered on, awake, and connected to Tailscale. Optional Windows tray mode keeps the backend running after closing the window; start-at-login is available in the installed app. Use the tray's Exit action to really stop the server.

**Mobile UI:** bottom navigation, both editing wizards, manual segment cuts, audio previews, cinematic/quiz previews, byte-based upload progress, job activity, real rendering progress where the engine reports it, ready-video download and optional file sharing (up to 100 MB in memory). Saving timeline/quiz edits checks the project revision; unsaved drafts remain in the current window. Once a job is accepted, it runs locally even if the phone disconnects. Interrupted uploads must be checked before retrying; active render cancellation, resumable chunk uploads and background push are not included in this initial version.

**Security:** Electron keeps its original ephemeral loopback port and secret session header. A distinct loopback-only port (8768) shares the *same* FastAPI instance, workers and disk storage. The private Serve proxy provides HTTPS and a verified Tailscale identity; paired cookies are Secure, HttpOnly, identity-bound and revocable. Only token hashes are stored locally. Remote sessions cannot access desktop administration or IPC. The service worker caches only a generic offline page. A conflict on port 8768 does not prevent the desktop from running. Browser-only source installations retain their existing local mode.

## Installation (Windows)

### Desktop app (Windows x64)

Download the tested `Alem-da-Letra-Studio-Setup-v4.0.1.exe` from [GitHub Releases](https://github.com/EdTonatto/alem-da-letra/releases) when the Windows workflow has completed successfully. Electron starts the bundled Python backend automatically. Python, Whisper libraries, FFmpeg/FFprobe, Deno and yt-dlp are bundled; the Whisper model downloads on first use. No manual BAT scripts are needed in the desktop edition.

Configure keys under **Conexões**; they are encrypted with Windows secure storage. For existing ZIP installations, close the old Studio, then choose **Importar Studio anterior** and select its folder. The desktop library must be empty. A copy of the data is imported and originals remain intact. Use **Abrir pasta de dados** to back up data. Updates are offered from GitHub Releases and require confirmation. The installer is unsigned; check the published SHA-256.

### Source/browser installation (optional)


### Requirements

- Windows and [Python 3.11 or 3.12 (64-bit)](https://www.python.org/downloads/windows/), with the Python launcher and PATH enabled.
- Internet access for installing dependencies, downloading the Whisper model, and making API requests when needed.
- FFmpeg with H.264 and subtitle support. The installer provides an FFmpeg binary through `imageio-ffmpeg`; a compatible system installation can also be used.

A dedicated GPU is not required. Transcription and rendering may take longer on slower computers.

### Setup

1. Clone this repository or download and extract its ZIP from GitHub.

   ```bash
   git clone https://github.com/EdTonatto/alem-da-letra.git
   cd alem-da-letra
   ```

2. Run `instalar.bat` to create the Python virtual environment and install the core dependencies.
3. Configure the features you intend to use:

   | Feature | Setup |
   | --- | --- |
   | HeyGen narration and voice conversion | Run `configurar.bat` and enter your [HeyGen API key](https://platform.heygen.com/). |
   | Automatic video timeline | Run `instalar_transcricao.bat`, then `configurar_openai.bat` with your [OpenAI API key](https://platform.openai.com/api-keys). |
   | Manual video editing with existing audio | No API key or Whisper installation is required. |

4. Run `iniciar.bat`. The Studio opens at [http://127.0.0.1:8767](http://127.0.0.1:8767). Keep the terminal open while using it.

The configuration scripts save credentials in a local `.env` file. See [`.env.example`](.env.example) for the available settings. The OpenAI model must support Structured Outputs and be available in your API account. The first automatic transcription downloads the configured Whisper model.

## How to use

### Musical quiz videos

In **Montar vídeo → Quiz musical**, import `Quiz_Alem_da_Letra_Kit.zip` generated by the Além da Letra Quiz skill. Import the ZIP or `Quiz_Timeline.json` directly. PNGs are optional for animated HTML quizzes; JSON-only projects synthesize original default tick and success effects. Select the real narration and music files; they are imported automatically with per-file feedback; videos imported in this audio step are used as audio sources only. Assign source roles (narration or M01/M02/etc.) or let the planner infer them from filenames and transcriptions. Click **Gerar montagem automática com GPT** to transcribe locally with Whisper and request a structured source-cut plan using your configured OpenAI model. The imported detailed script and optional additional instructions guide the plan. Review matched, provisional and unresolved cuts, edit them manually if needed, and render only after every cut has a valid source. The same audio can be reused. Use named separate narration files (INTRO, Q01_PERGUNTA, Q01_RESPOSTA, OUTRO, etc.) to match automatically, or request local Whisper alignment suggestions for one continuous narration. Verify suggested cuts, especially unverified music passages; the model cannot reliably identify an instrumental section from text alone. Adjust minimum on-screen time for voice cards, gains and optional countdown ticks. The countdown always lasts exactly three seconds, followed by the highlighted answer, success sound and narration after 0.25 s. Render locally to a 1080×1920 MP4, save the project and mark it ready for publication with a shared category tag. GPT planning requires explicit confirmation and consumes API credits; manual editing and rendering do not. Usage is recorded in the Usage tab. Limits: 30 questions and 15 minutes per quiz; 12 minutes per input audio.

**Quiz timeline (4.0.1):** import HTML-state kits without any PNGs. Click a colored segment to jump to its controls and audition the linked source cut. Adjust source start, cut duration and minimum reading time; subsequent output times update automatically. Countdown and answer order are preserved.

**Animated HTML quiz engine (3.7):** the Visual step defaults to HTML animation. Choose Rock/Emo, Neon/Arcade or Minimalist; upload a global background, per-question backgrounds and optional answer artwork. Choices enter sequentially; the countdown, waveform (driven by music amplitude), reveal, progress and final score ranking are frame-based. Enable narration text and word-by-word karaoke. Whisper timestamps from GPT planning are reused; manually assigned narration can be synchronized using the local Whisper button. Unmatched words use approximate timings, indicated in the preview. Outfit and Barlow Condensed fonts are bundled under their OFL licenses. Generate the preview after assigning all cuts; its audio is the same sample-aligned mix as the final export. Save visual settings with the cuts. The older Cards engine remains available for ZIP kits with all original PNGs.

**Video background (3.7.2):** in Visual do quiz → Vídeo de fundo, import an MP4, MOV, M4V, MKV or WebM (up to 300 MB and 12 minutes). It is normalized locally without sound and plays continuously behind the animation. Adjust dimming, blur, framing, position, source start and looping (or freeze on the final frame), and optionally brighten the clip during the music clue. Save along with the cuts and generate the preview. The enabled clip replaces static backgrounds, but answer artwork remains available. This feature uses the HTML animation engine and requires no GPT calls.

The HTML engine uses Playwright/Chromium and FFmpeg locally (no new GPT call). Windows installer builds bundle the Chromium headless shell. Existing Python installations: run `.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.venv\Scripts\python.exe -m playwright install chromium --only-shell`. Alternatively set `STUDIO_CHROMIUM` to an installed Chrome/Chromium/Edge executable. Render time depends on the CPU and clip length. Run `STUDIO_TEST_HTML=1` with the quiz motion test to execute the real browser smoke test.


### Video ideas (Kanban)

Open **Ideias de vídeos** to plan future content. Create, rename and reorder columns, add ideas with titles and notes, search, drag cards between columns or change their column in the editor. Use the arrow buttons to reorder cards; empty a column before deleting it. Create, rename or delete video tags in the board, assign one to any idea, and filter ideas by tag. The same tags are available in the final review step and in Ready videos. Removing a tag uncategorizes its items without deleting them. Changes are saved locally in `data/kanban.sqlite3` and project metadata, without paid API calls or credits.


### 1. Create a narration

Open **Gerar narração** and choose a workflow:

- **Text-to-speech:** paste your script, choose a compatible HeyGen voice, adjust the available voice settings, and generate.
- **Speech-to-speech:** upload or record audio, select an eligible instant voice clone, and convert the recording. Professional clones are not supported in this mode.

Review the result and download WAV/MP3, or reuse it in the video editor with **Usar no vídeo**. You can also supply narration created outside the Studio.

### Media library (optional downloads)

Open **Biblioteca de mídia** to obtain a single authorized YouTube video as **MP4** (up to 480p, 720p or 1080p depending on availability) or **MP3** (192 kbps). Download only when expressly allowed by YouTube and the applicable rights holders. No playlists, livestreams, login cookies, or access circumvention; limit 12 minutes and 300 MB per file. One download at a time, with progress, cancellation and local history.

On Windows, run `instalar_downloads.bat` after installing the Studio. If dependencies are missing, install the full FFmpeg/FFprobe and Deno via `winget install --id Gyan.FFmpeg -e` and `winget install --id DenoLand.Deno -e`. Close and reopen the terminal and Studio. The setup script installs/updates yt-dlp and its default extras in the local virtual environment. The downloader may stop working when the source platform changes; rerun the setup script for updates. Availability is not guaranteed. No API credits are used.

Choose **Usar no vídeo** to reuse a completed file as track A without uploading it again. The project receives its own copy, so removing the download does not break existing projects. Downloads are stored locally in `data/media/`.

### 2. Prepare the video

Open **Montar vídeo** and enter the song title, artist, and script. Upload the music and narration files, or select a previously generated narration. Optionally upload an overall image or video background.

Choose automatic analysis for an AI-assisted timeline, or manual editing to define the cuts yourself. With automatic analysis, confirm the API request and wait for the local transcription and OpenAI planning to finish.

#### Use a music video as the synchronized background

In the **Arquivos** creation step, select an audio file or a local music video (MP4, MOV, WebM, MKV, M4V; up to 300 MB and 12 minutes of audio) as any music track A–D. Enable **Usar os videoclipes como fundo sincronizado** (enabled by default when a video is selected). FFmpeg extracts the audio locally, Whisper transcribes it for automatic planning, and the Studio retains the original video, and crops the picture to 9:16. GPT receives only the script, timestamps, transcription and video availability; it does not inspect frames. The EDL's music source times drive the visuals, including the continuous music bed under narration. At an audio source crossfade, the picture cuts to the dominant source at the midpoint. The montage preserves absolute output timestamps across decoder/filter changes. Each scene and final MP4 are checked for missing frames and audio/video duration mismatch; an excerpt that crosses the end of a video stream is rejected instead of freezing the last image. Re-render existing projects locally to apply the fix. Per-segment still images take priority, followed by the uploaded overall still image, which always overrides every music video. If no still is supplied, the selected track’s video is used when enabled; audio-only tracks use the overall video background or a dark screen. The priority selector only affects overall video backgrounds. You can change the option in **Imagens** and save or render again without calling GPT.

#### Comparing multiple songs

Upload the main song as **Música A**, and optionally up to three additional files (B–D). The UI shows the mapping between track letters and file names. Each track is transcribed independently. In the detailed script, specify which track to play and source timestamps, for example:

```text
M01 — MUSIC ONLY
Track A, source 00:30–00:36.

M02 — MUSIC ONLY
Track B, source 00:15–00:21.
```

For exact output windows, use numbered rows such as `M01 | SOMENTE MÚSICA A | 00:00–00:06` and `M02 | SOMENTE MÚSICA B | 00:06–00:12` in the optional final timeline section. The EDL uses `music_track` (A–D) to select the song for both music-only cuts and narration backing. Lyrics, translations and source positions are track-specific. Review the cuts using the track selector or click a timeline block to listen to that source. Changes between tracks use short fades without changing the requested times. Only one song plays at once; simultaneous mashups are not supported. Additional transcriptions may increase local processing time and API input tokens, but planning remains one GPT request.

#### Script format

Select **Roteiro detalhado · direção livre (GPT)** to paste a complete director's script instead of preparing the subtitle list yourself. Include narration, song excerpts and translations, desired order, audio source positions, target duration and editing directions. For example:

```text
N01 — NARRATION
Speech: Imagine hearing a song for the first time.
Direction: keep the background music at 2.5%; use image N01.

M01 — MUSIC ONLY
Source in the song: 00:40–00:47.
Lyrics: (provide the corresponding lines).
Caption in Portuguese; no narration.
```

The same planning API request interprets the document, aligns the actual audio and generates the editable subtitles. Directions and labels are not captions. Source and output timestamps are separate. To enforce exact final-video times locally, include a single `[TIMELINE FINAL]` / `[/TIMELINE FINAL]` section containing the cumulative timestamp list or numbered N/M windows below. Otherwise, the GPT interprets the requested timing; review its result. Visual directions and unsupported effects are recorded in the timeline notes for manual review; images and global effects still use the existing controls.

For a comparison, label the files A–D in upload order and use explicit numbered windows, for example:

```text
[TIMELINE FINAL]
N01 | NARRAÇÃO A | 00:00–00:06 | volume=2.5%
M01 | SOMENTE MÚSICA B | 00:06–00:11 | origem=00:30–00:35 | volume=100%
N02 | NARRAÇÃO B | 00:11–00:18 | volume=2.5%
[/TIMELINE FINAL]
```

The track suffix on narration selects its backing track. Optional `origem=` locks the source cut (in the narration file for N, in the selected music file for M); the musical source duration must equal its output window. Optional `volume=` locks the music gain, not the voice gain, with configured fades still applied. Omit source coordinates when unknown and describe the desired excerpt separately. The local validator rejects disagreements rather than silently changing these fields.

Alternatively, select **Legendas com timestamps / blocos N e M** for the original format.


Use cumulative timestamps in seconds, followed by text. Mark exclusively musical passages with `[MUSIC]`, `[MUSICA]`, or `[MÚSICA]`.

```text
0 | 1.8 | What if change is not the problem?
2.1 | 4.5 | What if resisting it is?
4.5 | 8 | [MUSIC] Insert the lyrics for the selected excerpt here.
8 | 11 | Continue the narration.
```

The first two lines belong to a single narration segment, including the pause from 1.8 to 2.1 seconds. The music-only interval begins at 4.5 seconds. Consecutive marked music lines belong to the same musical segment, and the tags do not appear in the exported subtitles.

For bilingual music captions, the editable list also accepts `5 | 8 | [MÚSICA] Original line || Portuguese translation`. The GPT planner requests the original lyrics plus Brazilian Portuguese for sung intervals, and a single caption for narration. The renderer centers both lyric lines horizontally, with the smaller translation underneath; SRT includes both lines at the same timestamps. If the planner omits a musical cut, available timestamped Whisper words may be used as provisional lyrics (check the timeline notes and add the translation). If the audio does not provide a reliable reference, the interval remains flagged for review. No extra API request is made.

The script specifies the intended video times; the songs and narration must be matched against their actual source audio. Review the resulting synchronization before exporting. Instrumental passages can have empty captions.

### 3. Review and customize

- Check the colored timeline and listen to the original audio. The fixed timing mode respects the script's explicit windows; adaptive timing is available for scripts without timestamps.
- Edit the captions directly or use the advanced JSON editor to change source cuts and output times.
- Choose images under **Imagens por trecho**. PNG, JPEG and WebP are supported, up to 20 MB per image. Unassigned segments use the overall background.
- Adjust image transition duration, zoom strength, background music volume and audio fades.
- Select continuous or manual background music alignment. Continuous mode connects adjacent excerpts by source position and blends unavoidable jumps under narration; it does not perform beat detection.

Pauses in timestamped narration remain within the same segment, with the same image and quiet background music. If the voice is shorter than its window, the remaining pause is preserved. Review uncertain lyrics, cuts and captions rather than assuming the automatic plan is exact.

Saved video projects are now in the **Projetos salvos** tab under **Montar vídeo**. Open a saved project to return to the editor. The left-hand creation wizard has four steps (project, script, files, and review/assembly); advancing checks required fields and keeps selected files in place. The right-hand editor has five steps: timeline and cuts, images, subtitles, audio, and rendering. Use **Voltar / Avançar** or select a step directly; changes remain in the current draft until saved. **Salvar edição** is available at every step.

In the captions step, select a narration animation (classic, karaoke, outline highlight, pop, or word-by-word), font, size, position, highlight color and words per group. Word timing comes from the local Whisper narration transcript and is mapped through actual cuts and speed changes. Unmatched words use available timings and bounded estimates; animation remains enabled, with a review warning. The sung original can follow the narration effect or use its own animation, with the Portuguese translation remaining white underneath. Every song uses its own local word timestamps; SRT exports stay phrase-based. Centered narration moves below the title during the intro. Manual projects may transcribe missing audio timing locally at render time; no GPT call is needed.

#### Trim or remove a timeline segment

Click a colored segment in the validated timeline to select it and listen to its source. In the segment editor, enter the relative seconds to keep (**Manter a partir de / Manter até**) and click **Aplicar corte**, or click **Remover trecho** to delete the entire cut. Selecting a musical fill after a short voice segment lets you remove only that fill. Remaining output times and subtitle timestamps are recalculated, and retained images are repositioned when saving.

Use **Desfazer** before saving to undo visual edits. **Salvar edição** commits the draft; this intentionally releases fixed script timing while retaining the original script and the audio source files. Review captions that are cut through at the edges. Render again locally without another GPT request.

### 4. Export the video

Save the timeline and click **Renderizar MP4**. FFmpeg assembles the audio, images or background video, transitions and subtitles locally. Download the MP4 and SRT files once the render completes.

Changes to visuals, mixing or an already validated timeline can be rendered again without making additional HeyGen or OpenAI requests.

## Usage

Open **Usage** in the sidebar to review the last 7, 30 or 90 days (UTC).

- **OpenAI:** local timeline-planning calls and tokens. For official organization-wide completions usage and API costs, optionally create an [admin API key](https://platform.openai.com/settings/organization/admin-keys), run `configurar_usage.bat` and restart the Studio. An ordinary project key cannot retrieve these totals. This is not the ChatGPT subscription allowance or a prepaid balance; see the [OpenAI usage dashboard](https://platform.openai.com/usage).
- **HeyGen:** the current wallet balance or available credits/spend (depending on the account billing type) from the account API, using the existing HeyGen key. Local narration records also show completed TTS/STS jobs and recorded duration. The current account balance is independent of the selected period.

These are read-only queries. Local records are not billing records: deleted jobs, unsuccessful calls and older overwritten usage may be missing. Keep the optional admin key private; it has organization-level permissions and is stored only on the local backend, not sent to the browser. See the provider dashboards for authoritative billing.

## Data, privacy and costs

- Projects and generated audio are stored in `data/`. Back up this directory to preserve your work.
- HeyGen voice generation and OpenAI timeline planning require separate API credentials and may incur provider charges. A ChatGPT subscription does not include OpenAI API usage.
- Local transcription and FFmpeg rendering do not consume API credits. Automatic planning sends the script and timestamped transcriptions to OpenAI; the source video/audio files are not uploaded to OpenAI for that planning step.
- Speech generation and speech-to-speech conversion send the necessary input to HeyGen. Only use voices and audio you are authorized to use.
- The server is bound to localhost and is intended for single-user local use. Do not expose it directly to the internet or commit your `.env` file.

## Troubleshooting

- **Missing API key or voice:** run the appropriate configuration script, restart the Studio, and check that your HeyGen voice belongs to the key's workspace.
- **Whisper fails to initialize:** run `instalar_transcricao.bat` again, or use `verificar_whisper.bat` to check the installed model.
- **Failed timeline:** inspect the diagnostic message, correct the rejected plan if available, or resume preparation using saved audio and transcriptions. A new paid request requires confirmation.
- **FFmpeg or subtitle filter error:** install a full FFmpeg build, make it available on PATH, and restart the Studio.
- **Provider rate limit or network error:** check account usage before retrying; a failed connection does not necessarily mean a request was not billed.

## Development

The backend uses Python, FastAPI, Uvicorn, Faster-Whisper and FFmpeg. The frontend is built with HTML, CSS and JavaScript.

With the virtual environment activated:

```bash
python -m pip install -r requirements.txt
python -m pip install -r requirements-transcricao.txt
python run.py
```

Run the local test suite:

```bash
python -m unittest discover -s tests -v
node --test tests/test_captions.js
```

Some tests require FFmpeg, and the JavaScript tests require Node.js. The tests simulate external API requests and do not consume provider credits.


## Social publishing (optional)

In **Ready videos / Vídeos prontos**, save the description and hashtags, select YouTube Shorts, Instagram Reels and/or TikTok, confirm that you have the necessary rights, and choose **Publish now / send draft**. No scheduling or GPT/HeyGen request is involved. YouTube uploads use the selected visibility and audience designation; Instagram posts a Reel; TikTok receives an inbox draft that you must finish inside TikTok. The saved cover remains available as a separate download (this integration does not upload custom covers). YouTube/Instagram processing and copyright checks remain the platforms' responsibility.

### Configure platform credentials

Use **Conexões → Credenciais de publicação nas redes** in the installed Electron app (encrypted Windows credential storage), then save and restart. In the browser-only edition, use the corresponding variables in your local `.env` (never commit it). A configuration badge means that the required fields are present, not that a provider has verified the credentials.

- **YouTube:** enable the [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com), configure OAuth consent and an OAuth client, then authorize your own channel for `https://www.googleapis.com/auth/youtube.upload`. A temporary user access token works with `YOUTUBE_ACCESS_TOKEN`. For automatic token refresh, configure `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, and `YOUTUBE_REFRESH_TOKEN` together (these take precedence over the temporary token). For example, use your own web OAuth client with `https://developers.google.com/oauthplayground` as an authorized redirect URI, select your own credentials in the [OAuth Playground](https://developers.google.com/oauthplayground/), authorize the scope and exchange the authorization code. Google consent and verification requirements apply. See [upload documentation](https://developers.google.com/youtube/data/v3/docs/videos/insert).
- **Instagram:** create a [Meta developer app](https://developers.facebook.com/apps/) using **Facebook Login for Business** with a professional Instagram account (Creator or Business) linked to a Facebook Page. Obtain the Instagram professional account's numeric ID and an authorized token with the relevant publishing permissions (including `instagram_basic`, `instagram_content_publish`, and Page permissions as required). Set `INSTAGRAM_USER_ID` and `INSTAGRAM_ACCESS_TOKEN`. The local video is uploaded via the resumable Instagram Graph API; no public hosting is required in this mode. See [content publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/). The Graph API version defaults to v26.0 and can be set with `INSTAGRAM_GRAPH_VERSION` in the environment.
- **TikTok:** register an app in [TikTok for Developers](https://developers.tiktok.com/), enable Content Posting API and obtain approval for `video.upload`. Authorize your creator account and set `TIKTOK_ACCESS_TOKEN` to the resulting user access token. This integration uses the [draft upload flow](https://developers.tiktok.com/docs/en/content-posting-api-get-started-upload-content), never Direct Post. Your app and account must meet TikTok's requirements; approval is not guaranteed.

Credential acquisition and account authorization occur in each provider's developer tools, not inside Studio. Replace expired Instagram/TikTok tokens in Connections; no automatic refresh for these providers is included. Do not enter account passwords. The source/desktop build does not ship any provider credentials.

Keep Studio open until transfers complete. Uploads use a frozen local copy of the approved MP4, and each platform's result is stored independently. A transport interruption is marked as uncertain, rather than silently retrying and potentially creating duplicate videos. Use **Consultar TikTok** to check its draft status. Check YouTube Studio or Instagram for further processing, moderation, and claims; a successful upload is not a guarantee of public availability.
