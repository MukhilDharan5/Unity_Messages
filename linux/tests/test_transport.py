"""Exercise the modified real Unity daemon over pinned TLS and its granted public D-Bus API."""
import json
from pathlib import Path
import statistics
import sys
import time
import unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT.parent/'Unity_Linux/tests'))
import integration as h
from gi.repository import GLib


class MessagesTransport(unittest.TestCase):
    cli=h.Integration.__dict__['cli']
    call=h.Integration.__dict__['call']
    start_daemon=h.Integration.__dict__['start_daemon']
    @classmethod
    def setUpClass(cls): h.Integration.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls): h.Integration.tearDownClass.__func__(cls)

    def test_message_requests_events_reconnect_and_revocation(self):
        info=json.loads(self.cli('discover').stdout)
        peer=h.Peer(self.port,info['fingerprint']); self.cli('pair',h.DEVICE)
        secret=peer.read()['secret']; peer.close(); peer=h.Peer(self.port,info['fingerprint'],secret)
        path='/org/unityconnect/devices/d_'+h.DEVICE
        with self.assertRaises(GLib.Error): self.call(self.bus,path,'org.unityconnect.Device1','GetState')
        name=self.call(self.bus,h.MANAGER,'org.unityconnect.Manager1','RequestAccess','(sas)',('Messages test',['read','control']))
        self.cli('authorize',name)
        def state(): return json.loads(self.call(self.bus,path,'org.unityconnect.Device1','GetState'))
        def sms(): return state().get('state',{}).get('sms',{})
        payload=dict(revision=1,source='unity_messages',integration_state='connected',messages_state=dict(apiVersion=1,epoch='one',available=True,companionEnabled=True))
        peer.event('sms',payload); h.wait_for(lambda:sms()==payload)
        elapsed=[]
        for n in range(1,21):
            args=dict(threadId='1',limit=40)
            start=time.monotonic()
            op=self.call(self.bus,path,'org.unityconnect.Device1','Execute','(sss)',('sms','messages',json.dumps(dict(method='listMessages',args=args))))
            command=peer.read()
            self.assertEqual(command['feature'],'sms'); self.assertEqual(command['action'],'messages'); self.assertEqual(command['data']['args'],args)
            peer.send(dict(type='result',id=command['id'],ok=True,error='',data=dict(method='listMessages',result=dict(items=[dict(id='1',body='Hello',type=1,timestamp=1)],nextCursor=None))))
            def result():
                value=json.loads(self.call(self.bus,op,'org.unityconnect.Operation1','GetState'))
                return value if value['status']!='running' else None
            value=h.wait_for(result); self.assertEqual(value['status'],'completed')
            elapsed.append((time.monotonic()-start)*1000)
        for method,args in [('unknown',{}),('sendSms',dict(address='+123',body='Hi',nonce='bad')),('markRead',dict(threadId='-1'))]:
            with self.assertRaises(GLib.Error): self.call(self.bus,path,'org.unityconnect.Device1','Execute','(sss)',('sms','messages',json.dumps(dict(method=method,args=args))))
        # Each complete Messages snapshot replaces the old one, including removal of previous content.
        event=dict(version=1,epoch='one',sequence=2,event='DRAFT_CHANGED',timestamp=1,data=dict(address='+123'))
        payload.update(revision=2,messages_event=event); peer.event('sms',payload)
        h.wait_for(lambda:sms().get('messages_event')==event)
        payload.pop('messages_event'); payload.update(revision=3,integration_state='unavailable',messages_state={})
        peer.event('sms',payload); h.wait_for(lambda:sms()==payload)
        self.assertNotIn('messages_event',sms())
        def disconnected():
            try: return not state()['connected']
            except GLib.Error as error: return 'Disconnected' in error.message
        peer.close(); h.wait_for(disconnected)
        peer=h.Peer(self.port,info['fingerprint'],secret)
        payload.update(revision=1,integration_state='connected',messages_state=dict(epoch='two',available=True,companionEnabled=True))
        peer.event('sms',payload); h.wait_for(lambda:sms().get('messages_state',{}).get('epoch')=='two')
        self.cli('authorize',name,'--revoke')
        with self.assertRaises(GLib.Error): self.call(self.bus,path,'org.unityconnect.Device1','GetState')
        peer.close()
        report=dict(environment='Isolated localhost TLS peer + actual Unity daemon + D-Bus. Not a physical Android or carrier measurement.',samples=len(elapsed),medianMs=round(statistics.median(elapsed),2),p95Ms=round(sorted(elapsed)[int(len(elapsed)*.95)-1],2))
        (ROOT/'docs/loopback-latency.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report))


if __name__=='__main__': unittest.main()
