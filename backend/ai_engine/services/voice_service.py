import os
import subprocess
import tempfile
import wave
from functools import lru_cache
from pathlib import Path

import av
from django.conf import settings


@lru_cache(maxsize=1)
def get_asr_paths():
    base_dir = Path(settings.BASE_DIR)
    runtime_dir = base_dir / "_voice_asr_test" / "Release"

    executable = runtime_dir / "whisper-cli.exe"
    model = base_dir / "_voice_asr_test" / "ggml-taraneh-wbase-q8_0.bin"

    if not executable.is_file():
        raise FileNotFoundError("Local whisper-cli executable was not found.")

    if not model.is_file():
        raise FileNotFoundError("Taraneh-WBase model was not found.")

    return executable, model


def transcribe_audio(uploaded_file):
    source_path = None
    wav_path = None
    container = None

    try:
        with tempfile.NamedTemporaryFile(
            suffix=".audio",
            delete=False,
        ) as source_file:
            source_path = source_file.name

            for chunk in uploaded_file.chunks():
                source_file.write(chunk)

        wav_fd, wav_path = tempfile.mkstemp(suffix=".wav")
        os.close(wav_fd)

        container = av.open(source_path)
        audio_stream = next(
            stream
            for stream in container.streams
            if stream.type == "audio"
        )

        resampler = av.AudioResampler(
            format="s16",
            layout="mono",
            rate=16000,
        )

        with wave.open(wav_path, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(16000)

            for frame in container.decode(audio_stream):
                for converted in resampler.resample(frame):
                    output.writeframes(
                        converted.to_ndarray().tobytes()
                    )

            for converted in resampler.resample(None):
                output.writeframes(
                    converted.to_ndarray().tobytes()
                )

        container.close()
        container = None

        executable, model = get_asr_paths()

        result = subprocess.run(
            [
                str(executable),
                "-m", str(model),
                "-f", wav_path,
                "-l", "fa",
                "-t", "2",
                "-ng",
                "-np",
                "-nt",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
            cwd=str(executable.parent),
        )

        if result.returncode != 0:
            raise RuntimeError(
                f"Local ASR process failed: {result.stderr[-2000:]}"
            )

        transcript = " ".join(
            line.strip().lstrip("–- ").strip()
            for line in result.stdout.splitlines()
            if line.strip()
        ).strip()

        return {
            "text": transcript,
            "language": "fa",
            "language_probability": None,
        }

    finally:
        if container is not None:
            container.close()

        for path in (source_path, wav_path):
            if path and os.path.exists(path):
                os.remove(path)
