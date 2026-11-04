"""Remove the superseded SMS interface without changing Unity's SMS transport."""
import ast


MARKER = '    # SMS conversations belong to the standalone Unity Messages app.\n'


def standalone_messages(source):
    if MARKER in source:
        return source
    tree = ast.parse(source)
    window = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Window')
    obsolete = {'build_messages', 'open_messages_client', 'load_messages', 'show_messages',
                'render_threads', 'thread_selected', 'render_conversation', 'scroll_messages_end',
                'compose_message', 'send_message'}
    lines = source.splitlines(keepends=True)
    methods = [node for node in window.body if isinstance(node, ast.FunctionDef) and node.name in obsolete]
    for node in sorted(methods, key=lambda node: node.lineno, reverse=True):
        end = node.end_lineno
        while end < len(lines) and not lines[end].strip():
            end += 1
        del lines[node.lineno - 1:end]
    source = ''.join(lines)
    for prefix in ('.thread-row ', '.message-bubble ', '.message-outgoing ', '.conversation-pane ', '.composer '):
        source = ''.join(line for line in source.splitlines(keepends=True) if not line.startswith(prefix))
    removed_lines = {
        "        self.sms_revision = None\n", "        self.last_sms_id = None\n",
        "        self.message_pages = {}\n", "        self.message_data = []\n",
        "        self.selected_address = None\n", "        self.build_messages()\n",
        "        bp.add_setter(self.message_split, 'collapsed', True)\n",
        "                    (self.sms_button, 'sms'), (self.new_message, 'sms'), (self.message_refresh, 'sms'),\n",
        "            self.sms_address.set_text('')\n", "            self.sms_body.get_buffer().set_text('')\n",
        "        self.set_accels_for_action('app.new-message', ['<primary>n'])\n",
        "            'new-message': (lambda w, _: (self.show_page('messages'), w.compose_message()), None, None),\n",
    }
    source = ''.join(line for line in source.splitlines(keepends=True) if line not in removed_lines)
    source = source.replace('        self.messages_loaded = self.photos_loaded = False\n', '        self.photos_loaded = False\n', 1)
    source = source.replace("        # Libadwaita activates one matching breakpoint. The narrower condition\n        # must come last and collapse both navigation views together.\n", '')
    source = source.replace("        elif page == 'messages' and self.enabled('sms'):\n            self.load_messages()\n", '')
    source = source.replace("groups = {'notifications': ['notifications'], 'messages': ['sms'],", "groups = {'notifications': ['notifications'],")
    source = source.replace("        self.messages_native = state.get('sms', {}).get('source') == 'unity_messages'\n        self.native_message_launch.set_visible(self.messages_native)\n", '')
    first = source.index("        reports = state.get('sms', {}).get('reports', {})")
    last = source.index('        self.render_media_sources(', first)
    source = source[:first] + source[last:]
    first = source.index("        revision = state.get('sms', {}).get('revision')")
    last = source.index('        if not connected:', first)
    source = source[:first] + source[last:]
    first = source.index('            self.messages_loaded = self.photos_loaded = False')
    last = source.index('            self.photo_items,', first)
    source = source[:first] + '            self.photos_loaded = False\n' + source[last:]
    source = source.replace("'notifications': 'Notifications', 'messages': 'Messages',", "'notifications': 'Notifications',")
    source = source.replace("FEATURE_TITLES = {'sms': 'Text Messages',", "FEATURE_TITLES = {'sms': 'Unity Messages Bridge',")
    source = source.replace("title='Phone and laptop audio' if feature == 'audio' else feature.replace('_', ' ').title()", "title='Unity Messages bridge' if feature == 'sms' else 'Phone and laptop audio' if feature == 'audio' else feature.replace('_', ' ').title()")
    source = source.replace("'share-link': win.enabled('urls'), 'new-message': win.enabled('sms'),", "'share-link': win.enabled('urls'),")
    source = source.replace(", item('New Message…', 'new-message')", '')
    source = source.replace('Unity can display phone notifications, messages, files and Firefox page summaries, and use controls such as sending SMS, playing media and restoring Firefox pages.', 'Unity can display phone notifications, files and Firefox page summaries, and use controls such as playing media and restoring Firefox pages.')
    source = source.replace("'Open messages for a phone'", "'Open Unity Messages for a phone'")
    source = source.replace("    def do_command_line(self, command_line):\n        for option_name, page in [('open-messages', 'messages'), ('open-notifications', 'notifications')]:", """    def do_command_line(self, command_line):
        target = command_line.get_options_dict().lookup_value('open-messages', None)
        if target is not None:
            device = target.unpack()
            if len(device) != 32 or any(c not in '0123456789abcdef' for c in device): return 1
            return launch_messages(device)
        for option_name, page in [('open-notifications', 'notifications')]:""")
    helper = '''def launch_messages(device):
    """Keep old notification links working by opening the standalone client."""
    helper = Path(__file__).resolve().parents[2]/'libexec/unity/unityctl'
    if not helper.is_file(): helper = Path(GLib.find_program_in_path('unityctl') or '/nonexistent')
    try:
        Gio.Subprocess.new([str(helper), 'launch-messages', '--device='+device], Gio.SubprocessFlags.NONE)
        return 0
    except GLib.Error as error:
        print('Could not open Unity Messages: '+error.message, file=sys.stderr)
        return 1


'''
    source = source.replace('class App(Adw.Application):\n', helper + 'class App(Adw.Application):\n' + MARKER, 1)
    ast.parse(source)
    return source


def shell_smoke_test(source):
    source = source.replace("('messages', 1140, 820, False), ", '')
    source = source.replace("('messages', 420, 740, False), ", '')
    source = source.replace('assert len(win.pages) == 10', 'assert len(win.pages) == 9')
    source = source.replace("        assert win.pages['messages'].page_title == 'Messages'", "        assert 'messages' not in win.pages\n        assert not hasattr(win, 'sms_body')\n        assert not any(method == 'Execute' and args[0] == 'sms' for method, args in win.client.calls)")
    source = source.replace("        assert win.message_split.get_collapsed() == (win.get_width() <= 1080 * sp), 'Conversation breakpoint'\n", '')
    source = source.replace("    if name == 'messages':\n        win.selected_address = '+1 555 0100'\n        win.render_conversation()\n        win.message_split.set_show_content(True)\n", '')
    source = source.replace('win.messages_loaded = win.photos_loaded = True', 'win.photos_loaded = True')
    source = source.replace('assert not win.photo_items and not win.message_data', "assert not win.photo_items and not hasattr(win, 'message_data')")
    if "    win.show_messages({'messages': [" in source:
        first = source.index("    win.show_messages({'messages': [")
        last = source.index('    # An unrelated notification', first)
        source = source[:first] + source[last:]
    ast.parse(source)
    return source


def shell_desktop_test(source):
    source = source.replace("    choose('Share', 'New Message…')\n    assert win.stack.get_visible_child_name() == 'messages' and win.message_split.get_show_content()\n", '')
    source = source.replace("'device', 'page-messages', 'send-files'", "'device', 'page-notifications', 'send-files'")
    if "assert 'page-messages' not in actions and 'new-message' not in actions" not in source:
        source = source.replace("        app.sync_desktop()\n        assert app.lookup_action('find-phone').get_enabled()", "        assert 'page-messages' not in actions and 'new-message' not in actions\n        app.sync_desktop()\n        assert app.lookup_action('find-phone').get_enabled()")
    source = source.replace("menu_node(tree, 'Open Page', 'Messages')", "menu_node(tree, 'Open Page', 'Notifications')")
    source = source.replace("win.stack.get_visible_child_name() == 'messages'", "win.stack.get_visible_child_name() == 'notifications'")
    ast.parse(source)
    return source
