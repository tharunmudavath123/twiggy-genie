"""Provision an optional, checksum-pinned English recognizer at build time."""

import hashlib, io, urllib.request, zipfile
from pathlib import Path

name = "vosk-model-small-en-us-0.15"
if __name__ == "__main__":
    with urllib.request.urlopen(
        f"https://alphacephei.com/vosk/models/{name}.zip", timeout=120
    ) as response:
        data = response.read()
    if (
        hashlib.sha256(data).hexdigest()
        != "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
    ):
        raise ValueError("Speech model checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(Path("speech-models"))

    # Optional CPU transcription for the voice preview only. A network or
    # wheel failure leaves the already verified Vosk recognizer usable.
    import subprocess
    import sys

    weights = "ggml-base.en-q5_1.bin"
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--only-binary=:all:",
             "pywhispercpp==1.5.3"], check=True, timeout=150
        )
        url = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{weights}"
        with urllib.request.urlopen(url, timeout=100) as response:
            buf = response.read(65_000_000)
        if hashlib.sha256(buf).hexdigest() != (
            "4baf70dd0d7c4247ba2b81fafd9c01005ac77c2f9ef064e00dcf195d0e2fdd2f"
        ):
            raise ValueError("Unexpected Whisper weights")
        target = Path("speech-models") / weights
        tmp = target.with_suffix(".part")
        tmp.write_bytes(buf)
        tmp.replace(target)
        print("Verified Whisper base English")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print("Using Vosk for English speech.", type(exc).__name__)
