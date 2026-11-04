package org.unityconnect.messages

import android.Manifest
import android.app.PendingIntent
import android.app.role.RoleManager
import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.database.ContentObserver
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.ContactsContract
import android.provider.Telephony
import android.telephony.SmsManager
import android.telephony.SubscriptionManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.CopyOnWriteArraySet

class LocalDatabase(context: Context) : SQLiteOpenHelper(context, "metadata.db", null, 1) {
    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE meta (id TEXT PRIMARY KEY, pinned INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0, muted INTEGER NOT NULL DEFAULT 0)")
        db.execSQL("CREATE TABLE drafts (address TEXT PRIMARY KEY, body TEXT NOT NULL, version INTEGER NOT NULL)")
        db.execSQL("CREATE TABLE sends (nonce TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, uri TEXT NOT NULL, parts INTEGER NOT NULL, state TEXT NOT NULL)")
        db.execSQL("CREATE TABLE reports (nonce TEXT NOT NULL, part INTEGER NOT NULL, sent INTEGER NOT NULL DEFAULT 0, delivery INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(nonce,part))")
    }
    override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) = Unit
}

class MessagesStore(val context: Context) {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    val changes = MutableStateFlow(0L)
    val listeners = CopyOnWriteArraySet<(JSONObject) -> Unit>()
    val epoch: String = UUID.randomUUID().toString()
    private val db = LocalDatabase(context).writableDatabase
    private val resolver = context.contentResolver
    private val main = Handler(Looper.getMainLooper())
    private var observing = false
    private val pending = Runnable { emit("MESSAGES_CHANGED") }
    private val observer = object : ContentObserver(main) {
        override fun onChange(selfChange: Boolean) { main.removeCallbacks(pending); main.postDelayed(pending, 24) }
    }
    fun granted(permission: String) = context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED
    fun isDefaultSms() = context.getSystemService(RoleManager::class.java).isRoleHeld(RoleManager.ROLE_SMS)
    fun available() = isDefaultSms() && granted(Manifest.permission.READ_SMS) && granted(Manifest.permission.SEND_SMS)
    fun consent() = context.getSharedPreferences("settings", 0).getBoolean("companion", false)
    @android.annotation.SuppressLint("ApplySharedPref") // Persist the opt-in/revocation before publishing it.
    fun setConsent(enabled: Boolean) {
        context.getSharedPreferences("settings", 0).edit().putBoolean("companion", enabled).commit()
        emit(if (enabled) "INTEGRATION_ENABLED" else "INTEGRATION_DISABLED")
    }
    fun watch() { main.post {
        val should = available()
        if (should && !observing) {
            resolver.registerContentObserver(Telephony.Sms.CONTENT_URI, true, observer)
            resolver.registerContentObserver(Telephony.Threads.CONTENT_URI, true, observer)
            if (granted(Manifest.permission.READ_CONTACTS)) resolver.registerContentObserver(ContactsContract.Contacts.CONTENT_URI, true, observer)
            observing = true
        } else if (!should && observing) { resolver.unregisterContentObserver(observer); observing = false }
        emit("STATE_CHANGED")
    } }
    @Synchronized fun emit(kind: String, data: JSONObject = JSONObject()) {
        val seq = changes.value + 1
        changes.value = seq
        val event = JSONObject().put("version", 1).put("epoch", epoch).put("sequence", seq).put("event", kind).put("timestamp", System.currentTimeMillis()).put("data", data)
        // Binder listeners enqueue one-way callbacks; local listeners must never perform IO here.
        listeners.forEach { runCatching { it(event) } }
    }
    fun state() = JSONObject().put("apiVersion", 1).put("epoch", epoch).put("revision", changes.value)
        .put("available", available()).put("companionEnabled", consent()).put("defaultSms", isDefaultSms())
        .put("readSms", granted(Manifest.permission.READ_SMS)).put("sendSms", granted(Manifest.permission.SEND_SMS))
        .put("contacts", granted(Manifest.permission.READ_CONTACTS)).put("transport", "unity").put("mmsSupported", false)

    fun request(method: String, args: JSONObject = JSONObject()): Any {
        require(method in Rules.methods) { "Unsupported Messages method" }
        if (method == "getState") return state()
        check(available()) { "Set Unity Messages as the default SMS app and grant SMS permissions" }
        return when (method) {
            "resolveConversation" -> { val address=Rules.address(args.getString("address")); val id=Telephony.Threads.getOrCreateThreadId(context,address).toString(); metadata(id).put("id",id).put("address",address).put("name",displayName(address)) }
            "listConversations" -> conversations(args)
            "listMessages" -> messages(args)
            "searchMessages" -> search(args)
            "sendSms" -> send(args)
            "markRead" -> { val id = Rules.thread(args); resolver.update(Telephony.Sms.CONTENT_URI, ContentValues().apply { put("read", 1); put("seen", 1) }, "thread_id = ? AND read = 0", arrayOf(id)); Alerts.cancel(context, id); JSONObject().put("submitted", true) }
            "deleteConversation" -> { val id = Rules.thread(args); resolver.delete(Telephony.Sms.CONTENT_URI, "thread_id = ?", arrayOf(id)); db.delete("meta", "id = ?", arrayOf(id)); Alerts.cancel(context,id); emit("MESSAGES_CHANGED"); JSONObject().put("deleted", true) }
            "setConversation" -> {
                val id = Rules.thread(args)
                require(args.keys().asSequence().all { it in setOf("threadId", "pinned", "archived", "muted") })
                db.execSQL("INSERT OR IGNORE INTO meta(id) VALUES (?)", arrayOf(id))
                val values = ContentValues(); listOf("pinned", "archived", "muted").filter { args.has(it) }.forEach { values.put(it, if (args.getBoolean(it)) 1 else 0) }
                if (values.size() > 0) db.update("meta", values, "id = ?", arrayOf(id))
                emit("METADATA_CHANGED"); metadata(id)
            }
            "getDraft" -> draft(Rules.address(args.getString("address")))
            "setDraft" -> setDraft(args)
            "listSubscriptions" -> subscriptions()
            "searchContacts" -> contacts(args)
            else -> error("Unsupported Messages method")
        }
    }
    private fun metadata(id: String): JSONObject {
        val result = JSONObject().put("pinned", false).put("archived", false).put("muted", false)
        db.query("meta", arrayOf("pinned", "archived", "muted"), "id = ?", arrayOf(id), null,null,null).use { c -> if (c.moveToFirst()) listOf("pinned", "archived", "muted").forEachIndexed { i,key -> result.put(key,c.getInt(i)==1) } }
        return result
    }
    fun muted(id: String) = metadata(id).getBoolean("muted")
    private fun displayName(address: String): String {
        if (!granted(Manifest.permission.READ_CONTACTS)) return address
        return (resolver.query(Uri.withAppendedPath(ContactsContract.PhoneLookup.CONTENT_FILTER_URI, Uri.encode(address)), arrayOf("display_name"), null,null,null)?.use { if (it.moveToFirst()) it.getString(0) else null } ?: address).take(256)
    }
    private fun page(items: JSONArray, cursor: Any? = null) = JSONObject().put("items",items).put("nextCursor", cursor ?: JSONObject.NULL).put("epoch",epoch).put("revision",changes.value)
    private fun cursor(args: JSONObject): Pair<Long,Long>? = args.optJSONObject("cursor")?.let {
        val date=it.getLong("date"); val id=it.getLong("id"); require(date>=0 && id>0); date to id
    }
    private fun conversations(args: JSONObject): JSONObject {
        val limit=Rules.limit(args); val archived=args.optBoolean("archived",false); val after=cursor(args)
        val selection=after?.let { "(date < ? OR (date = ? AND _id < ?))" }
        val values=after?.let { arrayOf(it.first.toString(),it.first.toString(),it.second.toString()) }
        val items=JSONArray(); var next: JSONObject?=null
        resolver.query(Telephony.Threads.CONTENT_URI.buildUpon().appendQueryParameter("simple","true").build(),arrayOf("_id","date","read"),selection,values,"date DESC, _id DESC")?.use { c ->
            while(c.moveToNext()) {
                val id=c.getLong(0).toString(); val meta=metadata(id)
                if(meta.getBoolean("archived")!=archived) continue
                val top=resolver.query(Telephony.Sms.CONTENT_URI,arrayOf("address","body","date","type"),"thread_id = ?",arrayOf(id),"date DESC, _id DESC")?.use { s -> if(s.moveToFirst()) JSONObject().put("address",s.getString(0).orEmpty()).put("preview",s.getString(1).orEmpty().take(180)).put("timestamp",s.getLong(2)).put("type",s.getInt(3)) else null } ?: continue
                if(items.length()==limit) { val last=items.getJSONObject(items.length()-1); next=JSONObject().put("date",last.getLong("sortDate")).put("id",last.getString("id").toLong()); break }
                top.put("id",id).put("sortDate",c.getLong(1)).put("unread",c.getInt(2)==0).put("name",displayName(top.getString("address")))
                listOf("pinned","archived","muted").forEach { top.put(it,meta.get(it)) }; items.put(top)
            }
        }
        return page(items,next)
    }
    private fun message(c: android.database.Cursor) = JSONObject().put("id",c.getLong(0).toString()).put("threadId",c.getLong(1).toString()).put("address",c.getString(2).orEmpty()).put("body",c.getString(3).orEmpty()).put("timestamp",c.getLong(4)).put("type",c.getInt(5)).put("read",c.getInt(6)==1).put("status",c.getInt(7)).put("subscriptionId",c.getInt(8))
    private val projection = arrayOf("_id","thread_id","address","body","date","type","read","status","sub_id")
    private fun messages(args: JSONObject): JSONObject {
        val id=Rules.thread(args); val limit=Rules.limit(args); val after=cursor(args)
        val selection="thread_id = ?" + if(after!=null) " AND (date < ? OR (date = ? AND _id < ?))" else ""
        val values=listOf(id) + (after?.let { listOf(it.first.toString(),it.first.toString(),it.second.toString()) } ?: emptyList())
        return queryMessages(selection,values.toTypedArray(),limit)
    }
    private fun queryMessages(selection: String, values: Array<String>, limit: Int): JSONObject {
        val items=JSONArray(); var next: JSONObject?=null; var budget=0
        resolver.query(Telephony.Sms.CONTENT_URI,projection,selection,values,"date DESC, _id DESC")?.use { c ->
            while(c.moveToNext()) {
                val item=message(c); val bytes=item.toString().toByteArray().size
                if(items.length()>=limit || (budget+bytes>48000 && items.length()>0)) { val last=items.getJSONObject(items.length()-1); next=JSONObject().put("date",last.getLong("timestamp")).put("id",last.getString("id").toLong()); break }
                // Provider messages can exceed the remote frame budget. Show a transparent placeholder.
                if(bytes>48000) item.put("body","This message exceeds this version’s display limit.").put("oversized",true)
                items.put(item); budget+=minOf(bytes,48000)
            }
        }
        return page(items,next)
    }
    private fun search(args: JSONObject): JSONObject {
        val q=args.getString("query"); require(q.length in 1..128)
        val escaped=q.replace("\\","\\\\").replace("%","\\%").replace("_","\\_"); val after=cursor(args)
        val selection="(body LIKE ? ESCAPE '\\' OR address LIKE ? ESCAPE '\\')" + if(after!=null) " AND (date < ? OR (date = ? AND _id < ?))" else ""
        return queryMessages(selection,(listOf("%$escaped%","%$escaped%")+(after?.let { listOf(it.first.toString(),it.first.toString(),it.second.toString()) }?:emptyList())).toTypedArray(),Rules.limit(args))
    }
    @Synchronized fun draft(address: String): JSONObject {
        db.query("drafts",arrayOf("body","version"),"address = ?",arrayOf(address),null,null,null).use { c ->
            return if(c.moveToFirst()) JSONObject().put("body",c.getString(0)).put("version",c.getLong(1)) else JSONObject().put("body","").put("version",0)
        }
    }
    @Synchronized private fun setDraft(args: JSONObject): JSONObject {
        val address=Rules.address(args.getString("address")); val body=args.getString("body"); require(body.toByteArray().size<=4096)
        val current=draft(address); check(current.getLong("version")==args.getLong("expectedVersion")) { "DRAFT_CONFLICT: Copy your text, then reload the draft changed on another device." }
        val version=current.getLong("version")+1
        db.insertWithOnConflict("drafts",null,ContentValues().apply { put("address",address); put("body",body); put("version",version) },SQLiteDatabase.CONFLICT_REPLACE)
        emit("DRAFT_CHANGED",JSONObject().put("address",address)); return JSONObject().put("body",body).put("version",version)
    }
    private fun subscriptions(): JSONArray {
        val items=JSONArray()
        if(context.checkSelfPermission(Manifest.permission.READ_PHONE_STATE)==PackageManager.PERMISSION_GRANTED) {
            try { context.getSystemService(SubscriptionManager::class.java).activeSubscriptionInfoList.orEmpty().forEach { items.put(JSONObject().put("id",it.subscriptionId).put("label",it.displayName.toString())) } }
            catch(_: SecurityException) { /* Permission can be revoked between the check and the provider call. */ }
        }
        return items
    }
    private fun contacts(args: JSONObject): JSONObject {
        if(!granted(Manifest.permission.READ_CONTACTS)) error("Grant Contacts permission on the phone")
        val q=args.optString("query"); require(q.length<=128); val items=JSONArray(); val limit=Rules.limit(args)
        val uri=if(q.isBlank()) ContactsContract.CommonDataKinds.Phone.CONTENT_URI else Uri.withAppendedPath(ContactsContract.CommonDataKinds.Phone.CONTENT_FILTER_URI,Uri.encode(q))
        resolver.query(uri,arrayOf("display_name","data1"),null,null,"sort_key ASC")?.use { c -> while(c.moveToNext() && items.length()<limit) items.put(JSONObject().put("name",c.getString(0).orEmpty()).put("number",c.getString(1).orEmpty())) }
        return page(items)
    }
    @Synchronized private fun send(args: JSONObject): JSONObject {
        val address=Rules.address(args.getString("address")); val body=Rules.body(args.getString("body")); val nonce=Rules.nonce(args.getString("nonce")); val sub=args.optInt("subscriptionId",SubscriptionManager.getDefaultSmsSubscriptionId())
        val fingerprint=MessageDigest.getInstance("SHA-256").digest("$address\u0000$body\u0000$sub".toByteArray()).joinToString("") { "%02x".format(it) }
        db.query("sends",arrayOf("fingerprint","uri","state"),"nonce = ?",arrayOf(nonce),null,null,null).use { c -> if(c.moveToFirst()) {
            require(c.getString(0)==fingerprint) { "Send identifier reused for different content" }
            return JSONObject().put("nonce",nonce).put("messageId",Uri.parse(c.getString(1)).lastPathSegment).put("state",c.getString(2)).put("duplicate",true)
        } }
        check(SubscriptionManager.isValidSubscriptionId(sub)) { "Choose a default SMS SIM in Android settings or select a SIM" }
        val manager=context.getSystemService(SmsManager::class.java).createForSubscriptionId(sub)
        val parts=manager.divideMessage(body); require(parts.size in 1..32) { "Message exceeds 32 SMS parts" }
        val thread=Telephony.Threads.getOrCreateThreadId(context,address)
        val uri=resolver.insert(Telephony.Sms.Outbox.CONTENT_URI,ContentValues().apply { put("address",address); put("body",body); put("date",System.currentTimeMillis()); put("read",1); put("thread_id",thread); put("sub_id",sub); put("status",Telephony.Sms.STATUS_PENDING) }) ?: error("Could not save outgoing message")
        // Persist before calling the modem. An interrupted submission is never automatically replayed.
        db.insertOrThrow("sends",null,ContentValues().apply { put("nonce",nonce); put("fingerprint",fingerprint); put("uri",uri.toString()); put("parts",parts.size); put("state","submission_unknown") })
        fun reports(delivery: Boolean) = ArrayList(parts.indices.map { part -> PendingIntent.getBroadcast(context,0,Intent(context,SmsReportReceiver::class.java).setAction("org.unityconnect.messages.REPORT").setData(Uri.parse("unity-messages:$nonce/$part/$delivery")).putExtra("nonce",nonce).putExtra("part",part).putExtra("delivery",delivery),PendingIntent.FLAG_ONE_SHOT or PendingIntent.FLAG_MUTABLE) })
        try {
            manager.sendMultipartTextMessage(address,null,parts,reports(false),reports(true))
            // Reports may have arrived before this call returns. Do not regress their state.
            db.execSQL("UPDATE sends SET state = 'sending' WHERE nonce = ? AND state = 'submission_unknown'",arrayOf(nonce))
        } catch(e: Exception) {
            db.execSQL("UPDATE sends SET state = 'failed' WHERE nonce = ?",arrayOf(nonce))
            resolver.update(uri,ContentValues().apply { put("type",Telephony.Sms.MESSAGE_TYPE_FAILED) },null,null)
            emit("MESSAGES_CHANGED"); throw e
        }
        // Preserve any draft edited since the sender loaded it.
        args.optLong("draftVersion",-1).takeIf { it>=0 && draft(address).getLong("version")==it }?.let { setDraft(JSONObject().put("address",address).put("body","").put("expectedVersion",it)) }
        db.execSQL("UPDATE meta SET archived = 0 WHERE id = ?",arrayOf(thread.toString()))
        emit("MESSAGES_CHANGED")
        return JSONObject().put("nonce",nonce).put("messageId",uri.lastPathSegment).put("threadId",thread.toString()).put("state","sending")
    }
    @Synchronized fun report(nonce: String, part: Int, delivery: Boolean, ok: Boolean, status: Int?) {
        db.query("sends",arrayOf("uri","parts","state"),"nonce = ?",arrayOf(nonce),null,null,null).use { c ->
            if(!c.moveToFirst() || part !in 0 until c.getInt(1)) return
            val uri=Uri.parse(c.getString(0)); val count=c.getInt(1)
            db.execSQL("INSERT OR IGNORE INTO reports(nonce,part) VALUES (?,?)",arrayOf<Any>(nonce,part))
            val field=if(delivery) "delivery" else "sent"; val value=if(!ok || (delivery && status!=null && status>=64)) -1 else if(!delivery || (status!=null && status in 0..31)) 1 else 0
            // A failure is terminal and a pending delivery report cannot erase a final one.
            db.execSQL("UPDATE reports SET $field = CASE WHEN $field = -1 OR ? = -1 THEN -1 ELSE MAX($field,?) END WHERE nonce = ? AND part = ?",arrayOf<Any>(value,value,nonce,part))
            val progress=PartProgress(count)
            var state=if(c.getString(2)=="failed") "failed" else "sending"
            db.query("reports",arrayOf("part","sent","delivery"),"nonce = ?",arrayOf(nonce),null,null,null).use { r -> while(r.moveToNext()) {
                if(r.getInt(1)!=0) state=progress.report(r.getInt(0),false,r.getInt(1)>0,null)
                if(r.getInt(2)!=0) state=progress.report(r.getInt(0),true,r.getInt(2)>0,if(r.getInt(2)>0) 0 else 64)
            } }
            if(c.getString(2)=="failed") state="failed"
            db.execSQL("UPDATE sends SET state = ? WHERE nonce = ?",arrayOf(state,nonce))
            resolver.update(uri,ContentValues().apply {
                put("type",when(state) { "failed" -> Telephony.Sms.MESSAGE_TYPE_FAILED; "sent","delivered","delivery_failed" -> Telephony.Sms.MESSAGE_TYPE_SENT; else -> Telephony.Sms.MESSAGE_TYPE_OUTBOX })
                put("status",when(state) { "delivered" -> Telephony.Sms.STATUS_COMPLETE; "failed","delivery_failed" -> Telephony.Sms.STATUS_FAILED; else -> Telephony.Sms.STATUS_PENDING })
            },null,null)
            emit("SEND_STATE_CHANGED",JSONObject().put("nonce",nonce).put("state",state))
        }
    }
    @Synchronized fun receive(intent: Intent): JSONObject? {
        // Receiving must not depend on SEND_SMS: revoking send access must never discard an inbox SMS.
        if(!isDefaultSms() || !granted(Manifest.permission.RECEIVE_SMS)) return null
        val parts=Telephony.Sms.Intents.getMessagesFromIntent(intent); if(parts.isEmpty()) return null
        val address=parts.first().originatingAddress ?: return null; val body=parts.joinToString("") { it.messageBody.orEmpty() }; val timestamp=parts.first().timestampMillis
        // Protected delivery can be repeated after a receiver/process interruption.
        if(granted(Manifest.permission.READ_SMS)) resolver.query(Telephony.Sms.Inbox.CONTENT_URI,arrayOf("_id"),"address = ? AND date_sent = ? AND body = ?",arrayOf(address,timestamp.toString(),body),null)?.use { if(it.moveToFirst()) return null }
        val thread=Telephony.Threads.getOrCreateThreadId(context,address)
        val uri=resolver.insert(Telephony.Sms.Inbox.CONTENT_URI,ContentValues().apply { put("address",address); put("body",body); put("date",System.currentTimeMillis()); put("date_sent",timestamp); put("read",0); put("seen",0); put("thread_id",thread); put("sub_id",intent.getIntExtra("subscription",-1)) }) ?: return null
        db.execSQL("UPDATE meta SET archived = 0 WHERE id = ?",arrayOf(thread.toString()))
        val incoming=JSONObject().put("id",uri.lastPathSegment).put("threadId",thread.toString()).put("address",address).put("body",body.take(4096)).put("timestamp",System.currentTimeMillis()).put("name",displayName(address))
        emit("MESSAGE_RECEIVED",incoming); return incoming
    }
}
