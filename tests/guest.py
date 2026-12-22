"""Read-only check of the public demo in a clean mobile Chromium context."""
import argparse
from playwright.sync_api import expect, sync_playwright


def check(url, executable=None):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=executable)
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=110_000)
            expect(page.locator("#status")).to_have_text("LIVE", timeout=90_000)
            expect(page.locator("#account")).to_have_text("Sign in")
            expect(page.locator(".delivery").first).to_be_visible()
            score = page.locator("#score")
            before = score.inner_text()
            page.wait_for_function('old => document.querySelector("#score").innerText !== old',
                                   arg=before, timeout=15_000)
            print("Guest score updated:", before.split(), "->", score.inner_text().split())
            page.locator('button[data-view="scorecard"]').click()
            expect(page.locator("#stats")).to_contain_text("Batting")
            expect(page.locator("#stats")).to_contain_text("Bowling")
            expect(page.locator("#status")).to_have_text("LIVE")
            if errors:
                raise RuntimeError(errors)
            print("Guest scorecard passed in a new Chromium context.")
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="https://krikbuzz-live-uem6.onrender.com/")
    parser.add_argument("--executable", help="Optional path to an installed Chromium")
    args = parser.parse_args()
    check(args.url, args.executable)
