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


def settings(project):
    return {"renderer": project.get("quiz_renderer", "motion"),
            "theme": project.get("quiz_theme", "rock"),
            "captions": project.get("quiz_captions", True),
            "karaoke": project.get("quiz_karaoke", True)}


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
        entry={k: row[k] for k in ("id","kind","question","timer","start","end","frames","text","cut_length") if k in row}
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
            "theme":visual["theme"],"captions":visual["captions"],"karaoke":visual["karaoke"],
            "caption_summary":modes,"questions":questions,"images":images,"rows":result}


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


def render_html(scratch, model, progress):
    """Render each frame independently in Chromium and pipe JPEGs to FFmpeg."""
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError as exc:
        raise ValueError("Instale o renderizador: pip install -r requirements.txt; python -m playwright install chromium. Ou escolha Cards clássicos.") from exc
    count = round(model["duration"] * quiz.FPS)
    command = [video.get_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
               "-f", "image2pipe", "-framerate", str(quiz.FPS), "-vcodec", "mjpeg", "-i", "pipe:0",
               "-an", "-vf", "setsar=1,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "19", "-threads", "2", "-bf", "0", "-f", "h264", "cards.h264"]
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
                page.evaluate("async model => { window.motion = await QuizMotion.mount(document.getElementById('stage'), model); }", model)
                with (scratch / "encoder.log").open("wb") as log:
                    proc = subprocess.Popen(command, cwd=scratch, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
                    try:
                        for frame in range(count):
                            if frame % quiz.FPS == 0:
                                progress(f"Animando quiz HTML: {frame}/{count} quadros · {frame/count:.0%}")
                            page.evaluate("f => window.motion.seek(f)", frame)
                            proc.stdin.write(page.screenshot(type="jpeg", quality=92))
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
