"""Opt-in test with a WAV input device, real STT, commerce and basic server synthesis."""

from playwright.sync_api import sync_playwright
import os
from pathlib import Path

with sync_playwright() as p:
    audio = Path(os.getenv("VOICE_FIXTURE", "/tmp/utterance.wav")).resolve(strict=True)
    b = p.chromium.launch(
        executable_path=os.getenv("CHROMIUM_PATH"),
        args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            f"--use-file-for-fake-audio-capture={audio}",
            "--autoplay-policy=no-user-gesture-required",
        ],
    )
    t = b.new_page(viewport={"width": 390, "height": 844})
    t.on("pageerror", lambda e: print("pageerror", e, flush=True))
    t.set_default_timeout(30000)
    t.on(
        "response",
        lambda r: print(r.status, r.url, flush=True) if "speech" in r.url else None,
    )
    t.goto(os.getenv("BASE", "http://127.0.0.1:8000"), timeout=90000)
    t.wait_for_selector("#extra .meal")
    t.click("#talkGenie")
    t.wait_for_selector("#vEngine option[value=local]", state="attached")
    t.click("#vSettings")
    t.select_option("#vEngine", "local")
    t.select_option("#vSpeaker", "offline")
    t.click("#vGo")
    t.wait_for_function(
        "['ERROR','INTERRUPTED','SPEAKING'].includes(document.getElementById('studio').dataset.state)"
    )
    print(
        t.locator("#vHeard").inner_text(),
        t.locator("#vStatus").inner_text(),
        flush=True,
    )
    assert "vegetarian" in t.locator("#vHeard").inner_text()
    if t.locator("#vReview").is_visible():
        t.fill("#vEdit", "Show me vegetarian food")
        t.click("#vSubmit")
    t.wait_for_selector("#studio[data-state=SPEAKING]")
    print(
        t.locator("#vStats").text_content(),
        t.locator("#vReply").text_content(),
        flush=True,
    )
    assert t.locator("#vChoices .vFood").count() >= 1
    t.click("#vSpeak")
    t.wait_for_selector("#studio[data-state=LISTENING]")
    t.click("#vEnd")
    print(
        "Captured file audio, transcribed, ranked, played audio, interrupted and resumed.",
        flush=True,
    )
    b.close()
