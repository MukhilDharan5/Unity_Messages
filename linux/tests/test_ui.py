"""Exercise real libadwaita widgets with an asynchronous, phone-authoritative fixture."""
import copy
from pathlib import Path
import sys
import time
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gi
gi.require_version('Graphene', '1.0')
from gi.repository import Graphene
import unity_messages as m
from unity_messages import Adw, GLib, Gtk

PATH = '/org/unityconnect/devices/d_' + 'ab' * 16
NOW = int(time.time() * 1000)
CONVERSATIONS = [
    dict(id='1', address='+14155550101', name='Alex Morgan', preview='That sounds like a plan. See you there!', timestamp=NOW, pinned=True, unread=True),
    dict(id='2', address='+14155550102', name='Jamie Chen', preview='Sent you the address. Coffee at 10?', timestamp=NOW-3600000),
    dict(id='3', address='+14155550103', name='Sam Rivera', preview='You: The photos turned out so good', timestamp=NOW-7200000),
    dict(id='4', address='+14155550104', name='Mom', preview='Don’t forget your umbrella ☔', timestamp=NOW-86400000),
    dict(id='5', address='+14155550105', name='Taylor Brooks', preview='Thanks for checking in 💚', timestamp=NOW-172800000),
]
MESSAGES = [
    dict(id='10', threadId='1', address='+14155550101', body='Hey! Are we still on for the weekend?', timestamp=NOW-3600000, type=1, read=True),
    dict(id='11', threadId='1', address='+14155550101', body='Absolutely. I was thinking we could try that little place by the park.', timestamp=NOW-3500000, type=2, status=0, read=True),
    dict(id='12', threadId='1', address='+14155550101', body='The one with the outdoor tables? I’ve been wanting to go!', timestamp=NOW-3400000, type=1, read=True),
    dict(id='13', threadId='1', address='+14155550101', body='That’s the one 🌿\nSaturday around 10?', timestamp=NOW-3300000, type=2, status=0, read=True),
    dict(id='14', threadId='1', address='+14155550101', body='That sounds like a plan. See you there!', timestamp=NOW, type=1, read=True),
]


def pump(seconds=.15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)
        time.sleep(.002)


def screenshot(win, name):
    node = None
    for _ in range(30):
        win.queue_draw(); pump(.1)
        paintable = Gtk.WidgetPaintable.new(win); snapshot = Gtk.Snapshot()
        paintable.snapshot(snapshot, win.get_width(), win.get_height()); node = snapshot.to_node()
        if node:
            break
    if not node:
        raise AssertionError('No GTK render tree')
    texture = win.get_renderer().render_texture(node, Graphene.Rect().init(0, 0, win.get_width(), win.get_height()))
    directory = Path(__file__).resolve().parents[2]/'docs/screenshots'; directory.mkdir(parents=True, exist_ok=True)
    texture.save_to_png(str(directory/(name+'.png')))


class FakeBridge:
    def __init__(self, changed, error):
        self.changed, self.error = changed, error
        self.epoch = 0; self.approved = True; self.commands = []; self.delay = False; self.pending = []
        self.sessions = {PATH: ('connected', 1)}
        self.devices = {PATH: dict(name='Pixel 9', connected=True, capabilities={'sms': dict(status='available')}, state={'sms': dict(source='unity_messages', integration_state='connected', revision=1, messages_state=dict(available=True, epoch='one'))})}
        self.drafts = {}; self.fail_send = False

    def ready(self, path):
        return self.approved and self.devices.get(path, {}).get('connected', False)

    def execute(self, path, method, args=None, done=None, failed=None):
        args = copy.deepcopy(args or {}); self.commands.append((method, args))
        result = {'submitted': True}
        if method in ('listConversations', 'searchMessages'):
            result = dict(items=copy.deepcopy(CONVERSATIONS if method == 'listConversations' else MESSAGES[:1]), nextCursor=None)
        elif method == 'listMessages':
            result = dict(items=copy.deepcopy(MESSAGES) if args['threadId'] == '1' else [], nextCursor=None)
        elif method == 'getDraft':
            result = self.drafts.get(args['address'], dict(body='', version=0))
        elif method == 'setDraft':
            current = self.drafts.get(args['address'], dict(version=0))
            if current['version'] != args['expectedVersion']:
                if failed:
                    GLib.idle_add(lambda: (failed('DRAFT_CONFLICT: Changed elsewhere'), False)[1])
                return
            result = dict(body=args['body'], version=current['version']+1); self.drafts[args['address']] = result
        elif method == 'listSubscriptions':
            result = [dict(id=1, label='Personal'), dict(id=2, label='Work')]
        elif method == 'searchContacts':
            result = dict(items=[dict(name='Alex Morgan', number='+14155550101')])
        elif method == 'sendSms':
            if self.fail_send:
                if failed:
                    GLib.idle_add(lambda: (failed('The phone did not confirm this action'), False)[1])
                return
            result = dict(state='sending', threadId='1', messageId='15')
            self.drafts[args['address']] = dict(body='', version=self.drafts.get(args['address'], dict(version=0))['version']+1)
        def callback():
            if done:
                done(copy.deepcopy(result))
            return False
        if self.delay:
            self.pending.append(callback)
        else:
            GLib.idle_add(callback)

    def phone(self, path, number, done=None, failed=None):
        self.commands.append(('placeCall', {'number': number}))

    def refresh(self):
        self.changed()


class NativeUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = m.App(FakeBridge); cls.app.register(None); cls.app.activate(); pump(.5)

    def setUp(self):
        self.win = self.app.window; self.bridge = self.app.bridge
        self.bridge.approved = True; self.bridge.devices[PATH]['connected'] = True; self.bridge.delay = False; self.bridge.fail_send = False
        self.win.clear_private(); self.win.session = None; self.win.update(); pump()

    def test_01_native_conversation_layout_and_controls(self):
        win = self.win
        self.assertIsInstance(win, Adw.ApplicationWindow)
        self.assertEqual(len(win.items), 5)
        win.open_conversation(CONVERSATIONS[0]); pump()
        self.assertEqual(len(win.messages), 5)
        self.assertTrue(win.draft_loaded)
        self.assertIsNotNone(win.list.get_selected_row())
        self.assertLessEqual(win.composer_scroll.get_parent().get_parent().measure(Gtk.Orientation.VERTICAL, -1).minimum, 42)
        self.assertIn(('markRead', {'threadId': '1'}), self.bridge.commands)
        screenshot(win, 'linux-conversation')
        win.call(); self.assertEqual(self.bridge.commands[-1], ('placeCall', {'number': '+14155550101'}))
        win.set_meta('pinned'); pump(); self.assertIn(('setConversation', {'threadId': '1', 'pinned': False}), self.bridge.commands)
        win.set_default_size(390, 760)
        for _ in range(30):
            pump(.1)
            if win.split.get_collapsed():
                break
        self.assertTrue(win.split.get_collapsed(),f'Window did not resize: {win.get_width()}px'); screenshot(win, 'linux-compact')
        win.set_default_size(1080, 760); pump(.3)

    def test_02_send_waits_for_latest_shared_draft_and_keeps_uncertain_nonce(self):
        win = self.win; win.open_conversation(CONVERSATIONS[0]); pump()
        win.buffer.set_text('Hello from Linux'); win.send(); pump()
        sends = [args for method, args in self.bridge.commands if method == 'sendSms']
        self.assertTrue(sends); self.assertEqual(sends[-1]['body'], 'Hello from Linux')
        self.assertGreater(sends[-1]['draftVersion'], 0)
        self.assertEqual(win.draft_text(), '')
        self.bridge.fail_send = True; win.buffer.set_text('Try once'); win.send(); pump()
        nonce = [a['nonce'] for method, a in self.bridge.commands if method == 'sendSms'][-1]
        win.send(); pump()
        self.assertEqual([a['nonce'] for method, a in self.bridge.commands if method == 'sendSms'][-1], nonce)

    def test_03_disconnection_clears_private_state_and_ignores_stale_reply(self):
        win = self.win; self.bridge.delay = True
        win.open_conversation(CONVERSATIONS[0]); pump()
        self.bridge.devices[PATH]['connected'] = False; self.bridge.sessions[PATH] = ('offline', 2); win.update()
        for callback in self.bridge.pending:
            callback()
        self.bridge.pending.clear()
        self.assertEqual(win.messages, []); self.assertIsNone(win.selected)
        self.assertEqual(win.draft_text(), ''); self.assertFalse(win.send_button.get_sensitive())
        screenshot(win, 'linux-disconnected')

    def test_04_conflicting_draft_preserves_local_text(self):
        win = self.win; win.open_conversation(CONVERSATIONS[0]); pump()
        self.bridge.drafts[CONVERSATIONS[0]['address']] = dict(body='On the phone', version=win.draft_version+1)
        win.buffer.set_text('My local text'); win.flush_draft(); pump()
        self.assertEqual(win.draft_text(), 'My local text'); self.assertFalse(win.draft_loaded)
        dialog = win.get_visible_dialog()
        if dialog:
            dialog.force_close()

    def test_05_confirmed_incoming_event_renders_before_snapshot_round_trip(self):
        win = self.win; win.open_conversation(CONVERSATIONS[0]); pump()
        self.bridge.delay = True
        state = self.bridge.devices[PATH]['state']['sms']
        state['revision'] += 1
        state['messages_event'] = dict(event='MESSAGE_RECEIVED', data=dict(id='99', threadId='1', address='+14155550101', body='Pushed from the phone', timestamp=NOW+1000))
        win.update()
        self.assertEqual(win.messages[-1]['body'], 'Pushed from the phone')
        self.assertTrue(self.bridge.pending)
        self.bridge.pending.clear(); self.bridge.delay = False

    def test_06_dark_empty_and_compose_views(self):
        win = self.win; win.set_default_size(1080,760); pump(.3)
        screenshot(win,'linux-inbox')
        win.open_conversation(CONVERSATIONS[0]); pump()
        style=Adw.StyleManager.get_default(); style.set_color_scheme(Adw.ColorScheme.FORCE_DARK); pump(.2)
        screenshot(win,'linux-conversation-dark')
        style.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT); pump(.2)
        win.new_message(); pump(.2); screenshot(win,'linux-new-message')
        if win.get_visible_dialog():
            win.get_visible_dialog().force_close()


if __name__ == '__main__':
    unittest.main()
