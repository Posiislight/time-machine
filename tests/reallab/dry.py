"""Check the cases without the app or the model: does the click work, does the truth move, does it survive a reload?"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))


def dry(args):
    name, out = args
    from playwright.sync_api import sync_playwright
    from sites import CASES
    c = CASES[name]
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1280, 'height': 712}, locale='en-US',
                            user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36')
        page = ctx.new_page()
        page.set_default_timeout(12000)
        try:
            page.goto(c.url, wait_until='domcontentloaded')
            page.wait_for_timeout(c.settle)
            c.prepare(page)
            page.wait_for_timeout(500)
            before = c.truth(page)
            page.screenshot(path=f'{out}/{name}-dry.png')
            for s, *_ in c.clicks:
                page.locator(s).first.click(timeout=6000)
                page.wait_for_timeout(1200)
            after = c.truth(page)
            url = page.url
            page.reload(wait_until='domcontentloaded')
            page.wait_for_timeout(c.settle)
            kept = c.truth(page)
            return f'{name:<22} moved={before != after} kept={after == kept} {str(before)[:110]} -> {str(after)[:110]} {url[:70]}'
        except Exception as e:
            try:
                page.screenshot(path=f'{out}/{name}-dry.png')
            except Exception:
                pass
            return f'{name:<22} FAIL {page.title()[:40]!r} {str(e)[:170]!r}'
        finally:
            b.close()


if __name__ == '__main__':
    from sites import CASES
    out = sys.argv[1]
    names = sys.argv[2:] or list(CASES)
    with ProcessPoolExecutor(6) as pool:
        for line in pool.map(dry, [(n, out) for n in names]):
            print(line, flush=True)
