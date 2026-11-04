#!/usr/bin/env python3
"""Package the verified app, frontend and public signer inventory; never private keys."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
dist = ROOT/'dist'; dist.mkdir(exist_ok=True)
apk = ROOT/'app/build/outputs/apk/debug/app-debug.apk'
metadata=json.loads((apk.parent/'output-metadata.json').read_text())
version=metadata['elements'][0]['versionName']
if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',version) is None:
    raise SystemExit('Unexpected APK version name')
stem=f'UnityMessages-{version}'
shutil.copyfile(apk, dist/f'{stem}-debug.apk')
sdk = Path(os.environ.get('ANDROID_HOME', ROOT.parent/'Unity_Android/.tools/android-sdk'))
signer = sorted((sdk/'build-tools').glob('*/apksigner'))[-1]
result = subprocess.check_output([str(signer), 'verify', '--print-certs', str(apk)], text=True, stderr=subprocess.DEVNULL)
digest = re.search(r'certificate SHA-256 digest: ([a-f0-9]{64})', result).group(1)
(dist/'signer.sha256').write_text(digest+'\n')
with tarfile.open(dist/f'{stem}-linux.tar.gz', 'w:gz') as archive:
    for name in ('unity_messages.py', 'bridge.py', 'protocol.py', 'install.py', 'org.unityconnect.Unity.Messages.svg'):
        archive.add(ROOT/'linux'/name, arcname='UnityMessages/linux/'+name)
    archive.add(ROOT/'README.md', arcname='UnityMessages/README.md')
    archive.add(ROOT/'LICENSE', arcname='UnityMessages/LICENSE')
files = [dist/f'{stem}-debug.apk', dist/f'{stem}-linux.tar.gz', dist/'signer.sha256']
with tarfile.open(dist/f'{stem}-source.tar.gz', 'w:gz') as archive:
    for name in ('app','ipc','linux','tools','docs','integration','gradle','gradlew','gradlew.bat','settings.gradle.kts','build.gradle.kts','gradle.properties','README.md','LICENSE','.gitignore'):
        path=ROOT/name
        def source_only(item):
            parts=Path(item.name).parts
            return None if any(part in ('build','__pycache__') for part in parts) or item.name.endswith('.pyc') else item
        archive.add(path,arcname='UnityMessages/'+name,filter=source_only)
files.append(dist/f'{stem}-source.tar.gz')
if '--with-unity' in sys.argv:
    for name in ('unityd','unityctl'):
        shutil.copyfile(ROOT.parent/'Unity_Linux/target/release'/name,dist/name); (dist/name).chmod(0o755); files.append(dist/name)
    companion=dist/'UnityCompanion-Messages-debug.apk'
    shutil.copyfile(ROOT.parent/'Unity_Android/app/build/outputs/apk/debug/app-debug.apk',companion); files.append(companion)
(dist/'SHA256SUMS').write_text(''.join(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.name+'\n' for path in files))
print('Packaged Android APK and Linux frontend in '+str(dist))
