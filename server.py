import json, os, secrets, threading, time, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from core import Store
from agent import execute
from recovery import compare, repair_catalogue
from maritime import Maritime
from sessions import Sessions
from live import Live
from workspace import Workspace
import agent_tools
import shell_probe
import tool_probe
import undo as undo_rules
from continuation import Continuation
import executor as executor_mod, planner as planner_mod
import ai_planner
import patterns as patterns_mod
import hosted
import connections, mcp_client, mcp_proxy, native_maritime, probes, shopify_probe
from gate import Gate
from control import Control
from branches import Branches
from chat import Chat
from compensations import Compensations
from uiapi import UiApi
from observed import ObservedStore
from flashsale import FlashSale
BASE=Path(__file__).resolve().parent
if (BASE/'.env').exists():
    for line in (BASE/'.env').read_text(encoding='utf-8-sig').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k,v=line.split('=',1);os.environ.setdefault(k.strip(),v.strip().strip('"').strip("'"))
HOSTED=hosted.enabled()
PORT=int(os.environ.get('TIME_MACHINE_PORT') or (HOSTED and os.environ.get('PORT')) or 8765)
DATA=Path(os.environ.get('TIME_MACHINE_DATA') or BASE/'data')
SAVED=DATA/'settings.json'   # hosted only: keys typed into Settings, kept on the disk because the host replaces .env on every deploy
if HOSTED and SAVED.exists(): os.environ.update(json.loads(SAVED.read_text(encoding='utf-8')))
PASSWORD=hosted.password() if HOSTED else ''
store=Store(DATA); token=os.environ.get('TIME_MACHINE_TOKEN','').strip() or secrets.token_urlsafe(32); active=set(); errors={}; guard=threading.Lock()
for old in store.list_runs():
    if old['status']=='running': store.status(old['id'],'interrupted')
def sample():
    r=store.create('Prepare spring catalogue','Read supplier.csv. Supplier prices are per carton. Calculate unit prices and a 30% markup. Save catalogue.csv.')
    store.write(r,'supplier.csv','product,pack_size,carton_price\nAll-purpose cleaner,12,24\nPaper towel,6,18\nDish soap,12,20.40\nCleaning sponge,24,28.80\n')
    store.checkpoint(r,'Supplier data imported')
    store.write(r,'catalogue.csv','product,selling_price\nAll-purpose cleaner,31.20\nPaper towel,23.40\nDish soap,26.52\nCleaning sponge,37.44\n')
    store.save_messages(r,store.messages(r)+[{'role':'assistant','content':'Sample fixture: this catalogue intentionally uses carton prices as unit prices. Select the imported-data checkpoint and branch to correct the assumption.'}])
    store.checkpoint(r,'Incorrect pricing · sample fixture');store.status(r,'review');return r

_flash={}
def flash():
    """The flash-sale demo world, one per data folder. Its state lives in its own database file next to Time Machine's."""
    key=str(store.root)
    with guard:
        if key not in _flash:_flash[key]=FlashSale(store.root,agent_pace=float(os.environ.get('FLASH_AGENT_PACE') or .45),rewind_pace=float(os.environ.get('FLASH_REWIND_PACE') or .5))
        return _flash[key]
def flash_get(path,q):
    fs=flash();one=lambda k:q[k][0];opt=lambda k:q.get(k,[None])[0]
    routes={'overview':lambda:fs.overview(),'app':lambda:fs.app(one('name')),'agent':lambda:fs.agent_status(),'timeline':lambda:{'events':fs.timeline(opt('branch'))},
            'event':lambda:fs.event(one('id')),'checkpoints':lambda:{'checkpoints':fs.checkpoints(opt('branch'))},
            'rewind/preview':lambda:fs.rewind_preview(one('branch'),one('checkpoint')),'rewind/status':lambda:{'rewind':fs.rewind_status(opt('id'))},
            'branch':lambda:fs.branch_status(one('id')),'compare':lambda:fs.compare(),'policy':lambda:{'policy':fs.policy()}}
    name=path[len('/api/fs/'):]
    return routes[name]() if name in routes else None
def flash_post(path,b):
    fs=flash()
    routes={'reset':lambda:fs.reset(),'agent/start':lambda:fs.agent_start(b.get('pace')),'human/damage':lambda:fs.human_damage(b.get('warehouse','EWR'),b.get('qty',5)),
            'dispatcher/release':lambda:{'events':fs.dispatcher_release()},'rewind/start':lambda:fs.rewind_start(b['branch'],b['checkpoint'],b.get('receipt'),b.get('inject')),
            'rewind/retry':lambda:fs.rewind_retry(b['id']),'branch/create':lambda:fs.branch_create(b['checkpoint']),'branch/run':lambda:fs.branch_run(b['branch'])}
    name=path[len('/api/fs/'):]
    return routes[name]() if name in routes else None
def background(r):
    try: execute(store,r)
    except Exception as e: errors[r]=str(e)
    finally:
        with guard: active.discard(r)
CONNECTIONS=Path(os.environ.get('TIME_MACHINE_CONNECTIONS') or BASE/'connections.json')
_runtime=None; _runtime_lock=threading.Lock()
def runtime():
    """Execution plane and recovery, built once on first use from connections.json."""
    global _runtime
    with _runtime_lock:
        if _runtime is None:
            conn=connections.load(CONNECTIONS)
            if HOSTED:hosted.default_upstreams(conn)
            store.open_anchor()
            def clients(): return {n:mcp_client.McpClient(u['url'],u.get('headers')) for n,u in conn['upstreams'].items()}
            agent_side,own=clients(),clients()   # Time Machine's own sessions are never the agent's
            adapters=probes.registry(); native={}
            if 'maritime' in own:
                adapters['maritime_file']=native_maritime.FileProbe(own['maritime']); adapters[shell_probe.SOURCE]=shell_probe.ShellProbe(own['maritime'])
                native.update(native_maritime.table('maritime',conn['upstreams']['maritime'].get('shell_undo',False)))
            sessions=Sessions(store); seen=ObservedStore(store)
            control=Control(store)
            gate=Gate(sessions,adapters,conn['policy'],seen,conn['observed_ttl'],control=control)
            pats=patterns_mod.Patterns(store)
            cont=Continuation(sessions)
            proxy=mcp_proxy.McpProxy(gate,sessions,agent_side,native,conn['trusted'],seen,pats,cont)
            readers={n:mcp_client.McpClient(u['url'],u.get('headers'),timeout=10) for n,u in conn['upstreams'].items()}   # short waits: these reads sit in front of the agent's call
            proxy.objects=tool_probe.Objects(readers,proxy.tool_meta,conn['upstreams'],skip=tuple(native)); adapters.update(proxy.objects.adapters())
            undo_engine=undo_rules.Undo(sessions,adapters,Workspace(sessions).run_recipe,seen)
            ai=ai_planner.AiPlanner(model=conn['ai_model']) if os.environ.get('OPENROUTER_API_KEY') else None
            planner=planner_mod.Planner(sessions,adapters,proxy.tool_meta,pats,ai,native,conn['trusted'],proxy.objects)
            executor=executor_mod.Executor(sessions,gate,planner,undo_engine,own,native,pats,cont,control=control)
            proxy.undo_tools=agent_tools.AgentTools(sessions,planner,executor,control)
            _runtime={'conn':conn,'sessions':sessions,'gate':gate,'proxy':proxy,'own':own,'adapters':adapters,'native':native,'observed':seen,'undo':undo_engine,'planner':planner,'executor':executor,'patterns':pats,'continuation':cont,'control':control,'store':store,'branches':Branches(store,sessions),'chat':Chat(store),'compensations':Compensations(store,sessions)}
            _runtime['ui']=UiApi(_runtime)
        return _runtime
def reset_runtime():
    global _runtime
    with _runtime_lock: store.close(); _runtime=None
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,status,value,kind='application/json',headers=None):
        data=json.dumps(value).encode() if kind=='application/json' else value
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers();self.wfile.write(data)
    def login(self):
        try:size=int(self.headers.get('Content-Length','0'))
        except ValueError:size=0
        if not 0<size<=hosted.MAX_FORM:return self.send(400,hosted.page('Enter the password.'),'text/html; charset=utf-8')
        given=parse_qs(self.rfile.read(size).decode('utf-8','replace')).get('password',[''])[0].strip()
        if not hosted.same(given,PASSWORD):
            time.sleep(hosted.WRONG_DELAY)
            return self.send(401,hosted.page('That password is not right.'),'text/html; charset=utf-8')
        self.send(303,b'','text/plain',{'Location':'/','Set-Cookie':hosted.cookie(PASSWORD)})
    def gate(self):
        """Hosted only. True when the request was answered here (login, health check, or not signed in)."""
        path=urlparse(self.path).path
        if self.command=='GET' and path=='/healthz':self.send(200,{'ok':True});return True
        if path=='/login':
            if self.command=='POST':self.login()
            else:self.send(200,hosted.page(),'text/html; charset=utf-8')
            return True
        if hosted.signed_in(self.headers.get('Cookie'),PASSWORD) or (self.command=='POST' and path=='/mcp' and hosted.same(self.headers.get('X-Local-Token'),token)):return False
        if self.command=='GET' and not path.startswith('/api/'):self.send(303,b'','text/plain',{'Location':'/login'})
        else:self.send(401,{'error':'Sign in again'})
        return True
    def allowed(self):
        if HOSTED:return True   # gate() has already checked the login
        return self.headers.get('Host') in (f'127.0.0.1:{PORT}',f'localhost:{PORT}')
    STATIC_TYPES={'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8','woff2':'font/woff2','svg':'image/svg+xml','png':'image/png'}
    def static(self,rel):
        """Serves files under static/ only: no traversal, no encoded characters, allowlisted extensions."""
        root=(BASE/'static').resolve()
        if not rel or '%' in rel or '\\' in rel or '\x00' in rel or any(part in ('','.','..') for part in rel.split('/')):return self.send(404,{'error':'Not found'})
        kind=self.STATIC_TYPES.get(rel.rsplit('.',1)[-1].lower()) if '.' in rel else None
        target=(root/rel).resolve()
        if not kind or root not in target.parents or not target.is_file():return self.send(404,{'error':'Not found'})
        self.send(200,target.read_bytes(),kind)
    def do_GET(self):
        if HOSTED and self.gate():return
        if not self.allowed(): return self.send(403,{'error':'Local requests only'})
        if urlparse(self.path).path=='/mcp': return self.send(405,{'error':'Use POST for MCP'})
        u=urlparse(self.path);q=parse_qs(u.query)
        try:
            if u.path=='/api/state':
                r=q.get('run',[''])[0]
                return self.send(200,{'runs':store.list_runs(),'token':token,'configured':bool(os.environ.get('OPENROUTER_API_KEY')),'maritimeConfigured':bool(os.environ.get('MARITIME_API_KEY')),'shop':shopify_probe.products_url(),'model':os.environ.get('OPENROUTER_MODEL','z-ai/glm-5.3-flash'),'checkpoints':store.checkpoints(r) if r else [],'files':store.files(r) if r else [],'messages':store.messages(r) if r else [],'error':errors.get(r),'active':r in active})
            if u.path=='/api/diff': return self.send(200,{'changes':compare(store,q['run'][0],q['checkpoint'][0])})
            if u.path=='/api/sessions': return self.send(200,{'sessions':Sessions(store).list()})
            if u.path=='/api/session':
                state=Sessions(store).state(q['id'][0])
                state['effects']=[{**e,'class':undo_rules.classify(e),'tier':undo_rules.tier_of(e)} for e in state['effects']]
                state['dependencies']=[list(p) for p in undo_rules.edges(state['effects'])]
                return self.send(200,state)
            if u.path=='/api/rewind-preview': return self.send(200,Sessions(store).preview(q['session'][0],q['checkpoint'][0]))
            if u.path=='/api/file':return self.send(200,{'content':store.read(q['run'][0],q['path'][0])})
            if u.path=='/api/session/continuation': return self.send(200,{'summary':runtime()['continuation'].latest(q['id'][0])})
            if u.path=='/api/patterns': return self.send(200,{'patterns':runtime()['patterns'].export()})
            if u.path=='/api/patterns/export': return self.send(200,runtime()['patterns'].export())
            if u.path=='/api/connections': return self.send(200,{'connections':connections.public(runtime()['conn'])})
            if u.path.startswith('/api/fs/'):
                found=flash_get(u.path,q)
                return self.send(404,{'error':'Not found'}) if found is None else self.send(200,found)
            if u.path.startswith('/api/ui/'):
                ui=runtime()['ui'];one=lambda k:q[k][0];sid=q.get('id',[''])[0]
                routes={'/api/ui/sessions':lambda:ui.sessions(q.get('filter',[None])[0],q.get('q',[''])[0]),
                        '/api/ui/session':lambda:ui.session(sid),'/api/ui/action':lambda:ui.action(sid,one('effect')),
                        '/api/ui/progress':lambda:ui.progress(sid),'/api/ui/recovery/result':lambda:ui.recovery_result(sid),
                        '/api/ui/live/frame':lambda:ui.live_frame(sid),'/api/ui/branches':lambda:ui.branches(sid),
                        '/api/ui/compare':lambda:ui.compare(sid,one('a'),one('b')),
                        '/api/ui/demo/scenarios':lambda:ui.demo_scenarios(),'/api/ui/audit':lambda:ui.audit(sid),'/api/ui/autorun/status':lambda:ui.autorun_status(sid),
                        '/api/ui/rollback/preview':lambda:ui.rollback_preview(sid,q.get('checkpoint',[None])[0],[x for x in q.get('effects',[''])[0].split(',') if x] or None),
                        '/api/ui/forward/preview':lambda:ui.forward_preview(sid,q.get('checkpoint',[None])[0],[x for x in q.get('effects',[''])[0].split(',') if x] or None),
                        '/api/ui/forward/result':lambda:ui.forward_result(sid)}
                if u.path in routes: return self.send(200,routes[u.path]())
                return self.send(404,{'error':'Not found'})
            if u.path in ('/','/ui'): return self.send(200,(BASE/'static'/'ui.html').read_bytes(),'text/html; charset=utf-8')
            if u.path.startswith('/static/'): return self.static(u.path[len('/static/'):])
            name={'/index.html':'index.html','/app.js':'app.js','/style.css':'style.css','/classic':'classic.html','/classic.js':'classic.js','/classic.css':'classic.css'}.get(u.path)
            if not name:return self.send(404,{'error':'Not found'})
            kind={'html':'text/html; charset=utf-8','js':'application/javascript','css':'text/css'}[name.split('.')[-1]]
            return self.send(200,(BASE/'static'/name).read_bytes(),kind)
        except (ValueError,OSError,KeyError) as e:self.send(400,{'error':str(e)})
    def do_POST(self):
        if HOSTED and self.gate():return
        if not self.allowed() or not hosted.same(self.headers.get('X-Local-Token'),token):return self.send(403,{'error':'Reload this local dashboard'})
        try:
            if urlparse(self.path).path=='/mcp':
                size=int(self.headers.get('Content-Length','0'))
                if size<1 or size>2_100_000: raise ValueError('Invalid request size')
                status,extra,payload=runtime()['proxy'].handle(self.rfile.read(size),{k.lower():v for k,v in self.headers.items()})
                return self.send(status,b'' if payload is None else payload,'text/plain' if payload is None else 'application/json',extra)
            size=int(self.headers.get('Content-Length','0'))
            if size<1 or size>2_100_000:raise ValueError('Invalid request size')
            b=json.loads(self.rfile.read(size)); path=urlparse(self.path).path
            if not isinstance(b,dict): raise ValueError('Expected a JSON object')
            if path.startswith('/api/fs/'):
                found=flash_post(path,b)
                return self.send(404,{'error':'Not found'}) if found is None else self.send(200,found)
            if path.startswith('/api/ui/'):
                ui=runtime()['ui'];sid=b.get('session')
                routes={'/api/ui/session/pause':lambda:ui.pause(sid),'/api/ui/session/resume':lambda:ui.resume(sid),
                        '/api/ui/session/stop':lambda:ui.stop(sid),'/api/ui/session/pause-step':lambda:ui.pause_after_step(sid),
                        '/api/ui/session/abort':lambda:ui.abort(sid),
                        '/api/ui/recovery/start':lambda:ui.recovery_start(sid,b['receipt'],b.get('approvals') or [],b.get('checkpoint'),b.get('effects')),
                        '/api/ui/forward/start':lambda:ui.forward_start(sid,b['receipt'],b.get('checkpoint'),b.get('effects')),
                        '/api/ui/chat':lambda:ui.chat(sid,b['text']),
                        '/api/ui/live/refresh':lambda:ui.live_refresh(sid),
                        '/api/ui/autorun/start':lambda:ui.autorun_start(sid,b['task'],b.get('max_steps')),
                        '/api/ui/autorun/stop':lambda:ui.autorun_stop(sid),
                        '/api/ui/autorun/continue':lambda:ui.autorun_continue(sid,b.get('instruction')),
                        '/api/ui/autorun/approve':lambda:ui.autorun_approve(sid,b['suggestion']),
                        '/api/ui/autorun/handback':lambda:ui.autorun_handback(sid),
                        '/api/ui/autorun/dismiss':lambda:ui.autorun_dismiss(sid,b['suggestion']),
                        '/api/ui/branch':lambda:ui.create_branch(sid,b['name'],b['checkpoint'],b.get('prompt',''),b.get('mode','only')),
                        '/api/ui/compensation/propose':lambda:ui.compensation_propose(sid,b['effect'],b['text'],b.get('expected','')),
                        '/api/ui/compensation/approve':lambda:ui.compensation_approve(b['id'],b['approver'],b['decision']),
                        '/api/ui/compensation/execute':lambda:ui.compensation_execute(b['id']),
                        '/api/ui/compensation/verify':lambda:ui.compensation_verify(b['id'],b['result']),
                        '/api/ui/demo/play':lambda:ui.demo_play(b['id']),
                        '/api/ui/recovery/accept':lambda:ui.accept_discrepancy(sid,b['note']),'/api/ui/recovery/handoff':lambda:ui.recovery_handoff(sid),
                        '/api/ui/irreversible/ack':lambda:ui.acknowledge_irreversible(sid,b['effect'],b.get('note','')),
                        '/api/ui/branch/activate':lambda:ui.activate_branch(sid,b['name'])}
                if path in routes: return self.send(200,routes[path]())
                return self.send(404,{'error':'Not found'})
            if path=='/api/settings':
                allowed_keys=('MARITIME_API_KEY','OPENROUTER_API_KEY','OPENROUTER_MODEL','GOOGLE_CLIENT_ID','GOOGLE_CLIENT_SECRET','GOOGLE_REFRESH_TOKEN','STORE_URL','STORE_ADMIN_TOKEN')
                for key in allowed_keys:
                    value=b.get(key,'')
                    if not isinstance(value,str) or '\n' in value or '\r' in value:raise ValueError('Invalid setting')
                for key in allowed_keys:
                    if b.get(key,'').strip():os.environ[key]=b[key].strip()
                if HOSTED:
                    saved=json.loads(SAVED.read_text(encoding='utf-8')) if SAVED.exists() else {}
                    saved.update({key:b[key].strip() for key in allowed_keys if b.get(key,'').strip()})
                    fd=os.open(SAVED,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
                    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(saved,f)
                    return self.send(200,{'ok':True})
                env=BASE/'.env'
                kept=[l for l in (env.read_text(encoding='utf-8-sig').splitlines() if env.exists() else []) if l.split('=',1)[0].strip() not in allowed_keys]
                env.write_text('\n'.join(kept+[key+'='+os.environ.get(key,'') for key in allowed_keys])+'\n',encoding='utf-8')
                return self.send(200,{'ok':True})
            if path=='/api/live/create':   # reuse:true lets an awake, idle Time Machine computer stand in when Maritime's awake limit is reached
                saved=shopify_probe.computer_user(b.get('task'),runtime()['adapters'])   # a Shopify task runs where the person is signed in
                if saved:return self.send(200,Live().create(saved,'linux'))
                if b.get('reuse'): return self.send(200,Live().create_or_reuse(b['user'],b['os'],runtime()['ui'].auto.busy()))
                return self.send(200,Live().create(b['user'],b['os']))
            if path=='/api/live/computers': return self.send(200,{'computers':Live().computers()})
            if path=='/api/live/capture': return self.send(200,Live().capture(b['computer']))
            if path=='/api/live/action':   # the session's own computer (agent or computer resource), recorded and settled like an agent step
                return self.send(200,runtime()['ui'].live_action(b['session'],b['computer'],b['action'],b.get('description','Live computer input chosen by you')))
            if path=='/api/live/viewer':
                computer=runtime()['ui']._computer(b['session'])
                if not computer:raise ValueError('This session has no computer')
                return self.send(200,Live().viewer(computer))
            if path=='/api/live/suggest': return self.send(200,Live().suggest(b['computer'],b['task']))
            if path=='/api/effect/approve': runtime()['gate'].approve(b['session'],b['effect'],b['decision']); return self.send(200,{'ok':True})
            if path=='/api/effect/cancel': runtime()['gate'].cancel(b['session'],b['effect']); return self.send(200,{'ok':True})
            if path=='/api/patterns/import': return self.send(200,{'imported':runtime()['patterns'].import_(b['items'])})
            if path=='/api/recovery/plan': return self.send(200,runtime()['planner'].plan(b['session'],b.get('checkpoint'),b.get('effects')))
            if path=='/api/recovery/run': return self.send(200,runtime()['executor'].run(b['session'],b['receipt'],b.get('approvals') or [],b.get('checkpoint'),b.get('effects')))
            if path.startswith('/api/session/'):
                engine=Sessions(store); workspace=Workspace(engine)
                if path=='/api/session/create': return self.send(200,{'id':engine.create(b['title'],b['resources'])})
                if path=='/api/session/checkpoint': return self.send(200,{'id':engine.checkpoint(b['session'],b['label'])})
                if path=='/api/session/update': engine.update(b['session'],b['resources']); return self.send(200,{'ok':True})
                if path=='/api/session/effect': return self.send(200,{'id':engine.effect(b['session'],b['key'],b['kind'],b['status'],b['detail'])})
                if path=='/api/session/reconcile': workspace.reconcile(b['session'],b['effect'],b['status'],b['evidence']); return self.send(200,{'ok':True})
                if path=='/api/session/settle': return self.send(200,workspace.settle(b['session'],b['effect']))
                if path=='/api/session/undo/preview': return self.send(200,workspace.preview_undo(b['session'],b['effect']))
                if path=='/api/session/undo': return self.send(200,workspace.undo(b['session'],b['effect'],b['receipt'],b.get('acknowledge')))
                if path=='/api/session/rewind': return self.send(200,workspace.rewind(b['session'],b['checkpoint'],b['receipt'],b.get('acknowledge')))
                if path=='/api/session/start': return self.send(200,{'id':workspace.start(b['title'])})
                if path=='/api/session/task': return self.send(200,{'id':workspace.start_task(b['title'],b['computer'],b.get('target'))})
                if path=='/api/session/do': return self.send(200,{'id':workspace.do(b['session'],b['description'],b['actions'],b.get('undo'),b.get('kind','change'),b.get('key'),b.get('probe'),b.get('depends_on'))})
                if path=='/api/session/run': return self.send(200,workspace.run(b['session'],b['cmd'],b.get('external')))
                if path=='/api/session/publish': return self.send(200,{'name':workspace.publish(b['session'],b['name'])})
                if path=='/api/session/end': workspace.end(b['session']); return self.send(200,{'ok':True})
            if path=='/api/maritime/agents': return self.send(200,{'agents':Maritime().agents()})
            if path=='/api/maritime/files': return self.send(200,Maritime().files(b['agent']))
            if path=='/api/maritime/capture': return self.send(200,{'id':Maritime().capture(store,b['agent'],b['paths'])})
            with guard:
                if b.get('run') in active and path!='/api/branch':raise ValueError('Wait for this run to finish before changing its workspace')
                if path=='/api/sample':result={'id':sample()}
                elif path=='/api/create':result={'id':store.create(b['title'],b['instruction'])}
                elif path=='/api/branch':result={'id':store.branch(b['checkpoint'],b['instruction'])}
                elif path=='/api/checkpoint':result={'id':store.checkpoint(b['run'],b['label'])}
                elif path=='/api/demo':repair_catalogue(store,b['run']);result={'ok':True}
                elif path=='/api/file':store.write(b['run'],b['path'],b['content']);result={'ok':True}
                elif path=='/api/execute':
                    store.workspace(b['run'])
                    if not os.environ.get('OPENROUTER_API_KEY'):raise ValueError('Add OPENROUTER_API_KEY to .env and restart. The sample works without a key.')
                    active.add(b['run']);errors.pop(b['run'],None)
                    threading.Thread(target=background,args=(b['run'],),daemon=True).start();result={'ok':True}
                else:return self.send(404,{'error':'Not found'})
            self.send(200,result)
        except (ValueError,KeyError,OSError) as e:self.send(400,{'error':str(e)})
if __name__=='__main__':
    print(f'Time Machine: hosted on port {PORT}, password required' if HOSTED else f'Time Machine: http://127.0.0.1:{PORT} — Ctrl+C to stop',flush=True)
    if not HOSTED and os.environ.get('NO_BROWSER')!='1':threading.Timer(.8,lambda:webbrowser.open(f'http://127.0.0.1:{PORT}')).start()
    print('Cancelled held sends from the last run:',Sessions(store).cancel_held('Cancelled: Time Machine restarted during hold'),flush=True)
    ThreadingHTTPServer(('0.0.0.0' if HOSTED else '127.0.0.1',PORT),Handler).serve_forever()
