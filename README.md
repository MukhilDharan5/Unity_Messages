# Unity Messages

## Windows 10 and Windows 11

A native WinUI 3 desktop port is implemented in the adjacent `Unity_Windows`
project. Build it with `scripts/build.ps1 -Publish -SelfContained` and launch
`dist/Unity/UnityMessages.exe`, or use the installed **Unity Messages** Start menu
entry. It uses Unity's existing authenticated transport and this Android app's
Messages API, including shared drafts, search, SIMs and conversation metadata.
The main Unity Windows app no longer contains a Messages tab. The SMS-only scope
is unchanged. See `Unity_Windows/docs/communications.md` for setup and validation.

Part of [Unity](https://github.com/MukhilDharan5/Unity). This is an independent repository. See [repository scope and dependencies](docs/repository.md) and the [Core / Basic / Advanced definitions](https://github.com/MukhilDharan5/Unity/blob/main/README.md#unity-core-basic-and-advanced). The current sources are combined builds; separate tier builds are not implemented.


A native Android SMS app and a GTK 4/libadwaita Linux companion. Android owns the messages, SIM selection and carrier reports. Linux is a thin client of Android, connected through **Unity’s existing authenticated transport**. There is no separate socket server, cloud service or pairing system in Messages.

This is a **0.2.0 SMS-only implementation**. It does not implement MMS, RCS or iMessage. Set it as your default SMS app only if that limitation suits you. Incoming MMS pushes produce an explicit unsupported notification; they are not downloaded. Use an MMS-capable default application if you need multimedia or group MMS.

![Native Linux conversation](docs/screenshots/linux-conversation.png)

<img src="docs/screenshots/android-inbox.png" alt="Unity Messages Android inbox" width="300"> <img src="docs/screenshots/android-conversation.png" alt="Unity Messages Android conversation" width="300">

The Linux and Android UI test captures use example conversations.

## Included

- Android inbox, conversation view, contact search and new-message composer; default-SMS setup; send and receive SMS; dual SIM selection; private notifications; multipart sent/delivery reports.
- Native adaptive libadwaita Linux inbox and chat pane, search, conversation/history pagination, keyboard shortcuts, contact picker and SIM selection.
- Shared read state, archive, pins, notification muting and versioned drafts. Deleting a conversation deletes its SMS from the phone after confirmation.
- Calls open Unity Phone. Unity Phone’s Linux contact actions open Unity Messages. Android’s SMS intents and Phone’s “compose SMS” action target the selected default SMS app.
- Binder services with explicit user consent and package/certificate checks. Unity continues to own paired-device authorization, encryption, Wi-Fi/Bluetooth selection and reconnection.

Read [architecture and protocol](docs/architecture.md), [setup and builds](docs/build.md), and [validation](docs/validation.md) for scope and limitations.

## Try it

1. Build with `bash tools/build.sh` or use the APK in `dist/`. Keep the same signing key for updates.
2. Install **Unity Messages** on Android 12+. Set it as the default SMS application and grant its SMS permissions. Contacts, SIM labels and notifications have their own optional permissions.
3. In Messages → Settings, enable **Allow companion access**.
4. Run `python3 integration/apply.py` to inspect the changes to adjacent `Unity_Android`, `Unity_Linux` and `Unity_Phone`. Use `--apply` to install those source adapters, then rebuild Unity Android and Unity Linux. The adapter pins the public signer in `dist/signer.sha256`; regenerate the package before applying after a signing change.
5. Pair Android and Linux in Unity and enable the **Unity Messages bridge** in Unity’s Linux settings and **Messages** in Android’s Features. Consent and role changes update the connection state automatically.
6. Install the Linux frontend with `python3 linux/install.py` after installing the matching Unity build. Launch **Messages** from the app launcher or run `unity-messages`. Unity hosts the communication bridge; its main window has no duplicate inbox, composer or Messages page. The installed launcher grants access only to its verified child process. A source run (`python3 linux/unity_messages.py`) instead needs a separate client grant in Unity.

Linux requirements: Python 3 with PyGObject, GTK ≥4.12 and libadwaita ≥1.5; Unity with this project’s adapters. On Fedora: `python3-gobject gtk4 libadwaita`. Android build requirements: JDK 21, SDK 37, Gradle 9.6.0; the wrapper and adjacent Unity toolchain are supported.

Keyboard shortcuts: **Ctrl+N** new message, **Ctrl+F** search, **Enter** send, **Shift+Enter** newline, **Ctrl+Q** close.

## Design references

Version 0.2.0 replaces the promotional headers with a compact Messages interface: gray contact avatars, blue navigation and selection, green SMS bubbles, grouped timestamps and an inline composer. Both apps support light and dark appearances. Linux retains native libadwaita window controls and adapts to a single conversation pane at narrow widths.

[Fossify Messages](https://github.com/FossifyOrg/Messages) informed the local SMS ownership and permission model. [Messages on iPhone](https://support.apple.com/en-ca/guide/iphone/iph82fb73ba3/ios) and [Messages on Mac](https://support.apple.com/en-gb/guide/messages/welcome/mac) informed the conversation hierarchy, avatars, spacing and bubbles. Linux uses real [libadwaita navigation widgets](https://gnome.pages.gitlab.gnome.org/libadwaita/doc/main/class.NavigationSplitView.html). This is an independent implementation; no Fossify or Apple source, artwork or proprietary messaging protocol is included.

## Relationship to other Unity projects

Unity Messages owns SMS on Android and provides a Linux client. [Unity Android](https://github.com/MukhilDharan5/Unity_Android) bridges its approved service to [Unity Linux](https://github.com/MukhilDharan5/Unity_Linux), which provides the authenticated transport. [Unity Phone](https://github.com/MukhilDharan5/Unity_Phone) handles calling and contacts separately; the apps can open each other for the corresponding actions. See the [Unity hub](https://github.com/MukhilDharan5/Unity) for the project map.
