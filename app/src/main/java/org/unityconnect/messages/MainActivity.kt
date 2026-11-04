package org.unityconnect.messages

import android.Manifest
import android.app.role.RoleManager
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.*
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

fun JSONArray.objects() = (0 until length()).map { getJSONObject(it) }

class MessagesModel(private val store: MessagesStore) {
    val scope=CoroutineScope(SupervisorJob()+Dispatchers.Main.immediate)
    var conversations by mutableStateOf<List<JSONObject>>(emptyList())
    var messages by mutableStateOf<List<JSONObject>>(emptyList())
    var selected by mutableStateOf<JSONObject?>(null)
    var error by mutableStateOf("")
    var available by mutableStateOf(store.available())
    var visible=true
    var query by mutableStateOf("")
    var archived by mutableStateOf(false)
    var body by mutableStateOf("")
    var draftVersion by mutableLongStateOf(0)
    var draftLoaded by mutableStateOf(false)
    var sending by mutableStateOf(false)
    var loading by mutableStateOf(false)
    var cursor: JSONObject? by mutableStateOf(null)
    var messageCursor: JSONObject? by mutableStateOf(null)
    var subscriptions by mutableStateOf<List<JSONObject>>(emptyList())
    var subscriptionId by mutableIntStateOf(-1)
    var newMessageRequested by mutableStateOf(false)
    var prefill: String?=null
    private var generation=0
    private var refreshJob: Job?=null
    private var saveJob: Job?=null
    private val draftMutex=Mutex()
    private class DraftSession(val address: String, var version: Long, var valid: Boolean=true)
    private var activeDraft: DraftSession?=null
    private data class PendingSend(val address: String, val body: String, val sim: Int, val nonce: String)
    private var uncertain: PendingSend?=null
    init { scope.launch { store.changes.collect { refresh() } } }
    suspend fun request(method: String, args: JSONObject=JSONObject()): Any = withContext(Dispatchers.IO) { store.request(method,args) }
    fun refresh() {
        refreshJob?.cancel()
        refreshJob=scope.launch {
            available=store.available(); if(!available) { generation++; conversations=emptyList(); messages=emptyList(); selected=null; body=""; activeDraft=null; draftLoaded=false; return@launch }
            val token=generation; val current=selected
            try {
                val page=request(if(query.isBlank()) "listConversations" else "searchMessages",JSONObject().put("query",query).put("archived",archived)) as JSONObject
                if(token!=generation) return@launch
                conversations=page.getJSONArray("items").objects(); cursor=page.optJSONObject("nextCursor")
                if(current!=null && current.optString("id").isNotEmpty()) {
                    val pageMessages=request("listMessages",JSONObject().put("threadId",current.getString("id"))) as JSONObject
                    if(token==generation) {
                        messages=pageMessages.getJSONArray("items").objects(); messageCursor=pageMessages.optJSONObject("nextCursor")
                        if(visible && messages.any { it.optInt("type")==1 && !it.optBoolean("read") }) request("markRead",JSONObject().put("threadId",current.getString("id")))
                    }
                }
            } catch(e: CancellationException) { throw e } catch(e: Exception) { error=e.message?:"Could not load messages" }
        }
    }
    fun action(method: String, args: JSONObject, done: (Any)->Unit = {}) { scope.launch { try { done(request(method,args)); refresh() } catch(e: Exception) { error=e.message?:"Action failed" } } }
    fun open(item: JSONObject) {
        saveDraft(); generation++; saveJob?.cancel(); refreshJob?.cancel(); messages=emptyList(); messageCursor=null
        val id=item.optString("threadId",item.optString("id")); val address=item.getString("address")
        selected=JSONObject(item.toString()).put("id",id); body=""; draftVersion=0; draftLoaded=false; activeDraft=null; uncertain=null
        refresh()
        val token=generation
        scope.launch { try {
            if(runCatching { Rules.address(address) }.isFailure) {
                error="SMS replies are not available for this sender"
                if(id.isNotEmpty()) request("markRead",JSONObject().put("threadId",id))
                return@launch
            }
            if(id.isEmpty()) {
                val resolved=request("resolveConversation",JSONObject().put("address",address)) as JSONObject
                if(token!=generation) return@launch
                selected=resolved
            }
            val draft=request("getDraft",JSONObject().put("address",address)) as JSONObject
            if(token!=generation) return@launch
            body=draft.getString("body"); draftVersion=draft.getLong("version"); draftLoaded=true
            activeDraft=DraftSession(address,draftVersion)
            prefill?.let { value -> prefill=null; edit(if(body.isBlank()) value else "$body\n$value") }
            subscriptions=(request("listSubscriptions") as JSONArray).objects()
            if(subscriptions.size==1) subscriptionId=subscriptions.single().getInt("id")
            if(id.isNotEmpty()) request("markRead",JSONObject().put("threadId",id))
            refresh()
        } catch(e: Exception) { if(token==generation) error=e.message?:"Could not open conversation" } }
    }
    fun edit(value: String) { body=value; saveJob?.cancel(); saveJob=scope.launch { delay(350); persistDraft() } }
    private suspend fun persistDraft() = draftMutex.withLock {
        val session=activeDraft ?: return@withLock
        if(!draftLoaded || !session.valid) return@withLock
        val token=generation; val text=body
        try {
            val result=withContext(NonCancellable) { request("setDraft",JSONObject().put("address",session.address).put("body",text).put("expectedVersion",session.version)) as JSONObject }
            session.version=result.getLong("version")
            if(token==generation) draftVersion=session.version
        } catch(e: Exception) { session.valid=false; if(token==generation) { error=e.message?:"Could not save draft"; draftLoaded=false } }
    }
    fun saveDraft() {
        saveJob?.cancel()
        val session=activeDraft ?: return
        if(!draftLoaded || !session.valid) return
        val value=body
        // Finish the final draft write even when the activity stops.
        store.scope.launch { draftMutex.withLock { if(session.valid) runCatching { store.request("setDraft",JSONObject().put("address",session.address).put("body",value).put("expectedVersion",session.version)) as JSONObject }.onSuccess { session.version=it.getLong("version") } } }
    }
    fun back() { saveDraft(); generation++; selected=null; activeDraft=null; messages=emptyList(); body=""; draftLoaded=false; refresh() }
    fun send() {
        if(sending || !draftLoaded || body.isBlank()) return
        val address=selected?.getString("address") ?: return
        val text=body; val token=generation; val sim=subscriptionId
        val nonce=uncertain?.takeIf { it.address==address && it.body==text && it.sim==sim }?.nonce ?: UUID.randomUUID().toString().replace("-","")
        sending=true; saveJob?.cancel()
        scope.launch { draftMutex.withLock { try {
            val args=JSONObject().put("address",address).put("body",text).put("nonce",nonce).put("draftVersion",activeDraft?.version?:draftVersion)
            if(subscriptionId>=0) args.put("subscriptionId",subscriptionId)
            val reply=request("sendSms",args) as JSONObject
            if(token==generation) {
                if(reply.optString("state") in listOf("submission_unknown","failed")) { error="Submission ${reply.optString("state")}. Review this message before sending again."; uncertain=PendingSend(address,text,sim,nonce) }
                else { body=""; selected=JSONObject(selected.toString()).put("id",reply.optString("threadId",selected!!.optString("id"))); uncertain=null; val draft=request("getDraft",JSONObject().put("address",address)) as JSONObject; draftVersion=draft.getLong("version"); activeDraft?.version=draftVersion }
                refresh()
            }
        } catch(e: Exception) { if(token==generation) { uncertain=PendingSend(address,text,sim,nonce); error=e.message?:"Could not confirm sending. Retry uses the same send identifier." } }
        finally { sending=false } } }
    }
    fun more(older: Boolean=false) {
        if(loading) return
        val next=if(older) messageCursor else cursor; if(next==null) return
        val token=generation; loading=true
        scope.launch { try {
            val args=JSONObject().put("cursor",next).put("archived",archived).put("query",query)
            if(older) args.put("threadId",selected!!.getString("id"))
            val page=request(if(older) "listMessages" else if(query.isBlank()) "listConversations" else "searchMessages",args) as JSONObject
            if(token==generation) { val items=page.getJSONArray("items").objects(); if(older) { messages=(messages+items).distinctBy { it.getString("id") }; messageCursor=page.optJSONObject("nextCursor") } else { conversations=(conversations+items).distinctBy { it.getString("id") }; cursor=page.optJSONObject("nextCursor") } }
        } catch(e: Exception) { error=e.message?:"Could not load more" } finally { loading=false } }
    }
}

class MainActivity : ComponentActivity() {
    private val store get()=(application as MessagesApp).store
    private lateinit var model: MessagesModel
    private val permissions=registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { store.watch(); model.refresh() }
    private val role=registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { requestPermissions() }
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState); enableEdgeToEdge(); model=MessagesModel(store)
        setContent { MessagesTheme { MessagesScreen(model,store,::setup,::requestPermissions) } }
        handle(intent)
    }
    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); setIntent(intent); handle(intent) }
    override fun onResume() { super.onResume(); store.watch(); if(::model.isInitialized) { model.visible=true; model.refresh() } }
    override fun onStop() { if(::model.isInitialized) { model.visible=false; model.saveDraft() }; super.onStop() }
    override fun onDestroy() { if(::model.isInitialized) model.scope.cancel(); super.onDestroy() }
    private fun setup() {
        val manager=getSystemService(RoleManager::class.java)
        if(manager.isRoleAvailable(RoleManager.ROLE_SMS) && !manager.isRoleHeld(RoleManager.ROLE_SMS)) role.launch(manager.createRequestRoleIntent(RoleManager.ROLE_SMS)) else requestPermissions()
    }
    private fun requestPermissions() {
        permissions.launch((listOf(Manifest.permission.READ_SMS,Manifest.permission.SEND_SMS,Manifest.permission.RECEIVE_SMS,Manifest.permission.READ_CONTACTS,Manifest.permission.READ_PHONE_STATE)+if(Build.VERSION.SDK_INT>=33) listOf(Manifest.permission.POST_NOTIFICATIONS) else emptyList()).toTypedArray())
    }
    private fun handle(intent: Intent) {
        val raw=intent.getStringExtra("address") ?: intent.data?.takeIf { it.scheme in listOf("sms","smsto","mms","mmsto") }?.schemeSpecificPart?.substringBefore('?')
        val shared=intent.getStringExtra("sms_body") ?: intent.getStringExtra(Intent.EXTRA_TEXT)
        model.prefill=shared?.take(4096)
        if(!raw.isNullOrBlank()) runCatching { model.open(JSONObject().put("address",Rules.address(raw)).put("id",intent.getStringExtra("threadId")?:"")) }
        else if(!shared.isNullOrBlank()) model.newMessageRequested=true
    }
}

