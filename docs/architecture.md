# Ownership and synchronization

```mermaid
flowchart LR
    L[Linux Messages · libadwaita] <-->|Granted session D-Bus| U[Unity Linux daemon]
    U <-->|Existing authenticated Unity channel| A[Unity Android companion]
    A <-->|Pinned Binder + consent| M[Android Messages]
    M <--> P[Android SMS provider]
    M <--> S[SmsManager · selected SIM]
    L -->|Unity call_control| F[Unity Phone]
```

Messages has no Android internet permission and no Linux network transport. Android’s system SMS provider remains authoritative. App-private SQLite stores only conversation preferences, drafts, send deduplication records and multipart report state. It does not duplicate the message history. Linux stores SMS bodies and drafts only in memory and clears private views on disconnection, grant loss, feature loss or session replacement.

Unity’s main Linux window contains no SMS inbox, conversation list or composer. Messages navigation and compose menu actions have been removed; old notification links open the standalone Unity Messages client. Unity retains its bridge setting, authenticated transport and SMS event delivery.

SMS ownership uses `RoleManager.isRoleHeld(ROLE_SMS)`. Version 0.1.1 fixes a real-device case where `Telephony.Sms.getDefaultSmsPackage` returned null although the app held the SMS role and had all permissions. The manifest also declares the [SMS app discovery query required by Android](https://developer.android.com/reference/android/provider/Telephony.Sms#getDefaultSmsPackage(android.content.Context)). A hidden or stale legacy package lookup can no longer disable the inbox or SMS reception; losing the actual role still blocks access.

## Change delivery

An SMS delivery receiver writes the inbox row, emits an immediate `MESSAGE_RECEIVED` event and posts a private Android notification. Provider observers also capture external/read/deletion changes; duplicate invalidations are coalesced over 24 ms. Local metadata and draft edits emit events immediately. The companion relays events over Unity; Linux renders a confirmed incoming message in the active thread immediately from that event, then reconciles the conversation/list with the phone’s provider snapshot. There is no periodic Messages polling, per-message reconnect, fixed batch interval or second network connection.

Unity retains its existing LAN/Bluetooth routing and queue behavior. This implementation does not claim a physical latency bound: Android background policy, network contention, Bluetooth throughput, provider size and carrier latency remain factors. A local fixture benchmark is recorded separately from phone measurements.

Every app process has an epoch and increasing revision/event sequence. Reconnect or epoch changes invalidate the desktop session, outstanding replies and cached history. Gaps/queue overflow cause a fresh snapshot. The Rust daemon replaces complete Messages snapshots so revoked metadata or old events cannot survive by being merged into a newer snapshot.

Provider history uses `(date, _id)` keyset cursors, stable when messages share a timestamp. Newest pages replace previous visible data after invalidation; users can load older history again. Conversation pin ordering is applied to the loaded pages. Search treats `%`, `_` and `\` literally. Provider queries and SMS submission run off the Android UI thread. Remote pages stay below Unity’s frame budget; individual pre-existing SMS above that budget show a display-limit placeholder. Outbound bodies and drafts are bounded to 4096 UTF-8 bytes and 32 SMS segments.

## Sending and drafts

A client creates a 32-hex send nonce before submitting. Android persists the nonce, content/SIM fingerprint, provider row and multipart state **before** calling the modem. Reusing the same nonce returns the original result; changing its content or SIM fails. Neither disconnects, deadlines, startup nor reconnect automatically replay sends. An interrupted submission may remain `submission_unknown`: this deliberately avoids a second carrier submission when the previous outcome is unknown. Nonces are retained without expiration. A future maintenance feature may compact acknowledged records, but it must never silently expire an uncertain send.

Multipart reports persist per part. Duplicate/out-of-order reports cannot double-count parts, a failed part is terminal, and “delivered” requires positive delivery reports for every part. Submission alone never means sent/delivered. Reports depend on carrier support; an absent report can leave a message pending. Following a process interruption, callbacks can still update persisted rows.

Drafts are phone-owned `{body, version}` values keyed by normalized recipient. Writes include `expectedVersion`; stale writes fail with `DRAFT_CONFLICT` and preserve the newer phone draft. Linux preserves conflicting local text for copying before reload. Draft writes are serialized, debounce for 350 ms and flush before sending or changing conversation. Send clearing also checks the draft version, preserving another device’s newer edit. Offline sending and automatic delayed delivery are intentionally absent.

## Binder v1

Component: `org.unityconnect.messages/org.unityconnect.messages.MessagesIpcService`.
Permission: `org.unityconnect.messages.permission.CONTROL_MESSAGES` (`signature|knownSigner`, Android 12+).
Interfaces: `IUnityMessages.request`, `registerListener`, `unregisterListener`; one-way `IMessageEvents.onEvent`.

```json
{"version":1,"id":"request-id","method":"listMessages","args":{"threadId":"42","limit":60}}
```

```json
{"version":1,"id":"request-id","ok":true,"result":{"items":[],"nextCursor":null,"epoch":"process-uuid","revision":1}}
```

Errors carry `ok:false` and `error:{code,message}`. Untrusted callers receive a Binder `SecurityException` before parsing; nonconsenting callers cannot access messages or mutate data. Request size: 16 KiB; response size: 60,000 bytes. Unity’s narrower command/frame limits also apply. The service checks every package sharing the caller UID and its current complete signer set, including event deliveries. Package names alone do not authorize callers. Consent defaults off. Trusted listeners may register while access is off, but receive only empty consent/availability invalidations; `getState` exposes only the epoch/revision and disabled flags in this state. Disabling immediately invalidates desktop views and suppresses message events, while retaining this metadata subscription so re-enabling can reconnect without polling. Backup/transfer excludes private settings and pending data.

| Method | Arguments |
| --- | --- |
| `getState` | none; role, permission, consent and epoch/revision state |
| `resolveConversation` | `address`; resolves/creates the system thread ID |
| `listConversations` | optional `limit`, `cursor`, `archived` |
| `listMessages` | `threadId`, optional `limit`, `cursor` |
| `searchMessages` | `query`, optional `limit`, `cursor` |
| `searchContacts` | `query`, optional `limit` |
| `listSubscriptions` | none; current Android subscription IDs and labels |
| `sendSms` | `address`, `body`, `nonce`, optional `subscriptionId`, `draftVersion` |
| `markRead`, `deleteConversation` | `threadId` |
| `setConversation` | `threadId`, boolean `pinned`, `archived`, `muted` as needed |
| `getDraft` | `address` |
| `setDraft` | `address`, `body`, `expectedVersion` |

Events include `version`, `epoch`, `sequence`, `event`, `timestamp`, `data`. Event kinds: `MESSAGE_RECEIVED`, `MESSAGES_CHANGED`, `SEND_STATE_CHANGED`, `DRAFT_CHANGED`, `METADATA_CHANGED`, `STATE_CHANGED`, `INTEGRATION_ENABLED`, `INTEGRATION_DISABLED`.

## Unity integration

Linux uses `Device1.Execute("sms", "messages", {"method": METHOD, "args": ARGS})`, then observes the resulting `Operation1`. Results retain `{method,result}`. The capability state uses `source=unity_messages`, `integration_state`, `revision`, `messages_state`, optional `messages_event`. It preserves the existing `incoming` fields for Unity’s daemon-owned desktop SMS notifications. Notification mirroring suppresses duplicate Messages alerts when the SMS bridge is available.

The adapter removes SMS-provider and modem ownership from Unity’s SMS feature. Existing direct SMS access is not a fallback. Unity’s Messages page and SMS alert actions open the separate native Messages client. Unity Phone’s contact controls use `unityctl launch-messages --device=ID --recipient=NUMBER`; Android Phone uses the platform SMS intent. Calls from Messages use Unity’s existing Phone Binder/Telecom bridge. No call/audio implementation is duplicated.

The Linux frontend’s D-Bus grant is owned by its exact connection. The installed `unityctl` launcher verifies its script and the live child’s bus-reported PID/UID before authorizing read/control scopes. Manual source launches request access and remain blocked until separately approved. Only explicit user actions submit SMS, delete conversations or place calls.
