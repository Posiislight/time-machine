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
case('lambda-currency', 'https://ecommerce-playground.lambdatest.io/index.php?route=product/product&product_id=40', 'add to wish list / compare',
     [('button[title="Compare this Product"], button:has-text("Compare")', 'Compare this Product', 'Add the product to the comparison list.')],
     js("document.cookie.length"), kind='add')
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
