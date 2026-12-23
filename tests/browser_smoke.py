"""Run against a fresh local demo. Requires Playwright and Chromium."""
import argparse
import secrets
from playwright.sync_api import sync_playwright, expect


def run(url):
    with sync_playwright() as p:
        browser=p.chromium.launch()
        context=browser.new_context(viewport={'width':390,'height':844})
        page=context.new_page()
        errors=[]
        page.on('pageerror',lambda err: errors.append(str(err)))
        page.goto(url)
        expect(page.locator('#status')).to_have_text('LIVE',timeout=15000)
        expect(page.locator('.delivery').first).to_be_visible()
        for width in (320,375,390,768,1366,390):
            page.set_viewport_size({'width':width,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
        page.locator('#askOpen').click()
        page.get_by_text('Who is the top scorer?',exact=True).click()
        expect(page.locator('#answers')).to_contain_text('Top score')
        page.keyboard.press('Escape')
        page.locator('#account').click()
        page.locator('#switch').click()
        page.locator('#name').fill('Test fan')
        page.locator('#email').fill(secrets.token_hex(6)+'@example.org')
        page.locator('#password').fill(secrets.token_urlsafe(18))
        page.locator('#submitAuth').click()
        expect(page.locator('#account')).to_have_text('Test')
        page.locator('button[data-view="chat"]').click()
        page.locator('#chatInput').fill('Great over!')
        page.locator('#chatForm button').click()
        expect(page.locator('#messages')).to_contain_text('Great over!')
        page.locator('button[data-view="scorecard"]').click()
        expect(page.locator('#stats')).to_contain_text('Batting')
        page.evaluate('navigator.serviceWorker.ready.then(()=>true)')
        # Wait for the server to advance while this phone has no network.
        context.set_offline(True)
        expect(page.locator('#status')).to_have_text('OFFLINE')
        saved=page.evaluate("JSON.parse(localStorage.getItem('match-v1')).seq")
        page.reload()
        expect(page.locator('#status')).to_have_text('OFFLINE')
        page.locator('button[data-view="scorecard"]').click()
        expect(page.locator('#stats')).to_contain_text('Batting')
        expect(page.locator('#notice')).to_contain_text('Last delivery at')
        assert page.evaluate("JSON.parse(localStorage.getItem('match-v1')).seq")==saved
        # A separate API client observes the server without restoring the page.
        observer=p.request.new_context(base_url=url)
        try:
            for _ in range(20):
                high=observer.get('/api/matches').json()['matches'][0]['seq']
                if high>=saved+2:
                    break
                page.wait_for_timeout(400)
            assert high>=saved+2, 'Simulator did not advance during disconnect'
        finally:
            observer.dispose()
        with page.expect_websocket() as resumed:
            context.set_offline(False)
        assert resumed.value.url.endswith('since='+str(saved))
        expect(page.locator('#status')).to_have_text('LIVE',timeout=15000)
        expect(page.locator('#toast')).to_contain_text('Caught up')
        restored=page.evaluate("JSON.parse(localStorage.getItem('match-v1'))")
        assert restored['seq']>=high
        assert restored['seq']==restored['balls'][-1]['seq']
        assert restored['state']['runs']==restored['balls'][-1]['score']['runs']
        assert not errors, errors
        browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:8080/')
    run(parser.parse_args().url)
