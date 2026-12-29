"""Server-side HeyGen v3 client. Never send API credentials to the browser/CDN."""
import re
import base64
import wave
import subprocess
import shutil
from pathlib import Path
from urllib.parse import urlparse
import httpx


API = "https://api.heygen.com/v3/models/audio"
FREE = "heygen-voice-1-turbo-free"
MODELS = {FREE, "heygen-voice-1-turbo", "heygen-voice-1"}
STS = "heygen-voice-sts-0"
MAX_STS_SECONDS = 300
MAX_UPLOAD = 100 * 1024 * 1024

class HeyGenError(Exception):
    pass

def error_message(response):
    code = ""
    try:
        code = response.json().get("error", {}).get("code", "")
    except (ValueError, AttributeError):
        pass
    safe_code = code if isinstance(code, str) and re.fullmatch(r"[a-zA-Z0-9_]{1,80}", code) else ""
    messages = {
        401: "Chave API inválida ou expirada. Confira o arquivo .env.",
        403: "Sem permissão para esta operação. Confira o workspace e as permissões da chave.",
        402: "Cota gratuita encerrada ou créditos insuficientes. Nenhum modelo pago foi acionado automaticamente.",
        429: "Limite de requisições ou capacidade do HeyGen atingido. Aguarde antes de tentar novamente.",
        400: "O HeyGen recusou os parâmetros. Confira voz, modelo e roteiro ou áudio.",
        404: "Voz ou recurso não encontrado neste workspace.",
        409: "Voz ou conversão ainda não disponível. Aguarde e confira o uso no HeyGen; não repita automaticamente.",
    }
    msg = messages.get(response.status_code, "Falha no HeyGen. Confira o serviço; não houve nova tentativa automática.")
    return f"{msg} (HTTP {response.status_code}{', ' + safe_code if safe_code else ''})"

class HeyGen:
    def __init__(self, key):
        self.key = key
    def request(self, method, path, **kwargs):
        if not self.key:
            raise HeyGenError("Configure sua chave HeyGen no arquivo .env e reinicie o Studio.")
        headers = {"x-api-key": self.key, **kwargs.pop("headers", {})}
        try:
            with httpx.Client(timeout=httpx.Timeout(300, connect=15), follow_redirects=False) as client:
                r = client.request(method, API + path, headers=headers, **kwargs)
        except httpx.RequestError:
            raise HeyGenError("Falha de conexão ou tempo limite. Se era uma geração, ela pode ter sido processada pelo HeyGen; confira o uso antes de tentar de novo.") from None
        if not 200 <= r.status_code < 300:
            raise HeyGenError(error_message(r))
        try:
            return r.json(), r.headers.get("x-request-id", "")
        except ValueError:
            raise HeyGenError("Resposta inesperada da API.") from None

    def voices(self):
        result = []
        params = {"type": "private", "limit": 100}
        seen = set()
        while True:
            body, _ = self.request("GET", "/voices", params=params)
            if not isinstance(body, dict) or not isinstance(body.get("data"), list):
                raise HeyGenError("A API não retornou uma lista de vozes válida.")
            for voice in body["data"]:
                if isinstance(voice, dict) and voice.get("status") == "ACTIVE" and voice.get("voice_id") and voice.get("mode") in ("instant", "professional"):
                    result.append({k: voice.get(k) for k in ("voice_id", "name", "mode", "language")})
            token = body.get("next_token")
            if not body.get("has_more"):
                break
            if not token or token in seen:
                raise HeyGenError("A paginação das vozes falhou.")
            seen.add(token)
            params["token"] = token
        return result

    def synthesize(self, job, directory, progress):
        payload = {k: job[k] for k in ("voice_id", "text", "model", "language", "speed")}
        for key in ("pitch_shift","pitch_variance"):
            if key in job:
                payload[key]=job[key]
        if job["mode"] == "instant":
            payload["expressiveness_boost"] = job["expressiveness"]
        body, request_id = self.request("POST", "/tts", json=payload)
        return self.finish(body, request_id, directory, progress)

    def synthesize_directed(self, job, directory, progress):
        """Render each phrase once, preserving completed takes and local silence.
        No automatic paid retries; previous request IDs are optional continuity context.
        """
        directory.mkdir(parents=True,exist_ok=True)
        rows=job["voice_direction"]
        ffmpeg=get_ffmpeg()
        ids=[]; contexts=[]; timings=[]; frame=0; rate=44100
        reuse=job.get("reuse_job_id"); regenerate=job.get("regenerate_index")
        old=directory.parent/reuse if reuse else None
        joined=directory/"directed.wav"
        with wave.open(str(joined),"wb") as output:
            output.setparams((1,2,rate,0,"NONE","not compressed"))
            for i,row in enumerate(rows):
                progress(f"Frase {i+1}/{len(rows)} · {row['emotion']}",phrase_count=len(rows),completed_phrases=i,request_ids=ids.copy())
                payload={k:job[k] for k in ("voice_id","model","language")}
                payload.update(text=row["text"],speed=row["speed"],pitch_shift=row["pitch_shift"],pitch_variance=row["pitch_variance"])
                if job["mode"]=="instant":
                    if row.get("tag"):
                        payload["text"]="["+row["tag"]+"] "+row["text"]
                    else:
                        payload["expressiveness_boost"]=row["expressiveness"]
                    if contexts:
                        payload["previous_request_ids"]=contexts[-3:]
                wav=directory/f"phrase-{i+1:03d}.wav"
                if old is not None and i!=regenerate:
                    shutil.copyfile(old/wav.name,wav)
                else:
                    body,rid=self.request("POST","/tts",json=payload)
                    if rid:ids.append(rid);contexts.append(rid)
                    progress(f"Recebendo frase {i+1}/{len(rows)}",request_ids=ids.copy(),request_id=rid)
                    raw=directory/f"phrase-{i+1:03d}-source.wav"
                    url=body.get("data",{}).get("audio_url")
                    if not isinstance(url,str):
                        raise HeyGenError("HeyGen não retornou o áudio da frase. Confira o consumo antes de repetir.")
                    download_audio(url,raw)
                    subprocess.run([ffmpeg,"-nostdin","-v","error","-y","-i",str(raw),"-vn","-ac","1","-ar",str(rate),"-c:a","pcm_s16le",str(wav)],check=True,capture_output=True,timeout=120)
                    raw.unlink(missing_ok=True)
                with wave.open(str(wav),"rb") as part:
                    count=part.getnframes()
                    output.writeframes(part.readframes(count))
                timings.append({"index":i,"start":frame/rate,"end":(frame+count)/rate,"file":wav.name})
                frame+=count
                if i+1<len(rows):
                    silence=round(rate*row["pause_after_ms"]/1000)
                    output.writeframes(b"\0\0"*silence);frame+=silence
        progress("Finalizando a narração e normalizando volume…",completed_phrases=len(rows),phrase_timings=timings)
        subprocess.run([ffmpeg,"-nostdin","-v","error","-y","-i",str(joined),"-af","loudnorm=I=-16:TP=-1.5:LRA=11","-ar",str(rate),"-ac","1","-c:a","pcm_s16le",str(directory/"audio.wav")],check=True,capture_output=True,timeout=120)
        subprocess.run([ffmpeg,"-nostdin","-v","error","-y","-i",str(directory/"audio.wav"),"-c:a","libmp3lame","-b:a","192k",str(directory/"audio.mp3")],check=True,capture_output=True,timeout=120)
        joined.unlink(missing_ok=True)
        with wave.open(str(directory/"audio.wav"),"rb") as final:
            duration=final.getnframes()/final.getframerate()
        return {"duration":duration,"request_id":ids[-1] if ids else "","request_ids":ids,"phrase_timings":timings,"completed_phrases":len(rows)}

    def convert(self, job, directory, progress):
        # Input was decoded and duration-checked locally before the paid job.
        source = directory / "input.wav"
        audio = source.read_bytes()
        if not audio or len(audio) > 16 * 1000 * 1000:
            raise HeyGenError("Arquivo preparado excede o limite de 16 MB do HeyGen.")
        payload = {"voice_id": job["voice_id"], "model_id": STS,
                   "audio": {"type": "base64", "media_type": "audio/wav", "data": base64.b64encode(audio).decode("ascii")},
                   "remove_background_noise": job["remove_background_noise"]}
        body, request_id = self.request("POST", "/sts", json=payload, headers={"Idempotency-Key": job["id"]})
        return self.finish(body, request_id, directory, progress)

    def finish(self, body, request_id, directory, progress):
        data = body.get("data", {}) if isinstance(body, dict) else {}
        url = data.get("audio_url")
        if not isinstance(url, str):
            raise HeyGenError("HeyGen não retornou o link do áudio. Não repita sem conferir o uso.")
        progress("Baixando áudio do HeyGen…", request_id=request_id)
        directory.mkdir(parents=True, exist_ok=True)
        source = directory / "source.wav"
        download_audio(url, source)
        # Preserve one API call: both formats are created from the same returned audio.
        progress("Preparando arquivos WAV e MP3…")
        ffmpeg = get_ffmpeg()
        try:
            for ext, codec_args in (("wav", ["-c:a", "pcm_s16le"]), ("mp3", ["-c:a", "libmp3lame", "-b:a", "192k"])):
                subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(source), "-vn", *codec_args, str(directory / f"audio.{ext}")], check=True, capture_output=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            raise HeyGenError("O áudio foi recebido, mas a conversão local falhou. O arquivo original permanece na pasta data.") from None
        source.unlink(missing_ok=True)
        return {"duration": data.get("duration"), "request_id": request_id}

def get_ffmpeg():
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        raise HeyGenError("FFmpeg indisponível. Execute instalar.bat novamente.") from None

def prepare_sts_audio(source: Path, output: Path):
    """Decode bounded input to 24 kHz mono PCM, so even 300 s fits in 16 MB.
    Decode 301 s to detect and reject, not silently truncate, overlong inputs.
    Restrict external I/O protocols and ignore video/data/subtitles.
    """
    ffmpeg = get_ffmpeg()
    try:
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-y",
                        "-protocol_whitelist", "file,pipe", "-format_whitelist", "wav,mp3,flac,ogg,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,aac", "-i", str(source),
                        "-map", "0:a:0", "-vn", "-sn", "-dn", "-t", "301",
                        "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(output)],
                       check=True, capture_output=True, timeout=120)
        with wave.open(str(output), "rb") as wav:
            duration = wav.getnframes() / wav.getframerate()
    except (OSError, subprocess.SubprocessError, wave.Error, EOFError):
        raise HeyGenError("Não foi possível ler este áudio. Envie uma gravação válida.") from None
    if not 0 < duration <= MAX_STS_SECONDS:
        raise HeyGenError("O áudio deve ter duração maior que zero e até 5 minutos; divida o arquivo, se necessário.")
    return duration


def download_audio(url, target: Path):
    # Provider-generated HTTPS URL only; no API key and no redirects.
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443) or not any(host == suffix or host.endswith("." + suffix) for suffix in ("heygen.ai", "heygen.com", "amazonaws.com", "cloudfront.net", "googleapis.com", "blob.core.windows.net")):
        raise HeyGenError("O HeyGen retornou um endereço de áudio fora dos domínios aceitos. Confira a documentação antes de alterar a lista de domínios.")
    try:
        with httpx.Client(timeout=httpx.Timeout(120, connect=15), follow_redirects=False) as client:
            with client.stream("GET", url) as r:
                if r.status_code != 200:
                    raise HeyGenError("Não foi possível baixar o áudio gerado. Confira o uso no HeyGen.")
                total = 0
                with target.open("wb") as f:
                    for chunk in r.iter_bytes():
                        total += len(chunk)
                        if total > 150 * 1024 * 1024:
                            raise HeyGenError("O áudio excedeu o limite de 150 MB.")
                        f.write(chunk)
                if total == 0:
                    raise HeyGenError("O arquivo de áudio recebido está vazio.")
    except httpx.RequestError:
        raise HeyGenError("O áudio foi gerado, mas a transferência falhou. Confira o uso antes de tentar novamente.") from None
