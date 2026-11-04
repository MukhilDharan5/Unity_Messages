package org.unityconnect.messages

import android.content.pm.ProviderInfo
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import kotlinx.coroutines.cancel
import org.json.JSONObject
import org.junit.*
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.annotation.LooperMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[34],qualifiers="w411dp-h891dp")
@LooperMode(LooperMode.Mode.PAUSED)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class MessagesUiTest {
    @get:Rule val compose=createEmptyComposeRule()
    private lateinit var host: ActivityController<ComponentActivity>
    private lateinit var model: MessagesModel
    @Before fun setup() {
        val app=RuntimeEnvironment.getApplication() as MessagesApp
        host=Robolectric.buildActivity(ComponentActivity::class.java).setup().visible()
        model=MessagesModel(app.store); model.scope.cancel()
        host.get().setContent { MessagesTheme { MessagesScreen(model,app.store,{}, {}) } }
    }
    @After fun close() { host.pause().stop().destroy() }
    private fun screenshot(name: String) {
        repeat(3) { compose.mainClock.advanceTimeByFrame(); org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofMillis(32)); compose.waitForIdle() }
        val folder=java.io.File(requireNotNull(System.getProperty("unity.messages.screenshots"))); folder.mkdirs()
        compose.onRoot().captureToImage().asAndroidBitmap().let { bitmap -> java.io.File(folder,name).outputStream().use { bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it) } }
    }
    @Test fun inboxChatAndSetupUseNativeAccessibleControls() {
        compose.onNodeWithText("Set up SMS messaging").assertIsDisplayed()
        compose.onNodeWithText("This release supports SMS only. MMS and RCS are not supported.").assertExists()
        val now=System.currentTimeMillis()
        compose.runOnIdle {
            model.available=true
            model.conversations=listOf(
                JSONObject().put("id","1").put("address","+14155550101").put("name","Alex Morgan").put("preview","That sounds like a plan. See you there!").put("timestamp",now).put("unread",true).put("pinned",true),
                JSONObject().put("id","2").put("address","+14155550102").put("name","Jamie Chen").put("preview","Coffee at 10?").put("timestamp",now-3600000),
                JSONObject().put("id","3").put("address","+14155550103").put("name","Sam Rivera").put("preview","You: The photos turned out so good").put("timestamp",now-7200000),
                JSONObject().put("id","4").put("address","+14155550104").put("name","Mom").put("preview","Don’t forget your umbrella ☔").put("timestamp",now-86400000))
        }
        compose.onNodeWithText("Alex Morgan").assertIsDisplayed()
        compose.onNodeWithText("Connected to your everyday").assertDoesNotExist()
        compose.onNodeWithText("Your messages. Together.").assertDoesNotExist()
        compose.onNodeWithContentDescription("New message").assertIsEnabled()
        screenshot("android-inbox.png")
        compose.runOnIdle {
            model.selected=model.conversations.first(); model.draftLoaded=true
            model.messages=listOf(
                JSONObject().put("id","3").put("body","That sounds like a plan. See you there!").put("timestamp",now).put("type",1),
                JSONObject().put("id","2").put("body","Absolutely. Saturday around 10? 🌿").put("timestamp",now-60000).put("type",2).put("status",0),
                JSONObject().put("id","1").put("body","Hey! Are we still on for the weekend?").put("timestamp",now-120000).put("type",1))
        }
        compose.onNodeWithContentDescription("Send SMS").assertIsNotEnabled()
        compose.onNodeWithContentDescription("Text message").performTextInput("Hello")
        compose.onNodeWithContentDescription("Send SMS").assertIsEnabled()
        compose.onNodeWithText("That sounds like a plan. See you there!").assertIsDisplayed()
        screenshot("android-conversation.png")
    }
    @Test @Config(qualifiers="w411dp-h891dp-night") fun darkConversationKeepsComposerAndMessagesReadable() {
        compose.runOnIdle {
            model.available=true; model.draftLoaded=true
            model.selected=JSONObject().put("id","1").put("name","Alex Morgan").put("address","+14155550101")
            val now=System.currentTimeMillis()
            model.messages=listOf(
                JSONObject().put("id","2").put("body","See you Saturday!").put("timestamp",now).put("type",2).put("status",0),
                JSONObject().put("id","1").put("body","Sounds good. Coffee at 10?").put("timestamp",now-60000).put("type",1))
        }
        compose.onNodeWithText("Sounds good. Coffee at 10?").assertIsDisplayed()
        compose.onNodeWithContentDescription("Text message").assertIsDisplayed()
        screenshot("android-conversation-dark.png")
    }
}
