"""A popup window (read-only address bar) was left focused on the store computer: the task site must still open."""
import unittest

from autorun import AutoRun
from live import MaritimeError


class PopupComputer:
    """open_url is refused; typing an address only works once a new tab has moved focus to a normal window."""
    def __init__(self):
        self.popup_focused, self.address, self.typing = True, None, False

    def action(self, cid, action):
        if action['action'] == 'open_url':
            raise MaritimeError(400, 'unsupported action', 'rejected')
        if action['action'] == 'key' and action['text'] == 'ctrl+t':
            self.popup_focused = False
        if action['action'] == 'type' and not self.popup_focused:
            self.address = action['text'].strip()


class Sessions:
    def record(self, *a):
        pass


class OpenTargetTest(unittest.TestCase):
    def test_the_site_opens_even_with_a_popup_focused(self):
        computer = PopupComputer()
        agent = AutoRun.__new__(AutoRun)
        agent._live, agent.sessions, agent.sleep = computer, Sessions(), lambda s: None
        url = 'https://admin.shopify.com/store/x/products'
        agent._open_target('s', {'computer': 'c', 'target': {'url': url}, 'history': []})
        self.assertEqual(computer.address, url)


if __name__ == '__main__':
    unittest.main()
