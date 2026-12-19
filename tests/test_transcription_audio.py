"""Exercise the FFmpeg → numpy → Whisper path without loading a paid or remote model."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock
import shutil
import unittest

from studio import video
from test_video import wav_bytes

@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class WhisperAudioTests(unittest.TestCase):
    def test_real_ffmpeg_samples_mono_16k_float32(self):
        import numpy as np
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "narration.upload").write_bytes(wav_bytes(2, 700))
            duration = video.normalize("narration.upload", "narration.wav", directory)
            before = (directory / "narration.wav").read_bytes()
            samples = video.whisper_samples(directory, "narration")
            self.assertEqual(samples.dtype, np.float32)
            self.assertEqual(samples.ndim, 1)
            self.assertEqual(len(samples), 32000)
            self.assertAlmostEqual(duration, len(samples) / 16000)
            self.assertLessEqual(float(np.abs(samples).max()), 1.0)
            self.assertGreater(float(np.abs(samples).max()), 0.01)
            self.assertEqual((directory / "narration.wav").read_bytes(), before)

    def test_whisper_receives_numpy_instead_of_file_path(self):
        import numpy as np
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "music.upload").write_bytes(wav_bytes(2, 400))
            video.normalize("music.upload", "music.wav", directory)
            word = SimpleNamespace(start=.1, end=.6, word=" Teste")
            segment = SimpleNamespace(start=.1, end=.6, text=" Teste", words=[word])
            model = Mock()
            def fake_transcribe(samples, **kwargs):
                self.assertIsInstance(samples, np.ndarray)
                self.assertEqual(samples.dtype, np.float32)
                self.assertEqual(samples.shape, (32000,))
                self.assertEqual(kwargs["language"], None)
                self.assertFalse(kwargs["vad_filter"])
                self.assertTrue(kwargs["word_timestamps"])
                return iter([segment]), None
            model.transcribe.side_effect = fake_transcribe
            result = video.transcribe(directory, "music", "auto", model)
            self.assertEqual(result, [{"start":.1,"end":.6,"text":"Teste","words":[[.1,.6,"Teste"]]}])
            model.transcribe.assert_called_once()
