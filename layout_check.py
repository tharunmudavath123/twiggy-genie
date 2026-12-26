"""Run against an isolated development server after seeding."""

import os
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(12000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("""window.stats={lcp:0,layoutShiftSum:0}
    new PerformanceObserver(l=>{for(const e of l.getEntries()) stats.lcp=e.startTime}).observe({type:'largest-contentful-paint',buffered:true})
    new PerformanceObserver(l=>{for(const e of l.getEntries()) if(!e.hadRecentInput) stats.layoutShiftSum+=e.value}).observe({type:'layout-shift',buffered:true})""")
    page.goto("http://127.0.0.1:8000")
    page.wait_for_selector("#extra .meal")
    page.wait_for_timeout(1500)
    print("Local desktop, ms and shift sum", page.evaluate("stats"))
    for width in (360, 390, 430, 768, 1024, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_timeout(100)
        assert page.evaluate("document.documentElement.scrollWidth") <= width, width
    page.click("#searchBtn")
    page.locator("#panel .shop").first.click()
    page.wait_for_selector("#panel .foodinfo")
    page.click("#close")
    page.click("#optimize")
    page.click("#panel .primary")
    page.locator("#panel .meal .primary").first.click()
    page.wait_for_function("document.getElementById('count').textContent==='2'")
    page.click("#close")
    page.click("#results")
    page.wait_for_selector(".heroStat")
    for label in ("Production · hybrid", "Local rules", "Staging · rules"):
        page.locator("#panel select").first.select_option(label=label)
        page.wait_for_selector(".heroStat")
    page.click("#close")
    page.click("#lab")
    page.click("#panel .primary")
    page.wait_for_selector("text=Connected · 8 tools")
    page.get_by_role("button", name="Peanut", exact=True).click()
    page.wait_for_selector('pre:has-text("ALLERGEN_CONFLICT")')
    assert not errors, errors
    print(
        "PASS seven widths, menus, meal selection, evidence and MCP allergy rejection"
    )
    browser.close()
