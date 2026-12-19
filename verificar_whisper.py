"""Test the local model + FFmpeg pipeline; no OpenAI or HeyGen calls."""
from pathlib import Path
from tempfile import TemporaryDirectory
from importlib.metadata import version
import wave
from dotenv import load_dotenv
load_dotenv(Path(__file__).with_name(".env"))

from studio.video import load_whisper_model, transcribe
from studio.diagnostics import describe

try:
    print("Verificando a instalação e o cache local do Whisper. Nenhuma API paga será chamada.")
    print("Faster-Whisper:", version("faster-whisper"), "| PyAV:", version("av"))
    model = load_whisper_model(print)
    print("Testando leitura de áudio e transcrição local (amostra silenciosa)...")
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        with wave.open(str(directory / "narration.wav"), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(48000)
            f.writeframes(b"\0" * 48000 * 4)
        transcribe(directory, "narration", "pt", model)
    print("Pipeline local de áudio e Whisper OK. Você pode retomar a preparação do vídeo.")
except Exception as exc:
    print(describe(exc, "Verificação local do Whisper")[ "log" ])
    raise SystemExit(1)
