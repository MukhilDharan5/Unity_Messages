# Validation scope

Validation results for this checkout are summarized in `validation.json`. Native UI screenshots live in `screenshots/`. `loopback-latency.json` measures an isolated desktop TLS peer through the actual Unity daemon and D-Bus API; it is not an Android, Wi-Fi/Bluetooth or carrier benchmark.

The 0.2.0 interface was rendered and reviewed in Android light/dark conversation views and the inbox, plus Linux desktop, compact, dark, empty, disconnected and contact-picker views. Screenshots use synthetic contacts and messages. Native UI checks include selection highlighting and compact composer sizing; the Linux window controls remain available when no conversation is selected.

The automated checks cover Android compilation/lint; provider reads, search, keyset pagination, read/archive/pin/deletion behavior; draft compare-and-swap; persisted nonce deduplication and multipart reports across repository recreation; package/signer trust; role loss; consent revocation; native Compose rendering; native libadwaita layouts; latest-draft-before-send ordering; uncertain send retries; desktop stale-reply suppression and disconnection privacy; Unity command validation, TLS/D-Bus forwarding, reconnect and grant revocation.

Physical acceptance remains necessary before treating this as a daily-use messaging app:

1. Install matching APKs with their expected signing identities. Verify SMS role selection and permission denial/revocation on the target Android/OEM version.
2. Receive a real single-part and multipart SMS with Messages foregrounded, backgrounded and after process recreation. Verify one provider row and one desktop alert.
3. Send through every active SIM. Test radio-off/no-service, carrier failure, absent delivery reports and a connection drop during submission. Confirm no automatic duplicate sends.
4. Edit drafts on both screens, including simultaneous changes; verify conflict handling and version-preserving send clearing.
5. Check read/delete/archive/pin/mute changes on both devices, navigation from Unity Phone and desktop SMS alerts, sleep/resume and Unity reconnection.
6. Measure phone-event-to-desktop-render median/p95 under real LAN and Bluetooth conditions, including load from another Unity feature. Carrier delivery latency is a separate metric.
7. If you require MMS/RCS, keep an application that supports them as the default handler. This implementation must not be represented as multimedia-ready.

The read-only `InboxProbe` instrumentation reports role/permission flags, provider row counts and an inbox page count. It never exports sender addresses, message bodies or contact names and does not send messages or mark conversations read. Use it to reproduce the role-held/legacy-lookup-null regression on an actual device. The temporary diagnostic APK is separate from the installed application.

No real SMS was sent, no SMS history was edited by the diagnostic probe, and no production pairing was replaced. Real carrier send/receive behavior remains a separate acceptance step.
