# Talk to Genie · 26 December 2026

## Hands-free preview

Open [the preview](https://twiggy-genie-voice-upgrade.onrender.com/), choose Talk to Genie or use the composer microphone and choose Start hands-free conversation. Choose browser recognition for English, Hinglish, Telugu or Hindi where supported. Enable “Stop replies when I speak” before starting for local volume-based interruption, preferably with headphones. The interruption detector cannot recover speech that started during playback. Repeat the full instruction after listening resumes.

Try “Show dosa under 300”, “Repeat that”, “Masala Dosa”, “Second one”, then “Make it two”. A spoken “yes” alone never completes checkout. Listen to the complete review and follow the current approval instructions. Say “stop listening” to pause, or End to release the microphone and close the session.

The browser gets two silent restarts. A partial browser result goes to review with one spoken retry where appropriate. Editing the text cancels the retry. The default silence interval is 700 ms, reduced to 420 ms for short navigation and selection commands. Increase the pause in settings if you speak slowly. No new external speech provider is enabled. Browser recognition and playback are separate, so this is turn-based and does not provide simultaneous speech understanding during playback.

See [the current selection report and demo](VOICE_SELECTION.md). The staging links and measurements below describe earlier builds.

[Voice staging](https://twiggy-genie-voice-stage.onrender.com/) · [Demo steps](DEMO.md) · [Code under test](https://github.com/tharunmudavath123/twiggy-genie/commit/051ca6a82e65f4da3b997c55ff02da3770a04b72) · [CI](https://github.com/tharunmudavath123/twiggy-genie/actions/runs/51901561548)

## Follow-up release

The next revision fixes dish versus restaurant name collisions, maps spoken ordinals and common Hindi and Telugu food words, and handles contractions such as “Which one’s cheapest?” without a new search. It preserves the option cards after a comparison. The focused card sends its catalogue ID for server validation. Voice browsing highlights a fast match so “add that” refers to the spoken dish. Uncertain changes pause for review. **Mute replies** keeps recognition active but requires visible approval for silent previews.

The release adds six regression tests and a browser journey that selects the second result, checks its exact cart name and verifies silent playback. The local rerun passed 36/40, with zero detected constraint violations and mean 114.9 ms. The dated Evaluation Studio snapshots below remain the benchmarks for their listed commits.

A background task loads the configured English model without accessing the microphone. The browser trims excess silence before upload. With the same synthesized input, one Chromium rerun measured mic 96 ms, first sound 1,020 ms including the fixture silence, transcription 1,703 ms, MCP 298 ms, agent 519 ms and first speech 826 ms after submission. Last sound to first reply took 4,217 ms vs 4,650 ms previously. End of speech to finished playback took 11,740 ms vs 14,035 ms. This includes automated review, and the newer narration is shorter. The two-second goal remains open.

## What changed

The previous microphone used the native recognition API as a one-shot text draft. A generic handler collapsed failures into the same warning. Browser support, microphone capture, service availability and permissions could fail independently. There was no continuous session or second recognizer. The original user's device failure cannot be identified retrospectively without its browser error.

The composer mic offers a hands-free conversation and a separate draft button. Talk to Genie runs a continuous dialog with a live amplitude meter, partial native transcript, adjustable pause, optional review, replay, interruption and shared cart. The agent streams tool events, compares its previous choices and returns verified figures for narration. Selecting a recommendation uses the same authenticated checkout path as text. A missed opening verb during audio testing led to an unwanted implicit cart preview. Discovery now defaults to choices in voice mode.

## Adapters and data flow

- Browser recognition and device playback are available where supported. Browser services may process audio remotely. Native recognition language choices include English, Hindi, Hinglish and Telugu. Language quality, food names and mixed speech depend on the device. Some replies remain in English.
- Voice preview setup prefers quantized Whisper base.en through pywhispercpp on the server CPU. English transcripts require manual review before sending because model probabilities do not certify user intent. Select Browser speech for hands-free ordering. Vosk small US English 0.15 remains the installation fallback. Playback can use eSpeak NG. The English engine receives a completed WAV after explicit consent. It can mishear accents or menu names. Basic output supports en, hi and te. Neither service needs a paid key. Run `pip install vosk==0.3.45 espeakng-loader==0.2.4` and `python voice_setup.py` after the ordinary setup. Set `VOSK_PATH=speech-models/vosk-model-small-en-us-0.15` and `LOCAL_SPEECH=1`. These dependencies are optional and outside the default Docker image.
- Optional Whisper requires `GROQ_STT_KEY` or an existing Groq `LLM_URL` and `LLM_API_KEY` with explicit `VOICE_REUSE_GROQ=1`. Set `GROQ_STT_MODEL` if required. Automatic language selection depends on Whisper. An external OpenAI-compatible speech endpoint requires HTTPS `VOICE_TTS_URL`, `VOICE_TTS_KEY`, `VOICE_TTS_MODEL` and `VOICE_TTS_NAME`. Neither external speech service nor the LLM was configured on staging.
- Browser metadata cannot authenticate the physical speaker. Avoid background speech during confirmation. A fresh code, completed preview playback, native confidence of at least 0.93 and current approval are required in the interface. Use the visible button when confidence is unavailable. Server validation includes expiry, revision, additional high-value review and single-use placement. The synthetic assistant never speaks the code. Interrupted playback requires the button or a successful replay. There is no biometric protection against a recording of a current valid phrase.
- Stop speaking is tap-to-interrupt. Capture is paused during playback. Voice detection uses a level threshold and configurable silence, so loud rooms can delay completion. Interruption stops client work but cannot roll back an already committed operation. Check the refreshed cart before repeating a change.

## Verification

The original 89 tests and 18 isolated voice tests cover multilingual transcripts, spoken currency, preview binding, negative replies, confidence, duplicate turns, allergy rejection and high-value orders. Chromium adapter tests cover network loss, permission denial, unsupported speech, draft review, interruption, budget changes, cleanup and re-listening. Browser layouts cover 360, 390, 430, 768, 1024, 1440 and 1920 px. These are emulated widths. No physical microphone, Android Chrome, Safari, speaker intelligibility or live external model was tested.

Run `sh check.sh` after installing the browser requirements. To repeat the audio test use a disposable server with both optional adapters enabled and a PCM WAV of “Show me vegetarian food” with leading and trailing silence. Set `VOICE_FIXTURE` to its path and run `python voice_fixture.py`. The test uses Chromium's file-backed input and permits draft review. The test clip here was synthesized with FFmpeg flite, not a recording of a person. No fake adapter is shipped in the web UI.

## Measurements

One complete local Chromium run at 390 px used 16 kHz single-channel test speech and real Vosk and eSpeak processing. Timings overlap. The app detected the first sound 1,023 ms after input opened, including intentional leading silence. Capture startup took 106 ms. Transcription took 2,286 ms. Agent processing took 431 ms including 253 ms for MCP. Playback started 784 ms after submission, 4,650 ms after the last detected sound including silence and automated draft review. Playback ended at 14,035 ms after the last sound and listening resumed. Another run interrupted playback and resumed listening. The old draft interface did not measure voice round trips, so there is no comparable before figure. The two-second speech target remains unmet with this server adapter.

The prior local text run averaged 169.2 ms across the 40 intents. The voice revision averaged 125.7 ms with p95 200 ms on one local rules run. These timings are observations across separate runs. No model latency or model success rate can be inferred.

## Operations

Production remains on its original service pending a verified backup. Staging uses disposable SQLite, one worker and automatic deployments off. A local PostgreSQL restart test recovered the same ₹343 cart and placed receipt. Use the existing migration procedure before setting DATABASE_URL and REQUIRE_POSTGRES=1. Verify /readyz reports postgres before directing users to permanent storage.

The voice UI is in index.html and assets/voice.js, voice.css, ui.js and explore.js. Server integration is in app.py, speech.py and agent.py. Optional adapters use voice_setup.py and local_speech.py. The test entry points are check.sh, voice_tests.py, journey_check.py, voice_check.py and voice_fixture.py.

## Staging smoke results

On the evaluated revision, /readyz reported 120 restaurants, 3,000 dishes and SQLite. The external official SDK probe passed all eight tools, checkout, cancellation and replay checks. Two HTTPS uploads of the same English fixture returned “show me vegetarian food” in 19.231 s and 7.274 s while the evaluator was running. The preceding staging build took 13.614 s and 6.423 s without the same load. This is not a controlled speed comparison. English, Hindi and Telugu synthesis returned WAVs of 103,894, 41,626 and 41,636 bytes respectively. The server recognition timeout was raised to 35 seconds for slower cold runs. Use browser recognition where available for faster response.

[Full evaluation](EVALUATION.md) lists separate local, staging and previous production results. Evaluation Studio changes also touch assets/lab.js, layout_check.py, Dockerfile and .dockerignore.

## Final delivery checks

The staging dashboard revision 8c8c4ebd5897 exposed all three expected reports. The separate authenticated chat smoke sent final voice metadata. The fastest comparison made zero tool calls, selected the ₹272 dosa, held checkout on request, then accepted a fresh code and rejected replay. The SDK probe passed again. Two real server transcriptions of the synthetic clip took 11.165 and 5.109 seconds. The speech model was unchanged between deployments. Do not infer an acoustic speedup from varying load.

A final transfer optimization enabled gzip on voice assets, restaurant search and staging evidence. On loopback the voice script went from 31,944 to 10,285 bytes and the stylesheet from 6,207 to 2,204 bytes. The hero preload now requests high priority. Single Lighthouse 12.8.2 mobile runs before and after reported performance 96 then 86, accessibility 100 both times, LCP 2.725 then 2.436 s and CLS 0.025 then 0. Both runs warned of incomplete page-load timing. The second also flagged slow CPU and blocking time rose from 99 to 476 ms. Performance above 90 is not established. These were local lab readings, not field data.
