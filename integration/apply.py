#!/usr/bin/env python3
"""Apply narrow, repeatable adapters to the adjacent Unity projects. Defaults to a dry run."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from shell import standalone_messages, shell_smoke_test, shell_desktop_test

ROOT = Path(__file__).resolve().parents[1]


def replace_once(text, before, after):
    if after in text:
        return text
    if text.count(before) != 1:
        raise ValueError('Integration anchor changed: ' + before[:100])
    return text.replace(before, after, 1)


def plan(android, linux, phone, certificate):
    writes = {}
    telephony = android / 'app/src/main/java/org/unityconnect/companion/Telephony.kt'
    content = telephony.read_text()
    if 'class SmsFeature(' in content:
        first = content.index('class SmsFeature(')
        last = content.index('/** Compatibility notification feature', first)
        content = content[:first] + content[last:]
    writes[telephony] = content
    writes[telephony.with_name('MessagesBridge.kt')] = (ROOT/'integration/SmsFeature.kt').read_text().replace('@MESSAGES_CERTIFICATE@', certificate)
    for source in (ROOT/'ipc/src/main/aidl').rglob('*.aidl'):
        writes[android/'app/src/main/aidl'/source.relative_to(ROOT/'ipc/src/main/aidl')] = source.read_text()
    source = ROOT/'ipc/src/main/java/org/unityconnect/messages/ipc/UnityMessagesClient.kt'
    writes[android/'app/src/main/java/org/unityconnect/messages/ipc/UnityMessagesClient.kt'] = source.read_text()
    manifest = android/'app/src/main/AndroidManifest.xml'
    content = manifest.read_text()
    content = re.sub(r'^[ \t]*<uses-permission android:name="android.permission.(?:READ_SMS|SEND_SMS)" />\n', '', content, flags=re.M)
    permission = '    <uses-permission android:name="org.unityconnect.messages.permission.CONTROL_MESSAGES" />\n'
    if permission not in content:
        index = content.index('<application')
        content = content[:index] + permission + content[index:]
    if '<package android:name="org.unityconnect.messages" />' not in content:
        content = replace_once(content, '<queries>', '<queries>\n        <package android:name="org.unityconnect.messages" />')
    writes[manifest] = content
    activity = android/'app/src/main/java/org/unityconnect/companion/MainActivity.kt'
    content = activity.read_text()
    content = replace_once(content, 'smsPermission = action(messages, "SMS and phone permissions", "Review the permissions requested by Unity.", R.drawable.ic_shield) { requestPermissions(arrayOf(Manifest.permission.READ_SMS, Manifest.permission.SEND_SMS, Manifest.permission.READ_PHONE_STATE), 2) }', '''smsPermission = action(messages, "Set up Unity Messages", "Choose Unity Messages as the default SMS app and allow companion access in its settings.", R.drawable.ic_message) {
   val intent = packageManager.getLaunchIntentForPackage("org.unityconnect.messages")
   if (intent == null) message("Install Unity Messages first") else startActivity(intent)
  }''')
    content = replace_once(content, 'ui.describe(smsPermission, if (granted(Manifest.permission.READ_SMS) && granted(Manifest.permission.SEND_SMS) && granted(Manifest.permission.READ_PHONE_STATE)) "Permissions granted." else "Some permissions are missing. Tap to review.")', 'ui.describe(smsPermission, "Manage SMS permissions and companion access in Unity Messages.")')
    content = replace_once(content, 'id == "sms" && (!granted(Manifest.permission.READ_SMS) || !granted(Manifest.permission.SEND_SMS)) -> "Allow SMS permissions"', 'id == "sms" && runCatching { packageManager.getPackageInfo("org.unityconnect.messages", 0) }.isFailure -> "Install Unity Messages"')
    writes[activity] = content
    notifications = android/'app/src/main/java/org/unityconnect/companion/Notifications.kt'
    content = notifications.read_text()
    # SMS alerts already come through the Messages event stream when its bridge is available.
    content = replace_once(content, 'if (sbn.packageName == "org.unityconnect.phone") {', 'if (sbn.packageName == "org.unityconnect.phone" || (sbn.packageName == "org.unityconnect.messages" && CompanionService.instance?.features?.sms?.capability()?.optString("status") == "available")) {')
    writes[notifications] = content
    push_test = android/'app/src/test/java/org/unityconnect/companion/PushNotificationsTest.kt'
    content = push_test.read_text()
    start = ' @Test fun onlyNewInboxMessagesPushAndReconnectDoesNotReplayHistory() {'
    end = ' @Test fun phonePostsAlertButListSnapshotsAndOngoingUpdatesStayQuiet() {'
    if start in content:
        first = content.index(start); last = content.index(end, first)
        content = content[:first] + ''' @Test fun standaloneMessagesOwnsSmsAndCompanionNeverFallsBackToProvider() {
  val controller=Robolectric.buildService(CompanionService::class.java).create(); val service=controller.get()
  val provider=Provider(); provider.attachInfo(service,ProviderInfo().apply { authority="sms" }); ShadowContentResolver.registerProviderInternal("sms",provider)
  service.getSharedPreferences("settings",0).edit().putBoolean("enable.sms",true).commit()
  val connection=TestConnection(service)
  try {
   service.features.sms.watch(); shadowOf(Looper.getMainLooper()).idle()
   assertEquals("user_action_required",service.features.sms.capability().getString("status"))
   provider.rows.add(Sms(1,"+15550123","Private",1000))
   service.contentResolver.notifyChange(Uri.parse("content://sms"),null); shadowOf(Looper.getMainLooper()).idle()
   Thread.sleep(40)
   assertEquals(0,provider.baselines.get()); assertFalse(connection.lan.messages.any(::incoming))
   assertThrows(IllegalStateException::class.java) { service.features.sms.command("send",JSONObject().put("address","+15550123").put("body","No fallback")) }
  } finally { connection.close(); controller.destroy(); shadowOf(Looper.getMainLooper()).idle() }
 }
''' + content[last:]
    content = content.replace('fun smsAppCorrelationRequiresAnExactUniqueInboxRow()', 'fun notificationCorrelationNeverReadsSmsProviderInCompanion()')
    content = content.replace('assertEquals("10",service.features.sms.notificationMessageId("test.sms",1000,"Match"))', 'assertNull(service.features.sms.notificationMessageId("test.sms",1000,"Match")); assertEquals(0,provider.baselines.get())')
    writes[push_test] = content
    writes[linux/'unity-plugins/src/sms.rs'] = (ROOT/'integration/sms.rs').read_text()
    core = linux/'unity-core/src/lib.rs'
    content = core.read_text()
    content = replace_once(content, 'else if feature=="sms" {let previous=', 'else if feature=="sms" && value["source"]=="unity_messages" {d.state.insert(feature,value);}else if feature=="sms" {let previous=')
    writes[core] = content
    shell = linux/'unity-gtk/unity.py'
    content = shell.read_text()
    writes[shell] = standalone_messages(content)
    smoke = linux/'tests/gtk_smoke.py'
    writes[smoke] = shell_smoke_test(smoke.read_text())
    desktop = linux/'tests/desktop_integration_ui.py'
    writes[desktop] = shell_desktop_test(desktop.read_text())
    launcher = linux/'unityctl/src/gtk_launcher.rs'
    content = launcher.read_text()
    content = replace_once(content, 'fn checked_script(executable: &Path, phone: bool)', 'fn checked_script(executable: &Path, phone: bool, messages: bool)')
    content = replace_once(content, 'let script = prefix.join(if phone {', 'let script = prefix.join(if messages {\n        "share/unity-messages/unity_messages.py"\n    } else if phone {')
    content = replace_once(content, 'target: Option<(&str, &str)>,\n) -> Result<()> {', 'target: Option<(&str, &str)>,\n    recipient: Option<&str>,\n) -> Result<()> {')
    content = replace_once(content, 'let script = checked_script(&std::env::current_exe()?, phone)?;', 'let messages = target.is_some_and(|(option, _)| option == "unity-messages" || option == "open-messages");\n    let script = checked_script(&std::env::current_exe()?, phone, messages)?;')
    content = replace_once(content, 'if option == "phone-background" {', 'if messages {\n            if !device.is_empty() { command.arg(format!("--device={device}")); }\n        } else if option == "phone-background" {')
    content = replace_once(content, 'let mut child = command.spawn()?;', 'if let Some(number) = recipient {\n        command.arg(format!("--recipient={number}"));\n    }\n    let mut child = command.spawn()?;')
    content = content.replace('checked_script(&executable, false)', 'checked_script(&executable, false, false)')
    writes[launcher] = content
    main = linux/'unityctl/src/main.rs'
    content = main.read_text()
    content = replace_once(content, '    /// Open Unity Phone,', '    /// Open Unity Messages, the independent libadwaita SMS client.\n    LaunchMessages {\n        #[arg(long)]\n        device: Option<String>,\n        #[arg(long)]\n        recipient: Option<String>,\n    },\n    /// Open Unity Phone,')
    content = replace_once(content, 'target.map(|(option, device)| (option, device.as_str())),\n            )', 'target.map(|(option, device)| (option, device.as_str())),\n                None,\n            )')
    content = replace_once(content, 'device.as_deref().unwrap_or(""),\n                )),\n            )', 'device.as_deref().unwrap_or(""),\n                )),\n                None,\n            )')
    content = replace_once(content, '        Command::LaunchPhone { device, background } => {', '        Command::LaunchMessages { device, recipient } => {\n            if let Some(device) = &device {\n                anyhow::ensure!(device.len() == 32 && device.bytes().all(|c| c.is_ascii_digit() || (b\'a\'..=b\'f\').contains(&c)), "invalid device ID");\n            }\n            if let Some(number) = &recipient {\n                anyhow::ensure!(number.len() <= 64 && number.bytes().all(|c| c.is_ascii_digit() || b"+ ().-".contains(&c)), "invalid SMS recipient");\n            }\n            gtk_launcher::launch(&bus, &manager, Some(("unity-messages", device.as_deref().unwrap_or(""))), recipient.as_deref()).await?\n        }\n        Command::LaunchPhone { device, background } => {')
    writes[main] = content
    # Phone remains the call authority; its contact/message controls open the desktop Messages app.
    phone_ui = phone/'linux/unity_phone.py'
    content = phone_ui.read_text()
    content = replace_once(content, "box.append(button('Compose SMS on phone', lambda: self.rpc('composeSms', {'number':item['number']})))", "box.append(button('Message', lambda: self.compose_message(item['number'])))")
    content = replace_once(content, "r.add_suffix(button('Compose SMS on phone', lambda n=value: self.rpc('composeSms', {'number':n}), icon='mail-message-new-symbolic'))", "r.add_suffix(button('Message', lambda n=value: self.compose_message(n), icon='mail-message-new-symbolic'))")
    content = replace_once(content, "else: self.rpc('composeSms',{'number':number})", "else: self.compose_message(number)")
    content = content.replace("tooltip='Message on phone'", "tooltip='Message'")
    # The helper is attached to the window class that already owns rpc/path.
    before = '    def rpc('
    if '    def compose_message(' not in content:
        index = content.index(before)
        method = '''    def compose_message(self, number):
        helper = Path(__file__).resolve().parents[2]/'libexec/unity/unityctl'
        if not helper.is_file():
            self.rpc('composeSms', {'number':number}); return
        device = self.path.rsplit('d_',1)[-1] if self.path else ''
        try:
            Gio.Subprocess.new([str(helper),'launch-messages','--device='+device,'--recipient='+number],Gio.SubprocessFlags.NONE)
        except GLib.Error as error:
            self.app.error(error.message)

'''
        content = content[:index] + method + content[index:]
    writes[phone_ui] = content
    phone_test = phone/'linux/tests/test_ui.py'
    writes[phone_test] = phone_test.read_text().replace("quick('Message on phone')", "quick('Message')")
    return writes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--android', type=Path, default=ROOT.parent/'Unity_Android')
    parser.add_argument('--linux', type=Path, default=ROOT.parent/'Unity_Linux')
    parser.add_argument('--phone', type=Path, default=ROOT.parent/'Unity_Phone')
    parser.add_argument('--certificate', help='SHA-256 signer of the built Messages APK; detected from dist/signer.sha256 by default')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    certificate = args.certificate or (ROOT/'dist/signer.sha256').read_text().strip()
    if not re.fullmatch('[a-fA-F0-9]{64}', certificate):
        parser.error('Expected a 64-character signing certificate fingerprint')
    writes = plan(args.android, args.linux, args.phone, certificate.lower())
    changed = {path: data for path, data in writes.items() if not path.is_file() or path.read_text() != data}
    for path, data in changed.items():
        print(('WRITE ' if args.apply else 'WOULD WRITE ') + str(path))
        if args.apply:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data)
    print(f'{len(changed)} files ' + ('updated.' if args.apply else 'would change. Pass --apply to write.'))


if __name__ == '__main__':
    main()
