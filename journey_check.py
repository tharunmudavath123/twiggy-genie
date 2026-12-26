"""Browser journeys use new accounts and simulated checkout on localhost only."""

import os
from playwright.sync_api import sync_playwright

with sync_playwright() as runtime:
    browser = runtime.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    for width in (360, 390, 430, 768, 1024, 1440, 1920):
        errors = []
        page = browser.new_page(viewport={"width": width, "height": 844})
        page.set_default_timeout(11000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("http://127.0.0.1:8000")
        page.wait_for_selector("#extra .meal")
        page.fill("#input", "Show vegetarian options under 400")
        page.press("#input", "Enter")
        page.wait_for_selector(".contextActions button:enabled")
        page.wait_for_selector("#composer[aria-busy=false]")
        page.get_by_role("button", name="Cheapest", exact=True).click()
        page.wait_for_selector("text=Lowest price · Option")
        page.wait_for_selector("#composer[aria-busy=false]")
        page.fill("#input", "Add the third one")
        page.press("#input", "Enter")
        page.wait_for_selector(".liveTicket")
        page.wait_for_selector("#composer[aria-busy=false]")
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.locator(".liveTicket button.primary").click()
        page.wait_for_selector("text=Order placed")
        page.wait_for_selector("#tracking")
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert not errors, errors
        print(
            width,
            "comparison, selection, preview, approval and tracking passed",
            flush=True,
        )
        page.close()
    # Tapping Add in chat should produce the same preview as a spoken choice.
    for width in (360, 1440):
        page = browser.new_page(viewport={"width": width, "height": 810})
        page.goto("http://127.0.0.1:8000")
        page.wait_for_selector("#extra .meal")
        page.fill("#input", "show dosa under 300")
        page.press("#input", "Enter")
        page.wait_for_selector(".options .add")
        page.wait_for_selector("#composer[aria-busy=false]")
        page.locator(".options .add").first.click()
        page.wait_for_selector(".liveTicket")
        page.wait_for_selector("#composer[aria-busy=false]")
        assert page.text_content("#count") == "1"
        page.locator(".liveTicket button.primary").click()
        page.wait_for_selector("text=Order placed")
        page.wait_for_selector("#composer[aria-busy=false]")
        assert page.text_content("#count") == "0"
        page.close()
    # Browser API adapters only. No microphone, speech service or audio hardware required.
    page = browser.new_page()
    page.add_init_script("""navigator.mediaDevices.getUserMedia=async()=>new AudioContext().createMediaStreamDestination().stream;
    window.SpeechRecognition=class {
      start(){window.capturedLang=this.lang;this.onstart();this.onresult({results:[Object.assign([{transcript:"Show veg options",confidence:.99}],{isFinal:true})]});this.onend?.()}
    };
    Object.defineProperty(window,'speechSynthesis',{value:{getVoices(){return []},cancel(){},speak(x){window.readBack=x.text}}});
    window.SpeechSynthesisUtterance=class{constructor(text){this.text=text}};
    """)
    page.goto("http://127.0.0.1:8000")
    page.wait_for_selector("#extra .meal")
    page.click("#talk")
    page.select_option("#lang", "te-IN")
    page.click("#voice")
    page.click("#mic")
    page.click("#vGo")
    page.wait_for_selector("#studio", state="hidden")
    assert page.input_value("#input") == "Show veg options"
    assert page.evaluate("window.capturedLang") == "te-IN"
    page.press("#input", "Enter")
    page.wait_for_function("window.readBack?.includes('eligible options')")
    page.wait_for_selector("#composer[aria-busy=false]")
    page.fill("#input", "Decide for me")
    page.press("#input", "Enter")
    page.wait_for_selector(".liveTicket")
    page.wait_for_selector("text=I picked")
    print("Speech adapters, draft review and Decide for me passed")
    browser.close()
