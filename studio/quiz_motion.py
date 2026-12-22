"""Shared, frame-driven HTML quiz renderer. All audio cuts remain in quiz.schedule."""
import math
import os
import shutil
import subprocess
from pathlib import Path
from . import video
from . import quiz, quiz_captions

THEMES = {"rock", "arcade", "minimal"}
ROOT = Path(__file__).resolve().parent.parent / "static"
BACKGROUND_FILE = "motion-background.mp4"
BACKGROUND_DEFAULTS = {"enabled":True,"dim":70,"blur":3,"fit":"cover","x":50,"y":50,
                       "offset":0,"loop":True,"dynamic":False}


def background_settings(project):
    return {**BACKGROUND_DEFAULTS, **project.get("quiz_background_options", {})}


def background_asset(directory, project):
    asset=project.get("quiz_background")
    return asset if asset and (directory/BACKGROUND_FILE).is_file() else None


def normalize_background(directory, source, target):
    """Silent CFR H.264, short GOP for seeking, bounded even-sized frames."""
    report=video.ffmpeg([*video.clip_input(source),"-map","0:V:0","-an","-sn","-dn",
        "-vf","setpts=PTS-STARTPTS,fps=30,scale='min(1280,iw)':'min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
        "-frames:v",video.MAX_SECONDS*quiz.FPS+1,"-c:v","libx264","-preset","veryfast","-crf","21",
        "-g","30","-bf","0","-pix_fmt","yuv420p","-threads","2","-movflags","+faststart",
        "-progress","pipe:1",target],directory,timeout=600)
    frames=video.reported_frames(report)
    if not 3<=frames<=video.MAX_SECONDS*quiz.FPS:
        raise ValueError("O vídeo deve ter entre 0,1 e 720 segundos.")
    return {"frames":frames,"duration":frames/quiz.FPS}


def background_manifest(directory, project, url):
    asset=background_asset(directory,project)
    opts=background_settings(project)
    if not asset or not opts["enabled"]:
        return None
    # Quantize once for exact preview/export phase alignment.
    frame=min(asset["frames"]-1,max(0,round(opts["offset"]*quiz.FPS)))
    return {**opts,"offset":frame/quiz.FPS,"duration":asset["duration"],"frames":asset["frames"],
            "src":url(BACKGROUND_FILE)}


def encoder_command(model, source=None):
    common=[video.get_ffmpeg(),"-nostdin","-hide_banner","-loglevel","error","-y"]
    picture=["-f","image2pipe","-framerate",str(quiz.FPS),"-vcodec","png" if source else "mjpeg","-i","pipe:0"]
    output=["-an","-c:v","libx264","-preset","veryfast","-crf","19","-threads","2","-bf","0","-f","h264","cards.h264"]
    if not source:
        return [*common,*picture,"-vf","setsar=1,format=yuv420p",*output]
    bg=model["background"]
    x,y=float(bg["x"])/100,float(bg["y"])/100
    start=round(bg["offset"]*quiz.FPS)
    if bg["fit"]=="contain":
        fit=f"scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1080:1920:(ow-iw)*{x}:(oh-ih)*{y}:black"
    else:
        fit=f"scale=1080:1920:force_original_aspect_ratio=increase:force_divisible_by=2,crop=1080:1920:(iw-ow)*{x}:(ih-oh)*{y}"
    filters=f"trim=start_frame={start},settb=1/30,setpts=N,fps=30,{fit},setsar=1"
    if not bg["loop"]:
        filters+=f",tpad=stop_mode=clone:stop_duration={model['duration']}"
    if bg["blur"]:
        filters+=f",gblur=sigma={float(bg['blur'])}"
    # The same HTML shade, titles, options and captions are rendered as transparent
    # PNGs; FFmpeg supplies the moving video behind them, never its audio.
    graph=f"[0:v]{filters}[bg];[bg][1:v]overlay=shortest=1:format=auto,format=yuv420p[out]"
    return [*common,"-filter_complex_threads","2",*(["-stream_loop","-1"] if bg["loop"] else []),
            "-i",str(Path(source).resolve()),*picture,"-filter_complex",graph,"-map","[out]",
            "-r",str(quiz.FPS),"-fps_mode","cfr","-frames:v",str(round(model["duration"]*quiz.FPS)),*output]



def settings(project):
    return {"renderer": project.get("quiz_renderer", "motion"),
            "retention": any(r.get("timer_over_music") for r in project.get("quiz_phases",[])),
            "theme": project.get("quiz_theme", "rock"),
            "captions": project.get("quiz_captions", True),
            "karaoke": project.get("quiz_karaoke", True),
            "background":background_settings(project)}


def slots(project):
    return ["global", *[f"{kind}-{q['id']}" for q in project["quiz_questions"] for kind in ("background", "cover")]]


def image_name(slot):
    return "motion-" + slot + ".png"


def manifest(directory, project, rows, total, waveforms, url):
    """Only known local asset names become URLs; never execute script from a kit."""
    images = {slot: url(image_name(slot)) for slot in slots(project)
              if (directory / image_name(slot)).is_file()}
    questions = []
    for q in project["quiz_questions"]:
        phases = [r for r in rows if r.get("question") == q["id"]]
        questions.append({"id": q["id"], "question": str(q.get("question") or q.get("prompt") or phases[0].get("text") or "Que música é essa?"),
                          "options": q["options"], "correct_index": q["correct_index"],
                          "difficulty": str(q.get("difficulty") or q.get("level") or ""),
                          "start": phases[0]["start"], "end": phases[-1]["end"]})
    visual=settings(project)
    transcript_cache={}
    result=[]
    modes={"aligned":0,"partial":0,"estimated":0}
    for row in rows:
        entry={k: row[k] for k in ("id","kind","question","timer","start","end","frames","text","cut_length","timer_over_music") if k in row}
        entry["wave"]=waveforms.get(row["id"],[])
        if visual["captions"] and visual["karaoke"] and row["kind"] in {"voice","answer"} and row.get("text"):
            asset=row.get("asset")
            if asset and asset not in transcript_cache:
                transcript_cache[asset]=quiz_captions.read_cache(directory,asset)
            words,mode=quiz_captions.word_timing(row,transcript_cache.get(asset,[]))
            entry.update(caption_words=words,caption_mode=mode)
            if mode in modes:modes[mode]+=1
        result.append(entry)
    return {"title":project["title"],"fps":quiz.FPS,"duration":total,
            "retention":visual["retention"],"theme":visual["theme"],"captions":visual["captions"],"karaoke":visual["karaoke"],
            "caption_summary":modes,"questions":questions,"images":images,"rows":result,
            "background":background_manifest(directory,project,url)}


def browser_options():
    """Use the Playwright browser when packaged; allow existing Chrome/Edge for dev."""
    custom = os.getenv("STUDIO_CHROMIUM")
    if custom:
        if not Path(custom).is_file():
            raise ValueError("STUDIO_CHROMIUM não aponta para um navegador existente.")
        return {"executable_path": custom}
    if os.getenv("PLAYWRIGHT_BROWSERS_PATH"):
        return {}
    for name in ("chromium", "chromium-browser", "google-chrome", "msedge"):
        binary = shutil.which(name)
        if binary:
            return {"executable_path": binary}
    for base in (os.getenv("PROGRAMFILES"), os.getenv("PROGRAMFILES(X86)"), os.getenv("LOCALAPPDATA")):
        if base:
            for relative in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
                candidate = Path(base) / relative
                if candidate.is_file():
                    return {"executable_path": str(candidate)}
    return {}


def render_html(scratch, model, progress, background_source=None):
    """Render frame-driven HTML; use transparent PNGs when compositing a clip."""
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError as exc:
        raise ValueError("Instale o renderizador: pip install -r requirements.txt; python -m playwright install chromium. Ou escolha Cards clássicos.") from exc
    count = round(model["duration"] * quiz.FPS)
    composite=bool(model.get("background"))
    if composite and not background_source:
        raise ValueError("Arquivo de vídeo de fundo indisponível.")
    command=encoder_command(model,background_source if composite else None)
    try:
        with sync_playwright() as pw:
            options = browser_options()
            if os.getenv("STUDIO_CHROMIUM") or os.getenv("PLAYWRIGHT_BROWSERS_PATH"):
                browser = pw.chromium.launch(headless=True, args=["--allow-file-access-from-files"], **options)
            else:
                try:
                    browser = pw.chromium.launch(headless=True, args=["--allow-file-access-from-files"])
                except Error:
                    if not options: raise
                    browser = pw.chromium.launch(headless=True, args=["--allow-file-access-from-files"], **options)
            try:
                page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
                page.goto((ROOT / "quiz-motion-render.html").as_uri())
                if composite:
                    page.add_style_tag(content="html,body{background:transparent!important}")
                page.evaluate("async args => { window.motion = await QuizMotion.mount(document.getElementById('stage'), args.model, {composite:args.composite}); }", {"model":model,"composite":composite})
                with (scratch / "encoder.log").open("wb") as log:
                    proc = subprocess.Popen(command, cwd=scratch, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
                    try:
                        progress("Renderizando a animação HTML…",stage="frames",completed=0,total=count,unit="quadros")
                        for frame in range(count):
                            page.evaluate("f => window.motion.seek(f)", frame)
                            proc.stdin.write(page.screenshot(type="png", omit_background=True) if composite else page.screenshot(type="jpeg", quality=92))
                            completed=frame+1
                            if completed%quiz.FPS==0 or completed==count:
                                progress(f"Animando quiz HTML: {completed}/{count} quadros · {completed/count:.0%}",stage="frames",completed=completed,total=count,unit="quadros")
                        progress("Concluindo a codificação dos quadros…",stage="encode")
                        proc.stdin.close()
                        if proc.wait(timeout=180):
                            raise ValueError("FFmpeg não conseguiu codificar os quadros HTML.")
                    finally:
                        if proc.poll() is None:
                            proc.kill()
                            proc.wait()
                        if not proc.stdin.closed:
                            proc.stdin.close()
            finally:
                browser.close()
    except Error as exc:
        raise ValueError("Não foi possível renderizar no Chromium. Confira a instalação do Playwright/Chromium ou selecione Cards clássicos. " + str(exc)[:300]) from exc
