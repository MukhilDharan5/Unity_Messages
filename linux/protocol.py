"""Shared, framework-independent rules for the phone-authoritative SMS client."""
import re
import uuid

METHODS = frozenset(('getState', 'resolveConversation', 'listConversations', 'listMessages', 'searchMessages', 'sendSms',
    'markRead', 'deleteConversation', 'setConversation', 'getDraft', 'setDraft', 'listSubscriptions', 'searchContacts'))


def address(raw):
    if not isinstance(raw, str) or not 1 <= len(raw) <= 64 or re.fullmatch(r'[0-9+ ().-]+', raw) is None:
        raise ValueError('Enter a phone number.')
    value = re.sub(r'[^0-9+]', '', raw)
    if not re.fullmatch(r'\+?[0-9]+', value):
        raise ValueError('Enter a valid phone number.')
    return value


def device_path(value):
    if re.fullmatch(r'[a-f0-9]{32}', value or '') is None:
        raise ValueError('Invalid Unity device identifier.')
    return '/org/unityconnect/devices/d_' + value


def merge_messages(old, new):
    values = {str(item['id']): item for item in old}
    values.update((str(item['id']), item) for item in new)
    return sorted(values.values(), key=lambda item: (item['timestamp'], int(item['id'])))


def message_status(item):
    if item.get('type', 1) == 1:
        return ''
    if item['type'] == 5:
        return 'Not sent'
    if item['type'] in (4, 6):
        return 'Sending…'
    if item.get('status', -1) == 0:
        return 'Delivered'
    if item.get('status', -1) >= 64:
        return 'Delivery failed'
    return 'Sent'


def confirmed_incoming(event, thread_id):
    if not isinstance(event, dict) or event.get('event') != 'MESSAGE_RECEIVED':
        return None
    item = event.get('data')
    if not isinstance(item, dict) or item.get('threadId') != thread_id:
        return None
    if (not isinstance(item.get('id'), str) or re.fullmatch(r'[0-9]{1,19}', item['id']) is None or
            not isinstance(item.get('timestamp'), int) or not 0 <= item['timestamp'] < 32_503_680_000_000 or
            not isinstance(item.get('body'), str) or len(item['body']) >= 4096):
        return None
    return dict(item, type=1, read=False, status=-1)


class SendIntent:
    """Keep one nonce for retries of the same uncertain submission. Never replay on reconnect."""
    def __init__(self):
        self.key = None
        self.nonce = None

    def prepare(self, number, body, sim=None):
        number = address(number)
        if not body.strip() or len(body.encode('utf-8')) > 4096:
            raise ValueError('Messages must contain 1–4096 bytes.')
        key = (number, body, sim)
        if key != self.key:
            self.key, self.nonce = key, uuid.uuid4().hex
        data = dict(address=number, body=body, nonce=self.nonce)
        if sim is not None:
            data['subscriptionId'] = sim
        return data

    def clear(self):
        self.key = self.nonce = None
