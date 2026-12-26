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
  function stop() {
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
    $("vApproval").hidden = true;
    $("vCode").textContent = "";
  }
  function finish() {
    active = false;
    granted = false;
    stop();
    forget();
    state("ENDED");
    if (ui.open) ui.close();
  }
  function fail(e) {
    if (!ui.open) return;
    stop();
    active = false;
    granted = false;
    const key = e.name || e;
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
      local: "Your audio goes to Twiggy’s English recognizer on this server.",
      whisper:
        "Your audio goes through Twiggy to Groq Whisper for transcription.",
    }[engine()];
    $("vPrivacy").textContent =
      label +
      " Twiggy does not save audio. " +
      (draft
        ? "Review your draft before sending."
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
    const id = seq;
    api("speech/config")
      .then((conf) => {
        if (!ui.open || seq !== id || granted) return;
        settings = conf;
        if (conf.local)
          $("vEngine").add(new Option("Twiggy · English", "local"));
        if (conf.whisper) {
          $("vEngine").add(new Option("Groq Whisper", "whisper"));
          $("vLang").querySelector("[value=auto]").disabled = false;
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
  function food(root, d, action) {
    const line = node(root, action ? "button" : "div", "", "vFood");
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
        d.rating,
    );
    if (action) {
      node(words, "small", d.restaurant + " · Add +");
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
            noiseSuppression: true,
            autoGainControl: true,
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
          this.blocks.length * frame.length > this.ctx.sampleRate * 0.55
        )
          this.blocks.shift();
      }
      if (level > 0.018) {
        if (!this.detected) {
          this.detected = true;
          stamp("First sound", now() - this.began);
        }
        lastSound = this.sound = now();
      }
      if (
        this.detected &&
        now() - this.sound > +$("vPause").value &&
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
        complete(result.text, result.confidence);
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
        if (this.valid()) fail(e.error);
      };
      let final = "",
        confidence = null;
      const done = () => {
        if (!this.valid()) return;
        const ended = this.sound;
        this.close();
        if (ended) stamp("Final after sound", now() - ended);
        if (final) complete(final, confidence);
        else fail("no-speech");
      };
      rec.onresult = (e) => {
        if (!this.valid()) return;
        const parts = Array.from(e.results);
        $("vHeard").textContent = parts.map((x) => x[0].transcript).join(" ");
        clearTimeout(this.pause);
        if (!parts.every((x) => x.isFinal)) {
          final = "";
          return;
        }
        final = $("vHeard").textContent.trim();
        confidence = parts.every((x) => x[0].confidence > 0)
          ? Math.min(...parts.map((x) => x[0].confidence))
          : null;
        this.pause = setTimeout(
          done,
          Math.max(160, +$("vPause").value - (now() - (this.sound || now()))),
        );
      };
      rec.onend = done;
      rec.start();
    }
  }
  function listen() {
    if (!ui.open || !active || !granted || busy) return;
    stop();
    controller = new AbortController();
    lastSound = 0;
    started = now();
    stats = {};
    $("vHeard").textContent = "";
    $("vReview").hidden = true;
    state("REQUESTING_PERMISSION");
    const cap = new Capture(seq);
    input = cap;
    cap.start().catch((e) => {
      if (cap.valid()) fail(e);
    });
  }
  function complete(raw, confidence) {
    const text = raw.trim();
    if (!text) return fail("no-speech");
    $("vHeard").textContent = text;
    if (draft) {
      finish();
      voiceDraft = true;
      $("input").value = text;
      $("input").focus();
      return;
    }
    const sensitive =
      /\d|₹|clear|remove|replace|make it|double|groundnut|moongfali|जोड़|పల్లీ|అలెర్జీ|allerg|hundred|thousand|sau|nahi|without|exclude|मूंगफली|एलर्जी|వేరుశెనగ|अंडा|పాలు|peanut|nut|milk|dairy|gluten|soy|egg|shellfish|under|budget|add|two|three|four|first|second|third|rupee|cheyyi|karo|hata|रुप|జోడించు/i.test(
        text,
      );
    if (
      pending &&
      /^(?:yes|ha|confirm|पुष्टि|ఖరారు|हाँ|అవును)/i.test(text) &&
      !/but|lekin|remove|wait|change/i.test(text)
    ) {
      if (
        engine() !== "browser" ||
        confidence < 0.93 ||
        !text.includes(pending.challenge) ||
        !pending.read
      ) {
        state(
          "INTERRUPTED",
          "Please use the approval button or say ‘not yet’.",
        );
        return;
      }
    } else if (
      (confidence != null && confidence < 0.65) ||
      (sensitive && (confidence == null || confidence < 0.83))
    ) {
      state("INTERRUPTED", "Check what I heard before sending.");
      $("vEdit").value = text;
      $("vReview").hidden = false;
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
        : localized(
            "Do you want to place this order?",
            "क्या ऑर्डर कर दूँ?",
            "ఆర్డర్ చేయాలా?",
          );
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
      const best = options.reduce((a, b) =>
        a.eta_minutes <= b.eta_minutes ? a : b,
      );
      const name = best.name,
        price = best.price,
        mins = best.eta_minutes;
      const intro =
        options.length > 1
          ? localized("Fastest match. ", "सबसे जल्दी। ", "త్వరగా వచ్చేది. ")
          : "";
      return (
        intro +
        localized(
          `${name}, ${price} rupees, about ${mins} minutes. Say “add that” or choose another.`,
          `${name}, ${price} रुपये, करीब ${mins} मिनट। कौन सा चाहिए?`,
          `${name}, ${price} రూపాయలు, సుమారు ${mins} నిమిషాలు. ఏది కావాలి?`,
        )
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
      : "Confirm order";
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
    if (busy || !ui.open || !granted) return;
    const prior = pending;
    if (source === "button" && text !== "yes") source = "browser";
    stop();
    forget();
    active = true;
    const id = seq,
      at = now();
    controller = new AbortController();
    state("PROCESSING");
    $("vHeard").textContent = text;
    $("vReply").textContent = "";
    $("vChoices").replaceChildren();
    $("vReview").hidden = true;
    $("vPreview").hidden = true;
    let response,
      options,
      shortlist,
      focus,
      tools = 0,
      plans;
    try {
      const result = await send(text, text, {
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
          if (e.tool)
            state("PROCESSING", progress[e.tool] || "Working on your request…");
          if (e.finished) {
            tools += e.ms;
            stamp("Tools", tools);
          }
          if (e.planner) stamp(e.planner, e.provider_ms || 0);
          if (e.options) options = e.options;
          if (e.shortlist) {
            shortlist = e.shortlist;
            focus = e.focus_id;
          }
          if (e.plans) plans = e.plans;
          if (e.text) response = e;
        },
      });
      if (id !== seq) return;
      if (!result || !response)
        throw Error(
          "Connection interrupted. Review your cart before retrying.",
        );
      stamp("Agent", now() - at);
      $("vReply").textContent = result.ready
        ? "Review your order below."
        : result.answer;
      for (const d of options || shortlist || []) {
        food($("vChoices"), d, () => turn("Pick " + d.id, "card"));
        if (d.id === focus)
          $("vChoices").lastElementChild.classList.add("vFocused");
      }
      if (plans?.length)
        plans.forEach((p) =>
          node(
            $("vChoices"),
            "p",
            p.title +
              " · " +
              p.restaurant +
              " · " +
              money(p.total) +
              " · " +
              p.eta +
              " min",
          ),
        );
      if (result.ready) {
        pending = { ...response, read: false };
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
      last = spoken(result.answer, options, pending?.summary);
      if (silent) {
        showApproval();
        listen();
      } else speak(last, true, at);
    } catch (e) {
      if (id === seq) {
        fail(e);
        refresh().catch(() => {});
      }
    }
  }
  function speak(text, resume, at = now()) {
    if (!text || busy || !granted || silent) return;
    stop();
    const id = seq,
      signal = (controller = new AbortController()).signal;
    let timer;
    play = () => clearTimeout(timer);
    state("PROCESSING", "Preparing speech…");
    $("vSpeak").hidden = false;
    const onstart = () => {
      if (id !== seq || ended) return;
      state("SPEAKING");
      stamp("First speech", now() - at);
      if (lastSound) stamp("Sound to reply", now() - lastSound);
    };
    let ended = false;
    const end = (ok) => {
      if (id !== seq || ended) return;
      ended = true;
      clearTimeout(timer);
      if (pending) {
        pending.read = ok;
        showApproval();
      }
      stamp("Reply complete", now() - at);
      if (lastSound) stamp("Sound to finish", now() - lastSound);
      if (!ok) {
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
      }, 400);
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
        if (chosen) u.voice = chosen;
        u.onstart = () => {
          if (ui.dataset.state !== "SPEAKING") onstart();
        };
        u.onend = next;
        u.onerror = () => end(false);
        play = () => {
          clearTimeout(timer);
          u.onend = u.onerror = u.onstart = null;
          window.speechSynthesis.cancel();
        };
        speechSynthesis.speak(u);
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
  $("vGo").onclick = () => {
    if (active || busy) return;
    granted = active = true;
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
  $("vPreview").onclick = () => turn("show my cart", "review");
  $("vYes").onclick = () => {
    if (pending && !busy) turn("yes");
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
