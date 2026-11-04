"""Event-driven client of Unity's existing authenticated D-Bus and phone transport."""
import json
import gi
gi.require_version('Gio', '2.0')
from gi.repository import Gio, GLib
from protocol import METHODS

BUS = 'org.unityconnect'
ROOT = '/org/unityconnect/Manager'
DEVICE = 'org.unityconnect.Device1'


class Bridge:
    def __init__(self, changed, error):
        self.changed, self.error = changed, error
        self.bus = None
        self.approved = False
        self.devices, self.sessions, self.operations = {}, {}, {}
        self.epoch = 0
        self.pending = self.again = False
        self.device_pending, self.device_dirty = set(), set()
        Gio.bus_get(Gio.BusType.SESSION, None, self.connected)

    def call(self, path, interface, method, signature='()', args=(), done=None, failed=None):
        if not self.bus:
            (failed or self.error)('Start Unity to connect to your phone.')
            return
        def finished(source, result):
            try:
                values = source.call_finish(result).unpack()
            except GLib.Error as error:
                (failed or self.error)(error.message)
                return
            if done:
                done(values[0] if len(values) == 1 else values)
        self.bus.call(BUS, path, interface, method, GLib.Variant(signature, args), None,
            Gio.DBusCallFlags.NONE, 12000, None, finished)

    def manager(self, method, signature='()', args=(), done=None, failed=None):
        self.call(ROOT, 'org.unityconnect.Manager1', method, signature, args, done, failed)

    def connected(self, source, result):
        try:
            self.bus = Gio.bus_get_finish(result)
            self.bus.signal_subscribe(BUS, 'org.unityconnect.Manager1', 'Changed', ROOT, None, Gio.DBusSignalFlags.NONE, self.signal)
            self.bus.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus', 'NameOwnerChanged', '/org/freedesktop/DBus', BUS, Gio.DBusSignalFlags.NONE, self.owner)
            self.request_access()
        except GLib.Error as error:
            self.error(error.message)

    def request_access(self):
        self.manager('RequestAccess', '(sas)', ('Unity Messages', ['read', 'control']), lambda _: self.refresh())

    def invalidate(self):
        self.epoch += 1
        for meta in self.operations.values():
            GLib.source_remove(meta['timeout'])
        self.devices.clear(); self.sessions.clear(); self.operations.clear()
        self.device_pending.clear(); self.device_dirty.clear()
        self.pending = self.again = self.approved = False
        self.changed()

    def owner(self, *args):
        _, _, new = args[-1].unpack()
        self.invalidate()
        if new:
            self.request_access()
        else:
            self.error('Unity has stopped. Your messages will return when it reconnects.')

    def signal(self, *args):
        path = args[-1].unpack()[0]
        if path in self.operations:
            self.read_operation(path)
        elif path in self.devices and self.approved:
            self.read_device(path)
        elif path == ROOT or '/devices/' in path:
            self.refresh()

    def accept_device(self, path, item):
        item['capabilities'] = {c['id']: c for c in item.get('capabilities', [])}
        cap = item['capabilities'].get('sms', {})
        state = item.get('state', {}).get('sms', {})
        signature = (bool(item.get('connected')), cap.get('status'), state.get('source'),
            state.get('integration_state'), state.get('messages_state', {}).get('epoch'), 'sms' in item.get('disabled', []))
        previous = self.sessions.get(path, (None, 0))
        self.sessions[path] = (signature, previous[1] + int(signature != previous[0]))
        if not item.get('connected') or cap.get('status') != 'available' or 'sms' in item.get('disabled', []):
            item['state'] = {}
        return item

    def read_device(self, path):
        if path in self.device_pending:
            self.device_dirty.add(path)
            return
        self.device_pending.add(path)
        epoch = self.epoch
        def read(raw):
            if epoch != self.epoch:
                return
            self.device_pending.discard(path)
            if path in self.devices:
                self.devices[path] = self.accept_device(path, json.loads(raw)); self.changed()
            if path in self.device_dirty:
                self.device_dirty.discard(path); self.read_device(path)
        def failed(message):
            if epoch == self.epoch:
                self.device_pending.discard(path); self.device_dirty.discard(path); self.refresh()
        self.call(path, DEVICE, 'GetState', done=read, failed=failed)

    def refresh(self):
        if self.pending:
            self.again = True
            return
        self.pending = True
        epoch = self.epoch
        def failed(message):
            if epoch == self.epoch:
                self.invalidate(); self.error(message)
        def status(raw):
            if epoch != self.epoch:
                return
            self.approved = bool(json.loads(raw).get('approved'))
            if not self.approved:
                self.invalidate()
                return
            self.manager('ListDevices', done=listed, failed=failed)
        def listed(paths):
            if epoch != self.epoch:
                return
            remaining = set(paths); collected = {}
            if not remaining:
                self.devices = {}; self.finish_refresh(); return
            def received(path, raw):
                if epoch != self.epoch:
                    return
                collected[path] = self.accept_device(path, json.loads(raw)); remaining.discard(path)
                if not remaining:
                    self.devices = {p: collected[p] for p in paths}; self.finish_refresh()
            for path in paths:
                self.call(path, DEVICE, 'GetState', done=lambda raw, p=path: received(p, raw), failed=failed)
        self.manager('GetAccessStatus', done=status, failed=failed)

    def finish_refresh(self):
        self.pending = False
        self.changed()
        if self.again:
            self.again = False
            GLib.idle_add(lambda: (self.refresh(), False)[1])

    def ready(self, path):
        item = self.devices.get(path, {})
        state = item.get('state', {}).get('sms', {})
        return bool(self.approved and item.get('connected') and 'sms' not in item.get('disabled', []) and
            item.get('capabilities', {}).get('sms', {}).get('status') == 'available' and
            state.get('source') == 'unity_messages' and state.get('integration_state') == 'connected' and
            state.get('messages_state', {}).get('available'))

    def execute(self, path, method, args=None, done=None, failed=None):
        if method not in METHODS:
            raise ValueError('Unsupported Messages method')
        self.transport(path, 'sms', 'messages', {'method': method, 'args': args or {}},
            lambda result: done(result.get('result')) if done else None, failed)

    def phone(self, path, number, done=None, failed=None):
        self.transport(path, 'call_control', 'phone', {'method': 'placeCall', 'args': {'number': number}}, done, failed)

    def transport(self, path, feature, action, data, done=None, failed=None):
        if not self.ready(path):
            (failed or self.error)('Connect your phone and enable the Unity Messages bridge.')
            return
        epoch, session = self.epoch, self.sessions.get(path)
        def valid():
            return epoch == self.epoch and session == self.sessions.get(path) and self.ready(path)
        def started(operation):
            if not valid():
                return
            def expired():
                self.operations.pop(operation, None)
                if valid():
                    (failed or self.error)('The phone did not confirm this action. Sending is never retried automatically.')
                return False
            timeout = GLib.timeout_add_seconds(20, expired)
            self.operations[operation] = dict(path=path, epoch=epoch, session=session, done=done, failed=failed, timeout=timeout)
            self.read_operation(operation)
        def error(message):
            if valid():
                (failed or self.error)(message)
        self.call(path, DEVICE, 'Execute', '(sss)', (feature, action, json.dumps(data, ensure_ascii=False)), started, error)

    def read_operation(self, operation):
        meta = self.operations.get(operation)
        if not meta:
            return
        def valid():
            return meta['epoch'] == self.epoch and meta['session'] == self.sessions.get(meta['path']) and self.ready(meta['path'])
        def finish():
            self.operations.pop(operation, None); GLib.source_remove(meta['timeout'])
        def read(raw):
            if operation not in self.operations:
                return
            state = json.loads(raw)
            if state.get('status') == 'running':
                return
            finish()
            if not valid():
                return
            if state.get('status') == 'completed':
                if meta['done']:
                    meta['done'](state.get('result') or {})
            else:
                (meta['failed'] or self.error)(state.get('error') or 'The phone could not complete this action.')
        def unavailable(message):
            if operation not in self.operations:
                return
            finish()
            if valid():
                (meta['failed'] or self.error)(message)
        self.call(operation, 'org.unityconnect.Operation1', 'GetState', done=read, failed=unavailable)
