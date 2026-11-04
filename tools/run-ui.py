#!/usr/bin/env python3
"""Run GTK tests on an isolated Broadway display and session bus."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='unity-messages-ui-') as folder:
    root = Path(folder); runtime = root/'runtime'; runtime.mkdir(mode=0o700)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0)); port = probe.getsockname()[1]
    display_id = 100 + os.getpid() % 10000
    env = dict(os.environ, XDG_RUNTIME_DIR=str(runtime), XDG_CONFIG_HOME=str(root/'config'),
        XDG_DATA_HOME=str(root/'data'), GSETTINGS_BACKEND='memory', GDK_BACKEND='broadway',
        BROADWAY_DISPLAY=f':{display_id}', GSK_RENDERER='cairo', GTK_USE_PORTAL='0', PYTHONWARNINGS='ignore::DeprecationWarning')
    server = subprocess.Popen(['gtk4-broadwayd', '-a', '127.0.0.1', '-p', str(port), f':{display_id}'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = None
    try:
        for _ in range(150):
            if (runtime/f'broadway{display_id}.socket').exists():
                break
            if server.poll() is not None:
                raise RuntimeError('Broadway server failed')
            time.sleep(.02)
        profile = root/'firefox'; profile.mkdir()
        browser = subprocess.Popen(['/usr/bin/firefox', '-no-remote', '-headless', '-profile', str(profile), f'http://127.0.0.1:{port}/'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        result = subprocess.run(['dbus-run-session', '--', sys.executable, *(sys.argv[1:] or [str(ROOT/'linux/tests/test_ui.py')])], env=env, cwd=ROOT)
    finally:
        if browser and browser.poll() is None:
            browser.terminate(); browser.wait(timeout=15)
        server.terminate(); server.wait(timeout=10)
    raise SystemExit(result.returncode)
