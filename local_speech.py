"""Optional offline speech helper. One bounded request per process, no audio files."""

import ctypes as c
import io
import sys
import wave
from pathlib import Path


def render(text, language):
    import espeakng_loader as engine

    lib = c.CDLL(engine.get_library_path())
    rate = lib.espeak_Initialize(
        2, 0, str(Path(engine.get_data_path()).parent).encode(), 0
    )
    if rate <= 0 or lib.espeak_SetVoiceByName(language.encode()) != 0:
        raise ValueError("Voice is unavailable")
    samples = bytearray()

    @c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, c.c_void_p)
    def save(ptr, size, events):
        if ptr and size > 0:
            samples.extend(c.string_at(ptr, size * 2))
        return int(len(samples) > rate * 2 * 90)

    lib.espeak_SetSynthCallback(save)
    data = text.encode("utf-8")
    if (
        lib.espeak_Synth(data, len(data) + 1, 0, 1, 0, 1, None, None) != 0
        or not samples
    ):
        raise ValueError("Unable to render speech")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", "NONE"))
        f.writeframes(samples)
    return stream.getvalue()


if __name__ == "__main__":
    sys.stdout.buffer.write(render(sys.stdin.read(1200), sys.argv[1]))
