package org.unityconnect.messages

import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageInfo
import android.content.pm.Signature
import android.content.pm.SigningInfo
import org.json.JSONObject
import org.junit.*
import org.junit.Assert.*
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowBinder
import org.unityconnect.messages.ipc.IMessageEvents
import org.unityconnect.messages.ipc.IUnityMessages
import java.security.cert.CertificateFactory

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[34])
class MessagesIpcTest {
    private lateinit var controller: org.robolectric.android.controller.ServiceController<MessagesIpcService>
    private lateinit var app: MessagesApp
    private lateinit var api: IUnityMessages
    @Before fun setup() {
        app=RuntimeEnvironment.getApplication() as MessagesApp
        val cert=javaClass.getResourceAsStream("/companion-preview-next.cer")!!.use { CertificateFactory.getInstance("X.509").generateCertificate(it) }
        val signing=Shadow.newInstanceOf(SigningInfo::class.java); Shadows.shadowOf(signing).setSignatures(arrayOf(Signature(cert.encoded)))
        val pkg="org.unityconnect.companion.preview.next"
        Shadows.shadowOf(app.packageManager).installPackage(PackageInfo().apply { packageName=pkg; signingInfo=signing; applicationInfo=ApplicationInfo().apply { packageName=pkg; uid=12345 } })
        controller=Robolectric.buildService(MessagesIpcService::class.java).create()
        api=IUnityMessages.Stub.asInterface(controller.get().onBind(Intent()))
        ShadowBinder.setCallingUid(12345)
    }
    @After fun close() { controller.destroy(); ShadowBinder.reset() }
    private fun request(method: String, args: JSONObject=JSONObject())=JSONObject(api.request(JSONObject().put("version",1).put("id","test").put("method",method).put("args",args).toString()))
    @Test fun optOutOnlyExposesDisabledStateAndEmptyInvalidations() {
        val state=request("getState").getJSONObject("result")
        assertFalse(state.getBoolean("available")); assertFalse(state.getBoolean("companionEnabled")); assertFalse(state.has("readSms"))
        assertFalse(request("listConversations").getBoolean("ok"))
        val events=mutableListOf<JSONObject>()
        api.registerListener(object: IMessageEvents.Stub() { override fun onEvent(raw: String) { events.add(JSONObject(raw)) } })
        app.store.emit("MESSAGE_RECEIVED",JSONObject().put("body","Private")); assertTrue(events.isEmpty())
        app.store.setConsent(true); assertEquals("INTEGRATION_ENABLED",events.last().getString("event"))
        app.store.setConsent(false); assertEquals("INTEGRATION_DISABLED",events.last().getString("event")); assertEquals(0,events.last().getJSONObject("data").length())
        val count=events.size; app.store.emit("MESSAGE_RECEIVED",JSONObject().put("body","Private")); assertEquals(count,events.size)
        app.store.setConsent(true); assertEquals("INTEGRATION_ENABLED",events.last().getString("event"))
    }
    @Test fun untrustedUidFailsBeforeParsingOrListenerRegistration() {
        ShadowBinder.setCallingUid(99999)
        assertThrows(SecurityException::class.java) { api.request("not json") }
        assertThrows(SecurityException::class.java) { api.registerListener(object: IMessageEvents.Stub() { override fun onEvent(raw: String) {} }) }
    }
    @Test fun malformedArgumentsAreStructuredAndCannotEnableConsent() {
        val bad=JSONObject(api.request("""{"version":1,"id":"test","method":"getState","args":"bad"}"""))
        assertFalse(bad.getBoolean("ok")); assertEquals("INVALID_REQUEST",bad.getJSONObject("error").getString("code"))
        assertFalse(request("setConsent",JSONObject().put("enabled",true)).getBoolean("ok")); assertFalse(app.store.consent())
    }
}
