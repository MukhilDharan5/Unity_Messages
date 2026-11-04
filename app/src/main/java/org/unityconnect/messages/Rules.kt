package org.unityconnect.messages

import org.json.JSONObject

object Rules {
    val methods = setOf("getState", "resolveConversation", "listConversations", "listMessages", "searchMessages", "sendSms", "markRead", "deleteConversation", "setConversation", "getDraft", "setDraft", "listSubscriptions", "searchContacts")
    fun address(raw: String): String {
        require(raw.length in 1..64 && raw.all { it in '0'..'9' || it in "+ -()." }) { "Enter a phone number" }
        val result = raw.filter { it in '0'..'9' || it == '+' }
        require(result.any { it.isDigit() } && result.count { it == '+' } <= 1 && ('+' !in result || result.startsWith('+'))) { "Invalid phone number" }
        return result
    }
    fun thread(a: JSONObject): String = a.getString("threadId").also { require(it.length in 1..19 && it.all(Char::isDigit) && it.toLongOrNull()?.let { n -> n > 0 } == true) { "Invalid conversation" } }
    fun body(value: String) = value.also { require(it.isNotBlank() && it.toByteArray().size <= 4096) { "Messages must contain 1–4096 bytes" } }
    fun nonce(value: String) = value.also { require(it.matches(Regex("[a-f0-9]{32}"))) { "Invalid send identifier" } }
    fun limit(a: JSONObject) = a.optInt("limit", 40).also { require(it in 1..100) }
}

class PartProgress(private val count: Int, private val sent: MutableSet<Int> = mutableSetOf(), private val delivered: MutableSet<Int> = mutableSetOf(), private var failed: Boolean = false, private var deliveryFailed: Boolean = false) {
    init { require(count in 1..32) }
    fun report(part: Int, delivery: Boolean, ok: Boolean, status: Int?): String {
        require(part in 0 until count)
        if (!delivery) { if (ok) sent.add(part) else failed = true }
        else if (!ok || (status != null && status >= 64)) deliveryFailed = true
        else if (status != null && status in 0..31) delivered.add(part)
        return when { failed -> "failed"; deliveryFailed -> "delivery_failed"; delivered.size == count -> "delivered"; sent.size == count -> "sent"; else -> "sending" }
    }
}
