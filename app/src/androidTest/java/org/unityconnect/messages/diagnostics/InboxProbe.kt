package org.unityconnect.messages.diagnostics

import android.Manifest
import android.app.Activity
import android.app.Instrumentation
import android.app.role.RoleManager
import android.content.pm.PackageManager
import android.os.Bundle
import android.provider.Telephony
import org.json.JSONObject
import org.unityconnect.messages.MessagesApp

/** Real-device, read-only inbox probe. Only role/permission flags, counts and errors leave the process. */
class InboxProbe : Instrumentation() {
    override fun onCreate(arguments: Bundle?) { super.onCreate(arguments); start() }
    override fun onStart() {
        val context=targetContext
        val report=JSONObject()
        fun probe(key: String, work: ()->Any?) {
            try { report.put(key,work()?:JSONObject.NULL) }
            catch(e: Exception) { report.put(key+"Error",e.javaClass.simpleName+": "+e.message.orEmpty().take(500)) }
        }
        probe("roleHeld") { context.getSystemService(RoleManager::class.java).isRoleHeld(RoleManager.ROLE_SMS) }
        probe("defaultSmsApi") { Telephony.Sms.getDefaultSmsPackage(context) }
        probe("readSms") { context.checkSelfPermission(Manifest.permission.READ_SMS)==PackageManager.PERMISSION_GRANTED }
        probe("sendSms") { context.checkSelfPermission(Manifest.permission.SEND_SMS)==PackageManager.PERMISSION_GRANTED }
        probe("smsRows") { context.contentResolver.query(Telephony.Sms.CONTENT_URI,arrayOf("_id"),null,null,null)?.use { it.count } }
        probe("threadRows") { context.contentResolver.query(Telephony.Threads.CONTENT_URI.buildUpon().appendQueryParameter("simple","true").build(),arrayOf("_id","date","read"),null,null,"date DESC, _id DESC")?.use { it.count } }
        val store=(context.applicationContext as MessagesApp).store
        probe("storeAvailable") { store.available() }
        probe("companionEnabled") { store.consent() }
        probe("inboxPageItems") { (store.request("listConversations",JSONObject().put("limit",10)) as JSONObject).getJSONArray("items").length() }
        finish(Activity.RESULT_OK,Bundle().apply { putString("stream","\nINBOX_PROBE="+report.toString()+"\n") })
    }
}
