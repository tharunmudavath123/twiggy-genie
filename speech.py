"""Authenticated, opt-in speech adapters. No recording files or transcript logging."""

import asyncio, io, json, os, re, secrets, time, wave
import sys
import threading
import logging
from functools import lru_cache
from pathlib import Path
import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from commerce import digest

router = APIRouter(prefix="/api/speech")
MAX_BYTES = 980000
local_lock = asyncio.Lock()


def cpu_weights():
    root = os.getenv("VOSK_PATH")
    if not root or os.getenv("LOCAL_WHISPER_PATH"):
        return None
    path = Path(root).parent / "ggml-base.en-q5_1.bin"
    return path if path.is_file() else None


def groq_key():
    return os.getenv("GROQ_STT_KEY") or (
        os.getenv("LLM_API_KEY")
        if os.getenv("VOICE_REUSE_GROQ") == "1"
        and os.getenv("LLM_URL", "").startswith("https://api.groq.com/")
        else None
    )


@router.get("/config")
def config():
    return {
        "whisper": bool(groq_key()),
        "local_model": "Whisper base.en" if cpu_weights() else None,
        "device_fallback": os.getenv("LOCAL_SPEECH") == "1",
        "local": bool(
            any(
                os.getenv(key) and Path(os.environ[key]).is_dir()
                for key in ("LOCAL_WHISPER_PATH", "VOSK_PATH")
            )
        ),
        "tts": httpx.URL(os.environ["VOICE_TTS_URL"]).host
        if os.getenv("VOICE_TTS_URL", "").startswith("https://")
        and os.getenv("VOICE_TTS_KEY")
        else None,
    }


# One model per worker. lru_cache alone can run its factory twice on a cold miss.
model_lock = threading.Lock()


def model():
    with model_lock:
        return _model()


async def warm_speech():
    if not config()["local"]:
        return
    try:
        await asyncio.to_thread(model)
    except Exception:
        logging.warning(
            "English recognizer unavailable at startup. Browser speech remains available."
        )


@lru_cache(1)
def _model():
    if path := os.getenv("LOCAL_WHISPER_PATH"):
        from faster_whisper import WhisperModel

        return WhisperModel(
            path,
            device="cpu",
            compute_type="int8",
            cpu_threads=2,
            local_files_only=True,
        )
    if weights := cpu_weights():
        from pywhispercpp.model import Model as WhisperCPU

        return WhisperCPU(
            str(weights), n_threads=2, language="en", print_progress=False,
            print_realtime=False, no_context=True, temperature_inc=0.0,
            initial_prompt="Indian menu: masala dosa, Mysore masala dosa, paneer, idli, biryani, rupees.",
        )
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    return Model(os.environ["VOSK_PATH"])


def local_decode(raw):
    if os.getenv("LOCAL_WHISPER_PATH"):
        import numpy as np

        audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
        segments, _ = model().transcribe(
            audio,
            language="en",
            beam_size=3,
            temperature=0,
            condition_on_previous_text=False,
            initial_prompt="Indian menu: masala dosa, Mysore masala dosa, paneer, idli, biryani, rupees.",
        )
        # Model scores aren't calibrated recognition confidence. Require review.
        return dict(
            text=" ".join(s.text.strip() for s in segments),
            confidence=None,
            language="en",
            source="local",
            review=True,
        )
    if cpu_weights():
        import numpy as np

        audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
        # Use a shorter encoder window for commands. Leave enough room for
        # the entire clip including padding, even on a slow speaker's turn.
        # Normalize the leading silence without cutting soft speech.
        start = int(np.argmax(np.abs(audio) > 0.0005))
        samples = np.pad(audio[max(0, start - 4800):], (max(0, 4800 - start), 8000))
        window = min(1500, max(512, (len(samples) + 319) // 320 + 30))
        segments = model().transcribe(samples, audio_ctx=window)
        transcript = " ".join(segment.text.strip() for segment in segments).strip()
        # Whisper scores are not calibrated. A user must review these turns.
        return dict(text=transcript, confidence=None, language="en",
                    source="local", review=True)
    from vosk import KaldiRecognizer

    rec = KaldiRecognizer(model(), 16000)
    rec.SetWords(True)
    rec.AcceptWaveform(raw)
    data = json.loads(rec.FinalResult())
    return {
        "text": data["text"],
        "confidence": min((w["conf"] for w in data.get("result", [])), default=None),
        "language": "en",
        "source": "local",
    }


def failure(err):
    status = err.response.status_code if isinstance(err, httpx.HTTPStatusError) else 503
    if status == 429:
        return HTTPException(
            429, "Speech service is busy. Retry later or switch to browser speech."
        )
    if isinstance(err, httpx.TimeoutException):
        return HTTPException(
            504, "Speech service timed out. Retry or type your request."
        )
    return HTTPException(503, "Speech service unavailable. Try browser speech or text.")


@router.post("/transcribe")
async def transcribe(request: Request, engine: str, lang: str = "auto"):
    if (
        engine not in ("local", "whisper")
        or request.headers.get("x-voice-consent") != engine
    ):
        raise HTTPException(403, "Choose an audio provider and give consent first.")
    if lang not in ("en", "hi", "te", "auto") or (
        engine == "local" and lang not in ("en", "auto")
    ):
        raise HTTPException(
            422, "Language unsupported. Choose another speech provider."
        )
    if not config()[engine]:
        raise HTTPException(503, "Selected speech provider is not configured.")
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Please use a shorter request.")
        buf.extend(chunk)
    try:
        with wave.open(io.BytesIO(buf)) as f:
            if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (
                1,
                2,
                16000,
            ) or not 1600 <= f.getnframes() <= 480000:
                raise ValueError()
            pcm = f.readframes(f.getnframes())
            if len(pcm) != 2 * f.getnframes():
                raise ValueError()
    except (EOFError, ValueError, wave.Error, OverflowError):
        raise HTTPException(422, "No usable recording. Speak again or use text.")
    if engine == "local":
        if local_lock.locked():
            raise HTTPException(429, "Transcription busy. Please retry.")
        async with local_lock:
            try:
                return await asyncio.to_thread(local_decode, pcm)
            except Exception:
                raise HTTPException(503, "English speech recognition is unavailable.")
    fields = {
        "model": os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo"),
        "response_format": "verbose_json",
    }
    if lang != "auto":
        fields["language"] = lang
    try:
        async with httpx.AsyncClient(timeout=12) as c:
            r = await c.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": "Bearer " + groq_key()},
                data=fields,
                files={"file": ("speech.wav", bytes(buf), "audio/wav")},
            )
            data = r.raise_for_status().json()
        # Segment log probabilities cannot authorize an order.
        return {
            "text": data["text"],
            "language": data.get("language"),
            "confidence": None,
            "source": "whisper",
        }
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise failure(e)


class Narration(BaseModel):
    language: str = Field(default="en", pattern="^(en|hi|te)$")
    text: str = Field(min_length=1, max_length=1200)


synthesis_lock = asyncio.Lock()


@router.post("/offline")
async def offline(request: Request, body: Narration):
    if (
        not config()["device_fallback"]
        or request.headers.get("x-voice-consent") != "offline"
    ):
        raise HTTPException(403, "Server speech disabled or missing consent.")
    if synthesis_lock.locked():
        raise HTTPException(429, "Speech server busy.")
    async with synthesis_lock:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            str(Path(__file__).with_name("local_speech.py")),
            body.language,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            audio, _ = await asyncio.wait_for(proc.communicate(body.text.encode()), 6)
        except asyncio.TimeoutError:
            raise HTTPException(504, "Audio timed out.")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
    if proc.returncode or not audio:
        raise HTTPException(503, "Voice unavailable.")
    return Response(
        audio, media_type="audio/wav", headers={"Cache-Control": "no-store"}
    )


@router.post("/speak")
async def speak(request: Request, body: Narration):
    if not config()["tts"] or request.headers.get("x-voice-consent") != "tts":
        raise HTTPException(403, "Speech provider disabled or missing consent.")
    try:
        async with httpx.AsyncClient(timeout=12) as c:
            r = await c.post(
                os.environ["VOICE_TTS_URL"],
                headers={"Authorization": "Bearer " + os.environ["VOICE_TTS_KEY"]},
                json={
                    "model": os.environ["VOICE_TTS_MODEL"],
                    "voice": os.environ["VOICE_TTS_NAME"],
                    "input": body.text,
                    "response_format": "mp3",
                },
            )
            r.raise_for_status()
            return Response(
                r.content,
                media_type="audio/mpeg",
                headers={"Cache-Control": "no-store"},
            )
    except (httpx.HTTPError, KeyError) as e:
        raise failure(e)


class VoiceTurn(BaseModel):
    turn: str = Field(min_length=8, max_length=80)
    confidence: float | None = Field(default=None, ge=0, le=1)
    final: bool = False
    source: str = Field(pattern="^(browser|whisper|local|button|review|card)$")
    awaiting: bool = False


def voice_command(msg, state):
    v = msg.voice
    if not v:
        return msg.text
    if not v.final:
        raise ValueError("Please finish speaking first.")
    past = state.setdefault("_turns", [])
    if v.turn in past:
        raise ValueError("Already received that turn. Check your cart.")
    past.append(v.turn)
    del past[:-64]
    t = msg.text.lower().strip().strip(" !?.।")
    ticket = state.get("ticket") or {}
    code = state.get("_challenge")
    # Never reinterpret ordinary voice transcripts as text-channel approval.
    spoken = bool(code and t in (f"confirm {code}", f"पुष्टि {code}", f"ఖరారు {code}"))
    if spoken or v.source == "button":
        if not (
            ticket
            and v.awaiting
            and msg.approval == digest(ticket["confirmation_id"])
            and ticket["expires_at"] > time.time()
        ):
            raise ValueError(
                "That preview is no longer current. Review your cart again."
            )
        if (v.source == "button" and t == "yes") or (
            spoken and v.source == "browser" and (v.confidence or 0) >= 0.93
        ):
            return "yes"
        raise ValueError("Please use the visible approval button.")
    if re.fullmatch(
        r"(?:yes[, ]+)?(?:confirm|place|submit) (?:my |the |this )?order(?: now)?(?: please)?",
        t,
    ):
        return "preview"
    from selection import PHASES, resolve, corrections

    if (
        not ticket
        and state.get("phase") in PHASES
        and (resolve(corrections(t), state) is not None or state.get("meal_choices"))
    ):
        if v.source in ("review", "card") or (v.confidence or 0) >= 0.83:
            return msg.text
        raise ValueError("Please review the dish before adding it.")
    if re.fullmatch(r"wait[, ]+just (?:one|two|three|four|[1-9])", t):
        if v.source == "review" or (v.confidence or 0) >= 0.83:
            return msg.text
        raise ValueError("Please check the quantity.")
    if re.match(
        r"^(?:yes|haan|han|ha|confirm|maybe|wait|cancel that|not yet|हाँ|हां|పుష్టి|అవును|ఖరారు|place it|okay|ok)\b",
        t,
    ) or t.startswith("पुष्टि"):
        state.pop("ticket", None)
        return "wait"
    if v.source == "card" and not re.fullmatch(r"pick d[0-9]{4}", t):
        raise ValueError("Please choose a current dish.")
    if (
        v.source in {"browser", "whisper", "local"}
        and (v.confidence or 0) < 0.83
        and re.search(
            r"\d|₹|allerg|peanut|groundnut|nut|milk|dairy|gluten|soy|egg|shellfish|under|budget|add|remove|replace|make it|double|clear|rupee|hundred|karo|cheyyi|hata|moongfali|जोड़|मूंगफली|एलर्जी|వేరుశెనగ|పల్లీ|అలెర్జీ|జోడించు",
            t,
        )
    ):
        raise ValueError(
            "Please review the transcript before changing items or limits."
        )
    if v.confidence is not None and v.confidence < 0.65:
        raise ValueError("I’m unsure what you said. Please repeat or type the request.")
    return msg.text


def challenge(state):
    if not state.get("ticket"):
        state.pop("_challenge", None)
        return None
    state["_challenge"] = str(1000 + secrets.randbelow(9000))
    return state["_challenge"]
