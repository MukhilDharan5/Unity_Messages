# Unity Messages — Android and Linux: repository scope

Part of [Unity](https://github.com/MukhilDharan5/Unity). [Core](https://github.com/MukhilDharan5/Unity/blob/main/docs/core.md), [Basic](https://github.com/MukhilDharan5/Unity/blob/main/docs/basic.md) and [Advanced](https://github.com/MukhilDharan5/Unity/blob/main/docs/advanced.md) describe feature boundaries, not additional repositories.

## Ownership

Android `app/` owns SMS role, provider operations, sending/receiving and reports. `ipc/` defines its Android contract. `linux/` owns the libadwaita inbox/composer. `integration/` maintains adapters for the Android/Linux communication apps and optional Phone integration.

Messages is an optional Basic application over Unity Core, with its own SMS permissions and companion consent. It must not open a second network listener or duplicate pairing. Current support is SMS only; MMS/RCS remain unsupported. The main Unity UI does not own another inbox.

## Independent development

Build using `docs/build.md` and the local Gradle wrapper with SDK/JDK configured. The build can optionally reuse an adjacent Unity Android toolchain. The Linux frontend requires installed Unity Linux and the Android companion/Message bridge for remote use. Adapter commands accept `--android`, `--linux`, `--phone` and `--certificate` for explicit source paths; they default to a dry run. Optional `tools/package.py --with-unity` bundles matching prebuilt adjacent companion binaries; normal packages contain Messages only.

The repository split preserves the current implementation and work in progress. It does not create tier-specific packages, enforce privilege isolation, change Android package identities/signers, or establish new physical-device/security validation. Keep protocol and IPC changes coordinated with the other affected repositories.

## Related repositories

| Repository | Purpose |
| --- | --- |
| [Unity](https://github.com/MukhilDharan5/Unity) | Documentation and tier definitions |
| [Unity Linux](https://github.com/MukhilDharan5/Unity_Linux) | Linux communication and platform app |
| [Unity Windows](https://github.com/MukhilDharan5/Unity_Windows) | Windows communication and platform app |
| [Unity Android](https://github.com/MukhilDharan5/Unity_Android) | Android connectivity companion |
| [Unity Phone](https://github.com/MukhilDharan5/Unity_Phone) | Android and Linux Phone apps |
| [Unity Messages](https://github.com/MukhilDharan5/Unity_Messages) | Android and Linux SMS apps |
| [Unity Continuity Companion](https://github.com/MukhilDharan5/Unity_Continuity_Companion) | Firefox extension and browser continuity |
