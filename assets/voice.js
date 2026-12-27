// One controller owns both the editable draft and the hands-free conversation.
(() => {
  const ui = $("studio"),
    now = () => performance.now(),
    lang = () => $("vLang").value,
    engine = () => $("vEngine").value;
  const native = () =>
    window.SpeechRecognition || window.webkitSpeechRecognition;
  const errors = {
    "not-allowed":
      "Microphone blocked. Allow microphone access in site settings, then retry.",
    denied: "Permission was declined or dismissed. Retry and choose Allow.",
    NotFoundError:
      "No microphone detected. Connect a microphone and try again.",
    NotReadableError:
      "The microphone may be in use. Close other recording apps and retry.",
    "audio-capture":
      "Could not open your microphone. Check the input device and close other recording apps.",
    "no-speech": "No speech detected. Move closer to the microphone and retry.",
    unsupported:
      "Browser speech is unavailable. Choose another recognition option in Voice settings or use text.",
    "language-not-supported":
      "This language is unavailable. Switch language or recognition service.",
    network:
      "Speech recognition lost its connection. Reconnect or choose another engine in Voice settings.",
    "service-not-allowed":
      "Browser recognition service unavailable. Try another engine or use text.",
    aborted: "Recording interrupted. Retry when you’re ready.",
    AbortError: "Recording interrupted. Tap retry to reconnect.",
    TimeoutError: "Speech request timed out. Check the connection and retry.",
    timeout: "Listening timed out. Try a shorter request.",
    permissionTimeout:
      "Permission is still pending. Close the browser prompt, then retry.",
    InvalidStateError:
      "The previous recording is still closing. Retry in a moment.",
    insecure: "Microphone access requires HTTPS or localhost.",
    blocked: "This device blocked playback. Tap Replay or switch voices.",
  };
  const progress = {
    view_cart: "Checking your cart…",
    search_restaurants: "Finding suitable restaurants…",
    get_menu: "Checking the menu…",
    add_to_cart: "Updating your cart…",
    preview_order: "Preparing your order preview…",
    place_order: "Placing your order…",
    track_order: "Checking your order…",
    cancel_order: "Cancelling your order…",
  };
  const states = {
    IDLE: "What sounds good?",
    REQUESTING_PERMISSION: "Waiting for microphone access…",
    LISTENING: "I’m listening…",
    TRANSCRIBING: "Finishing your transcript…",
    PROCESSING: "Understanding your request…",
    SPEAKING: "Genie is speaking",
    AWAITING_CONFIRMATION: "Review your order",
    INTERRUPTED: "Microphone paused",
    ERROR: "Try again",
    ENDED: "Conversation ended",
  };
  function state(name, label = states[name]) {
    ui.dataset.state = name;
    $("vStatus").textContent = label;
    $("vSpeak").hidden = name !== "SPEAKING";
    $("vMute").hidden =
      !active ||
      name === "PROCESSING" ||
      name === "ERROR" ||
      name === "SPEAKING";
    $("vMute").textContent = name === "INTERRUPTED" ? "Resume mic" : "Mute mic";
    $("vReplay").disabled =
      silent ||
      !last ||
      [
        "REQUESTING_PERMISSION",
        "PROCESSING",
        "TRANSCRIBING",
        "SPEAKING",
      ].includes(name);
    $("vSettings").disabled = name === "PROCESSING";
    $("vLang").disabled = name === "PROCESSING";
  }
  let lastFailure, emptyTurns = 0, reviewAttempts = 0, sessionId = 0;
  let seq = 0,
    active = false,
    silent = false,
    draft = false,
    granted = false,
    settings = {},
    input = null,
    controller = null,
    play = null,
    delay,
    expiry,
    pending = null,
    last = "",
    stats = {},
    started = 0,
    lastSound = 0,
    spokenLang = "en-IN",
    voiceList = [];
  function stamp(k, ms) {
    stats[k] = Math.round(ms);
    $("vStats").textContent = Object.entries(stats)
      .map(([name, n]) => name + " " + n + " ms")
      .join(" · ");
  }
  let monitor = null,
    interrupted = false,
    picking = false;
  function endMonitor() {
    monitor?.();
    monitor = null;
  }
  // Local-only energy detector. Never start a speech recognizer during playback.
  async function watchSpeech(id) {
    if (!$("vInterrupt").checked || monitor || draft) return;
    let stream,
      ctx,
      frame,
      closed = false;
    const close = () => {
      closed = true;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach((t) => t.stop());
      ctx?.close().catch(() => {});
    };
    monitor = close;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: false,
        },
      });
      if (
        closed ||
        id !== seq ||
        stream.getAudioTracks()[0]?.getSettings().echoCancellation === false
      ) {
        close();
        return;
      }
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      const meter = ctx.createAnalyser(),
        data = new Float32Array(1024);
      meter.fftSize = 1024;
      ctx.createMediaStreamSource(stream).connect(meter);
      let since = 0,
        floor = 0.012;
      function scan() {
        if (closed || id !== seq) return;
        meter.getFloatTimeDomainData(data);
        const level = Math.sqrt(
          data.reduce((a, n) => a + n * n, 0) / data.length,
        );
        if (level > Math.max(0.045, 3.2 * floor)) {
          since ||= now();
          if (now() - since >= 140) {
            interrupted = true;
            $("vSpeak").click();
            return;
          }
        } else {
          since = 0;
          floor = 0.94 * floor + 0.06 * level;
        }
        frame = requestAnimationFrame(scan);
      }
      scan();
    } catch {
      close();
    }
  }
  function readingOption(number) {
    const list = $("vChoices");
    list.querySelector("[aria-current]")?.removeAttribute("aria-current");
    if (!number) return;
    const row = list.querySelectorAll(".vFood")[number - 1];
    if (!row) return;
    row.setAttribute("aria-current", "true");
    row.scrollIntoView({block:"nearest"});
  }
  function stop() {
    readingOption();
    endMonitor();
    seq++;
    clearTimeout(delay);
    input?.close();
    input = null;
    controller?.abort();
    controller = null;
    play?.();
    play = null;
    window.speechSynthesis?.cancel();
  }
  function forget() {
    pending = null;
    clearTimeout(expiry);
    $("vReviewNow").hidden = true;
    $("vApproval").hidden = true;
    $("vCode").textContent = "";
  }
  function finish() {
    proposed = null;
    active = false;
    granted = false;
    stop();
    forget();
    state("ENDED");
    if (ui.open) ui.close();
  }
  function fail(e) {
    if (!ui.open) return;
    lastFailure = e;
    const key = e.name || e;
    if (key === "no-speech" && active && granted && !draft && emptyTurns++ < 2) {
      stop();
      const id = seq;
      state("INTERRUPTED", "Still here. Reopening the microphone…");
      delay = setTimeout(() => { if (seq === id) listen(); }, 250);
      return;
    }
    stop();
    active = false;
    granted = false;
    if (pending) {
      showApproval();
      granted = true;
    }
    state(
      "ERROR",
      errors[key] ||
        e.message ||
        "Speech service unavailable. Try again or use text.",
    );
    const fallback =
      engine() === "browser" &&
      [
        "network",
        "service-not-allowed",
        "unsupported",
        "language-not-supported",
      ].includes(key)
        ? settings.whisper
          ? "whisper"
          : settings.local && locale() === "en-IN"
            ? "local"
            : null
        : null;
    $("vFallback").hidden = !fallback;
    if (fallback) {
      $("vFallback").textContent =
        "Switch to " +
        (fallback === "local" ? "Twiggy English" : "Groq Whisper");
      $("vFallback").onclick = () => {
        if (fallback === "local") $("vLang").value = "en-IN";
        $("vEngine").value = fallback;
        reset();
      };
    }
    $("vGo").textContent = "Retry listening";
    $("vConsent").hidden = false;
  }
  function locale() {
    return lang() === "mix" ? "en-IN" : lang() === "auto" ? spokenLang : lang();
  }
  function consent() {
    const label = {
      browser:
        "Browser recognition may send audio to your browser’s speech service.",
      local: settings.local_model
        ? "Twiggy runs English Whisper on its server. Check the transcript before sending."
        : "Your audio goes to Twiggy’s English recognizer on this server.",
      whisper:
        "Your audio goes through Twiggy to Groq Whisper for transcription.",
    }[engine()];
    $("vConversation").hidden = !draft;
    $("vGo").classList.toggle("vPrimary", !draft);
    $("vPrivacy").textContent =
      label +
      " Twiggy does not save audio. If interruption is enabled, your microphone also measures volume locally during replies. " +
      (draft
        ? "Hands-free sends final speech to chat and saves chat history. Dictation creates an editable draft."
        : engine() === "local" && settings.local_model
          ? "Only reviewed requests are sent to chat. "
          : "Final speech sends automatically to chat. Chat history is saved. ") +
      ($("vSpeaker").value === "offline"
        ? "Twiggy’s server will read replies using a basic synthesized voice."
        : $("vSpeaker").value === "external"
          ? "Replies, including your delivery details, will be sent to " +
            settings.tts +
            " for speech."
          : "Your device may use online speech playback.");
  }
  function reset() {
    stop();
    active = false;
    granted = false;
    forget();
    last = "";
    $("vReview").hidden = true;
    $("vFallback").hidden = true;
    $("vConsent").hidden = false;
    $("vGo").textContent = draft
      ? "Allow & record draft"
      : "Allow & start listening";
    consent();
    state("IDLE", draft ? "Record a voice draft" : undefined);
  }
  function speakers() {
    const select = $("vSpeaker"),
      old = select.value;
    select.replaceChildren(new Option("Device default", ""));
    voiceList = window.speechSynthesis?.getVoices?.() || [];
    voiceList.forEach((v, i) => {
      if (/^(en|hi|te)/i.test(v.lang))
        select.add(new Option(v.name + " · " + v.lang, String(i)));
    });
    if (settings.device_fallback)
      select.add(new Option("Twiggy · basic voice", "offline"));
    if (settings.tts) select.add(new Option(settings.tts, "external"));
    if ([...select.options].some((x) => x.value === old)) select.value = old;
  }
  function open(isDraft) {
    if (busy || ui.open || !cart) return;
    draft = isDraft;
    interrupted = false;
    picking = false;
    $("interruptChoice").hidden = false;
    $("vSound").hidden = isDraft;
    settings = {};
    ui.showModal();
    ui.scrollTop = 0;
    $("vHeard").textContent = $("vReply").textContent = "";
    $("vChoices").replaceChildren();
    $("vLang").value = $("lang").value;
    $("vPrefs").hidden = true;
    $("vSettings").setAttribute("aria-expanded", "false");
    $("vEngine").replaceChildren(new Option("Browser speech", "browser"));
    $("vLang").querySelector("[value=auto]").disabled = true;
    $("vStats").textContent = "Available after a turn";
    speakers();
    reset();
    paintCart();
    lastFailure = null;
    const id = ++sessionId;
    api("speech/config")
      .then((conf) => {
        if (!ui.open || sessionId !== id) return;
        settings = conf;
        if (conf.local)
          $("vEngine").add(new Option(conf.local_model || "Twiggy · English", "local"));
        if (conf.whisper) {
          $("vEngine").add(new Option("Groq Whisper", "whisper"));
          $("vLang").querySelector("[value=auto]").disabled = false;
        }
        if (granted || ui.dataset.state === "ERROR") {
          if (ui.dataset.state === "ERROR" && lastFailure) fail(lastFailure);
          return;
        }
        if (!native())
          $("vEngine").value = conf.whisper
            ? "whisper"
            : conf.local
              ? "local"
              : "browser";
        speakers();
        if (!window.speechSynthesis && conf.device_fallback)
          $("vSpeaker").value = "offline";
        consent();
      })
      .catch(() => {});
  }
  function food(root, d, action, number, selected = false) {
    const line = node(root, action ? "button" : "div", "", "vFood");
    if (number) node(line, "span", String(number), "vIndex");
    picture(line, d);
    const words = node(line, "span");
    node(words, "strong", (d.quantity ? d.quantity + " × " : "") + d.name);
    node(
      words,
      "small",
      money(d.price * (d.quantity || 1)) +
        " · " +
        d.eta_minutes +
        " min · ★ " +
        d.rating + " · " + d.veg_type,
    );
    if (action) {
      node(
        words,
        "small",
        d.restaurant + (selected ? " · In cart · Review" : " · Add +"),
      );
      line.onclick = action;
    }
  }
  function paintCart() {
    if (!ui.open || !cart) return;
    if (pending && pending.summary.revision !== cart.revision) {
      forget();
      last = "";
      stop();
      state("INTERRUPTED", "Cart changed. Review again.");
    }
    const limit = Math.min(cart.budget, cap ?? cart.budget);
    $("vTotal").textContent = money(cart.total);
    $("vBudget").max = Math.max(1, limit);
    $("vBudget").value = cart.total;
    $("vLeft").textContent =
      money(Math.max(0, limit - cart.total)) + " left of " + money(limit);
    $("vCart").replaceChildren();
    cart.items.forEach((d) => food($("vCart"), d));
    $("vGuard").textContent =
      "Safety Shield · " +
      (cart.items.length
        ? cart.checks?.diet && cart.checks?.listed_allergens
          ? "Diet and listed allergens checked"
          : "Review food restrictions"
        : profile.diet +
          " · " +
          (profile.allergens.length
            ? "Avoid " + profile.allergens.join(", ")
            : "No exclusions set")) +
      ". Kitchen cross-contact is unknown.";
    $("vPreview").hidden = !cart.items.length || !!pending || draft || !granted;
  }
  function wav(blocks, rate) {
    const total = blocks.reduce((n, x) => n + x.length, 0),
      samples = new Float32Array(total);
    let at = 0;
    for (const b of blocks) {
      samples.set(b, at);
      at += b.length;
    }
    const n = Math.floor((total * 16000) / rate),
      buffer = new ArrayBuffer(44 + 2 * n),
      v = new DataView(buffer);
    function tag(i, t) {
      Array.from(t).forEach((c, j) => v.setUint8(i + j, c.charCodeAt(0)));
    }
    tag(0, "RIFF");
    v.setUint32(4, 36 + 2 * n, true);
    tag(8, "WAVEfmt ");
    v.setUint32(16, 16, true);
    v.setUint16(20, 1, true);
    v.setUint16(22, 1, true);
    v.setUint32(24, 16000, true);
    v.setUint32(28, 32000, true);
    v.setUint16(32, 2, true);
    v.setUint16(34, 16, true);
    tag(36, "data");
    v.setUint32(40, 2 * n, true);
    for (let i = 0; i < n; i++) {
      const a = Math.floor((i * rate) / 16000),
        end = Math.max(a + 1, Math.floor(((i + 1) * rate) / 16000));
      let sum = 0;
      for (let j = a; j < end; j++) sum += samples[j];
      v.setInt16(
        44 + 2 * i,
        Math.max(-1, Math.min(1, sum / (end - a))) * 32767,
        true,
      );
    }
    return buffer;
  }
  async function speechApi(path, body, consentType, signal) {
    const response = await fetch("/api/speech/" + path, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + token,
        "X-Voice-Consent": consentType,
        "Content-Type": ["tts", "offline"].includes(consentType)
          ? "application/json"
          : "audio/wav",
      },
      body,
      signal: AbortSignal.any
        ? AbortSignal.any([
            signal,
            AbortSignal.timeout(consentType === "local" ? 35000 : 18000),
          ])
        : signal,
    });
    if (!response.ok)
      throw new Error(
        (await response.json()).detail ||
          "Speech service failed. Try a different engine.",
      );
    return ["tts", "offline"].includes(consentType)
      ? response.blob()
      : response.json();
  }
  class Capture {
    constructor(id) {
      this.id = id;
      this.blocks = [];
      this.levels = new Array(48).fill(0);
    }
    valid() {
      return this.id === seq && !this.closed;
    }
    close() {
      this.closed = true;
      clearTimeout(this.timer);
      clearTimeout(this.pause);
      if (this.rec) {
        this.rec.onend =
          this.rec.onerror =
          this.rec.onresult =
          this.rec.onstart =
            null;
        try {
          this.rec.abort();
        } catch {}
      }
      this.stream?.getTracks().forEach((t) => t.stop());
      this.proc?.disconnect();
      this.ctx?.close().catch(() => {});
      this.blocks = [];
      $("vOrb").style.removeProperty("--level");
      $("vWave").getContext("2d").clearRect(0, 0, 440, 60);
    }
    async start() {
      if (!isSecureContext) throw "insecure";
      if (engine() === "browser" && !native()) throw "unsupported";
      if (!navigator.mediaDevices?.getUserMedia) throw "unsupported";
      if (engine() === "local" && lang() !== "en-IN")
        throw "language-not-supported";
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) throw "unsupported";
      this.ctx = new AC();
      this.ctx.resume().catch(() => {});
      this.timer = setTimeout(
        () => this.valid() && fail("permissionTimeout"),
        22000,
      );
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: engine() === "browser",
            autoGainControl: engine() === "browser",
            channelCount: 1,
          },
        });
      } catch (e) {
        if (e.name !== "NotAllowedError") throw e;
        const perm = await navigator.permissions
          ?.query({ name: "microphone" })
          .catch(() => null);
        throw perm?.state === "denied" ? "not-allowed" : "denied";
      }
      if (!this.valid()) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      this.stream = stream;
      clearTimeout(this.timer);
      stream
        .getTracks()
        .forEach((t) => (t.onended = () => this.valid() && fail("aborted")));
      this.began = now();
      stamp("Mic", this.began - started);
      this.timer = setTimeout(
        () => this.valid() && fail(this.detected ? "timeout" : "no-speech"),
        26000,
      );
      const src = this.ctx.createMediaStreamSource(stream);
      this.proc = this.ctx.createScriptProcessor(2048, 1, 1);
      this.proc.onaudioprocess = (e) =>
        this.pcm(e.inputBuffer.getChannelData(0));
      src.connect(this.proc);
      this.proc.connect(this.ctx.destination);
      if (engine() === "browser") this.browser();
      else this.listening();
    }
    listening() {
      if (this.valid())
        state(
          pending ? "AWAITING_CONFIRMATION" : "LISTENING",
          pending ? "Listening for your decision…" : undefined,
        );
    }
    pcm(frame) {
      if (!this.valid()) return;
      let sum = 0;
      for (let x of frame) sum += x * x;
      const level = Math.sqrt(sum / frame.length);
      this.levels.shift();
      this.levels.push(level);
      const ctx = $("vWave").getContext("2d");
      ctx.clearRect(0, 0, 440, 60);
      ctx.fillStyle = "#c44e32";
      this.levels.forEach((x, i) => {
        const h = Math.min(56, 2 + x * 420);
        ctx.fillRect(i * 9 + 3, 30 - h / 2, 5, h);
      });
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches)
        $("vOrb").style.setProperty("--level", 1 + Math.min(0.15, level));
      if (engine() !== "browser") {
        // Retain a short pre-roll without uploading seconds of room noise.
        this.blocks.push(frame.slice());
        if (
          !this.detected &&
          this.blocks.length * frame.length > this.ctx.sampleRate * 0.85
        )
          this.blocks.shift();
      }
      this.floor ??= 0.004;
      if (level < 0.02) this.floor = 0.95 * this.floor + 0.05 * level;
      if (level > Math.min(0.035, Math.max(0.012, this.floor * 2.6))) {
        if (!this.detected) {
          this.detected = true;
          stamp("First sound", now() - this.began);
        }
        lastSound = this.sound = now();
      }
      if (
        this.detected &&
        now() - this.sound >
          +$("vPause").value + (this.sound - this.began < 750 ? 380 : 0) &&
        engine() !== "browser"
      )
        this.upload();
    }
    async upload() {
      const tail = Math.floor(
        (Math.max(0, now() - this.sound - 400) * this.ctx.sampleRate) /
          1000 /
          this.blocks[0].length,
      );
      const body = wav(
          tail ? this.blocks.slice(0, -tail) : this.blocks,
          this.ctx.sampleRate,
        ),
        at = now();
      this.close();
      state("TRANSCRIBING");
      try {
        const result = await speechApi(
          "transcribe?engine=" +
            engine() +
            "&lang=" +
            (lang() === "auto" || lang() === "mix"
              ? "auto"
              : locale().slice(0, 2)),
          body,
          engine(),
          controller.signal,
        );
        if (this.id !== seq) return;
        if (lang() === "auto")
          spokenLang =
            { hindi: "hi-IN", telugu: "te-IN", hi: "hi-IN", te: "te-IN" }[
              result.language
            ] || "en-IN";
        stamp("STT", now() - at);
        complete(result.text, result.confidence, result.review);
      } catch (e) {
        if (this.id === seq) fail(e);
      }
    }
    browser() {
      const Rec = native(),
        rec = (this.rec = new Rec());
      rec.lang = locale();
      rec.continuous = true;
      rec.interimResults = true;
      rec.onstart = () => this.listening();
      rec.onerror = (e) => {
        if (!this.valid()) return;
        if (e.error === "no-speech" && heard) return done();
        fail(e.error);
      };
      const segments = [];
      let heard = "", final = "",
        confidence = null;
      const done = () => {
        if (!this.valid()) return;
        const ended = this.sound;
        this.close();
        if (ended) stamp("Final after sound", now() - ended);
        if (final) complete(final, confidence);
        else if (heard) complete(heard, null, true);
        else fail("no-speech");
      };
      rec.onresult = (e) => {
        if (!this.valid()) return;
        const start = e.resultIndex ?? 0;
        const incoming = Array.from(e.results);
        const delta = start > 0 && incoming.length <= start;
        for (
          let i = start;
          i < (delta ? start + incoming.length : incoming.length);
          i++
        ) {
          const part = incoming[delta ? i - start : i];
          if (part?.[0] && !segments[i]?.isFinal) segments[i] = part;
        }
        if (!delta) segments.length = incoming.length;
        const parts = segments.filter(Boolean);
        if (!parts.length || parts.length !== segments.length) {
          final = "";
          return;
        }
        heard = $("vHeard").textContent = parts
          .map((x) => x[0].transcript.trim())
          .join(" ");
        clearTimeout(this.pause);
        if (!parts.every((x) => x.isFinal)) {
          final = "";
          // A service can stall with only interim results. Keep the audio tail
          // out of commerce until the user repeats or reviews it.
          const check = () => {
            if (!this.valid()) return;
            if (now() - (this.sound || 0) < 1250) this.pause = setTimeout(check, 300);
            else done();
          };
          this.pause = setTimeout(check, Math.max(2200, +$("vPause").value + 700));
          return;
        }
        final = $("vHeard").textContent.trim();
        confidence = parts.every((x) => x[0].confidence > 0)
          ? Math.min(...parts.map((x) => x[0].confidence))
          : null;
        const trailing =
          /\b(?:i would like|i want|give me|under|without|allergic to|add|make it|do not|don't|of|the|for|and)$/i.test(
            final,
          );
        const pause = +$("vPause").value;
        const quick = /^(?:(?:the )?(first|second|third|last) one|show more|not yet|option (?:one|two|three))\b[.!?]?$/i.test(final);
        const partialCode = pending && /^(confirm|पुष्टि|ఖరారు)(?:[, -]+(?:[0-9]+|zero|one|two|three|four|five|six|seven|eight|nine))*[,. ]*$/i.test(final);
        const silence = partialCode ? Math.max(1850, pause) : quick && pause === 700 ? 420 : pause + (trailing ? 950 : 0);
        const received = now();
        const settle = () => {
          if (!this.valid()) return;
          const left = silence - (now() - Math.max(received, this.sound || 0));
          if (left > 10) this.pause = setTimeout(settle, left);
          else done();
        };
        this.pause = setTimeout(settle, silence);
      };
      rec.onend = done;
      rec.start();
    }
  }
  function listen() {
    if (!ui.open || !active || !granted || busy) return;
    stop();
    $("vFallback").hidden = true;
    controller = new AbortController();
    lastSound = 0;
    started = now();
    stats = {};
    if (!reviewAttempts || $("vReview").hidden) {
      $("vHeard").textContent = "";
      $("vReview").hidden = true;
    }
    state("REQUESTING_PERMISSION");
    const cap = new Capture(seq);
    input = cap;
    cap.start().catch((e) => {
      if (cap.valid()) fail(e);
    });
  }
  // Only invite a fresh utterance. Never forward a guess or replay a mutation.
  let proposed = null;
  function repeatRequest(text, message, uncertain = false) {
    proposed = null;
    const position = /^(?:add )?(?:the )?(first|second|third)(?: one| 1)?[.!?]?$/i.exec(text);
    if (uncertain && position && picking && !pending && engine() === "browser") {
      const index = ["first", "second", "third"].indexOf(position[1].toLowerCase());
      const card = $("vChoices").querySelectorAll("[data-dish]")[index];
      if (card?.dataset.label.startsWith("Add ")) {
        proposed = {card, text};
        message = card.dataset.label + "? Check the dish or repeat the number.";
      }
    }
    $("vSubmit").textContent = proposed ? proposed.card.dataset.label : "Send edited request";
    state("INTERRUPTED", message);
    $("vEdit").value = text;
    $("vReview").hidden = false;
    $("vReview").scrollIntoView({block:"nearest"});
    if (pending) {
      showApproval();
      $("vApproval").scrollIntoView({block:"nearest"});
      return;
    }
    if (silent || engine() !== "browser" || reviewAttempts >= 1) return;
    reviewAttempts++;
    const id = seq;
    delay = setTimeout(() => {
      if (id !== seq || $("vReview").hidden || document.activeElement === $("vEdit")) return;
      speak(proposed ? localized(
        "Did you mean " + proposed.card.dataset.label.slice(4) + "? Say add it, or say the number again.",
        "नंबर फिर से बोलें या डिश चुनें।", "మళ్లీ నంబర్ చెప్పండి లేదా వంటకాన్ని ఎంచుకోండి."
      ) : localized("Could you say that again?", "फिर से बोलेंगे?", "మళ్ళీ చెబుతారా?"), true);
    }, 850);
  }
  $("vEdit").oninput = () => {
    proposed = null;
    $("vSubmit").textContent = "Send edited request";
  };
  $("vEdit").onfocus = () => {
    if (!active || busy) return;
    stop();
    state("INTERRUPTED", "Check the transcript, then send or resume.");
  };
  function complete(raw, confidence, review = false) {
    // Accept four actual digits, or four explicitly spoken digit names.
    // Never infer missing digits, homophones, or an approval from a sentence.
    let text = raw.trim();
    const code = /^(confirm|पुष्टि|ఖరారు)[, ]+(.+?)[.!]?$/i.exec(text);
    if (code) {
      const names = "zero one two three four five six seven eight nine".split(" ");
      const pieces = code[2].toLowerCase().split(/[, -]+/);
      const digits = pieces.map(x => names.includes(x) ? String(names.indexOf(x)) : x).join("");
      if (/^\d{4}$/.test(digits)) text = code[1] + " " + digits;
    }
    if (!text) return fail("no-speech");
    emptyTurns = 0;
    $("vHeard").textContent = text;
    if (draft) {
      finish();
      voiceDraft = true;
      $("input").value = text;
      $("input").focus();
      return;
    }
    // A clipped approval must never go through the editable chat route.
    if (pending && (review || interrupted) && /^(?:yes|confirm|पुष्टि|ఖరారు|[0-9])/i.test(text)) {
      interrupted = false;
      showApproval();
      state("INTERRUPTED", "I missed part of that. Review your order, then tap the approval button or resume the mic.");
      $("vApproval").scrollIntoView({block:"center"});
      return;
    }
    if (
      review ||
      interrupted ||
      /^(?:of |i would like to save |.*\b(?:under|allergic to|without|not|do not|give me|make it)$)/i.test(
        text,
      )
    ) {
      interrupted = false;
      repeatRequest(text, "Check the complete request before sending.");
      return;
    }
    // These commands are local controls, never instructions to commerce.
    const command = text.toLowerCase().replace(/[.!?]+$/, "").trim();
    if (/^(?:stop listening|mute (?:the )?mic|pause listening)$/.test(command)) {
      stop();
      state("INTERRUPTED", "Mic paused. Tap Resume mic to continue.");
      return;
    }
    if (last && !silent && /^(?:repeat(?: that)?|say that again|can you repeat that|come again|फिर से बोलो|మళ్ళీ చెప్పు)$/.test(command)) {
      reviewAttempts = 0;
      $("vReview").hidden = true;
      speak(last, true);
      return;
    }
    if (proposed && /^(?:yes,? )?add (?:it|that)$/.test(command)) {
      const {card, text: heard} = proposed;
      if (!pending && picking && confidence >= 0.83 && engine() === "browser" &&
          $("vChoices").contains(card) && $("vEdit").value === heard) {
        card.click();
      } else {
        repeatRequest(text, "Tap the dish or say its number again.");
      }
      return;
    }
    if (proposed && /^(yes|okay|go ahead)$/.test(command)) {
      state("INTERRUPTED", "Tap the dish or say its number again.");
      return;
    }
    proposed = null;
    const sensitive =
      picking ||
      /\d|₹|clear|remove|replace|make it|double|groundnut|moongfali|जोड़|పల్లీ|అలెర్జీ|allerg|hundred|thousand|sau|nahi|without|exclude|मूंगफली|एलर्जी|వేరుశెనగ|अंडा|పాలు|peanut|nut|milk|dairy|gluten|soy|egg|shellfish|under|budget|add|two|three|four|first|second|third|rupee|cheyyi|karo|hata|रुप|జోడించు/i.test(
        text,
      );
    if (
      pending &&
      (/^(?:yes|ha|confirm|पुष्टि|ఖరారు|हाँ|అవును)/i.test(text) ||
        /^(?:please )?(?:go ahead|checkout|check out|(?:place|approve|submit) (?:my |this |the )?order)(?: please)?$/.test(command)) &&
      !/but|lekin|remove|wait|change/i.test(text)
    ) {
      if (
        engine() !== "browser" ||
        confidence < 0.93 ||
        !/^(confirm|पुष्टि|ఖరారు) \d{4}$/i.test(text) ||
        text.split(" ")[1] !== pending.challenge ||
        !pending.read
      ) {
        if (!silent && engine() === "browser" && pending.read && pending.challenge && reviewAttempts++ < 1) {
          const digits = pending.challenge.split("").join(", ");
          $("vReply").textContent = "Still in your cart. Say the confirmation phrase below or tap Confirm order.";
          speak(localized("Your order is still pending. Say confirm, then ", "पुष्टि बोलें, फिर ", "ఖరారు అని చెప్పి ") + digits + ".", true);
        } else {
          $("vApproval").scrollIntoView({block:"center"});
          state("INTERRUPTED", "Use the approval button or resume the mic to make a change.");
        }
        return;
      }
    } else if (
      (confidence != null && confidence < 0.65) ||
      (sensitive && (confidence == null || confidence < 0.83))
    ) {
      repeatRequest(text, "Check what I heard before sending.", true);
      return;
    }
    turn(text, engine(), confidence);
  }
  function localized(en, hi, te) {
    return locale() === "te-IN"
      ? te
      : locale() === "hi-IN" || lang() === "mix"
        ? hi
        : en;
  }
  function spoken(text, options, q) {
    if (q) {
      const items = q.items.map((d) => d.quantity + " " + d.name).join(", "),
        r = q.items[0].restaurant;
      const price = q.total,
        mins = q.eta_minutes,
        address = q.address + ", " + q.city;
      const next = q.requires_second_confirmation
        ? localized(
            "Approve this review first. Another confirmation will be required.",
            "दूसरी पुष्टि भी ज़रूरी होगी।",
            "మరోసారి నిర్ధారణ అవసరం.",
          )
        : "";
      return (
        localized(
          `From ${r}. ${items}. Total ${price} rupees. Delivery to ${address} in about ${mins} minutes.`,
          `${r} से ${items}। कुल ${price} रुपये। ${address} पर करीब ${mins} मिनट में डिलीवरी।`,
          `${r} నుంచి ${items}. మొత్తం ${price} రూపాయలు. ${address} కి సుమారు ${mins} నిమిషాల్లో డెలివరీ.`,
        ) +
        " " +
        next
      );
    }
    if (options?.length && !/^(No |Only )/.test(text)) {
      if (options.length > 1) {
        const names = options.map(d => d.name);
        const list = options.map((d, i) => {
          const shop = names.indexOf(d.name) !== names.lastIndexOf(d.name)
            ? " " + d.restaurant : "";
          return (i + 1) + ", " + d.name + shop + ", " + d.price +
            localized(" rupees", " रुपये", " రూపాయలు");
        });
        return list.join(". ") + localized(
          ". Which one would you like?", ". कौन सा चाहिए?", ". ఏది కావాలి?"
        );
      }
      const {name, price, eta_minutes: mins} = options[0];
      return localized(
        `${name}, ${price} rupees, about ${mins} minutes. Would you like that?`,
        `${name}, ${price} रुपये, करीब ${mins} मिनट। इसे जोड़ूँ?`,
        `${name}, ${price} రూపాయలు, సుమారు ${mins} నిమిషాలు. జోడించనా?`,
      );
    }
    if (
      text.includes("(tie)") &&
      /^(Lowest price|Fastest|Highest rating)/.test(text)
    ) {
      const names = Array.from(
        text.matchAll(/Option (\d+) ·/g),
        (m) => m[1],
      ).join(", ");
      const value = text.startsWith("Lowest")
        ? text.match(/₹(\d+)/)?.[1] + " " + localized("rupees", "रुपये", "రూపాయలు")
        : text.startsWith("Fastest")
          ? text.match(/(\d+) min/)?.[1] +
            " " +
            localized("minutes", "मिनट", "నిమిషాలు")
          : localized("rating", "रेटिंग", "రేటింగ్") +
            " " +
            text.match(/★ ([\d.]+)/)?.[1];
      if (!value.includes("undefined"))
        return localized(
          `Options ${names} tie at ${value}. Which one would you like?`,
          `विकल्प ${names} बराबर हैं। ${value}। कौन सा चाहिए?`,
          `${names} సమానం. ${value}. ఏది కావాలి?`,
        );
    }
    if (text.includes("Price difference ₹")) {
      const gap = text.match(
        /Price difference ₹(\d+) · delivery difference (\d+) min/,
      );
      if (gap)
        return localized(
          `The two options differ by ${gap[1]} rupees and ${gap[2]} minutes.`,
          `अंतर ${gap[1]} रुपये और ${gap[2]} मिनट का है।`,
          `తేడా ${gap[1]} రూపాయలు, ${gap[2]} నిమిషాలు.`,
        );
    }
    if (text.startsWith("Order placed"))
      return localized(
        "Your simulated order was placed.",
        "आपका डेमो ऑर्डर हो गया।",
        "మీ డెమో ఆర్డర్ పూర్తయింది.",
      );
    if (/^(Nothing ordered|No order placed)/.test(text))
      return localized("No order placed.", "ऑर्डर नहीं किया।", "ఆర్డర్ చేయలేదు.");
    if (/^(Lowest price|Fastest|Highest rating)/.test(text)) {
      text = text
        .replace(
          "Lowest price",
          localized("Lowest price", "सबसे सस्ता", "అతి తక్కువ ధర"),
        )
        .replace("Fastest", localized("Fastest", "सबसे जल्दी", "త్వరగా"))
        .replace(
          "Highest rating",
          localized("Highest rating", "सबसे अच्छी रेटिंग", "అత్యధిక రేటింగ్"),
        );
    }
    return text
      .replace(/^[A-Z_]+:\s*/, "")
      .replace(/₹([\d,]+)/g, "$1 " + localized("rupees", "रुपये", "రూపాయలు"))
      .replace(/\bmin\b/g, localized("minutes", "मिनट", "నిమిషాలు"))
      .replace(/★/g, localized("rating", "रेटिंग", "రేటింగ్"))
      .replace(/[·/]/g, ", ")
      .replace(/×/g, " ")
      .slice(0, 550);
  }
  function showApproval() {
    if (!pending) return;
    $("vApproval").hidden = false;
    $("vYes").disabled = false;
    $("vYes").textContent = pending.summary.requires_second_confirmation
      ? "Approve first review"
      : "Confirm order · " + money(pending.summary.total);
    $("vCode").textContent =
      pending.read && engine() === "browser"
        ? "Say “" +
          localized("confirm", "पुष्टि", "ఖరారు") +
          " " +
          pending.challenge +
          "” or use the button."
        : "Use the button to approve.";
  }
  async function turn(text, source = "button", confidence = null) {
    proposed = null;
    if (busy || !ui.open || !granted) return;
    reviewAttempts = 0;
    $("vFallback").hidden = true;
    const prior = pending;
    if (source === "button" && text !== "yes") source = "browser";
    stop();
    forget();
    active = true;
    const id = seq,
      at = now();
    controller = new AbortController();
    state("PROCESSING");
    const label =
      source === "card"
        ? $("vChoices").querySelector('[data-dish="' + text.slice(5) + '"]')
            ?.dataset.label || "Review dish"
        : text;
    $("vHeard").textContent = label;
    $("vReply").textContent = "";
    const previousCards = [...$("vChoices").children];
    $("vChoices").replaceChildren();
    $("vReview").hidden = true;
    $("vPreview").hidden = true;
    let placed = false, response, nearby,
      options,
      shortlist,
      cartEdit,
      focus,
      tools = 0,
      plans;
    try {
      const result = await send(text, label, {
        signal: AbortSignal.any
          ? AbortSignal.any([controller.signal, AbortSignal.timeout(30000)])
          : controller.signal,
        approval: prior?.approval,
        metadata: {
          turn: crypto.randomUUID(),
          source,
          confidence,
          final: true,
          awaiting: !!prior,
        },
        event: (e) => {
          if (id !== seq) return;
          if (e.tool) {
            ui.dataset.conversation = e.tool === "search_restaurants" ? "SEARCHING" : e.tool === "add_to_cart" ? "UPDATING_CART" : "PROCESSING";
            state("PROCESSING", progress[e.tool] || "Working on your request…");
          }
          if (e.finished === "place_order" && e.ok) placed = true;
          if (e.finished) {
            tools += e.ms;
            stamp("Tools", tools);
          }
          if (e.planner) stamp(e.planner, e.provider_ms || 0);
          if (e.restaurants) nearby = e;
          if (e.options) options = e.options;
          if (e.shortlist) {
            shortlist = e.shortlist;
            cartEdit = e.cart_edit;
            focus = e.focus_id;
          }
          if (e.plans) plans = e.plans;
          if (e.selected_id) focus = e.selected_id;
          if (e.intent_ms != null) stamp("Resolve", e.intent_ms);
          if (e.text) {
            response = e;
            ui.dataset.conversation = e.phase || "IDLE";
            if (e.summary) {
              $("vQuote").textContent = spoken("", null, e.summary);
              $("vApproval").hidden = false;
              $("vYes").disabled = true;
              $("vCode").textContent = "Review the details before confirming.";
            }
          }
        },
      });
      if (id !== seq) return;
      if (!result || !response)
        throw Error(
          "Connection interrupted. Review your cart before retrying.",
        );
      stamp("Agent", now() - at);
      // Only a successful placement in this turn ends the voice session.
      // Keep the receipt and order tracking in the underlying conversation.
      if (placed) {
        $("vReply").textContent = result.answer;
        paintCart();
        finish();
        return;
      }
      picking = ["AWAITING_SELECTION", "AWAITING_CLARIFICATION"].includes(
        response.phase,
      );
      if (!result.ready) forget();
      // A clarification or safety response may have no new result event.
      // Use the server's current choices, never stale cards from another turn.
      if (picking && !options && !shortlist && !nearby && !plans && response.voice_choices?.length) {
        shortlist = response.voice_choices;
        cartEdit = response.voice_edit;
      }
      $("vReply").textContent = result.ready
        ? "In your cart · " +
          money(response.summary.total) +
          " · Review your order below."
        : result.answer;
      if (nearby) {
        node($("vChoices"), "p", "Say a number to open a menu.", "vHint");
        restaurantChoices($("vChoices"), nearby, text => turn(text, "review"));
      }
      const visible = options || shortlist || [];
      if (visible.length > 1)
        node(
          $("vChoices"),
          "p",
          visible.length === 3
            ? "Say “first one”, “second one” or “third one” to choose."
            : "Say an option number or tap a dish.",
          "vHint",
        );
      for (const [i, d] of visible.entries()) {
        food(
          $("vChoices"),
          d,
          () => turn("Pick " + d.id, "card"),
          result.ready ? null : i + 1,
          result.ready,
        );
        const button = $("vChoices").lastElementChild;
        if (cartEdit) button.lastElementChild.lastElementChild.textContent = d.restaurant + " · Select for edit";
        button.dataset.dish = d.id;
        button.dataset.label = (result.ready ? "Review " : cartEdit ? "Edit " : "Add ") + d.name;

        if (d.id === focus)
          $("vChoices").lastElementChild.classList.add("vFocused");
      }
      if (plans?.length)
        plans.forEach((p, i) =>
          node(
            $("vChoices"),
            "p",
            (i + 1) + ". " + p.title +
              " · " +
              p.restaurant +
              " · " +
              money(p.total) +
              " · " +
              p.eta +
              " min",
          ),
        );
      if (result.ready) ui.scrollTop = 0;
      if (result.ready) {
        pending = { ...response, read: false };
        $("vReviewNow").textContent = "Review order · " + money(response.summary.total);
        $("vReviewNow").hidden = false;
        $("vQuote").textContent = spoken("", null, response.summary);
        expiry = setTimeout(
          () => {
            if (!pending) return;
            forget();
            stop();
            last = "";
            paintCart();
            state("INTERRUPTED", "Preview expired. Please review again.");
          },
          Math.max(0, response.summary.expires_at * 1000 - Date.now()),
        );
      }
      paintCart();
      const choices = response.phase === "AWAITING_CLARIFICATION" && !cartEdit ? shortlist : options;
      last = spoken(result.answer, choices, pending?.summary);
      if (response.phase === "AWAITING_CLARIFICATION" && !cartEdit &&
          shortlist?.length && locale() === "en-IN" && lang() !== "mix") {
        const names = shortlist.map(d => d.name);
        if (names.length === 2 && names[0] !== names[1]) {
          last = "Which did you mean? First, " + names[0] + ". Or second, " + names[1] + "?";
        } else if (names.length === 1) {
          last = result.answer;
        }
      }
      if (nearby) {
        last = nearby.restaurants.map((r, i) =>
          (i + 1) + ", " + r.name + ", " + r.km.toFixed(1) +
          localized(" kilometres", " किलोमीटर", " కిలోమీటర్లు")
        ).join(". ") + localized(". Which menu would you like?", ". कौन सा मेन्यू दिखाऊँ?", ". ఏ మెనూ చూపించాలి?");
      }
      if (plans?.length) last = plans.map((p,i) => (i+1) + ". " + p.title + ", " + p.total + " rupees.").join(" ") + " Which plan?";
      if (pending && engine() === "browser" && pending.challenge && !silent) {
        const digits = pending.challenge.split("").join(", ");
        last += localized(
          " To approve, say confirm followed by these digits. ",
          " पुष्टि के लिए पुष्टि बोलें और फिर ये अंक। ",
          " ఖరారు చేయడానికి ఖరారు అని చెప్పి ఈ అంకెలు చెప్పండి. "
        ) + digits + ".";
      }
      if (pending && engine() !== "browser")
        last += localized(" Tap the approval button after review.", " जाँच कर बटन दबाएँ।", " చూసి బటన్ నొక్కండి.");
      if (nearby || visible.length > 1)
        $("vChoices").scrollIntoView({block: "nearest"});
      if (silent) {
        showApproval();
        listen();
      } else speak(last, true, at);
    } catch (e) {
      if (id === seq) {
        if (placed) {
          finish();
          refresh().catch(error);
          return;
        }
        if (!response) $("vChoices").replaceChildren(...previousCards);
        fail(e);
        refresh().catch(() => {});
      }
    }
  }
  function speak(text, resume, at = now()) {
    if (!text || busy || !granted || silent) return;
    $("vFallback").hidden = true;
    if (pending) {
      pending.read = false;
      $("vYes").disabled = true;
      $("vCode").textContent = "Reviewing your order…";
    }
    stop();
    const id = seq,
      signal = (controller = new AbortController()).signal;
    let timer, startTimer;
    play = () => { clearTimeout(timer); clearTimeout(startTimer); };
    state("PROCESSING", "Preparing speech…");
    $("vSpeak").hidden = false;
    const onstart = () => {
      if (id !== seq || ended) return;
      clearTimeout(startTimer);
      state("SPEAKING");
      watchSpeech(id);
      stamp("First speech", now() - at);
      if (lastSound) stamp("Sound to reply", now() - lastSound);
    };
    let ended = false;
    const end = (ok) => {
      if (id !== seq || ended) return;
      ended = true;
      readingOption();
      clearTimeout(startTimer);
      endMonitor();
      clearTimeout(timer);
      if (pending) {
        pending.read = ok;
        showApproval();
      }
      stamp("Reply complete", now() - at);
      if (lastSound) stamp("Sound to finish", now() - lastSound);
      if (!ok) {
        if (settings.device_fallback && $("vSpeaker").value !== "offline") {
          const fallback = $("vFallback");
          fallback.hidden = false;
          fallback.textContent = "Replay with Twiggy’s basic server voice";
          fallback.onclick = () => {
            fallback.hidden = true;
            if (!$("vSpeaker").querySelector('[value="offline"]')) speakers();
            $("vSpeaker").value = "offline";
            speak(text, resume);
          };
        }
        state(
          "INTERRUPTED",
          "No playback. Try Replay or choose a device voice.",
        );
        return;
      }
      if (!resume) {
        state("INTERRUPTED");
        return;
      }
      state("INTERRUPTED", "Ready for your next request");
      delay = setTimeout(() => {
        if (id === seq) listen();
      }, 200);
    };
    const device = () => {
      if (id !== seq || ended) return;
      if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
        end(false);
        return;
      }
      const pieces = text.split(/(?<=[.!?।])\s+/u);
      const next = () => {
        if (id !== seq) return;
        if (!pieces.length) {
          end(true);
          return;
        }
        const u = new SpeechSynthesisUtterance(pieces.shift());
        u.lang = locale();
        u.rate = +$("vRate").value;
        const chosen = voiceList[$("vSpeaker").value];
        const available = speechSynthesis.getVoices?.() || [];
        const exact = available.filter(v => v.lang.replace("_","-").toLowerCase() === u.lang.toLowerCase());
        const preferred = chosen || exact.find(v => /natural|neural|premium/i.test(v.name)) || exact[0];
        if (preferred) u.voice = preferred;
        u.onstart = () => {
          if (id !== seq || ended) return;
          if (ui.dataset.state !== "SPEAKING") onstart();
          readingOption(Number(/^(\d+), /.exec(u.text)?.[1]));
        };
        u.onend = next;
        u.onerror = () => end(false);
        play = () => {
          clearTimeout(timer);
          clearTimeout(startTimer);
          u.onend = u.onerror = u.onstart = null;
          window.speechSynthesis.cancel();
        };
        if (ui.dataset.state !== "SPEAKING") {
          startTimer = setTimeout(() => {
            if (id !== seq || ended) return;
            play?.();
            end(false);
          }, 4200);
        }
        try {
          if (speechSynthesis.paused) speechSynthesis.resume();
          speechSynthesis.speak(u);
        } catch { end(false); }
      };
      next();
    };
    timer = setTimeout(() => {
      if (id === seq) {
        play?.();
        end(false);
      }
    }, 60000);
    const offline = $("vSpeaker").value === "offline";
    if (!offline && $("vSpeaker").value !== "external") {
      device();
      return;
    }
    speechApi(
      offline ? "offline" : "speak",
      JSON.stringify({ text, language: locale().slice(0, 2) }),
      offline ? "offline" : "tts",
      signal,
    )
      .then((blob) => {
        if (id !== seq) return;
        const url = URL.createObjectURL(blob),
          audio = new Audio(url);
        audio.playbackRate = +$("vRate").value;
        play = () => {
          clearTimeout(timer);
          audio.onplaying = audio.onended = audio.onerror = null;
          audio.pause();
          audio.removeAttribute("src");
          URL.revokeObjectURL(url);
        };
        audio.onplaying = onstart;
        audio.onended = () => {
          URL.revokeObjectURL(url);
          end(true);
        };
        audio.play().catch(() => {
          URL.revokeObjectURL(url);
          device();
        });
      })
      .catch(device);
  }
  $("talkGenie").onclick = () => open(false);
  $("mic").onclick = () => open(true);
  $("vConversation").onclick = () => {
    draft = false;
    $("vSound").hidden = false;
    consent();
    $("vGo").click();
  };
  $("vGo").onclick = () => {
    if (active || busy) return;
    emptyTurns = reviewAttempts = 0;
    granted = active = true;
    $("vFallback").hidden = true;
    $("vConsent").hidden = true;
    $("vPrefs").hidden = true;
    $("vSettings").setAttribute("aria-expanded", "false");
    if (lang() !== "auto") $("lang").value = locale();
    paintCart();
    listen();
  };
  $("vSettings").onclick = () => {
    const prefs = $("vPrefs");
    prefs.hidden = !prefs.hidden;
    $("vSettings").setAttribute("aria-expanded", String(!prefs.hidden));
    if (!prefs.hidden && active) reset();
  };
  for (const k of ["vLang", "vEngine", "vSpeaker"]) {
    $(k).onchange = () => {
      if (lang() === "auto") $("vEngine").value = "whisper";
      reset();
    };
  }
  $("vMute").onclick = () => {
    if (ui.dataset.state === "INTERRUPTED") {
      reviewAttempts = emptyTurns = 0;
      active = true;
      listen();
      return;
    }
    stop();
    state("INTERRUPTED");
  };
  $("vSubmit").onclick = () => {
    if ($("vEdit").value.trim()) turn($("vEdit").value.trim(), "review", null);
  };
  $("vSound").onclick = () => {
    silent = !silent;
    $("vSound").setAttribute("aria-pressed", String(silent));
    $("vSound").textContent = silent ? "Unmute replies" : "Mute replies";
    if (silent && !$("vSpeak").hidden) $("vSpeak").click();
    $("vReplay").disabled =
      silent ||
      !last ||
      busy ||
      !granted ||
      ui.dataset.state === "TRANSCRIBING";
  };
  $("vReplay").onclick = () => speak(last, true);
  $("vSpeak").onclick = () => {
    stop();
    showApproval();
    listen();
  };
  $("vReviewNow").onclick = () => {
    if (!pending || busy) return;
    stop();
    showApproval();
    state("INTERRUPTED", "Check the items and total before approving.");
    $("vApproval").scrollIntoView({block:"center"});
    $("vNo").focus({preventScroll:true});
  };
  $("vPreview").onclick = () => turn("show my cart", "review");
  $("vYes").onclick = () => {
    if (pending && !busy && !$("vYes").disabled) {
      $("vYes").disabled = true;
      turn("yes");
    }
  };
  $("vNo").onclick = () => turn("not yet");
  $("vEnd").onclick = finish;
  $("vText").onclick = () => {
    const heard = $("vReview").hidden ? "" : $("vEdit").value;
    finish();
    showChat(true);
    if (heard) {
      voiceDraft = true;
      $("input").value = heard;
    }
    $("input").focus();
  };
  ui.oncancel = (e) => {
    e.preventDefault();
    finish();
  };
  ui.onclose = () => {
    if (!ui.open && ui.dataset.state !== "ENDED") finish();
  };
  window.addEventListener("genie-cart", paintCart);
  window.addEventListener("pagehide", finish);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && ui.open) finish();
  });
  window.addEventListener("offline", () => {
    if (ui.open) fail("network");
  });
})();
