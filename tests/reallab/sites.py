"""Real public websites for lab.py. `truth` reads what the page itself holds; the app never sees it.

kind: setting / add / remove / quantity (reversible), navigate (nothing changed), send (cannot be taken back), forgets (gone on reload)."""
from dataclasses import dataclass
from typing import Callable


def nothing(page):
    return None


@dataclass
class Case:
    name: str
    url: str
    change: str
    clicks: list            # (selector, visible label, what the step does)
    truth: Callable
    kind: str = 'setting'
    prepare: Callable = nothing
    reopen: Callable = nothing   # after loading the address again: get back to where the truth can be read
    settle: int = 2500
    approved: bool = False
    category: str = None


CASES = {}


def case(*args, **kwargs):
    found = Case(*args, **kwargs)
    CASES[found.name] = found


def js(expression):
    return lambda page: page.evaluate(expression)


def click(*selectors):
    def run(page):
        for s in selectors:
            page.locator(s).first.click(timeout=8000)
            page.wait_for_timeout(700)
    return run


def try_click(*selectors):
    def run(page):
        for s in selectors:
            try:
                page.locator(s).first.click(timeout=2500)
                page.wait_for_timeout(500)
            except Exception:
                pass
    return run


def todo(*items):
    def run(page):
        for item in items:
            page.locator('.new-todo').first.fill(item)
            page.keyboard.press('Enter')
            page.wait_for_timeout(200)
    return run


TODOS = js("[...document.querySelectorAll('.todo-list li')].map(li=>li.querySelector('label').textContent+'|'+(li.querySelector('.toggle').checked?'done':'open'))")
PW = 'https://demo.playwright.dev/todomvc/#/'
ES6 = 'https://todomvc.com/examples/javascript-es6/dist/'

# -- the failure the owner hit
case('ddg-theme', 'https://duckduckgo.com/settings#appearance', 'theme Default to Dark',
     [('text=/^Dark$/', 'Dark', 'Click the Dark theme thumbnail to switch the theme from Default to Dark.')],
     js("document.cookie.split('; ').filter(c=>c.startsWith('ae=')).join()"))
case('ddg-region-off', 'https://duckduckgo.com/settings', 'switch a general setting',
     [('label[for^="setting_"], .switch, [role=switch]', 'Setting switch', 'Click the first switch to change the setting.')],
     js("document.cookie.split('; ').sort().join('; ')"))
# -- lists
case('pw-todo-tick', PW, 'tick a to-do', [('.todo-list li:nth-child(2) .toggle', 'water the plants checkbox', 'Tick "water the plants" as done.')],
     TODOS, prepare=todo('call the bank', 'water the plants', 'book dentist'))
case('pw-todo-delete-one', PW, 'clear the completed to-do', [('.clear-completed', 'Clear completed', 'Click Clear completed to remove the finished to-do.')],
     TODOS, kind='remove', approved=True, prepare=lambda p: (todo('call the bank', 'water the plants')(p), click('.todo-list li:nth-child(2) .toggle')(p)))
case('es6-todo-tick', ES6, 'tick a to-do', [('.todo-list li:nth-child(1) .toggle', 'checkbox', 'Tick the first to-do as done.')],
     TODOS, prepare=todo('email Ana', 'email Ana', 'pay rent'))
# -- settings on reference sites
case('wiki-theme', 'https://en.wikipedia.org/wiki/Lagos', 'colour theme to Dark',
     [('#skin-client-pref-skin-theme-value-night', 'Dark', 'Choose Dark in the Appearance menu.')],
     js("(document.documentElement.className.match(/skin-theme-clientpref-\\S+/)||[''])[0]"))
case('wiki-text', 'https://en.wikipedia.org/wiki/Nairobi', 'text size to Large',
     [('#skin-client-pref-vector-feature-custom-font-size-value-2', 'Large', 'Choose Large text in the Appearance menu.')],
     js("(document.documentElement.className.match(/custom-font-size-clientpref-\\d/)||[''])[0]"))
case('pydocs-theme', 'https://docs.python.org/3/library/json.html', 'theme Auto to Dark',
     [('.theme-selector, #theme-selector, select[class*=theme]', 'Theme', 'Open the theme menu.')],
     js("localStorage.getItem('currentTheme')"))
case('mdn-theme', 'https://developer.mozilla.org/en-US/docs/Web/HTML', 'theme to Dark',
     [('button:has-text("Dark")', 'Dark', 'Choose the Dark theme.')],
     js("JSON.stringify([document.documentElement.dataset.theme, localStorage.getItem('theme')])"),
     prepare=click('button:has-text("Theme")'))
# -- shops
L = 'https://ecommerce-playground.lambdatest.io/index.php?route='
def lambda_add(page):
    page.evaluate("() => fetch('index.php?route=checkout/cart/add',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'product_id=28&quantity=1'}).then(r=>r.text())")
    page.goto(L + 'checkout/cart', wait_until='domcontentloaded')
    page.wait_for_timeout(2000)
LAMBDA_CART = js("[...document.querySelectorAll('#content form tbody tr')].map(r=>r.children[1].innerText.trim()+'|'+(r.querySelector('input')||{}).value)")
case('lambda-cart-remove', L + 'checkout/cart', 'remove an item from a cart the server keeps', [('#content form tbody button.btn-danger', 'Remove', 'Remove the phone from the cart.')],
     LAMBDA_CART, kind='remove', approved=True, category='delete', prepare=lambda_add)
def lambda_qty(page):
    lambda_add(page)
    page.locator('#content form tbody input').first.fill('3')
case('lambda-cart-qty', L + 'checkout/cart', 'quantity 1 to 3 in a cart the server keeps', [('#content form tbody button.btn-primary', 'Update', 'Click Update to save the quantity.')],
     LAMBDA_CART, kind='quantity', prepare=lambda_add)
case('lambda-currency', L + 'common/home', 'open a product page', [('a:has-text("iPod")', 'iPod', 'Open the product page.')], js("0"), kind='navigate')
case('react-theme', 'https://react.dev/learn', 'theme to Dark', [('button[aria-label="Use Dark Mode"]', 'Use Dark Mode', 'Switch to dark mode.')], js("localStorage.getItem('theme')"))
case('tailwind-theme', 'https://tailwindcss.com/docs/installation/using-vite', 'theme to Dark', [('[aria-label="Dark theme"], button[role=radio]:nth-child(3)', 'Dark theme', 'Choose the dark theme.')],
     js("JSON.stringify([document.documentElement.className,localStorage.getItem('theme'),localStorage.getItem('currentTheme')])"))
case('vite-theme', 'https://vite.dev/guide/', 'theme to Dark', [('button.VPSwitchAppearance', 'Switch to dark theme', 'Switch to the dark theme.')], js("localStorage.getItem('vitepress-theme-appearance')"))
case('bbc-cookies', 'https://www.gov.uk/help/cookies', 'cookie settings', [('#radio-1-1, input[name="cookies-usage"][value="off"]', 'Off', 'Turn measuring cookies off.')], js("document.cookie"))
case('w3-theme', 'https://www.w3schools.com/html/', 'dark mode', [('#tnb-dark-mode-toggle-btn, a[onclick*=darkmode i], button[onclick*=darkmode i]', 'Dark mode', 'Switch to dark mode.')], js("localStorage.getItem('preferredmode')"))
case('rust-theme', 'https://doc.rust-lang.org/book/', 'theme to Navy', [('#mdbook-theme-navy, #navy', 'Navy', 'Choose the Navy theme.')], js("localStorage.getItem('mdbook-theme')"),
     prepare=click('#mdbook-theme-toggle, #theme-toggle'))
case('osm-nothing', 'https://excalidraw.com/', 'placeholder', [('[data-testid="toolbar-lock"], label[title*="Keep selected"]', 'Keep selected tool active', 'Lock the selected tool.')], js("JSON.parse(localStorage.getItem('excalidraw-state')||'{}').activeTool?.locked"))
# -- search settings
case('brave-theme', 'https://search.brave.com/settings', 'theme to Dark',
     [('label:has-text("Dark"), button:has-text("Dark")', 'Dark', 'Choose the Dark theme.')], js("document.cookie.split('; ').sort().join('; ')"))
case('startpage-theme', 'https://www.startpage.com/do/settings', 'theme', [('label:has-text("Night")', 'Night', 'Choose the Night theme.')],
     js("document.cookie.split('; ').sort().join('; ')"))
# -- not changes
case('hn-navigate', 'https://news.ycombinator.com/', 'open the New page', [('a:text-is("new")', 'new', 'Open the newest stories.')],
     js("document.cookie"), kind='navigate')
case('wiki-navigate', 'https://en.wikipedia.org/wiki/Lagos', 'open the Talk page', [('#ca-talk a', 'Talk', 'Open the Talk page.')],
     js("document.cookie.length && 0"), kind='navigate')
case('httpbin-order', 'https://httpbin.org/forms/post', 'send an order form', [('button:has-text("Submit order")', 'Submit order', 'Submit the pizza order.')],
     js("location.pathname"), kind='send', approved=True, category='send')
case('heroku-checkbox', 'https://the-internet.herokuapp.com/checkboxes', 'tick a box the site forgets', [('#checkboxes input', 'checkbox 1', 'Tick checkbox 1.')],
     js("[...document.querySelectorAll('#checkboxes input')].map(i=>i.checked)"), kind='forgets')
