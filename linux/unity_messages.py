#!/usr/bin/env python3
"""Unity Messages for GNOME. The Android app owns every SMS and shared draft."""
import argparse
import datetime as dt
from pathlib import Path
import sys
import time
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango
from bridge import Bridge
from protocol import SendIntent, address, device_path, merge_messages, message_status, confirmed_incoming

APP_ID = 'org.unityconnect.Unity.Messages'
CSS = '''
@define-color messages_bg #ffffff;
@define-color messages_fg #1c1c1e;
@define-color messages_sidebar #f3f3f5;
@define-color messages_search #e6e6e9;
@define-color messages_secondary #8e8e93;
@define-color messages_line #d1d1d6;
@define-color messages_incoming #e9e9eb;
@define-color messages_green #34c759;
.messages-window, .message-content { background: @messages_bg; color: @messages_fg; }
.messages-sidebar { background: @messages_sidebar; }
.messages-window headerbar { background: transparent; box-shadow: none; min-height: 48px; }
.sidebar-title { font-size: 17px; font-weight: 600; letter-spacing: -.3px; }
.eyebrow { font-size: 12px; color: @messages_secondary; }
.messages-search { border-radius: 9px; background: @messages_search; box-shadow: none; border: none; min-height: 32px; }
.messages-search:focus-within { outline-color: alpha(#007aff, .45); }
.conversation-list { background: transparent; padding: 0 0 8px; }
.conversation-list > row { border-radius: 9px; margin: 2px 8px; padding: 10px 9px; min-height: 56px; }
.conversation-list > row:hover { background: alpha(@messages_fg, .045); }
.conversation-list > row:selected { background: #007aff; color: white; }
.conversation-list > row:selected .conversation-preview,
.conversation-list > row:selected .conversation-time { color: alpha(white, .85); }
.conversation-list > row:selected .conversation-unread { color: white; }
.conversation-name { font-weight: 600; font-size: 14px; letter-spacing: -.15px; }
.conversation-preview { font-size: 12px; color: @messages_secondary; }
.conversation-time { font-size: 11px; color: @messages_secondary; }
.conversation-unread { color: #007aff; font-size: 19px; }
.messages-window .messages-avatar avatar { background-image: linear-gradient(to bottom, #b6bcc6, #9098a5); border-radius: 9999px; color: white; }
.message-header { margin: 0 7px; }
.bubble { border-radius: 18px; padding: 8px 13px; font-size: 15px; }
.bubble-incoming { background: @messages_incoming; color: @messages_fg; }
.bubble-outgoing { background: @messages_green; color: white; }
.bubble-incoming.bubble-tail { border-bottom-left-radius: 5px; }
.bubble-outgoing.bubble-tail { border-bottom-right-radius: 5px; }
.message-meta { font-size: 10px; font-weight: 500; color: @messages_secondary; margin: 3px 4px 5px; }
.date-label { font-size: 11px; font-weight: 500; color: @messages_secondary; margin: 17px 0 14px; }
.composer { border-radius: 20px; padding: 3px 4px 3px 13px; background: @messages_bg; border: 1px solid @messages_line; }
.composer textview, .composer text { background: transparent; }
.composer textview { font-size: 15px; }
.composer-placeholder { font-size: 15px; color: @messages_secondary; }
.send-button { border-radius: 50%; min-width: 30px; min-height: 30px; padding: 0; background: @messages_green; color: white; }
.send-button:disabled { background: @messages_incoming; color: @messages_secondary; opacity: 1; }
.sync-label { font-size: 11px; color: @messages_secondary; }
.empty-title { font-size: 17px; font-weight: 500; color: @messages_secondary; }
.device-status { padding: 12px 18px; font-size: 11px; color: @messages_secondary; }
.filter-choice:checked { background: alpha(#007aff, .12); color: #007aff; }
.sim-picker { font-size: 11px; min-height: 26px; }
.sim-picker > button { padding: 0 7px; border-radius: 13px; min-height: 26px; }
'''
DARK_CSS = '''
@define-color messages_bg #1c1c1e;
@define-color messages_fg #f5f5f7;
@define-color messages_sidebar #252527;
@define-color messages_search #363638;
@define-color messages_secondary #98989f;
@define-color messages_line #48484a;
@define-color messages_incoming #3a3a3c;
@define-color messages_green #30b94b;
'''


def label(value='', css=None, **kwargs):
    widget = Gtk.Label(label=str(value), **kwargs)
    if css:
        widget.add_css_class(css)
    if kwargs.get('wrap'):
        widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return widget


def button(title, callback, icon=None, css=None):
    widget = Gtk.Button(icon_name=icon, tooltip_text=title) if icon else Gtk.Button(label=title)
    widget.connect('clicked', lambda *_: callback())
    if css:
        widget.add_css_class(css)
    return widget


def clear(widget):
    while widget.get_first_child():
        widget.remove(widget.get_first_child())


def clock(timestamp):
    value = dt.datetime.fromtimestamp(timestamp / 1000)
    return value.strftime('%H:%M') if value.date() == dt.date.today() else value.strftime('%d %b')


class MessagesWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='Messages', default_width=1080, default_height=760)
        self.add_css_class('messages-window')
        self.set_size_request(360, 420)
        self.bridge = app.bridge
        self.path = None
        self.session = None
        self.generation = 0
        self.selected = None
        self.items, self.messages = [], []
        self.cursor = self.message_cursor = None
        self.last_revision = None
        self.query = ''
        self.archived = False
        self.list_pending = self.list_again = self.thread_pending = self.thread_again = False
        self.draft_loaded = self.draft_dirty = self.draft_saving = self.sending = False
        self.draft_version = 0
        self.draft_timer = self.search_timer = None
        self.restoring = self.selecting = False
        self.send_intent = SendIntent()
        self.subscriptions = []
        self.after_save = None
        self.sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.sidebar.add_css_class('messages-sidebar')
        toolbar = Adw.ToolbarView(content=self.sidebar)
        header = Adw.HeaderBar(show_end_title_buttons=False)
        self.sidebar_header = header
        header.set_title_widget(label('Messages', 'sidebar-title'))
        header.pack_start(button('Settings', self.settings, 'open-menu-symbolic', 'flat'))
        self.new_button = button('New message', self.new_message, 'document-edit-symbolic', 'flat')
        header.pack_end(self.new_button); toolbar.add_top_bar(header)
        self.search = Gtk.SearchEntry(placeholder_text='Search', tooltip_text='Search messages', margin_start=14, margin_end=14, margin_top=4, margin_bottom=10)
        self.search.add_css_class('messages-search')
        self.search.connect('search-changed', self.search_changed); self.sidebar.append(self.search)
        self.filters = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, margin_start=5, margin_end=5, margin_top=5, margin_bottom=5)
        self.all_button = Gtk.ToggleButton(label='All Messages', active=True)
        self.archive_button = Gtk.ToggleButton(label='Archived', group=self.all_button)
        self.all_button.add_css_class('flat'); self.archive_button.add_css_class('flat')
        self.all_button.add_css_class('filter-choice'); self.archive_button.add_css_class('filter-choice')
        self.all_button.connect('toggled', lambda w: self.filter_changed(False) if w.get_active() else None)
        self.archive_button.connect('toggled', lambda w: self.filter_changed(True) if w.get_active() else None)
        self.filters.append(self.all_button); self.filters.append(self.archive_button)
        self.filters_menu = Gtk.MenuButton(icon_name='view-list-symbolic', tooltip_text='Filter messages')
        self.filters_menu.add_css_class('flat'); self.filters_menu.set_popover(Gtk.Popover(child=self.filters)); header.pack_end(self.filters_menu)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.list.add_css_class('conversation-list')
        self.list.connect('row-activated', self.row_activated)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.list)
        self.sidebar.append(scroll)
        self.more_button = button('Load more', lambda: self.load_list(True), css='flat')
        self.more_button.set_visible(False); self.sidebar.append(self.more_button)
        self.device_model = Gtk.StringList()
        self.device_picker = Gtk.DropDown(model=self.device_model, margin_start=14, margin_end=14)
        self.device_paths = []
        self.device_picker.connect('notify::selected', self.device_selected); self.sidebar.append(self.device_picker)
        self.status = label('Connect your phone in Unity', 'device-status', xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.sidebar.append(self.status)

        self.thread_stack = Gtk.Stack(vexpand=True)
        self.empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.empty.append(label('No Conversation Selected', 'empty-title'))
        self.thread_stack.add_named(self.empty, 'empty')
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.add_css_class('message-content')
        self.thread_header = Adw.HeaderBar()
        self.thread_title = Adw.WindowTitle(title='Messages')
        recipient = Gtk.Box(spacing=10)
        self.recipient_header = recipient
        self.header_avatar = Adw.Avatar(size=32, show_initials=True, valign=Gtk.Align.CENTER)
        self.header_avatar.add_css_class('messages-avatar')
        recipient.append(self.header_avatar); recipient.append(self.thread_title); recipient.add_css_class('message-header')
        self.thread_header.set_title_widget(recipient)
        self.call_button = button('Call with Unity Phone', self.call, 'call-start-symbolic', 'flat')
        self.thread_header.pack_end(self.call_button)
        self.menu = Gtk.MenuButton(icon_name='view-more-symbolic', tooltip_text='Conversation details')
        popover = Gtk.Popover(); options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=6, margin_end=6, margin_top=6, margin_bottom=6)
        self.pin_button = button('Pin conversation', lambda: self.set_meta('pinned'), css='flat')
        self.archive_action = button('Archive conversation', lambda: self.set_meta('archived'), css='flat')
        self.mute_button = button('Mute notifications', lambda: self.set_meta('muted'), css='flat')
        for widget in (button('Call', self.call, css='flat'), self.pin_button, self.archive_action, self.mute_button, button('Delete conversation…', self.delete, css='destructive-action')):
            options.append(widget)
        popover.set_child(options); self.menu.set_popover(popover); self.thread_header.pack_end(self.menu)
        self.thread_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, margin_start=24, margin_end=24, margin_top=4, margin_bottom=12)
        clamp = Adw.Clamp(maximum_size=860, tightening_threshold=600, child=self.thread_box)
        self.thread_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=clamp)
        content.append(self.thread_scroll)
        composer_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=22, margin_end=22, margin_bottom=16)
        self.sim_model = Gtk.StringList.new(['Default SIM'])
        self.sim_picker = Gtk.DropDown(model=self.sim_model, halign=Gtk.Align.START)
        self.sim_picker.add_css_class('sim-picker'); self.sim_picker.add_css_class('flat')
        self.sim_picker.set_visible(False); composer_area.append(self.sim_picker)
        composer_row = Gtk.Box(valign=Gtk.Align.END)
        self.composer = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, hexpand=True, top_margin=6, bottom_margin=5, left_margin=0, right_margin=0, accepts_tab=False)
        self.buffer = self.composer.get_buffer(); self.buffer.connect('changed', self.draft_changed)
        key = Gtk.EventControllerKey(); key.connect('key-pressed', self.composer_key); self.composer.add_controller(key)
        self.composer_scroll = Gtk.ScrolledWindow(min_content_height=28, max_content_height=140, propagate_natural_height=False, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL, child=self.composer)
        overlay = Gtk.Overlay(child=self.composer_scroll, hexpand=True)
        self.placeholder = label('Text Message', 'composer-placeholder', xalign=0, halign=Gtk.Align.START, valign=Gtk.Align.START, margin_top=6, can_target=False)
        overlay.add_overlay(self.placeholder)
        composer_frame = Gtk.Box(hexpand=True); composer_frame.add_css_class('composer'); composer_frame.append(overlay)
        self.send_button = button('Send SMS', self.send, 'go-up-symbolic', 'send-button')
        self.send_button.set_valign(Gtk.Align.END)
        self.send_button.set_size_request(30, 30)
        composer_frame.append(self.send_button)
        composer_row.append(composer_frame); composer_area.append(composer_row); content.append(composer_area)
        self.footer = label('', 'sync-label', margin_bottom=8, wrap=True, justify=Gtk.Justification.CENTER)
        self.footer.set_visible(False); content.append(self.footer)
        self.thread_stack.add_named(content, 'thread')
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.banner = Adw.Banner(title='Connect your phone in Unity', button_label='Open Unity', revealed=True)
        self.banner.connect('button-clicked', lambda *_: self.open_unity()); main.append(self.banner); main.append(self.thread_stack)
        main_toolbar = Adw.ToolbarView(content=main); main_toolbar.add_top_bar(self.thread_header)
        self.split = Adw.NavigationSplitView(sidebar=Adw.NavigationPage(title='Messages', child=toolbar), content=Adw.NavigationPage(title='Conversation', child=main_toolbar), min_sidebar_width=300, max_sidebar_width=340, sidebar_width_fraction=.30)
        self.split.connect('notify::collapsed', lambda *_: self.update_header())
        self.toast = Adw.ToastOverlay(child=self.split); self.set_content(self.toast)
        breakpoint = Adw.Breakpoint.new(Adw.BreakpointCondition.parse('max-width: 650sp'))
        breakpoint.add_setter(self.split, 'collapsed', True); self.add_breakpoint(breakpoint)
        self.connect('close-request', self.closing)
        self.update()

    def show_error(self, message):
        if getattr(self, 'last_toast', None):
            self.last_toast.dismiss()
        self.last_toast = Adw.Toast(title=str(message)[:240], timeout=8)
        self.toast.add_toast(self.last_toast)

    def ready(self):
        return self.bridge.ready(self.path)

    def update_header(self):
        selected = self.selected is not None
        self.recipient_header.set_visible(selected)
        self.menu.set_visible(selected)
        self.call_button.set_visible(selected and not self.split.get_collapsed())
        self.sidebar_header.set_show_end_title_buttons(self.split.get_collapsed())

    def update(self):
        paths = list(self.bridge.devices)
        if paths != self.device_paths:
            self.device_paths = paths
            self.selecting = True
            self.device_model.splice(0, self.device_model.get_n_items(), [self.bridge.devices[p].get('name', 'Phone') for p in paths])
            if self.path in paths:
                self.device_picker.set_selected(paths.index(self.path))
            self.selecting = False
        self.device_picker.set_visible(len(paths) > 1)
        if self.path not in paths:
            preferred = getattr(self.get_application(), 'preferred_device', None)
            self.path = preferred if preferred in paths else (paths[0] if paths else None)
        signature = (self.path, self.bridge.epoch, self.bridge.sessions.get(self.path))
        if signature != self.session:
            self.session = signature; self.clear_private()
        item = self.bridge.devices.get(self.path, {})
        state = item.get('state', {}).get('sms', {})
        ready = self.ready()
        self.banner.set_revealed(not ready)
        reason = item.get('capabilities', {}).get('sms', {}).get('reason') or state.get('error')
        self.banner.set_title(reason or ('Connect your phone in Unity' if not paths else 'Enable companion access in Unity Messages on your phone'))
        self.status.set_label(('●  ' + item.get('name', 'Phone') + ' · Connected') if ready else '○  Waiting for your phone')
        self.status.set_visible(not ready)
        self.new_button.set_sensitive(ready); self.search.set_sensitive(ready); self.filters.set_sensitive(ready)
        self.composer.set_sensitive(ready and not self.sending)
        self.composer.set_editable(ready and self.draft_loaded and not self.sending)
        self.send_button.set_sensitive(ready and self.draft_loaded and bool(self.draft_text().strip()) and not self.sending)
        self.call_button.set_sensitive(ready and self.selected is not None)
        self.menu.set_sensitive(ready and self.selected is not None and bool(self.selected.get('id')))
        self.update_header()
        if ready:
            if not self.selected and getattr(self.get_application(), 'recipient', None):
                number = self.get_application().recipient; self.get_application().recipient = None
                self.new_message(number)
            revision = (state.get('revision'), state.get('messages_state', {}).get('epoch'))
            if revision != self.last_revision:
                self.last_revision = revision
                event = state.get('messages_event', {})
                item = confirmed_incoming(event, self.selected.get('id')) if self.selected else None
                if item:
                    # Android has already persisted this row. Render the confirmed push immediately,
                    # then reconcile with the provider snapshot without waiting for a network round trip.
                    self.messages = merge_messages(self.messages, [item]); self.render_thread()
                self.load_list()
                if self.selected:
                    self.load_thread()
                    if event.get('event') == 'DRAFT_CHANGED' and event.get('data', {}).get('address') == self.selected['address'] and not self.draft_dirty and not self.draft_saving:
                        self.load_draft()

    def clear_private(self):
        self.generation += 1
        if getattr(self, 'last_toast', None):
            self.last_toast.dismiss(); self.last_toast = None
        self.after_save = None
        dialog = self.get_visible_dialog()
        if dialog:
            dialog.force_close()
        self.selected = None; self.items = []; self.messages = []; self.cursor = self.message_cursor = None
        self.last_revision = None
        self.list_pending = self.list_again = self.thread_pending = self.thread_again = False
        self.sending = self.draft_loaded = self.draft_dirty = self.draft_saving = False
        if self.draft_timer:
            GLib.source_remove(self.draft_timer); self.draft_timer = None
        self.set_draft_text(''); clear(self.list); clear(self.thread_box)
        self.thread_stack.set_visible_child_name('empty'); self.split.set_show_content(False)
        self.send_intent.clear(); self.more_button.set_visible(False)
        self.update_header()

    def device_selected(self, *_):
        if self.selecting:
            return
        index = self.device_picker.get_selected()
        if index < len(self.device_paths) and self.path != self.device_paths[index]:
            self.choose_device(self.device_paths[index])

    def choose_device(self, path):
        if self.ready() and self.draft_loaded and (self.draft_dirty or self.draft_saving):
            self.after_save = lambda: self.choose_device(path); self.flush_draft(); return
        self.path = path; self.update()

    def search_changed(self, *_):
        if self.search_timer:
            GLib.source_remove(self.search_timer)
        def run():
            self.search_timer = None; self.query = self.search.get_text().strip(); self.load_list(); return False
        self.search_timer = GLib.timeout_add(180, run)

    def filter_changed(self, archived):
        self.archived = archived; self.load_list()
        self.filters_menu.popdown()

    def load_list(self, more=False):
        if not self.ready():
            return
        if self.list_pending:
            self.list_again = True; return
        if more and not self.cursor:
            return
        self.list_pending = True
        token, path, query, archived = self.generation, self.path, self.query, self.archived
        args = {'query': query, 'archived': archived, 'limit': 40}
        if more:
            args['cursor'] = self.cursor
        def received(page):
            if token != self.generation or path != self.path:
                return
            self.list_pending = False
            if query != self.query or archived != self.archived:
                self.load_list(); return
            items = page.get('items', [])
            self.items = merge_messages(self.items, items) if more and query else list({str(i['id']): i for i in (self.items if more else []) + items}.values())
            self.cursor = page.get('nextCursor'); self.render_list()
            if self.list_again:
                self.list_again = False; self.load_list()
        def failed(message):
            if token == self.generation:
                self.list_pending = False; self.list_again = False; self.show_error(message)
        self.bridge.execute(path, 'searchMessages' if query else 'listConversations', args, received, failed)

    def render_list(self):
        clear(self.list)
        for item in sorted(self.items, key=lambda i: (bool(i.get('pinned')), i.get('timestamp', 0), int(i['id'])), reverse=True):
            row = Gtk.ListBoxRow(); row.item = item
            box = Gtk.Box(spacing=9)
            name = item.get('name') or item['address']
            unread = label('•' if item.get('unread') else '', 'conversation-unread', width_chars=1)
            box.append(unread)
            avatar = Adw.Avatar(size=42, text=name, show_initials=True, valign=Gtk.Align.CENTER); avatar.add_css_class('messages-avatar'); box.append(avatar)
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
            line = Gtk.Box(spacing=6)
            line.append(label(name, 'conversation-name', xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
            line.append(label(clock(item.get('timestamp', 0)), 'conversation-time'))
            words.append(line)
            preview = label(item.get('preview', item.get('body', '')), 'conversation-preview', xalign=0, lines=2, wrap=True, ellipsize=Pango.EllipsizeMode.END)
            preview.set_size_request(-1,32); words.append(preview)
            box.append(words)
            if item.get('pinned'):
                box.append(Gtk.Image(icon_name='view-pin-symbolic', pixel_size=12))
            row.set_child(box); self.list.append(row)
            if self.selected and item.get('id') == self.selected.get('id'):
                self.list.select_row(row)
                if not self.query:
                    self.selected.update(item); self.update_menu()
                    self.thread_title.set_title(self.selected.get('name') or self.selected['address'])
                    self.header_avatar.set_text(self.selected.get('name') or self.selected['address'])
        if not self.items:
            self.list.append(label('No Results' if self.query else 'No Messages', 'dim-label', margin_top=40, margin_bottom=40))
        self.more_button.set_visible(self.cursor is not None)

    def row_activated(self, _, row):
        if hasattr(row, 'item'):
            self.open_conversation(row.item)

    def open_conversation(self, item):
        if self.selected and self.draft_loaded and (self.draft_dirty or self.draft_saving):
            self.after_save = lambda: self.open_conversation(item)
            self.flush_draft()
            return
        self.generation += 1
        self.list_pending = self.thread_pending = self.list_again = self.thread_again = False
        self.selected = dict(item)
        if self.query:
            self.selected['id'] = item['threadId']
        self.messages = []; self.message_cursor = None
        self.draft_loaded = self.draft_dirty = self.draft_saving = self.sending = False
        self.send_intent.clear(); self.set_draft_text('')
        self.thread_title.set_title(item.get('name') or item['address'])
        self.thread_title.set_subtitle('')
        self.header_avatar.set_text(item.get('name') or item['address'])
        self.thread_stack.set_visible_child_name('thread'); self.split.set_show_content(True)
        self.render_list()
        self.load_thread(); self.load_draft(); self.update_menu()
        token = self.generation
        self.bridge.execute(self.path, 'listSubscriptions', done=lambda items: self.accept_sims(items) if token == self.generation else None)
        if not self.selected.get('id'):
            def resolved(result):
                if token == self.generation:
                    self.selected.update(result); self.thread_title.set_title(result.get('name') or result['address']); self.header_avatar.set_text(result.get('name') or result['address']); self.load_thread(); self.update_menu()
            self.bridge.execute(self.path, 'resolveConversation', {'address': self.selected['address']}, resolved)
        if self.selected.get('id'):
            self.bridge.execute(self.path, 'markRead', {'threadId': self.selected['id']})
        self.update()

    def load_thread(self, older=False):
        if not self.ready() or not self.selected:
            return
        if not self.selected.get('id'):
            self.render_thread(); return
        if self.thread_pending:
            self.thread_again = True; return
        if older and not self.message_cursor:
            return
        self.thread_pending = True; token = self.generation
        args = {'threadId': self.selected['id'], 'limit': 60}
        if older:
            args['cursor'] = self.message_cursor
        def received(page):
            if token != self.generation:
                return
            self.thread_pending = False
            self.messages = merge_messages(self.messages if older else [], page.get('items', []))
            self.message_cursor = page.get('nextCursor'); self.render_thread(scroll=not older)
            if self.is_active() and any(i.get('type') == 1 and not i.get('read', False) for i in self.messages):
                self.bridge.execute(self.path, 'markRead', {'threadId': self.selected['id']})
            if self.thread_again:
                self.thread_again = False; self.load_thread()
        def failed(message):
            if token == self.generation:
                self.thread_pending = self.thread_again = False; self.show_error(message)
        self.bridge.execute(self.path, 'listMessages', args, received, failed)

    def render_thread(self, scroll=True):
        clear(self.thread_box)
        if self.message_cursor:
            self.thread_box.append(button('Earlier messages', lambda: self.load_thread(True), css='flat'))
        if not self.messages:
            self.thread_box.append(label('Text Message · SMS', 'date-label'))
        previous = None
        latest_outgoing = next((str(item['id']) for item in reversed(self.messages) if item.get('type', 1) != 1), None)
        for index, item in enumerate(self.messages):
            moment = dt.datetime.fromtimestamp(item['timestamp'] / 1000)
            new_date = previous is None or moment.date() != dt.datetime.fromtimestamp(previous['timestamp'] / 1000).date() or item['timestamp'] - previous['timestamp'] > 3600000
            if new_date:
                day = 'Today' if moment.date() == dt.date.today() else moment.strftime('%a, %d %b')
                self.thread_box.append(label(day + '  ' + moment.strftime('%H:%M'), 'date-label'))
            outgoing = item.get('type', 1) != 1
            alignment = Gtk.Align.END if outgoing else Gtk.Align.START
            next_item = self.messages[index+1] if index+1 < len(self.messages) else None
            tail = next_item is None or (next_item.get('type', 1) != 1) != outgoing or next_item['timestamp'] - item['timestamp'] > 300000
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=alignment, margin_top=7 if previous is not None and (previous.get('type', 1) != 1) != outgoing else 0)
            bubble = label(item['body'], 'bubble', xalign=0, wrap=True, selectable=True, max_width_chars=52)
            bubble.set_halign(alignment); bubble.add_css_class('bubble-outgoing' if outgoing else 'bubble-incoming')
            if tail:
                bubble.add_css_class('bubble-tail')
            column.append(bubble)
            status = message_status(item)
            if outgoing and (str(item['id']) == latest_outgoing or item.get('type') == 5 or item.get('status', -1) >= 64):
                status = {'Not sent': 'Not Delivered', 'Delivery failed': 'Delivery Failed'}.get(status, status)
                metadata = label(status, 'message-meta', halign=alignment)
                if item.get('type') == 5:
                    metadata.add_css_class('error')
                column.append(metadata)
            self.thread_box.append(column)
            previous = item
        if scroll:
            def bottom():
                adjustment = self.thread_scroll.get_vadjustment(); adjustment.set_value(max(0, adjustment.get_upper() - adjustment.get_page_size())); return False
            GLib.idle_add(bottom)

    def draft_text(self):
        return self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), True)

    def set_draft_text(self, value):
        self.restoring = True; self.buffer.set_text(value); self.restoring = False

    def load_draft(self):
        if not self.selected:
            return
        token, number = self.generation, self.selected['address']
        try:
            address(number)
        except ValueError:
            self.footer.set_label('SMS replies are not available for this sender')
            self.footer.set_visible(True)
            return
        self.footer.set_label(''); self.footer.set_visible(False)
        def received(draft):
            if token == self.generation and not self.draft_dirty:
                self.draft_version = draft['version']; self.draft_loaded = True; self.set_draft_text(draft['body']); self.update()
                if getattr(self, 'pending_prefill', None):
                    prefill = self.pending_prefill; self.pending_prefill = None
                    if not draft['body']:
                        self.set_draft_text(prefill); self.draft_changed()
        self.bridge.execute(self.path, 'getDraft', {'address': number}, received)

    def draft_changed(self, *_):
        self.placeholder.set_visible(not bool(self.draft_text()))
        def resize():
            rect = self.composer.get_iter_location(self.buffer.get_end_iter())
            self.composer_scroll.set_min_content_height(min(130,max(28,rect.y+rect.height+8)))
            return False
        GLib.idle_add(resize)
        if self.restoring:
            return
        self.draft_dirty = True
        if self.draft_timer:
            GLib.source_remove(self.draft_timer)
        self.draft_timer = GLib.timeout_add(350, self.save_draft)
        self.send_button.set_sensitive(self.ready() and self.draft_loaded and bool(self.draft_text().strip()) and not self.sending)

    def save_draft(self):
        self.draft_timer = None
        if not self.ready() or not self.selected or not self.draft_loaded or self.draft_saving or not self.draft_dirty:
            return False
        self.draft_saving = True
        token, text = self.generation, self.draft_text()
        args = dict(address=self.selected['address'], body=text, expectedVersion=self.draft_version)
        def received(draft):
            if token != self.generation:
                return
            self.draft_saving = False; self.draft_version = draft['version']
            self.draft_dirty = text != self.draft_text()
            if self.draft_dirty:
                self.save_draft()
            elif self.after_save:
                callback = self.after_save; self.after_save = None; callback()
        def failed(message):
            if token == self.generation:
                self.draft_saving = False; self.after_save = None; self.show_error(message)
                if 'DRAFT_CONFLICT' in message:
                    self.draft_loaded = False; self.show_draft_conflict()
        self.bridge.execute(self.path, 'setDraft', args, received, failed)
        return False

    def flush_draft(self):
        if self.draft_timer:
            GLib.source_remove(self.draft_timer); self.draft_timer = None
        self.save_draft()

    def show_draft_conflict(self):
        dialog = Adw.AlertDialog(heading='This draft changed on another device', body='Your text is still here. Copy it before reloading the shared draft.')
        dialog.add_response('cancel', 'Keep my text'); dialog.add_response('reload', 'Reload draft')
        def response(_, choice):
            if choice == 'reload':
                self.draft_dirty = False; self.load_draft()
        dialog.connect('response', response); dialog.present(self)

    def accept_sims(self, items):
        self.subscriptions = items
        self.sim_model.splice(0, self.sim_model.get_n_items(), ['Default SIM'] + [s['label'] for s in items])
        self.sim_picker.set_selected(1 if len(items) == 1 else 0)
        self.sim_picker.set_visible(len(items) > 1)

    def composer_key(self, _, keyval, keycode, state):
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state & Gdk.ModifierType.SHIFT_MASK:
            self.send(); return True
        return False

    def send(self):
        if not self.ready() or not self.selected or not self.draft_loaded or self.sending:
            return
        if self.draft_dirty or self.draft_saving:
            self.after_save = self.send; self.flush_draft(); return
        index = self.sim_picker.get_selected()
        sim = self.subscriptions[index-1]['id'] if index and index <= len(self.subscriptions) else None
        try:
            args = self.send_intent.prepare(self.selected['address'], self.draft_text(), sim)
        except ValueError as error:
            self.show_error(error); return
        if self.draft_timer:
            GLib.source_remove(self.draft_timer); self.draft_timer = None
        args['draftVersion'] = self.draft_version
        self.sending = True; token = self.generation; self.update()
        def received(result):
            if token != self.generation:
                return
            self.sending = False
            if result.get('state') in ('submission_unknown', 'failed'):
                self.show_error('Submission ' + result['state'] + '. Review the message on your phone.'); self.update(); return
            self.send_intent.clear(); self.draft_dirty = False; self.set_draft_text('')
            if result.get('threadId'):
                self.selected['id'] = result['threadId']
            self.load_draft(); self.load_thread(); self.load_list(); self.update()
        def failed(message):
            if token == self.generation:
                self.sending = False; self.show_error(message); self.update()
        self.bridge.execute(self.path, 'sendSms', args, received, failed)

    def update_menu(self):
        if not self.selected:
            return
        self.pin_button.set_label('Unpin conversation' if self.selected.get('pinned') else 'Pin conversation')
        self.archive_action.set_label('Move to inbox' if self.selected.get('archived') else 'Archive conversation')
        self.mute_button.set_label('Unmute notifications' if self.selected.get('muted') else 'Mute notifications')

    def set_meta(self, key):
        if not self.selected or not self.selected.get('id'):
            return
        value = not self.selected.get(key, False); token = self.generation
        self.menu.popdown()
        def done(_):
            if token == self.generation:
                self.selected[key] = value; self.update_menu(); self.load_list()
        self.bridge.execute(self.path, 'setConversation', {'threadId': self.selected['id'], key: value}, done)

    def delete(self):
        if not self.selected or not self.selected.get('id'):
            return
        self.menu.popdown()
        dialog = Adw.AlertDialog(heading='Delete this conversation?', body='This permanently deletes the SMS conversation from your phone and connected devices.')
        dialog.add_response('cancel', 'Cancel'); dialog.add_response('delete', 'Delete')
        dialog.set_response_appearance('delete', Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response('cancel'); dialog.set_close_response('cancel')
        token = self.generation
        def response(_, choice):
            if choice == 'delete' and token == self.generation:
                self.bridge.execute(self.path, 'deleteConversation', {'threadId': self.selected['id']}, lambda _: (self.clear_private(), self.load_list()))
        dialog.connect('response', response); dialog.present(self)

    def call(self):
        if self.selected:
            self.bridge.phone(self.path, self.selected['address'], failed=self.show_error)

    def new_message(self, number='', body=''):
        dialog = Adw.Dialog(title='New Message', content_width=420, content_height=250)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_start=20, margin_end=20, margin_top=8, margin_bottom=20)
        entry = Gtk.Entry(placeholder_text='Name or phone number', text=number)
        entry.add_css_class('messages-search'); entry.set_hexpand(True)
        to = Gtk.Box(spacing=10); to.append(label('To:', 'eyebrow', xalign=0)); to.append(entry); box.append(to)
        contacts = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE); contacts.add_css_class('boxed-list')
        contact_scroll = Gtk.ScrolledWindow(child=contacts, max_content_height=220, propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        box.append(contact_scroll)
        error = label('', 'error', wrap=True); error.set_visible(False); box.append(error)
        request = [0]
        def search(*_):
            request[0] += 1; token = request[0]; query = entry.get_text()
            try:
                address(query); go.set_sensitive(True)
            except ValueError:
                go.set_sensitive(False)
            def received(page):
                if token != request[0]:
                    return
                clear(contacts)
                items = page.get('items', [])[:8]
                contact_scroll.set_visible(bool(items))
                for item in items:
                    row = Adw.ActionRow(title=item['name'], subtitle=item['number'], activatable=True, use_markup=False)
                    row.connect('activated', lambda _, i=item: entry.set_text(i['number'])); contacts.append(row)
            self.bridge.execute(self.path, 'searchContacts', {'query': query, 'limit': 8}, received, lambda _: contact_scroll.set_visible(False))
        entry.connect('changed', search)
        def start():
            try:
                value = address(entry.get_text())
            except ValueError as problem:
                error.set_label(str(problem)); error.set_visible(True); return
            dialog.close(); self.open_conversation(dict(id='', address=value, name=value))
            if body:
                # Prefill only after the shared draft has loaded, without overwriting it.
                self.pending_prefill = body
        go = button('Continue', start, css='suggested-action'); go.set_halign(Gtk.Align.END); go.set_sensitive(False); box.append(go)
        entry.connect('activate', lambda *_: start())
        view = Adw.ToolbarView(content=box); header = Adw.HeaderBar(); header.pack_start(button('Cancel', dialog.close, css='flat')); view.add_top_bar(header); dialog.set_child(view); dialog.present(self)
        search()

    def settings(self):
        dialog = Adw.PreferencesDialog(title='Messages')
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title='Connection', description='Sync SMS with your phone through Unity.')
        group.add(Adw.ActionRow(title='SMS Messaging', subtitle='MMS, RCS and iMessage are not supported.'))
        row = Adw.ActionRow(title='Connection', subtitle='Enable companion access in Unity Messages on Android, then enable Messages in Unity on both devices.')
        row.add_suffix(button('Open Unity', self.open_unity, 'external-link-symbolic')); group.add(row)
        page.add(group); dialog.add(page); dialog.present(self)

    def open_unity(self):
        helper = Path(__file__).resolve().parents[2]/'libexec/unity/unityctl'
        if not helper.is_file():
            helper = Path(GLib.find_program_in_path('unityctl') or '/nonexistent')
        try:
            Gio.Subprocess.new([str(helper), 'launch-gtk'], Gio.SubprocessFlags.NONE)
        except GLib.Error:
            self.show_error('Install and start Unity, then pair your phone.')

    def closing(self, *_):
        if self.ready() and self.draft_loaded and (self.draft_dirty or self.draft_saving):
            self.after_save = self.close; self.flush_draft(); return True
        return False


class App(Adw.Application):
    def __init__(self, bridge_factory=Bridge, preferred_device=None, recipient=None):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.bridge_factory = bridge_factory; self.preferred_device = preferred_device
        self.recipient = recipient
        self.add_main_option('device', 0, GLib.OptionFlags.NONE, GLib.OptionArg.STRING, 'Select a paired phone', 'DEVICE')
        self.add_main_option('recipient', 0, GLib.OptionFlags.NONE, GLib.OptionArg.STRING, 'Compose an SMS', 'NUMBER')
        self.bridge = self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        style = Adw.StyleManager.get_default()
        provider = Gtk.CssProvider()
        def update_style(*_):
            provider.load_from_string(CSS + (DARK_CSS if style.get_dark() else ''))
        update_style(); style.connect('notify::dark', update_style)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.bridge = self.bridge_factory(self.changed, self.error)
        for name, callback, accelerators in [('new', lambda: self.window.new_message() if self.window.ready() else None, ['<Primary>n']), ('search', lambda: self.window.search.grab_focus(), ['<Primary>f']), ('quit', lambda: self.window.close() if self.window else self.quit(), ['<Primary>q'])]:
            action = Gio.SimpleAction.new(name, None); action.connect('activate', lambda _, __, cb=callback: cb()); self.add_action(action); self.set_accels_for_action('app.'+name, accelerators)

    def do_activate(self):
        if self.window is None:
            self.window = MessagesWindow(self)
        self.window.present()

    def do_command_line(self, command_line):
        options = command_line.get_options_dict()
        device = options.lookup_value('device', None); recipient = options.lookup_value('recipient', None)
        try:
            if device and device.unpack():
                self.preferred_device = device_path(device.unpack())
            if recipient:
                self.recipient = address(recipient.unpack())
        except ValueError:
            return 1
        self.activate()
        if self.preferred_device and self.preferred_device != self.window.path:
            self.window.choose_device(self.preferred_device)
        if self.recipient and self.window.ready():
            number = self.recipient; self.recipient = None; self.window.new_message(number)
        self.window.update()
        return 0

    def changed(self):
        if self.window:
            self.window.update()

    def error(self, message):
        if self.window:
            self.window.show_error(message)


def main():
    return App().run(sys.argv)


if __name__ == '__main__':
    raise SystemExit(main())
