package org.unityconnect.messages

import android.content.Intent
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import org.json.JSONObject
import java.text.DateFormat
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

private val SmsGreen=Color(0xFF34C759)

@Composable fun MessagesTheme(content: @Composable ()->Unit) {
    val dark=isSystemInDarkTheme()
    val scheme=if(dark) darkColorScheme(
        primary=Color(0xFF0A84FF), background=Color(0xFF000000), surface=Color(0xFF000000),
        surfaceContainer=Color(0xFF1C1C1E), surfaceContainerHigh=Color(0xFF2C2C2E),
        secondaryContainer=Color(0xFF2C2C2E), onSecondaryContainer=Color.White,
        onSurface=Color(0xFFF5F5F7), onSurfaceVariant=Color(0xFF98989E), outlineVariant=Color(0xFF38383A)
    ) else lightColorScheme(
        primary=Color(0xFF007AFF), background=Color.White, surface=Color.White,
        surfaceContainer=Color(0xFFF2F2F7), surfaceContainerHigh=Color(0xFFE9E9EB),
        secondaryContainer=Color(0xFFE5E5EA), onSecondaryContainer=Color(0xFF1C1C1E),
        onSurface=Color(0xFF1C1C1E), onSurfaceVariant=Color(0xFF8E8E93), outlineVariant=Color(0xFFD1D1D6)
    )
    val typography=Typography(
        bodyLarge=TextStyle(fontSize=17.sp,lineHeight=22.sp,letterSpacing=0.sp),
        bodyMedium=TextStyle(fontSize=15.sp,lineHeight=20.sp,letterSpacing=0.sp),
        titleMedium=TextStyle(fontSize=17.sp,lineHeight=22.sp,fontWeight=FontWeight.SemiBold,letterSpacing=0.sp),
        labelLarge=TextStyle(fontSize=17.sp,lineHeight=22.sp,fontWeight=FontWeight.Normal,letterSpacing=0.sp)
    )
    MaterialTheme(colorScheme=scheme,typography=typography,content=content)
}

@Composable private fun Avatar(name: String, size: Int=48) {
    val initials=name.trim().split(' ').filter(String::isNotBlank).take(2).joinToString("") { it.first().uppercase() }.take(2)
    Box(Modifier.size(size.dp).clip(CircleShape).background(Brush.verticalGradient(listOf(Color(0xFFBCC1CA),Color(0xFF9197A3)))),contentAlignment=Alignment.Center) {
        Text(initials,color=Color.White,fontSize=(size*.36).sp,fontWeight=FontWeight.Medium)
    }
}

@Composable private fun CircleControl(icon: Int, title: String, enabled: Boolean=true, action: ()->Unit) {
    IconButton(onClick=action,enabled=enabled,modifier=Modifier.size(40.dp).background(MaterialTheme.colorScheme.surfaceContainer,CircleShape)) {
        Icon(painterResource(icon),title,tint=if(enabled) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.size(22.dp))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable fun MessagesScreen(model: MessagesModel, store: MessagesStore, setup: ()->Unit, permissions: ()->Unit) {
    var settings by remember { mutableStateOf(false) }
    var compose by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var filters by remember { mutableStateOf(false) }
    var delete by remember { mutableStateOf(false) }
    val current=model.selected
    val call={
        current?.let { person -> runCatching {
            store.context.startActivity(Intent(Intent.ACTION_DIAL,Uri.fromParts("tel",person.getString("address"),null)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }.onFailure { model.error="Install Unity Phone or another dialer" } }
        Unit
    }
    LaunchedEffect(model.newMessageRequested) { if(model.newMessageRequested) { compose=true; model.newMessageRequested=false } }
    BackHandler(current!=null) { model.back() }
    Scaffold(
        containerColor=MaterialTheme.colorScheme.background,
        topBar={
            if(current==null) Column(Modifier.statusBarsPadding().fillMaxWidth()) {
                Row(Modifier.fillMaxWidth().height(52.dp).padding(horizontal=18.dp),verticalAlignment=Alignment.CenterVertically) {
                    Box {
                        TextButton(onClick={ filters=true },contentPadding=PaddingValues(0.dp)) {
                            Text("Filters",fontSize=17.sp)
                            Icon(painterResource(R.drawable.ic_chevron_down),null,modifier=Modifier.padding(start=3.dp).size(15.dp))
                        }
                        DropdownMenu(expanded=filters,onDismissRequest={ filters=false }) {
                            DropdownMenuItem(text={ Text("All Messages") },onClick={ filters=false; model.archived=false; model.refresh() })
                            DropdownMenuItem(text={ Text("Archived") },onClick={ filters=false; model.archived=true; model.refresh() })
                        }
                    }
                    Spacer(Modifier.weight(1f))
                    CircleControl(R.drawable.ic_more,"Settings") { settings=true }
                    Spacer(Modifier.width(10.dp))
                    CircleControl(R.drawable.ic_compose,"New message",model.available) { compose=true }
                }
                Text(if(model.archived) "Archived" else "Messages",fontSize=34.sp,lineHeight=41.sp,fontWeight=FontWeight.Bold,letterSpacing=(-.9).sp,modifier=Modifier.padding(start=20.dp,top=3.dp,bottom=10.dp))
            } else Column(Modifier.statusBarsPadding()) {
                CenterAlignedTopAppBar(
                    expandedHeight=80.dp,
                    colors=TopAppBarDefaults.centerAlignedTopAppBarColors(containerColor=MaterialTheme.colorScheme.surface),
                    title={ Column(horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(3.dp)) {
                        Avatar(current.optString("name",current.getString("address")),36)
                        Row(verticalAlignment=Alignment.CenterVertically) {
                            Text(current.optString("name",current.getString("address")),fontSize=13.sp,fontWeight=FontWeight.Medium,maxLines=1,overflow=TextOverflow.Ellipsis,modifier=Modifier.widthIn(max=190.dp))
                            Icon(painterResource(R.drawable.ic_chevron_right),null,modifier=Modifier.size(12.dp),tint=MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    } },
                    navigationIcon={ IconButton(onClick=model::back) { Icon(painterResource(R.drawable.ic_back),"Back",tint=MaterialTheme.colorScheme.primary,modifier=Modifier.size(28.dp)) } },
                    actions={
                        IconButton(onClick=call) { Icon(painterResource(R.drawable.ic_call),"Call with Unity Phone",tint=MaterialTheme.colorScheme.primary) }
                        Box {
                            IconButton(onClick={ menu=true }) { Icon(painterResource(R.drawable.ic_more),"Conversation options",tint=MaterialTheme.colorScheme.primary) }
                            DropdownMenu(expanded=menu,onDismissRequest={ menu=false }) {
                                if(current.optString("id").isNotEmpty()) {
                                    listOf("pinned" to Pair("Pin Conversation","Unpin Conversation"),"archived" to Pair("Archive Conversation","Move to Inbox"),"muted" to Pair("Hide Alerts","Show Alerts")).forEach { (key,titles) ->
                                        DropdownMenuItem(text={ Text(if(current.optBoolean(key)) titles.second else titles.first) },onClick={ menu=false; model.action("setConversation",JSONObject().put("threadId",current.getString("id")).put(key,!current.optBoolean(key))); model.back() })
                                    }
                                    DropdownMenuItem(text={ Text("Delete Conversation",color=MaterialTheme.colorScheme.error) },onClick={ menu=false; delete=true })
                                }
                            }
                        }
                    },windowInsets=WindowInsets(0,0,0,0)
                )
                HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant.copy(alpha=.4f),thickness=.5.dp)
            }
        },
        bottomBar={ if(current!=null && model.available) Composer(model) }
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            if(model.error.isNotEmpty()) Surface(color=MaterialTheme.colorScheme.errorContainer) {
                Row(Modifier.padding(12.dp),verticalAlignment=Alignment.CenterVertically) {
                    Text(model.error,Modifier.weight(1f),fontSize=13.sp)
                    if(model.error.contains("DRAFT_CONFLICT") && current!=null) TextButton(onClick={ model.error=""; model.open(current) }) { Text("Reload") }
                    TextButton(onClick={ model.error="" }) { Text("Dismiss") }
                }
            }
            when {
                !model.available -> Column(Modifier.fillMaxSize().padding(28.dp),verticalArrangement=Arrangement.Center,horizontalAlignment=Alignment.CenterHorizontally) {
                    Icon(painterResource(R.drawable.ic_messages),null,modifier=Modifier.size(54.dp),tint=SmsGreen)
                    Text("Set Up Messages",fontSize=22.sp,fontWeight=FontWeight.SemiBold,modifier=Modifier.padding(top=18.dp,bottom=8.dp))
                    Text("Choose Unity Messages as your default SMS app.",textAlign=TextAlign.Center,color=MaterialTheme.colorScheme.onSurfaceVariant)
                    Button(onClick=setup,shape=RoundedCornerShape(24.dp),modifier=Modifier.padding(top=22.dp)) { Text("Set up SMS messaging") }
                    Text("This release supports SMS only. MMS and RCS are not supported.",fontSize=12.sp,textAlign=TextAlign.Center,modifier=Modifier.padding(top=22.dp),color=MaterialTheme.colorScheme.onSurfaceVariant)
                }
                current==null -> {
                    SearchField(model.query) { model.query=it; model.refresh() }
                    if(model.conversations.isEmpty()) Box(Modifier.weight(1f).fillMaxWidth(),contentAlignment=Alignment.Center) {
                        Text(if(model.query.isBlank()) "No Messages" else "No Results",fontSize=17.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)
                    } else LazyColumn(Modifier.weight(1f),contentPadding=PaddingValues(bottom=12.dp)) {
                        items(model.conversations.sortedByDescending { it.optBoolean("pinned") },key={ it.getString("id") }) { item -> ConversationRow(item) { model.open(item) } }
                        if(model.cursor!=null) item { TextButton(onClick={ model.more() },modifier=Modifier.fillMaxWidth(),enabled=!model.loading) { Text("Load More") } }
                    }
                }
                else -> {
                    val latestOutgoing=model.messages.firstOrNull { it.optInt("type")!=1 }?.optString("id")
                    LazyColumn(Modifier.fillMaxSize().padding(horizontal=14.dp),reverseLayout=true,contentPadding=PaddingValues(top=16.dp,bottom=12.dp),verticalArrangement=Arrangement.spacedBy(3.dp)) {
                        items(model.messages,key={ it.getString("id") }) { item ->
                            val index=model.messages.indexOf(item)
                            val older=model.messages.getOrNull(index+1)
                            val newer=model.messages.getOrNull(index-1)
                            val dateNeeded=older==null || item.getLong("timestamp")-older.getLong("timestamp")>3600000L || !sameDay(item.getLong("timestamp"),older.getLong("timestamp"))
                            val tail=newer==null || (newer.optInt("type")==1)!=(item.optInt("type")==1) || newer.getLong("timestamp")-item.getLong("timestamp")>300000L
                            Column {
                                if(dateNeeded) Text(messageDate(item.getLong("timestamp")),fontSize=11.sp,fontWeight=FontWeight.Medium,color=MaterialTheme.colorScheme.onSurfaceVariant,textAlign=TextAlign.Center,modifier=Modifier.fillMaxWidth().padding(top=17.dp,bottom=13.dp))
                                MessageBubble(item,tail,item.optString("id")==latestOutgoing)
                            }
                        }
                        if(model.messageCursor!=null) item { TextButton(onClick={ model.more(true) },modifier=Modifier.fillMaxWidth()) { Text("Earlier Messages") } }
                        item { Text("Text Message · SMS",fontSize=11.sp,color=MaterialTheme.colorScheme.onSurfaceVariant,textAlign=TextAlign.Center,modifier=Modifier.fillMaxWidth().padding(top=8.dp,bottom=3.dp)) }
                    }
                }
            }
        }
    }
    if(settings) AlertDialog(onDismissRequest={ settings=false },title={ Text("Settings") },shape=RoundedCornerShape(28.dp),text={ Column(verticalArrangement=Arrangement.spacedBy(16.dp)) {
        Text("Sync SMS with your paired computers through Unity.")
        var enabled by remember { mutableStateOf(store.consent()) }
        Row(verticalAlignment=Alignment.CenterVertically) { Text("Allow companion access",Modifier.weight(1f)); Switch(checked=enabled,onCheckedChange={ enabled=it; store.setConsent(it) }) }
        TextButton(onClick=permissions,contentPadding=PaddingValues(0.dp)) { Text("Permissions") }
        Text("SMS only. MMS and RCS are not supported.",fontSize=12.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)
    } },confirmButton={ TextButton(onClick={ settings=false }) { Text("Done") } })
    if(compose) NewMessageDialog(model) { compose=false }
    if(delete && current!=null) AlertDialog(onDismissRequest={ delete=false },title={ Text("Delete Conversation?") },text={ Text("This permanently deletes the SMS conversation from your phone and connected devices.") },confirmButton={ TextButton(onClick={ delete=false; model.action("deleteConversation",JSONObject().put("threadId",current.getString("id"))); model.back() }) { Text("Delete",color=MaterialTheme.colorScheme.error) } },dismissButton={ TextButton(onClick={ delete=false }) { Text("Cancel") } })
}

@Composable private fun SearchField(value: String, changed: (String)->Unit) {
    Row(Modifier.padding(start=18.dp,end=18.dp,bottom=12.dp).fillMaxWidth().height(38.dp).background(MaterialTheme.colorScheme.surfaceContainer,RoundedCornerShape(11.dp)).padding(horizontal=10.dp),verticalAlignment=Alignment.CenterVertically) {
        Icon(painterResource(R.drawable.ic_search),null,tint=MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.size(19.dp))
        BasicTextField(value,onValueChange=changed,singleLine=true,textStyle=TextStyle(color=MaterialTheme.colorScheme.onSurface,fontSize=17.sp,letterSpacing=0.sp),modifier=Modifier.weight(1f).padding(start=7.dp).semantics { contentDescription="Search messages" },decorationBox={ field ->
            Box { if(value.isEmpty()) Text("Search",fontSize=17.sp,color=MaterialTheme.colorScheme.onSurfaceVariant); field() }
        })
    }
}

@Composable private fun Composer(model: MessagesModel) {
    var simMenu by remember { mutableStateOf(false) }
    Column(Modifier.navigationBarsPadding().imePadding().fillMaxWidth().padding(horizontal=14.dp,vertical=7.dp)) {
        if(model.subscriptions.size>1) Box {
            TextButton(onClick={ simMenu=true },contentPadding=PaddingValues(horizontal=8.dp,vertical=0.dp),modifier=Modifier.height(32.dp)) {
                Text(model.subscriptions.firstOrNull { it.optInt("id")==model.subscriptionId }?.optString("label")?:"Default SIM",fontSize=12.sp)
                Icon(painterResource(R.drawable.ic_chevron_down),null,modifier=Modifier.padding(start=4.dp).size(12.dp))
            }
            DropdownMenu(expanded=simMenu,onDismissRequest={ simMenu=false }) { model.subscriptions.forEach { sim ->
                DropdownMenuItem(text={ Text(sim.getString("label")) },onClick={ model.subscriptionId=sim.getInt("id"); simMenu=false })
            } }
        }
        Row(Modifier.fillMaxWidth().heightIn(min=40.dp).border(1.dp,MaterialTheme.colorScheme.outlineVariant,RoundedCornerShape(23.dp)).padding(start=14.dp,end=4.dp,top=4.dp,bottom=4.dp),verticalAlignment=Alignment.Bottom) {
            BasicTextField(model.body,onValueChange=model::edit,enabled=!model.sending,readOnly=!model.draftLoaded,maxLines=5,textStyle=TextStyle(color=MaterialTheme.colorScheme.onSurface,fontSize=17.sp,lineHeight=22.sp,letterSpacing=0.sp),modifier=Modifier.weight(1f).padding(top=4.dp,bottom=4.dp,end=7.dp).semantics { contentDescription="Text message" },decorationBox={ field ->
                Box { if(model.body.isEmpty()) Text("Text Message",fontSize=17.sp,color=MaterialTheme.colorScheme.onSurfaceVariant); field() }
            })
            val canSend=model.body.isNotBlank()&&model.draftLoaded&&!model.sending
            FilledIconButton(onClick=model::send,enabled=canSend,modifier=Modifier.size(32.dp),colors=IconButtonDefaults.filledIconButtonColors(containerColor=SmsGreen,contentColor=Color.White,disabledContainerColor=MaterialTheme.colorScheme.surfaceContainerHigh,disabledContentColor=MaterialTheme.colorScheme.onSurfaceVariant)) {
                if(model.sending) Text("…") else Icon(painterResource(R.drawable.ic_send),"Send SMS",modifier=Modifier.size(24.dp))
            }
        }
    }
}

@Composable private fun ConversationRow(item: JSONObject, open: ()->Unit) {
    val name=item.optString("name",item.getString("address"))
    Row(Modifier.fillMaxWidth().clickable(onClick=open).padding(start=8.dp,end=17.dp,top=11.dp,bottom=11.dp),verticalAlignment=Alignment.CenterVertically) {
        Box(Modifier.width(14.dp),contentAlignment=Alignment.Center) { if(item.optBoolean("unread")) Box(Modifier.size(8.dp).background(MaterialTheme.colorScheme.primary,CircleShape)) }
        Avatar(name,48)
        Column(Modifier.weight(1f).padding(start=12.dp),verticalArrangement=Arrangement.spacedBy(3.dp)) {
            Row(verticalAlignment=Alignment.CenterVertically) {
                Text(name,Modifier.weight(1f),fontSize=17.sp,fontWeight=FontWeight.SemiBold,maxLines=1,overflow=TextOverflow.Ellipsis)
                Text(inboxDate(item.optLong("timestamp")),fontSize=13.sp,color=MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.padding(start=6.dp))
                Icon(painterResource(R.drawable.ic_chevron_right),null,tint=MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha=.6f),modifier=Modifier.padding(start=4.dp).size(12.dp))
            }
            Text(item.optString("preview",item.optString("body")),maxLines=2,minLines=2,overflow=TextOverflow.Ellipsis,fontSize=15.sp,lineHeight=19.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    HorizontalDivider(Modifier.padding(start=82.dp,end=18.dp),thickness=.5.dp,color=MaterialTheme.colorScheme.outlineVariant.copy(alpha=.65f))
}

@Composable private fun MessageBubble(item: JSONObject, tail: Boolean, showStatus: Boolean) {
    val outgoing=item.optInt("type")!=1
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val bubbleWidth=maxWidth*.81f
        Column(Modifier.fillMaxWidth(),horizontalAlignment=if(outgoing) Alignment.End else Alignment.Start) {
            Surface(color=if(outgoing) SmsGreen else MaterialTheme.colorScheme.surfaceContainerHigh,shape=RoundedCornerShape(19.dp,19.dp,if(outgoing&&tail) 5.dp else 19.dp,if(!outgoing&&tail) 5.dp else 19.dp),modifier=Modifier.widthIn(max=bubbleWidth)) {
                Text(item.getString("body"),Modifier.padding(horizontal=13.dp,vertical=8.dp),color=if(outgoing) Color.White else MaterialTheme.colorScheme.onSurface,fontSize=17.sp,lineHeight=22.sp,letterSpacing=0.sp)
            }
            if(outgoing && (showStatus || item.optInt("type")==5 || item.optInt("status")>=64)) {
                val status=when {
                    item.optInt("type")==5 -> "Not Delivered"
                    item.optInt("type") in listOf(4,6) -> "Sending…"
                    item.optInt("status")==0 -> "Delivered"
                    item.optInt("status")>=64 -> "Delivery Failed"
                    else -> "Sent"
                }
                Text(status,fontSize=11.sp,fontWeight=FontWeight.Medium,color=if(item.optInt("type")==5) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.padding(end=4.dp,top=3.dp,bottom=5.dp))
            }
        }
    }
}

private fun sameDay(first: Long, second: Long): Boolean {
    val a=Calendar.getInstance().apply { timeInMillis=first }; val b=Calendar.getInstance().apply { timeInMillis=second }
    return a.get(Calendar.YEAR)==b.get(Calendar.YEAR) && a.get(Calendar.DAY_OF_YEAR)==b.get(Calendar.DAY_OF_YEAR)
}
private fun inboxDate(value: Long): String = if(sameDay(value,System.currentTimeMillis())) DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(value)) else SimpleDateFormat("M/d/yy",Locale.getDefault()).format(Date(value))
private fun messageDate(value: Long): String {
    val date=if(sameDay(value,System.currentTimeMillis())) "Today" else SimpleDateFormat("EEE, MMM d",Locale.getDefault()).format(Date(value))
    return "$date  ${DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(value))}"
}

@Composable private fun NewMessageDialog(model: MessagesModel, dismiss: ()->Unit) {
    var number by remember { mutableStateOf("") }
    var contacts by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    LaunchedEffect(number) { delay(180); if(number.isNotBlank()) runCatching { contacts=(model.request("searchContacts",JSONObject().put("query",number).put("limit",8)) as JSONObject).getJSONArray("items").objects() } }
    AlertDialog(onDismissRequest=dismiss,title={ Text("New Message") },shape=RoundedCornerShape(28.dp),text={ Column {
        OutlinedTextField(number,onValueChange={ number=it },label={ Text("To:") },singleLine=true,keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Phone))
        contacts.take(5).forEach { person -> TextButton(onClick={ number=person.getString("number") }) { Text("${person.getString("name")} · ${person.getString("number")}",maxLines=1) } }
    } },confirmButton={ TextButton(onClick={ runCatching { val address=Rules.address(number); model.open(JSONObject().put("id","").put("address",address)); dismiss() }.onFailure { model.error=it.message?:"Enter a valid number" } },enabled=number.isNotBlank()) { Text("Continue") } },dismissButton={ TextButton(onClick=dismiss) { Text("Cancel") } })
}
