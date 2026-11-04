package org.unityconnect.messages

import android.app.Service
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Binder
import android.os.IBinder
import android.os.RemoteCallbackList
import org.json.JSONObject
import org.unityconnect.messages.ipc.IMessageEvents
import org.unityconnect.messages.ipc.IUnityMessages
import java.security.MessageDigest

object CompanionTrust {
    val pins = mapOf(
        "org.unityconnect.companion" to setOf("7d8b0dd9e14b7b8949cc40f9bd6686c0d0cbb395fa4310d7c7b05ab28ce6e19c", "cea4fb2b54c411ddacdd609b57ccb33207796fa5e104dce62628334d38bb7b57"),
        "org.unityconnect.companion.preview" to setOf("f53f3eb0f8e9f8c671a252211d3f8b2bc94c2467439a18c636162f89d66ae1d3"),
        "org.unityconnect.companion.preview.next" to setOf("cea4fb2b54c411ddacdd609b57ccb33207796fa5e104dce62628334d38bb7b57")
    )
    fun matches(packages: List<String>, certificates: Map<String,Set<String>>) = packages.isNotEmpty() && packages.all { pkg -> certificates[pkg]?.let { it.size==1 && pins[pkg]?.contains(it.single())==true }==true }
}
class MessagesIpcService : Service() {
    private val callbacks=RemoteCallbackList<IMessageEvents>()
    private val store get()=(application as MessagesApp).store
    private val callbackLock=Any()
    private fun verify(uid: Int, requireConsent: Boolean = true) {
        val packages=packageManager.getPackagesForUid(uid)?.toList().orEmpty()
        val certificates=packages.associateWith { pkg -> runCatching { packageManager.getPackageInfo(pkg,PackageManager.GET_SIGNING_CERTIFICATES).signingInfo?.apkContentsSigners.orEmpty().map { MessageDigest.getInstance("SHA-256").digest(it.toByteArray()).joinToString("") { byte -> "%02x".format(byte) } }.toSet() }.getOrDefault(emptySet()) }
        if(!CompanionTrust.matches(packages,certificates)) throw SecurityException("Untrusted Unity caller")
        if(requireConsent && !store.consent()) throw SecurityException("Enable companion access in Unity Messages")
    }
    private val event: (JSONObject)->Unit = { data -> synchronized(callbackLock) {
        val count=callbacks.beginBroadcast()
        try { for(i in 0 until count) runCatching {
            verify(callbacks.getBroadcastCookie(i) as Int,false)
            if(store.consent() || data.optString("event") in setOf("INTEGRATION_DISABLED","STATE_CHANGED")) callbacks.getBroadcastItem(i).onEvent(data.toString())
        } } finally { callbacks.finishBroadcast() }
    } }
    private val api=object : IUnityMessages.Stub() {
        override fun request(raw: String): String {
            verify(Binder.getCallingUid(),false); require(raw.toByteArray().size<=16384)
            var id=""
            val response=JSONObject().put("version",1)
            try {
                val req=JSONObject(raw); id=req.getString("id"); require(id.length<=80 && req.getInt("version")==1)
                require(req.keys().asSequence().all { it in setOf("version","id","method","args") })
                val args=if(req.has("args")) req.getJSONObject("args") else JSONObject()
                val method=req.getString("method")
                if(method!="getState" && !store.consent()) throw SecurityException("Enable companion access in Unity Messages")
                val token=Binder.clearCallingIdentity()
                val result=try {
                    if(method=="getState" && !store.consent()) JSONObject().put("apiVersion",1).put("epoch",store.epoch).put("revision",store.changes.value).put("available",false).put("companionEnabled",false)
                    else store.request(method,args)
                } finally { Binder.restoreCallingIdentity(token) }
                response.put("ok",true).put("result",result)
            } catch(e: Exception) {
                response.put("ok",false).put("error",JSONObject().put("code",when(e) { is SecurityException -> "PERMISSION_DENIED"; is IllegalArgumentException, is org.json.JSONException -> "INVALID_REQUEST"; else -> "UNAVAILABLE" }).put("message",e.message?.take(250)?:"Request failed"))
            }
            val result=response.put("id",id).toString(); check(result.toByteArray().size<=60000) { "Response exceeds Unity frame budget" }; return result
        }
        override fun registerListener(listener: IMessageEvents) { val uid=Binder.getCallingUid(); verify(uid,false); synchronized(callbackLock) { callbacks.register(listener,uid) } }
        override fun unregisterListener(listener: IMessageEvents) { verify(Binder.getCallingUid(),false); synchronized(callbackLock) { callbacks.unregister(listener) } }
    }
    override fun onCreate() { super.onCreate(); store.listeners.add(event); store.watch() }
    override fun onBind(intent: Intent?): IBinder = api
    override fun onDestroy() { store.listeners.remove(event); synchronized(callbackLock) { callbacks.kill() }; super.onDestroy() }
}
