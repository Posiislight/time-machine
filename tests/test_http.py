import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import server
from core import Store
from fakes import FakeProbe

class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.patch=patch.object(server,'store',Store(self.temp.name));self.patch.start()
    def tearDown(self):
        self.patch.stop();self.temp.cleanup()
    def request(self,path,data=None,token=True):
        import io
        body=b'' if data is None else json.dumps(data).encode()
        headers='Host: 127.0.0.1:8765\r\nContent-Length: '+str(len(body))+'\r\n'
        if token:headers+='X-Local-Token: '+server.token+'\r\n'
        raw=(('GET' if data is None else 'POST')+' '+path+' HTTP/1.0\r\n'+headers+'\r\n').encode()+body
        class Connection:
            def __init__(self): self.output=bytearray()
            def makefile(self,*args): return io.BytesIO(raw)
            def sendall(self,value): self.output.extend(value)
        connection=Connection()
        server.Handler(connection,('127.0.0.1',12345),None)
        head,body=bytes(connection.output).split(b'\r\n\r\n',1)
        return int(head.split()[1]),json.loads(body)
    def raw_get(self,path):
        import io
        raw=('GET '+path+' HTTP/1.0\r\nHost: 127.0.0.1:8765\r\n\r\n').encode()
        class Connection:
            def __init__(self): self.output=bytearray()
            def makefile(self,*args): return io.BytesIO(raw)
            def sendall(self,value): self.output.extend(value)
        connection=Connection()
        server.Handler(connection,('127.0.0.1',12345),None)
        head,body=bytes(connection.output).split(b'\r\n\r\n',1)
        return int(head.split()[1]),head.decode().lower(),body
    def test_ui_shell_and_static_assets_are_served(self):
        status,head,body=self.raw_get('/ui');self.assertEqual(status,200);self.assertIn('text/html',head);self.assertIn(b'id="view"',body)
        status,head,body=self.raw_get('/');self.assertEqual(status,200);self.assertIn(b'id="view"',body)
        for p in ('/classic','/index.html'):
            status,head,body=self.raw_get(p);self.assertEqual(status,200)
        status,head,_=self.raw_get('/static/tokens.css');self.assertEqual(status,200);self.assertIn('text/css',head)
        status,head,_=self.raw_get('/static/ui/main.js');self.assertEqual(status,200);self.assertIn('javascript',head)
    def test_static_rejects_traversal_and_unlisted_types(self):
        for path in ('/static/ui/../../server.py','/static/%2e%2e/server.py','/static/..%2fserver.py','/static/ui/%2e%2e/%2e%2e/connections.json','/static/..\\server.py','/static/nope.css','/static/ui/','/static/ui/x.py'):
            self.assertEqual(self.raw_get(path)[0],404,path)
    def probed_effect(self):
        p=FakeProbe(world={'store:a':1});self.world=p.world
        pa=patch('probes.registry',return_value={'store':p});pa.start();self.addCleanup(pa.stop)
        sid=self.request('/api/session/task',{'title':'Edit','computer':'11111111-2222-3333-4444-555555555555'})[1]['id']
        status,_=self.request('/api/session/do',{'session':sid,'description':'Set a to 2','actions':None,'probe':{'source':'store','target':{}}})
        self.assertEqual(status,200);p.world['store:a']=2
        eid=self.request('/api/session?id='+sid)[1]['effects'][0]['id']
        self.assertEqual(self.request('/api/session/settle',{'session':sid,'effect':eid})[0],200)
        return sid
    def test_viewer_route_returns_a_control_link_for_the_session_computer(self):
        server.reset_runtime()
        try:   # reset closes the anchor connection before tearDown removes the temp dir
            cid='11111111-2222-3333-4444-555555555555'
            sid=self.request('/api/session/task',{'title':'Edit','computer':cid})[1]['id']
            with patch.object(server.Live,'request',return_value={'url':'https://viewer.example/x'}) as call, patch.object(server.Live,'path',lambda self,c:'/c/'+c):
                self.assertEqual(self.request('/api/live/viewer',{'session':sid}),(200,{'url':'https://viewer.example/x'}))
            self.assertEqual(call.call_args[0][0],'/c/'+cid+'/viewer');self.assertEqual(call.call_args[0][1]['mode'],'control')
            with patch.object(server.Live,'request',return_value={'url':'javascript:alert(1)'}), patch.object(server.Live,'path',lambda self,c:'/c/'+c):
                self.assertEqual(self.request('/api/live/viewer',{'session':sid})[0],400)
        finally:server.reset_runtime()
    def test_approving_a_live_task_suggestion_accepts_its_computer(self):
        server.reset_runtime()
        try:   # reset closes the anchor connection before tearDown removes the temp dir
            cid='11111111-2222-3333-4444-555555555555'
            sid=self.request('/api/session/task',{'title':'Edit','computer':cid})[1]['id']
            with patch.object(server.Live,'action',return_value={'ok':True}):
                status,body=self.request('/api/live/action',{'session':sid,'computer':cid,'action':{'action':'key','text':'Return'}})
            self.assertEqual(status,200,body)
        finally:server.reset_runtime()
    def test_mcp_route_initializes_through_runtime(self):
        import tempfile as tf
        from fake_mcp import FakeMcp
        fake = FakeMcp([{'name': 'echo', 'inputSchema': {'type': 'object'}}], {})
        self.addCleanup(fake.close)
        conn_dir = tf.TemporaryDirectory(); self.addCleanup(conn_dir.cleanup)
        path = Path(conn_dir.name) / 'connections.json'
        path.write_text(json.dumps({'upstreams': {'fake': {'url': fake.url}}}), encoding='utf-8')
        server.reset_runtime()
        try:   # reset closes the anchor connection, which must happen before tearDown removes the temp dir
            with patch.object(server, 'CONNECTIONS', path):
                status, body = self.request('/mcp', {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}})
        finally:
            server.reset_runtime()
        self.assertEqual(status, 200)
        self.assertEqual(body['result']['serverInfo']['name'], 'time-machine')

    def test_runtime_planner_knows_native_reads_and_trusted_servers(self):
        import tempfile as tf
        conn_dir = tf.TemporaryDirectory(); self.addCleanup(conn_dir.cleanup)
        path = Path(conn_dir.name) / 'connections.json'
        path.write_text(json.dumps({'upstreams': {'maritime': {'url': 'http://127.0.0.1:9/mcp'}}, 'trusted': ['crm']}), encoding='utf-8')
        server.reset_runtime()
        try:   # nothing is contacted: clients are only built
            with patch.object(server, 'CONNECTIONS', path):
                rt = server.runtime()
                self.assertIs(rt['planner'].native, rt['native'])
                self.assertIn('read_file', rt['planner'].native['maritime'])
                self.assertEqual(rt['planner'].trusted, ('crm',))
        finally:
            server.reset_runtime()
    def test_ui_routes_smoke(self):
        pc=patch.object(server,'CONNECTIONS',Path(self.temp.name)/'no-connections.json');pc.start();self.addCleanup(pc.stop)
        server.reset_runtime()
        try:
            sid=self.request('/api/session/create',{'title':'Shop','resources':{'agent':{'recovery':'logical','state':{}}}})[1]['id']
            status,body=self.request('/api/ui/sessions')
            self.assertEqual((status,body['counts']['all'],body['sessions'][0]['status']),(200,1,'running'))
            self.assertEqual(self.request('/api/ui/session?id='+sid)[1]['control']['state'],'running')
            self.assertEqual(self.request('/api/ui/session/pause',{'session':sid},token=False)[0],403)
            self.assertEqual(self.request('/api/ui/session/pause',{'session':sid})[0],200)
            self.assertEqual(self.request('/api/ui/session?id='+sid)[1]['status'],'paused')
            self.assertEqual(self.request('/api/ui/session/resume',{'session':sid})[0],200)
            status,chat=self.request('/api/ui/chat',{'session':sid,'text':'Use the paper towels'})
            self.assertEqual((status,chat['suggestion']),(200,None))
            self.assertEqual(self.request('/api/ui/chat',{'session':sid,'text':''})[0],400)
            self.assertEqual(self.request('/api/ui/branch',{'session':sid,'name':'Bad Name','checkpoint':'x'})[0],400)
            self.assertEqual(self.request('/api/ui/progress?id='+sid)[1]['total'],0)
            self.assertFalse(self.request('/api/ui/live/frame?id='+sid)[1]['connected'])
            self.assertEqual(self.request('/api/ui/live/refresh',{'session':sid},token=False)[0],403)
            self.assertFalse(self.request('/api/ui/live/refresh',{'session':sid})[1]['ok'])
            self.assertEqual(self.request('/api/ui/branches?id='+sid)[1]['branches'][0]['name'],'main')
            self.assertEqual(self.request('/api/ui/nothing')[0],404)
            status,scenarios=self.request('/api/ui/demo/scenarios')
            self.assertEqual((status,len(scenarios['scenarios'])),(200,3))
            self.assertEqual(self.request('/api/ui/demo/play',{'id':'shopping'},token=False)[0],403)
            status,played=self.request('/api/ui/demo/play',{'id':'shopping'})
            self.assertEqual(status,200)
            self.assertEqual(len(self.request('/api/ui/session?id='+played['id'])[1]['effects']),12)
            self.assertEqual(self.request('/api/ui/demo/play',{'id':'nope'})[0],400)
            mark=self.request('/api/ui/session?id='+played['id'])[1]['checkpoints'][1]['id']
            status,preview=self.request('/api/ui/rollback/preview?id='+played['id']+'&checkpoint='+mark)
            self.assertEqual((status,preview['view']['counts']['reversed']),(200,5))
            self.assertEqual(self.request('/api/ui/rollback/preview?id='+played['id'])[0],400)
            last=self.request('/api/ui/session?id='+played['id'])[1]['effects'][-1]['id']
            self.assertEqual(self.request('/api/ui/irreversible/ack',{'session':played['id'],'effect':last,'note':'ok'},token=False)[0],403)
            self.assertEqual(self.request('/api/ui/irreversible/ack',{'session':played['id'],'effect':last,'note':'ok'})[0],200)
            self.assertEqual(self.request('/api/ui/audit?id='+played['id'])[1]['events'][-1]['kind'],'irreversible_acknowledged')
            self.assertEqual(self.request('/api/ui/recovery/accept',{'session':played['id'],'note':''})[0],400)
            self.assertEqual(self.request('/api/ui/branch/activate',{'session':played['id'],'name':'main'})[0],400)
            self.assertEqual(self.request('/api/ui/branch/activate',{'session':played['id'],'name':'fix-paper-qty'})[0],200)
            self.assertEqual(self.request('/api/ui/recovery/handoff',{'session':played['id']})[0],200)
        finally:
            server.reset_runtime()
    def test_recovery_plan_and_run_routes(self):
        pc=patch.object(server,'CONNECTIONS',Path(self.temp.name)/'no-connections.json');pc.start();self.addCleanup(pc.stop)
        p=FakeProbe(world={'store:a':1})
        pa=patch('probes.registry',return_value={'store':p});pa.start();self.addCleanup(pa.stop)
        server.reset_runtime()
        try:   # reset closes the anchor connection, which must happen before tearDown removes the temp dir
            rt=server.runtime()
            sid=rt['sessions'].create('R',{'agent':{'recovery':'logical','state':{}}})
            eid=rt['gate'].recorder.begin(sid,'a','change','Set a',probe={'source':'store','target':{}})
            p.world['store:a']=2
            rt['gate'].recorder.settle(sid,eid)
            status,plan=self.request('/api/recovery/plan',{'session':sid,'effects':[eid]})
            self.assertEqual(status,200)
            status,out=self.request('/api/recovery/run',{'session':sid,'effects':[eid],'receipt':plan['receipt']})
            self.assertEqual((status,out['state']),(200,'Confirmed restored'))
        finally:
            server.reset_runtime()
    def test_full_sample_branch_repair_diff_and_persistence(self):
        status,result=self.request('/api/sample',{});self.assertEqual(status,200)
        original=result['id'];_,state=self.request('/api/state?run='+original)
        checkpoint=state['checkpoints'][0]['id']
        _,branch=self.request('/api/branch',{'checkpoint':checkpoint,'instruction':'Correct unit prices'})
        run=branch['id'];self.assertEqual(self.request('/api/demo',{'run':run})[0],200)
        _,file=self.request('/api/file?run='+run+'&path=catalogue.csv')
        self.assertIn('2.21',file['content'])
        _,diff=self.request('/api/diff?run='+run+'&checkpoint='+checkpoint)
        self.assertEqual(next(x['status'] for x in diff['changes'] if x['path']=='catalogue.csv'),'added')
        self.assertIn('31.20',server.store.read(original,'catalogue.csv'))
        self.assertEqual(Store(self.temp.name).read(run,'catalogue.csv'),file['content'])
    def test_session_preview_acknowledgment_and_rewind_http(self):
        status,result=self.request('/api/session/create',{'title':'Notes','resources':{'notes':{'recovery':'logical','state':{'step':'one'}}}})
        self.assertEqual(status,200)
        sid=result['id']
        cp=self.request('/api/session/checkpoint',{'session':sid,'label':'Start'})[1]['id']
        self.request('/api/session/effect',{'session':sid,'key':'a','kind':'message','status':'completed','detail':'Sent'})
        self.request('/api/session/effect',{'session':sid,'key':'b','kind':'external','status':'completed','detail':'Posted'})
        _,plan=self.request('/api/rewind-preview?session='+sid+'&checkpoint='+cp)
        body={'session':sid,'checkpoint':cp,'receipt':plan['receipt']}
        self.assertEqual(self.request('/api/session/rewind',body)[0],400)
        body['acknowledge']=True
        status,branch=self.request('/api/session/rewind',body)
        self.assertEqual(status,200)
        _,recovered=self.request('/api/session?id='+branch['id'])
        self.assertEqual(len(recovered['effects']),2)

    def test_session_state_includes_class_tier_and_dependencies(self):
        sid=self.probed_effect()
        _,body=self.request('/api/session?id='+sid)
        self.assertEqual((body['effects'][0]['class'],body['effects'][0]['tier']),('reversible','service'))
        self.assertIn('dependencies',body)
    def test_undo_preview_and_run_round_trip(self):
        sid=self.probed_effect();eid=self.request('/api/session?id='+sid)[1]['effects'][0]['id']
        status,plan=self.request('/api/session/undo/preview',{'session':sid,'effect':eid});self.assertEqual(status,200)
        status,result=self.request('/api/session/undo',{'session':sid,'effect':eid,'receipt':plan['receipt'],'acknowledge':True})
        self.assertEqual(status,200);self.assertEqual(len(result['undone']),1)
    def test_settings_keep_unknown_env_lines(self):
        with tempfile.TemporaryDirectory() as d, patch.object(server,'BASE',Path(d)), patch.dict('os.environ',{},clear=True):
            (Path(d)/'.env').write_text('# note\nTM_COMPUTER=x\nOPENROUTER_MODEL=old\n',encoding='utf-8')
            status,_=self.request('/api/settings',{'OPENROUTER_MODEL':'new','STORE_URL':'http://s'})
            text=(Path(d)/'.env').read_text(encoding='utf-8')
        self.assertEqual(status,200);self.assertIn('# note\nTM_COMPUTER=x\n',text)
        self.assertIn('OPENROUTER_MODEL=new',text);self.assertNotIn('OPENROUTER_MODEL=old',text);self.assertIn('STORE_URL=http://s',text)

    def test_unauthorized_and_invalid_mutations_are_rejected(self):
        self.assertEqual(self.request('/api/sample',{},token=False)[0],403)
        self.assertEqual(self.request('/api/create',[])[0],400)
        self.assertEqual(self.request('/api/demo',{'run':'../outside'})[0],400)

if __name__=='__main__':unittest.main()
