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
      const stream=new AudioContext().createMediaStreamDestination().stream;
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
      speak(u){answers++;window.cancelled=false;u.onstart();if(!window.hold)setTimeout(()=>u.onend?.(),30)}
    }});
    window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
    """)
    t.goto("http://127.0.0.1:8000")
    t.wait_for_selector("#extra .meal")
    t.click("#talkGenie")

    def wait(state):
        t.wait_for_selector(f'#studio[data-state="{state}"]', timeout=10000)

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
    t.click("#vSound")
    count = t.evaluate("answers")
    t.evaluate("say('clear cart')")
    wait("LISTENING")
    t.evaluate("say('show dosas under 400')")
    wait("LISTENING")
    names = t.locator("#vChoices .vFood strong").all_text_contents()
    assert len(names) > 1 and all("Dosa" in n for n in names)
    t.evaluate("say('the second one')")
    wait("LISTENING")
    t.click("#vChoices .vFood")
    wait("AWAITING_CONFIRMATION")
    assert names[1] in t.inner_text("#vCart")
    assert t.evaluate("answers") == count
    assert "button" in t.inner_text("#vCode")
    t.click("#vSound")
    t.click("#vEnd")
    assert t.evaluate("tracks.every(x=>x.readyState==='ended') && rec.stopped")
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
