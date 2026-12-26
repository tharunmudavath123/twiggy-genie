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
