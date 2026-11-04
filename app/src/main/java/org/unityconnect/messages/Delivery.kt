package org.unityconnect.messages

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.IBinder
import android.telephony.SmsMessage
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File

object Alerts {
    fun channels(context: Context) {
        context.getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel("messages","Messages",NotificationManager.IMPORTANCE_HIGH).apply { lockscreenVisibility=Notification.VISIBILITY_PRIVATE })
    }
    fun cancel(context: Context, thread: String) = context.getSystemService(NotificationManager::class.java).cancel(thread,1)
    fun incoming(context: Context, data: JSONObject) {
        val store=(context.applicationContext as MessagesApp).store; val id=data.getString("threadId")
        if(store.muted(id)) return
        post(context,id,data.optString("name",data.getString("address")),data.getString("body"),Intent(context,MainActivity::class.java).putExtra("threadId",id).putExtra("address",data.getString("address")))
    }
    fun post(context: Context, tag: String, title: String, body: String, intent: Intent) {
        val click=PendingIntent.getActivity(context,0,intent.setData(Uri.parse("unity-messages://notification/$tag")),PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val notification=Notification.Builder(context,"messages").setSmallIcon(R.drawable.ic_messages).setContentTitle(title).setContentText(body).setStyle(Notification.BigTextStyle().bigText(body)).setVisibility(Notification.VISIBILITY_PRIVATE).setCategory(Notification.CATEGORY_MESSAGE).setContentIntent(click).setAutoCancel(true).build()
        runCatching { context.getSystemService(NotificationManager::class.java).notify(tag,1,notification) }
    }
}
class SmsReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if(intent.action != android.provider.Telephony.Sms.Intents.SMS_DELIVER_ACTION) return
        val pending=goAsync(); val store=(context.applicationContext as MessagesApp).store
        store.scope.launch { try { store.receive(intent)?.let { Alerts.incoming(context,it) } } finally { pending.finish() } }
    }
}
class SmsReportReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val nonce=intent.getStringExtra("nonce") ?: return
        val ok=resultCode==Activity.RESULT_OK
        val status=intent.getByteArrayExtra("pdu")?.let { runCatching { SmsMessage.createFromPdu(it,intent.getStringExtra("format")?:"3gpp").status }.getOrNull() }
        val pending=goAsync(); val store=(context.applicationContext as MessagesApp).store
        store.scope.launch { try { store.report(nonce,intent.getIntExtra("part",-1),intent.getBooleanExtra("delivery",false),ok,status) } finally { pending.finish() } }
    }
}
/** SMS-only release: preserve the protected carrier push and make the limitation visible. */
class MmsReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if(intent.action != android.provider.Telephony.Sms.Intents.WAP_PUSH_DELIVER_ACTION) return
        val data=intent.getByteArrayExtra("data") ?: return
        val pending=goAsync(); val store=(context.applicationContext as MessagesApp).store
        store.scope.launch { try {
            val folder=File(context.filesDir,"mms-pushes").apply { mkdirs() }
            // Bound retained push metadata; this does not download or decode the carrier MMS.
            folder.listFiles().orEmpty().sortedBy { it.lastModified() }.dropLast(49).forEach { it.delete() }
            File(folder,"${System.currentTimeMillis()}.pdu").writeBytes(data.take(65536).toByteArray())
            Alerts.post(context,"mms","An MMS arrived","This SMS-only version cannot download MMS. Switch to an MMS-capable default app and ask the sender to resend.",Intent(context,MainActivity::class.java))
        } finally { pending.finish() } }
    }
}
class RespondService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // A call-screen quick reply opens a populated composer for review.
        val target=Intent(this,MainActivity::class.java).setAction(Intent.ACTION_SENDTO).setData(intent?.data).putExtra("sms_body",intent?.getStringExtra(Intent.EXTRA_TEXT)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        runCatching { startActivity(target) }; stopSelf(startId); return START_NOT_STICKY
    }
}
