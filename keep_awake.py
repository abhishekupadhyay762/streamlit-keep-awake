"""
Keeps Streamlit Community Cloud apps awake.

It opens each app in a real (headless) browser, the same way a visitor would.
If the app is asleep, it clicks "Yes, get this app back up!" and waits until the
app has really started. A plain HTTP ping does NOT work for Streamlit, because
the app only wakes up when a browser loads it.

To add or remove an app, edit the APPS list below (copy the address from the
browser bar when the app is open).
"""

import os
import re
import sys
import time
from playwright.sync_api import sync_playwright

APPS = [
    "https://seo-audit-tools.streamlit.app/",
    "https://seo-report.streamlit.app/",
    "https://ai-mention-tracker.streamlit.app/",
    "https://core-web-vitals-score.streamlit.app/",
    "https://bulk-da-pa-checker-ab.streamlit.app/",
]

WAKE_BUTTON = re.compile(r"get this app back up", re.I)
SLEEP_TEXT = re.compile(r"(gone to sleep|app is asleep|get this app back up)", re.I)
MISSING_TEXT = re.compile(r"(does not exist|you do not have access to this app|app not found)", re.I)
CRASH_TEXT = re.compile(r"(error running app|oh no\.)", re.I)
APP_READY = '[data-testid="stAppViewContainer"]'

WAKE_WAIT = 300      # seconds to wait for a sleeping app to start
STAY = 30            # seconds to stay on an awake app so the visit counts


def all_text(page) -> str:
    """Visible text of the page and of every frame inside it."""
    out = []
    for frame in page.frames:
        try:
            out.append(frame.locator("body").inner_text(timeout=3000))
        except Exception:
            pass
    return "\n".join(out)


def find_wake_button(page):
    for frame in page.frames:
        try:
            for btn in (frame.get_by_role("button", name=WAKE_BUTTON), frame.get_by_text(WAKE_BUTTON)):
                if btn.count() and btn.first.is_visible():
                    return btn.first
        except Exception:
            pass
    return None


def app_is_ready(page) -> bool:
    """True when the Streamlit app itself has drawn its page (not the sleep or loading screen)."""
    for frame in page.frames:
        try:
            if frame.locator(APP_READY).count() and not SLEEP_TEXT.search(all_text(page)):
                return True
        except Exception:
            pass
    return False


def wait_until_ready(page, seconds: int) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        time.sleep(10)
        if app_is_ready(page):
            return True
        btn = find_wake_button(page)   # the button sometimes needs a second click
        if btn:
            try:
                btn.click()
            except Exception:
                pass
    return False


def visit(page, url: str) -> str:
    """Returns AWAKE, WOKEN, ASLEEP, CRASHED or MISSING."""
    page.goto(url, wait_until="domcontentloaded", timeout=90_000)
    time.sleep(12)  # let the sleep screen or the app render

    for attempt in (1, 2):
        text = all_text(page)
        if MISSING_TEXT.search(text):
            return "MISSING"
        btn = find_wake_button(page)
        if btn or SLEEP_TEXT.search(text):
            print(f"  asleep, waking (try {attempt}) {url}")
            if btn:
                btn.click()
            if wait_until_ready(page, WAKE_WAIT):
                time.sleep(STAY)
                return "WOKEN"
            page.reload(wait_until="domcontentloaded", timeout=90_000)
            time.sleep(12)
            continue
        if wait_until_ready(page, 60):
            time.sleep(STAY)   # stay a little so the visit counts as real traffic
            return "AWAKE"
        if CRASH_TEXT.search(all_text(page)):
            return "CRASHED"
        page.reload(wait_until="domcontentloaded", timeout=90_000)
        time.sleep(12)
    return "CRASHED" if CRASH_TEXT.search(all_text(page)) else "ASLEEP"


ADVICE = {
    "AWAKE": "Awake",
    "WOKEN": "Was asleep, woken up",
    "ASLEEP": "Still asleep: open it and click the wake button, or Manage app > Reboot",
    "CRASHED": "App shows an error: open Manage app and read the logs",
    "MISSING": "Address not found: check the URL in the APPS list",
}


def main():
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for url in APPS:
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            try:
                status = visit(page, url)
            except Exception as e:
                status = "ASLEEP"
                print(f"  error on {url}: {e}")
            finally:
                page.close()
            print(f"  {status:8} {url}")
            results.append((url, status))
        browser.close()

    # A table on the run's page in GitHub Actions
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("| App | Result |\n|---|---|\n")
            for url, status in results:
                f.write(f"| {url} | {ADVICE[status]} |\n")

    bad = [u for u, s in results if s in ("ASLEEP", "CRASHED", "MISSING")]
    if bad:
        print("\nThese apps need attention:\n  " + "\n  ".join(bad))
        sys.exit(1)  # makes GitHub email you that the run failed
    print("\nAll apps are awake.")


if __name__ == "__main__":
    main()
