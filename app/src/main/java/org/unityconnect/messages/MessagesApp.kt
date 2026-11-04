package org.unityconnect.messages

import android.app.Application
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter

class MessagesApp : Application() {
    lateinit var store: MessagesStore
        private set
    override fun onCreate() {
        super.onCreate(); store=MessagesStore(this); store.watch(); Alerts.channels(this)
        val receiver=object : BroadcastReceiver() { override fun onReceive(context: Context, intent: Intent) { store.watch() } }
        val filter=IntentFilter(android.provider.Telephony.Sms.Intents.ACTION_DEFAULT_SMS_PACKAGE_CHANGED)
        if(android.os.Build.VERSION.SDK_INT>=33) registerReceiver(receiver,filter,Context.RECEIVER_NOT_EXPORTED) else registerReceiver(receiver,filter)
    }
}
