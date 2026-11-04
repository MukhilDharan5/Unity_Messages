#!/usr/bin/env python3
"""Install the native frontend beside a Unity build with the Messages launcher adapter."""
import argparse
from pathlib import Path
import shutil
import stat

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--prefix', type=Path, default=Path.home()/'.local')
args = parser.parse_args()
prefix = args.prefix.expanduser().resolve()
helper = prefix/'libexec/unity/unityctl'
if not helper.is_file():
    parser.error('Install the integrated Unity Linux build first; libexec/unity/unityctl is required.')
target = prefix/'share/unity-messages'; target.mkdir(parents=True, exist_ok=True)
for name in ('unity_messages.py', 'bridge.py', 'protocol.py'):
    shutil.copyfile(ROOT/'linux'/name, target/name); (target/name).chmod(0o644)
bin = prefix/'bin'; bin.mkdir(parents=True, exist_ok=True)
launcher = bin/'unity-messages'
# Python launcher preserves arguments as an argv vector; paths and numbers never enter a shell.
launcher.write_text('#!/usr/bin/python3\nimport os,sys\nos.execv('+repr(str(helper))+', ['+repr(str(helper))+', "launch-messages", *sys.argv[1:]])\n')
launcher.chmod(0o755)
desktop = prefix/'share/applications/org.unityconnect.Unity.Messages.desktop'; desktop.parent.mkdir(parents=True, exist_ok=True)
desktop.write_text('[Desktop Entry]\nType=Application\nName=Messages\nComment=Your phone’s SMS messages, connected with Unity\nExec="'+str(launcher).replace('"','\\"')+'"\nIcon=org.unityconnect.Unity.Messages\nTerminal=false\nCategories=Network;Chat;GTK;GNOME;\nStartupNotify=true\n')
icons = prefix/'share/icons/hicolor/scalable/apps'; icons.mkdir(parents=True, exist_ok=True)
shutil.copyfile(ROOT/'linux/org.unityconnect.Unity.Messages.svg', icons/'org.unityconnect.Unity.Messages.svg')
print('Installed Unity Messages at '+str(target))
