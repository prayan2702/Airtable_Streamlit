"""
keep_streamlit_awake.py — Streamlit Community Cloud app ko sone (hibernate) se bachao.

Streamlit free app 12 ghante bina visitor ke so jata hai. Sirf HTTP GET/ping kaam nahi karta
(wo sirf static HTML shell deta hai, app ka Python process start nahi hota). Isliye asli browser
(Playwright / headless Chromium) se app kholte hain:
  • app soya hua ho  → "Yes, get this app back up!" button dabate hain aur app ke jagne ka intezaar
  • app jaga hua ho  → page khulta hai, WebSocket connect hota hai (ye 'traffic' ginta hai)
Phir kuch second page khula rakhte hain.

Env:
  STREAMLIT_APP_URLS  ek ya zyada app URLs (har line par ek, ya comma se alag) — sab ko ek ke baad ek visit karta hai
  STREAMLIT_APP_URL   (purana, optional) ek URL; dono set hon to dono ka union liya jata hai
  WAKE_TIMEOUT_SEC    (optional, default 300)  app ke jagne tak max intezaar
  HOLD_SECONDS        (optional, default 30)   app ready hone ke baad page kitni der khula rakhein
"""
import os
import re
import sys
import time
from datetime import datetime

from playwright.sync_api import sync_playwright

def _parse_urls() -> list[str]:
    raw = os.environ.get("STREAMLIT_APP_URLS", "") + "\n" + os.environ.get("STREAMLIT_APP_URL", "")
    urls = []
    for u in re.split(r"[\s,]+", raw):
        u = u.strip().rstrip("/")
        if u and u not in urls:
            urls.append(u)
    return urls


WAKE_TIMEOUT = int(os.environ.get("WAKE_TIMEOUT_SEC", "300"))
HOLD_SECONDS = int(os.environ.get("HOLD_SECONDS", "30"))

WAKE_BTN_RE  = re.compile(r"get this app back up", re.I)
APP_SELECTOR = '[data-testid="stApp"]'


def log(msg: str):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def _frames(page):
    """Main page + saare iframes (Streamlit Cloud app kabhi iframe ke andar hota hai)."""
    return [page] + [f for f in page.frames if f != page.main_frame]


def _click_wake_button(page) -> bool:
    for fr in _frames(page):
        try:
            btn = fr.get_by_role("button", name=WAKE_BTN_RE)
            if btn.count() > 0 and btn.first.is_visible():
                btn.first.click(timeout=5000)
                return True
        except Exception:
            continue
    return False


def _app_ready(page) -> bool:
    for fr in _frames(page):
        try:
            if fr.locator(APP_SELECTOR).count() > 0:
                return True
        except Exception:
            continue
    return False


def visit(browser, url: str) -> bool:
    """Ek app ko visit karo / jagao. True = app jaga hua mila ya jaga diya."""
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    try:
        log(f"App URL: {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)

        if "/-/auth" in page.url or "share.streamlit.io/-/auth" in page.url:
            log("❌ App PRIVATE hai (Streamlit login maang raha hai). Is tarike se jaga nahi sakte — "
                "app ko Public karo (App settings → Sharing) ya doosra tarika use karo.")
            return False

        woke     = False
        deadline = time.monotonic() + WAKE_TIMEOUT
        ready    = False
        while time.monotonic() < deadline:
            if _click_wake_button(page):
                if not woke:
                    log("😴 App so raha tha → 'get this app back up' dabaya, jagne ka intezaar...")
                woke = True
                time.sleep(5)
                continue
            if _app_ready(page):
                ready = True
                break
            time.sleep(3)

        if not ready:
            snippet = ""
            try:
                snippet = page.inner_text("body")[:300].replace("\n", " ")
            except Exception:
                pass
            log(f"❌ {WAKE_TIMEOUT}s mein app ready nahi hua. Page title: {page.title()!r} | text: {snippet!r}")
            return False

        log("✅ App jaga hua hai" + (" (abhi jagaya)" if woke else " (pehle se jaga tha)")
            + f" — {HOLD_SECONDS}s page khula rakh raha hu (WebSocket traffic ke liye)")
        time.sleep(HOLD_SECONDS)
        return True
    except Exception as e:
        log(f"❌ {url}: {type(e).__name__}: {e}")
        return False
    finally:
        page.close()


def main() -> int:
    urls = _parse_urls()
    if not urls:
        log("❌ STREAMLIT_APP_URLS set nahi hai (GitHub → Settings → Secrets and variables → Actions → Variables).")
        return 1

    results = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            for url in urls:          # ek app fail ho to baaki apps phir bhi visit hote hain
                results[url] = visit(browser, url)
        finally:
            browser.close()

    log("── Summary ──")
    for url, ok in results.items():
        log(f"  {'✅' if ok else '❌'} {url}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
