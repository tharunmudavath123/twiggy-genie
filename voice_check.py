"""Controlled browser events for session lifecycle. No real microphone required."""

import os
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    t = b.new_page(viewport={"width": 360, "height": 800})
    errors = []
    t.on("pageerror", lambda e: errors.append(str(e)))
    t.add_init_script("""window.tracks=[]; window.answers=0;
    navigator.mediaDevices.getUserMedia=async()=>{
      if(window.denied)throw new DOMException('denied','NotAllowedError');
      const ctx=new AudioContext(), dest=ctx.createMediaStreamDestination(),stream=dest.stream;
      if(window.trigger) {
        stream.getAudioTracks()[0].getSettings=()=>({echoCancellation:true});
        const tone=ctx.createOscillator();tone.connect(dest);
        window.interruptReply=()=>{tone.start();tone.stop(ctx.currentTime+1)};
        window.trigger=false;
      }
      tracks.push(...stream.getTracks());return stream
    };
    window.SpeechRecognition=class {
      start(){window.rec=this;this.onstart()}
      abort(){this.stopped=true}
    };
    window.say=(transcript,confidence=.99)=>{
      let r=rec, done=r.onend;
      r.onresult({results:[Object.assign([{transcript,confidence}],{isFinal:true})]});
      done();done()
    };
    Object.defineProperty(window,'speechSynthesis',{value:{
      getVoices(){return []},cancel(){window.cancelled=true},
      speak(u){window.currentSpeech=u;(window.utteranceLog ||= []).push(u.text);window.utterance=u.text;answers++;window.cancelled=false;u.onstart();if(!window.hold)setTimeout(()=>u.onend?.(),30)}
    }});
    window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
    """)
    t.goto("http://127.0.0.1:8000")
    t.wait_for_selector("#extra .meal")
    t.click("#talkGenie")

    def wait(state):
        t.wait_for_selector(f'#studio[data-state="{state}"]', timeout=10000)

    def ended():
        t.wait_for_function("!studio.open && studio.dataset.state==='ENDED'")
        t.wait_for_selector("#tracking")
        count = t.evaluate("[answers,tracks.length]")
        t.wait_for_timeout(500)
        assert count == t.evaluate("[answers,tracks.length]")
        assert t.evaluate("tracks.every(x=>x.readyState==='ended') && rec.stopped && cancelled")
        assert not t.locator("#vCart .vFood").count()

    def reopen():
        t.click("#talkGenie")
        t.click("#vGo")
        wait("LISTENING")

    for w in [360, 390, 430, 768, 1024, 1440, 1920]:
        t.set_viewport_size(dict(width=w, height=844))
        assert t.evaluate("studio.scrollWidth<=studio.clientWidth+1"), w
    t.evaluate("window.denied=true")
    t.click("#vGo")
    wait("ERROR")
    assert "ermission" in t.inner_text("#vStatus") or "blocked" in t.inner_text(
        "#vStatus"
    )
    t.evaluate("window.denied=false")
    t.click("#vGo")
    wait("LISTENING")
    t.evaluate("rec.onerror({error:'network'})")
    wait("ERROR")
    assert "connection" in t.inner_text("#vStatus")
    t.click("#vGo")
    wait("LISTENING")
    t.evaluate("window.hold=true;say('show veg food under 500')")
    wait("SPEAKING")
    assert t.evaluate("tracks.every(x=>x.readyState==='ended')")
    t.click("#vSpeak")
    wait("LISTENING")
    assert t.evaluate("window.cancelled")
    t.evaluate("window.hold=false;say('budget 400')")
    wait("LISTENING")
    assert "400" in t.inner_text("#vLeft")
    t.evaluate("say('add the first one',.5)")
    wait("INTERRUPTED")
    assert t.is_visible("#vReview")
    t.click("#vSubmit")
    wait("AWAITING_CONFIRMATION")
    assert t.locator("#vCart .vFood").count() == 1
    t.evaluate("say('not yet')")
    wait("LISTENING")
    assert not t.is_visible("#vApproval")
    t.set_viewport_size(dict(width=390, height=844))
    t.click("#vSound")
    count = t.evaluate("answers")
    t.evaluate("say('clear cart')")
    wait("LISTENING")
    t.evaluate("say('show dosas under 400')")
    wait("LISTENING")
    names = t.locator("#vChoices .vFood strong").all_text_contents()
    assert len(names) > 1 and all("Dosa" in n for n in names)
    t.evaluate("""() => {
      const segment=(transcript,final)=>Object.assign([{transcript,confidence:.99}],{isFinal:final});
      const r=rec, done=r.onend;
      r.onresult({resultIndex:0,results:[segment("the",true),segment("sec",false)]});
      if(vHeard.textContent!=="the sec")throw Error("missing interim");
      r.onresult({resultIndex:1,results:[segment("second one",true)]});
      if(vHeard.textContent!=="the second one")throw Error("truncated transcript");
      done(); done();
    }""")
    wait("AWAITING_CONFIRMATION")
    assert names[1] in t.inner_text("#vCart")
    assert "1 ×" in t.inner_text("#vCart")
    t.click("#vChoices .vFood")
    wait("AWAITING_CONFIRMATION")
    assert names[1] in t.inner_text("#vCart")
    assert t.evaluate("answers") == count
    assert "button" in t.inner_text("#vCode")
    t.click("#vSound")
    t.evaluate("window.hold=true;say('keep it one')")
    wait("SPEAKING")
    assert t.is_visible("#vApproval") and t.is_disabled("#vYes")
    t.click("#vSpeak")
    wait("AWAITING_CONFIRMATION")
    assert "button" in t.inner_text("#vCode")
    t.evaluate("window.hold=false")
    t.click("#vYes")
    t.wait_for_function("vReply.textContent.includes('Order placed')")
    ended()
    reopen()
    t.evaluate(
        "vInterrupt.checked=true;window.trigger=true;window.hold=true;say('show dosa')"
    )
    wait("SPEAKING")
    # Start the test audio only after the observer has seen playback begin.
    t.wait_for_function("typeof window.interruptReply === 'function'")
    t.evaluate("window.interruptReply()")
    wait("LISTENING")
    assert t.evaluate("window.cancelled && !window.trigger")
    t.evaluate("say('first one')")
    wait("INTERRUPTED")
    assert t.is_visible("#vReview") and not t.locator("#vCart .vFood").count()
    t.click("#vEnd")
    assert t.evaluate("tracks.every(x=>x.readyState==='ended') && rec.stopped")
    # After starting, complete a nested choice and the separate review by speech events.
    t.evaluate("window.hold=false;vInterrupt.checked=false")
    t.click("#talkGenie")
    t.click("#vGo")
    wait("LISTENING")
    for phrase in ["give me a dosa under 300", "Masala Dosa"]:
        t.evaluate("v => say(v)", phrase)
        wait("LISTENING")
    assert t.locator("#vChoices .vIndex").all_text_contents() == ["1", "2"]
    narrowed = t.locator("#vChoices .vFood strong").all_text_contents()
    assert narrowed == ["Masala Dosa (Large)", "Masala Dosa"]
    t.evaluate("say('second one')")
    wait("AWAITING_CONFIRMATION")
    assert t.inner_text("#vCart strong") == "1 × Masala Dosa"
    import re

    digits = re.search(r"confirm (\d{4})", t.inner_text("#vCode"))[1]
    assert ", ".join(digits) in t.evaluate("window.utterance")
    t.evaluate("v => say(v)", "confirm " + " ".join(digits))
    t.wait_for_function("vReply.textContent.includes('Order placed')")
    ended()
    # The composer microphone supports both hands-free and editable dictation.
    t.click("#talk")
    t.click("#mic")
    t.click("#vConversation")
    wait("LISTENING")
    t.evaluate("window.prev=rec;rec.onerror({error:'no-speech'})")
    t.wait_for_function("prev!==rec && studio.dataset.state==='LISTENING'")
    t.evaluate("""() => {
        const r=rec;
        r.onresult({results:[Object.assign([{transcript:'add two'}],{isFinal:false})]});
        r.onend()
    }""")
    wait("INTERRUPTED")
    assert t.input_value("#vEdit") == "add two"
    assert not t.locator("#vCart .vFood").count()
    wait("LISTENING")
    assert "again" in t.evaluate("utterance")
    t.evaluate("window.utteranceLog=[];say('show dosa under 300')")
    wait("LISTENING")
    assert t.evaluate("utteranceLog.join(' ').includes('2, Mysore Masala Dosa')")
    t.evaluate("window.previous=utteranceLog.join(' ');window.utteranceLog=[];say('repeat that')")
    wait("LISTENING")
    assert t.evaluate("previous===utteranceLog.join(' ')")
    t.evaluate("say('stop listening')")
    wait("INTERRUPTED")
    assert t.evaluate("tracks.every(x=>x.readyState==='ended')")
    t.click("#vMute")
    wait("LISTENING")
    t.evaluate("say('first one')")
    wait("AWAITING_CONFIRMATION")
    t.evaluate("say('yes')")
    wait("AWAITING_CONFIRMATION")
    assert t.locator("#vCart .vFood").count() == 1
    assert "confirm" in t.inner_text("#vCode")
    t.click("#vEnd")
    # Enter review before the narrator finishes, without approving on interruption.
    t.click("#talkGenie")
    t.click("#vGo")
    wait("LISTENING")
    t.evaluate("window.hold=true;say('place the order')")
    wait("SPEAKING")
    assert t.is_disabled("#vYes")
    t.click("#vReviewNow")
    wait("INTERRUPTED")
    assert t.is_enabled("#vYes") and t.locator("#vCart .vFood").count() == 1
    t.evaluate("window.hold=false")
    t.click("#vYes")
    t.wait_for_function("vReply.textContent.includes('Order placed')")
    ended()
    reopen()
    t.evaluate("say('show dosa under 300')")
    wait("LISTENING")
    t.evaluate("say('add the first one to my cart please')")
    wait("AWAITING_CONFIRMATION")
    code = re.search(r"confirm (\d{4})", t.inner_text("#vCode"))[1]
    words = "zero one two three four five six seven eight nine".split()
    t.evaluate("s=>say(s)", "confirm, " + ", ".join(words[int(x)] for x in code))
    t.wait_for_function("vReply.textContent.includes('Order placed')")
    ended()
    # Misheard speech from a recorded session must lead to a specific choice.
    reopen()
    t.evaluate("say('show dosa under 300')")
    wait("LISTENING")
    t.evaluate("say('Yes I would like to say Masala Dosa that is it')")
    wait("LISTENING")
    assert t.locator("#vChoices .vFood").count() == 2
    assert t.locator("#vCart .vFood").count() == 0
    t.evaluate("say('the regular one')")
    wait("AWAITING_CONFIRMATION")
    assert t.inner_text("#vCart strong") == "1 × Masala Dosa"
    t.evaluate("""() => {
      const r=rec;
      r.onresult({results:[Object.assign([{transcript:"confirm"}],{isFinal:false})]});
      r.onend();
    }""")
    wait("INTERRUPTED")
    assert not t.is_visible("#vReview") and t.is_enabled("#vYes")
    assert t.locator("#vCart .vFood").count() == 1
    t.click("#vYes")
    ended()
    # Fresh session with a low-confidence third choice and a separate approval.
    reopen()
    t.evaluate("say('show dosa under 300')")
    wait("LISTENING")
    third = t.locator("#vChoices [data-dish]").nth(2).get_attribute("data-label")
    t.evaluate("say('third one',.55)")
    wait("INTERRUPTED")
    assert t.inner_text("#vSubmit") == third
    assert t.locator("#vCart .vFood").count() == 0
    wait("LISTENING")
    t.evaluate("say('add it')")
    wait("AWAITING_CONFIRMATION")
    assert t.locator("#vCart .vFood").count() == 1
    assert third[4:] in t.inner_text("#vCart")
    code = re.search(r"confirm (\d{4})", t.inner_text("#vCode"))[1]
    t.evaluate("say('place my order')")
    wait("AWAITING_CONFIRMATION")
    assert code in t.inner_text("#vCode")
    t.evaluate("""() => {
      window.firstSegment=Object.assign([{transcript:'confirm',confidence:.99}],{isFinal:true});
      window.codeRec=rec;
      rec.onresult({results:[firstSegment]});
    }""")
    t.wait_for_timeout(1100)
    assert t.evaluate("rec===codeRec && !rec.stopped")
    t.evaluate("""digits => {
      const tail=Object.assign([{transcript:digits,confidence:.99}],{isFinal:true});
      rec.onresult({resultIndex:1,results:[firstSegment,tail]});
      rec.onend();
    }""",code)
    t.wait_for_function("vReply.textContent.includes('Order placed')")
    ended()
    reopen()
    t.evaluate("window.hold=true; say('show dosa under 300')")
    wait("SPEAKING")
    rows = t.locator("#vChoices .vFood")
    assert rows.count() == 3
    assert "third one" in t.inner_text("#vChoices")
    for index in range(3):
        if index:
            t.evaluate("window.currentSpeech.onend()")
        assert rows.nth(index).get_attribute("aria-current") == "true"
        assert rows.nth(index).locator("strong").inner_text() in t.evaluate("utterance")
    assert rows.nth(2).evaluate("el=>el.getBoundingClientRect().bottom <= studio.getBoundingClientRect().bottom+1")
    dish = rows.nth(2).locator("strong").inner_text()
    t.evaluate("window.hold=false;window.currentSpeech.onend()")
    wait("LISTENING")
    t.evaluate("say('the third one to place the order')")
    wait("AWAITING_CONFIRMATION")
    assert t.inner_text("#vCart strong") == "1 × " + dish
    t.click("#vNo")
    wait("LISTENING")
    assert not t.is_visible("#vApproval")
    t.click("#vSound")
    t.evaluate("say('review my order')")
    wait("AWAITING_CONFIRMATION")
    t.click("#vYes")
    ended()
    reopen()
    t.click("#vSound")
    t.evaluate("window.utteranceLog=[];say('show me a nearby restaurants')")
    wait("LISTENING")
    shops = t.locator("#vChoices .nearbyShop")
    assert shops.count() == 3
    names = shops.locator("strong").all_text_contents()
    assert all(name in t.evaluate("utteranceLog.join(' ')") for name in names)
    assert "km" in shops.first.inner_text()
    assert t.evaluate("studio.scrollWidth<=studio.clientWidth+1")
    t.evaluate("say('second one')")
    wait("LISTENING")
    assert not t.locator("#vCart .vFood").count()
    assert names[1] in t.inner_text("#vReply")
    dishes = t.locator("#vChoices .vFood")
    assert dishes.count() == 3
    chosen = dishes.nth(2).locator("strong").inner_text()
    t.evaluate("say('third one')")
    wait("AWAITING_CONFIRMATION")
    assert t.inner_text("#vCart strong") == "1 × " + chosen
    t.click("#vNo")
    wait("LISTENING")
    t.click("#vEnd")
    t.click("#talk")
    t.fill("#input", "restaurants near me")
    t.press("#input","Enter")
    t.wait_for_selector("#thread .nearbyShop")
    t.wait_for_selector("#composer[aria-busy=false]")
    t.locator("#thread .nearbyShop").first.click()
    t.wait_for_selector("#composer[aria-busy=false]")
    t.wait_for_function("name=>thread.innerText.includes('menu at '+name)", arg=names[0])
    print("Nearby restaurants, menu, item review and chat tap passed", names, chosen, flush=True)
    t.evaluate("window.SpeechRecognition=window.webkitSpeechRecognition=undefined")
    t.route("**/api/speech/config", lambda r: r.fulfill(json={}))
    t.click("#talkGenie")
    t.click("#vGo")
    wait("ERROR")
    assert "unavailable" in t.inner_text("#vStatus")
    assert not errors, errors
    b.close()
    print(
        "Voice adapters PASS: 7 widths, consent, network, interruption, budget, review, cart, rejection, cleanup, unsupported browser"
    )
