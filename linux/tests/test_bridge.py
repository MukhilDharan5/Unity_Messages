from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bridge import Bridge, GLib

PATH='/org/unityconnect/devices/d_'+'ab'*16


class BridgeState(unittest.TestCase):
    def bridge(self):
        bridge=Bridge.__new__(Bridge)
        bridge.changed=lambda:None; bridge.error=lambda message:None
        bridge.epoch=1; bridge.approved=True; bridge.operations={}; bridge.sessions={}; bridge.devices={}
        bridge.pending=bridge.again=False; bridge.device_pending=set(); bridge.device_dirty=set()
        return bridge

    def item(self,source='unity_messages',connected=True):
        return dict(connected=connected,capabilities=[dict(id='sms',status='available')],state={'sms':dict(source=source,integration_state='connected',messages_state=dict(available=True,epoch='one'))})

    def test_only_phone_authoritative_messages_session_is_ready(self):
        bridge=self.bridge()
        bridge.devices[PATH]=bridge.accept_device(PATH,self.item(source='legacy'))
        self.assertFalse(bridge.ready(PATH))
        bridge.devices[PATH]=bridge.accept_device(PATH,self.item())
        self.assertTrue(bridge.ready(PATH))
        old=bridge.sessions[PATH]
        bridge.devices[PATH]=bridge.accept_device(PATH,self.item(connected=False))
        self.assertFalse(bridge.ready(PATH)); self.assertEqual(bridge.devices[PATH]['state'],{})
        self.assertNotEqual(old,bridge.sessions[PATH])

    def test_results_from_replaced_session_are_discarded(self):
        bridge=self.bridge(); bridge.devices[PATH]=bridge.accept_device(PATH,self.item())
        replies=[]; errors=[]
        timer=GLib.timeout_add_seconds(30,lambda:False)
        bridge.operations['op']=dict(path=PATH,epoch=bridge.epoch,session=bridge.sessions[PATH],done=replies.append,failed=errors.append,timeout=timer)
        callbacks={}
        bridge.call=lambda *args,**kwargs:callbacks.update(kwargs)
        bridge.read_operation('op')
        bridge.sessions[PATH]=('replaced',2)
        callbacks['done']('{"status":"completed","result":{"body":"Old private data"}}')
        self.assertEqual(replies,[]); self.assertEqual(errors,[]); self.assertEqual(bridge.operations,{})

    def test_revocation_invalidates_cached_data_and_pending_operations(self):
        bridge=self.bridge(); bridge.devices[PATH]=bridge.accept_device(PATH,self.item())
        timer=GLib.timeout_add_seconds(30,lambda:False)
        bridge.operations['op']=dict(timeout=timer)
        bridge.invalidate()
        self.assertEqual(bridge.devices,{}); self.assertEqual(bridge.operations,{})
        self.assertFalse(bridge.approved); self.assertEqual(bridge.epoch,2)


if __name__=='__main__': unittest.main()
