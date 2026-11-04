"""Old Unity message links must open the standalone app without an embedded inbox."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('unity_shell', ROOT.parent/'Unity_Linux/unity-gtk/unity.py')
shell = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shell)


def command_line(device):
    options = SimpleNamespace(lookup_value=lambda name, _: shell.GLib.Variant('s', device) if name == 'open-messages' else None)
    return SimpleNamespace(get_options_dict=lambda: options)


class StandaloneMessagesLinks(unittest.TestCase):
    def test_old_message_link_opens_standalone_client_without_a_unity_window(self):
        device = 'ab'*16
        with patch.object(shell, 'launch_messages', return_value=0) as launch:
            self.assertEqual(shell.App.do_command_line(None, command_line(device)), 0)
            launch.assert_called_once_with(device)

    def test_invalid_device_does_not_launch_an_app(self):
        with patch.object(shell, 'launch_messages') as launch:
            for device in ('../phone', 'a'*31, 'Z'*32):
                self.assertEqual(shell.App.do_command_line(None, command_line(device)), 1)
            launch.assert_not_called()

    def test_compatibility_link_uses_verified_messages_launcher(self):
        device = 'ab'*16
        with patch.object(shell.Gio.Subprocess, 'new') as launch:
            self.assertEqual(shell.launch_messages(device), 0)
            args = launch.call_args.args[0]
            self.assertEqual(args[1:], ['launch-messages', '--device='+device])


if __name__ == '__main__':
    unittest.main()
