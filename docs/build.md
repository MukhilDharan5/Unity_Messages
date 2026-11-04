# Build and install

## Android

Use JDK 21 and the Android 37 SDK. Set `ANDROID_HOME` or an untracked `local.properties` with `sdk.dir`. Run:

```sh
bash tools/build.sh
```

The script builds the debug APK, runs Android/Robolectric tests, runs app and IPC lint and packages the result. The adjacent Unity Android toolchain can supply Java/SDK. For an offline build, use an existing Gradle dependency cache and pass `--offline`. `GRADLE_RO_DEP_CACHE` must point at the canonical parent of `modules-2`, not `modules-2` itself. Local verification used the adjacent Gradle 9.6.0 executable with a project-private Gradle user home and read-only shared cache.

`python3 tools/package.py --with-unity` also includes the matching integrated Unity companion APK and release `unityd`/`unityctl` binaries when those adjacent builds have completed. The source archive includes the adapters and tests. The Linux frontend archive expects an installed matching Unity build; it does not contain a second background transport.

For persistent development signing, set `UNITY_MESSAGES_DEBUG_KEYSTORE` to a retained development keystore outside source. This build assumes the conventional Android debug alias/password. The public signer is extracted with `apksigner` by `tools/package.py`; signing secrets are never packaged. A release signing workflow and store distribution are not configured.

Changing the Messages signing identity requires rebuilding the Unity adapter with the new public `dist/signer.sha256`. Changing the companion signing identity requires intentionally updating Messages’ trusted package/certificate allowlist and known-signer resources. Uninstalling an app is not an upgrade strategy because it may delete its private drafts/settings.

## Integration

Keep `Unity_Messages`, `Unity_Android`, `Unity_Linux` and `Unity_Phone` beside each other. After building/package generation:

```sh
python3 integration/apply.py
python3 integration/apply.py --apply
```

The default is a dry run. It computes all edits before writing and rejects unexpected integration anchors. Re-running against unchanged sources is idempotent. It preserves unrelated source changes. It intentionally migrates the existing SMS feature from direct provider/modem access to Messages Binder calls. Rebuild and install the matching Unity Android companion with its retained signing key and rebuild/install Unity Linux with its normal scripts. Reinstall the Unity Phone Linux frontend to pick up its contact action changes. Unity Phone Android needs no change: it already uses Android’s default SMS intent.

## Linux frontend

After installing the matching Unity Linux build:

```sh
python3 linux/install.py
unity-messages
```

The default prefix is `~/.local`. A custom prefix is supported with `--prefix`. The installer expects `PREFIX/libexec/unity/unityctl`, installs the frontend into `PREFIX/share/unity-messages`, and adds a desktop entry, original SVG icon and argv-preserving launcher. It does not change your default URI handlers, start a daemon, rewrite pairing credentials or alter existing access grants.

For source inspection, run `python3 linux/unity_messages.py`. Grant its separate **Unity Messages** session in Unity, or inspect/authorize its exact client ID with `unityctl clients` and `unityctl authorize ID`. The client label alone is not an identity. Production use should use the PID-verified installed launcher.

## Tests

```sh
python3 -m unittest discover -s linux/tests -p test_protocol.py -v
python3 tools/run-ui.py
dbus-run-session -- python3 linux/tests/test_transport.py
```

The UI runner creates an isolated local Broadway display, headless Firefox viewer, temporary configuration and session bus. It does not manipulate your active desktop. It requires `gtk4-broadwayd`, Firefox and PyGObject. Transport tests require the adjacent Unity Linux debug daemon and CLI to have been rebuilt. They pair a test-only TLS peer with an isolated temporary daemon, never a physical phone. Screenshots and the loopback latency report are written under `docs/`.
