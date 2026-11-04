package org.unityconnect.messages

import android.Manifest
import android.app.role.RoleManager
import android.content.ContentProvider
import android.content.ContentValues
import android.content.pm.ProviderInfo
import android.database.Cursor
import android.database.MatrixCursor
import android.database.sqlite.SQLiteDatabase
import android.net.Uri
import android.telephony.SubscriptionManager
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowContentResolver
import org.robolectric.shadows.ShadowTelephony

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class MessagesTest {
    private lateinit var store: MessagesStore
    private lateinit var provider: Provider
    class Provider : ContentProvider() {
        lateinit var sql: SQLiteDatabase
        override fun onCreate(): Boolean {
            sql=SQLiteDatabase.create(null)
            sql.execSQL("CREATE TABLE sms (_id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id INTEGER DEFAULT 1, address TEXT, body TEXT, date INTEGER, date_sent INTEGER DEFAULT 0, type INTEGER DEFAULT 1, read INTEGER DEFAULT 0, seen INTEGER DEFAULT 0, status INTEGER DEFAULT -1, sub_id INTEGER DEFAULT 1)")
            return true
        }
        override fun getType(uri: Uri)="vnd.android.cursor.dir/sms"
        override fun query(uri: Uri, projection: Array<out String>?, selection: String?, args: Array<out String>?, sort: String?): Cursor {
            if(uri.path=="/threadID") return MatrixCursor(arrayOf("_id")).apply { addRow(arrayOf(1L)) }
            if(uri.authority=="mms-sms") return sql.rawQuery("SELECT thread_id AS _id,MAX(date) AS date,MIN(read) AS read FROM sms GROUP BY thread_id ORDER BY date DESC, _id DESC",null)
            return sql.query("sms",projection,selection,args,null,null,sort)
        }
        override fun insert(uri: Uri, values: ContentValues?): Uri {
            val copy=ContentValues(values)
            if(uri.path=="/outbox") copy.put("type",4)
            return Uri.parse("content://sms/"+sql.insertOrThrow("sms",null,copy))
        }
        override fun update(uri: Uri, values: ContentValues?, selection: String?, args: Array<out String>?): Int {
            val id=uri.lastPathSegment?.toLongOrNull()
            return sql.update("sms",values,if(id!=null) "_id = ?" else selection,if(id!=null) arrayOf(id.toString()) else args)
        }
        override fun delete(uri: Uri, selection: String?, args: Array<out String>?)=sql.delete("sms",selection,args)
    }
    @Before fun setup() {
        val app=RuntimeEnvironment.getApplication() as MessagesApp
        shadowOf(app).grantPermissions(Manifest.permission.READ_SMS,Manifest.permission.SEND_SMS)
        ShadowTelephony.ShadowSms.setDefaultSmsPackage(app.packageName)
        shadowOf(app.getSystemService(RoleManager::class.java)).addHeldRole(RoleManager.ROLE_SMS)
        provider=Provider(); provider.attachInfo(app,ProviderInfo().apply { authority="sms" })
        ShadowContentResolver.registerProviderInternal("sms",provider)
        ShadowContentResolver.registerProviderInternal("mms-sms",provider)
        store=app.store
    }
    private fun seed(body: String="Hello", date: Long=100, thread: Int=1) {
        provider.sql.execSQL("INSERT INTO sms(thread_id,address,body,date) VALUES (?,?,?,?)",arrayOf<Any>(thread,"+15550123",body,date))
    }
    @Test fun validationRejectsUnsafeNumbersAndOversizeMessages() {
        assertEquals("+15551234567",Rules.address("+1 (555) 123-4567"))
        for(number in listOf("++123","12+3","*123#","１２３","")) assertThrows(IllegalArgumentException::class.java) { Rules.address(number) }
        assertThrows(IllegalArgumentException::class.java) { Rules.body("💬".repeat(1025)) }
        assertThrows(IllegalArgumentException::class.java) { Rules.nonce("bad") }
    }
    @Test fun multipartReportsHandleDuplicatesOutOfOrderAndTerminalFailures() {
        val state=PartProgress(2)
        assertEquals("sending",state.report(0,true,true,0))
        assertEquals("sending",state.report(0,true,true,0))
        assertEquals("delivered",state.report(1,true,true,0))
        assertEquals("delivered",state.report(0,false,true,null))
        assertEquals("failed",state.report(1,false,false,null))
        assertEquals("failed",state.report(1,false,true,null))
        assertEquals("sending",PartProgress(1).report(0,true,true,32))
        assertEquals("delivery_failed",PartProgress(1).report(0,true,true,64))
    }
    @Test fun companionTrustRejectsUnrecognizedPackagesAndExtraSigners() {
        val pkg="org.unityconnect.companion.preview.next"; val pin=CompanionTrust.pins.getValue(pkg).single()
        assertTrue(CompanionTrust.matches(listOf(pkg),mapOf(pkg to setOf(pin))))
        assertFalse(CompanionTrust.matches(listOf(pkg,"untrusted"),mapOf(pkg to setOf(pin))))
        assertFalse(CompanionTrust.matches(listOf(pkg),mapOf(pkg to setOf(pin,"unknown"))))
        assertFalse(CompanionTrust.matches(emptyList(),emptyMap()))
    }
    @Test fun roleLossFailsClosedForReadsAndMutations() {
        seed(); assertTrue(store.available())
        shadowOf(RuntimeEnvironment.getApplication().getSystemService(RoleManager::class.java)).removeHeldRole(RoleManager.ROLE_SMS)
        ShadowTelephony.ShadowSms.setDefaultSmsPackage("another.app")
        assertFalse(store.available())
        assertThrows(IllegalStateException::class.java) { store.request("listConversations") }
        assertThrows(IllegalStateException::class.java) { store.request("markRead",JSONObject().put("threadId","1")) }
    }
    @Test fun heldSmsRoleLoadsInboxWhenLegacyPackageLookupReturnsNull() {
        seed()
        ShadowTelephony.ShadowSms.setDefaultSmsPackage(null)
        assertNull(android.provider.Telephony.Sms.getDefaultSmsPackage(RuntimeEnvironment.getApplication()))
        assertTrue(store.available())
        assertTrue(store.state().getBoolean("defaultSms"))
        assertEquals(1,(store.request("listConversations") as JSONObject).getJSONArray("items").length())
    }
    @Test fun legacyPackageLookupCannotAuthorizeAnAppThatLostTheSmsRole() {
        val app=RuntimeEnvironment.getApplication()
        assertEquals(app.packageName,android.provider.Telephony.Sms.getDefaultSmsPackage(app))
        shadowOf(app.getSystemService(RoleManager::class.java)).removeHeldRole(RoleManager.ROLE_SMS)
        assertFalse(store.available())
        assertFalse(store.state().getBoolean("defaultSms"))
    }
    @Test fun readArchivePinAndDeleteOperateOnPhoneAuthority() {
        seed()
        val page=store.request("listConversations") as JSONObject
        assertEquals(1,page.getJSONArray("items").length()); assertTrue(page.getJSONArray("items").getJSONObject(0).getBoolean("unread"))
        store.request("markRead",JSONObject().put("threadId","1"))
        assertEquals(1,provider.sql.rawQuery("SELECT read FROM sms",null).use { it.moveToFirst(); it.getInt(0) })
        store.request("setConversation",JSONObject().put("threadId","1").put("archived",true).put("pinned",true))
        assertEquals(0,(store.request("listConversations") as JSONObject).getJSONArray("items").length())
        val archived=store.request("listConversations",JSONObject().put("archived",true)) as JSONObject
        assertTrue(archived.getJSONArray("items").getJSONObject(0).getBoolean("pinned"))
        store.request("deleteConversation",JSONObject().put("threadId","1"))
        assertEquals(0,provider.sql.rawQuery("SELECT COUNT(*) FROM sms",null).use { it.moveToFirst(); it.getInt(0) })
    }
    @Test fun keysetPagingHandlesEqualTimestampsAndLiteralSearchWildcards() {
        repeat(5) { seed("Message $it",100) }; seed("A literal 100% value",101)
        val first=store.request("listMessages",JSONObject().put("threadId","1").put("limit",3)) as JSONObject
        val next=store.request("listMessages",JSONObject().put("threadId","1").put("limit",3).put("cursor",first.getJSONObject("nextCursor"))) as JSONObject
        val ids=(first.getJSONArray("items").objects()+next.getJSONArray("items").objects()).map { it.getString("id") }
        assertEquals(6,ids.size); assertEquals(6,ids.toSet().size)
        assertEquals(1,(store.request("searchMessages",JSONObject().put("query","100%")) as JSONObject).getJSONArray("items").length())
    }
    @Test fun draftCompareAndSwapPreservesCompetingEdits() {
        val a=JSONObject().put("address","+15550123").put("body","From Linux").put("expectedVersion",0)
        val first=store.request("setDraft",a) as JSONObject; assertEquals(1,first.getLong("version"))
        assertThrows(IllegalStateException::class.java) { store.request("setDraft",JSONObject(a.toString()).put("body","Stale phone edit")) }
        assertEquals("From Linux",store.draft("+15550123").getString("body"))
        assertEquals(2,(store.request("setDraft",a.put("expectedVersion",1).put("body","Latest edit")) as JSONObject).getLong("version"))
    }
    @Test fun persistedSendNonceDoesNotResubmitAcrossRepositoryRestart() {
        val nonce="ab".repeat(16)
        val fingerprint=java.security.MessageDigest.getInstance("SHA-256").digest("+15550123\u0000Hello\u00001".toByteArray()).joinToString("") { "%02x".format(it) }
        val app=RuntimeEnvironment.getApplication()
        LocalDatabase(app).writableDatabase.execSQL("INSERT INTO sends(nonce,fingerprint,uri,parts,state) VALUES (?,?,?,1,'submission_unknown')",arrayOf(nonce,fingerprint,"content://sms/42"))
        val args=JSONObject().put("address","+15550123").put("body","Hello").put("nonce",nonce).put("subscriptionId",1)
        val result=MessagesStore(app).request("sendSms",args) as JSONObject
        assertTrue(result.getBoolean("duplicate")); assertEquals("submission_unknown",result.getString("state")); assertEquals("42",result.getString("messageId"))
        assertThrows(IllegalArgumentException::class.java) { store.request("sendSms",args.put("body","Different")) }
    }
    @Test fun persistedMultipartReportsSurviveStoreRecreation() {
        seed(); val app=RuntimeEnvironment.getApplication(); val nonce="cd".repeat(16)
        LocalDatabase(app).writableDatabase.execSQL("INSERT INTO sends(nonce,fingerprint,uri,parts,state) VALUES (?,'hash','content://sms/1',2,'sending')",arrayOf(nonce))
        store.report(nonce,0,false,true,null)
        MessagesStore(app).report(nonce,1,false,true,null)
        assertEquals(2,provider.sql.rawQuery("SELECT type FROM sms WHERE _id=1",null).use { it.moveToFirst(); it.getInt(0) })
        store.report(nonce,0,true,true,0); MessagesStore(app).report(nonce,1,true,true,0)
        assertEquals(0,provider.sql.rawQuery("SELECT status FROM sms WHERE _id=1",null).use { it.moveToFirst(); it.getInt(0) })
    }
    @Test fun consentDefaultsOffAndRevocationIsMetadataOnly() {
        assertFalse(store.consent()); val events=mutableListOf<JSONObject>(); val listener: (JSONObject)->Unit={ events.add(it) }
        store.listeners.add(listener)
        store.setConsent(true); store.setConsent(false)
        assertEquals("INTEGRATION_DISABLED",events.last().getString("event")); assertEquals(0,events.last().getJSONObject("data").length())
        store.listeners.remove(listener)
    }
}
