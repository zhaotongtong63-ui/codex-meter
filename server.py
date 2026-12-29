"""Local-only web interface for Codex usage. Run with --open for a desktop launch."""
import argparse
import contextlib
from datetime import date, datetime, timedelta
import gzip
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
from urllib.parse import urlsplit,parse_qs
import uuid
import webbrowser

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import meter
import official
import cycles
import rankings

BIND='127.0.0.1'
PORT=17863
APP='codex-usage-monitor-v1'
STATIC={'/':('index.html','text/html; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),
        '/board.js':('board.js','text/javascript; charset=utf-8'),'/board.css':('board.css','text/css; charset=utf-8'),
        '/meter.js':('meter.js','text/javascript; charset=utf-8'),'/favicon.ico':('launcher/meter.ico','image/x-icon')}


def day_bounds(params):
    today=date.today().isoformat()
    a,b=[date.fromisoformat(params.get(key,[today])[0]) for key in ('from','to')]
    if a>b or b-a>timedelta(days=3660):raise ValueError
    return [int(datetime.combine(d,datetime.min.time()).timestamp()*1000) for d in (a,b+timedelta(days=1))]


def names(whitelist,visible=True):
    # Resolve display labels and parent links in memory only. No prompt bodies or credentials.
    labels,parents,nicks={},{},{}
    try:
        with contextlib.closing(meter.connect(meter.HOME/'state_5.sqlite')) as c:
            with contextlib.suppress(sqlite3.Error):
                parents.update(c.execute('SELECT child_thread_id,parent_thread_id FROM thread_spawn_edges'))
            if visible:
                for sid,name,nick in c.execute("""SELECT id,substr(coalesce(nullif(trim(name),''),
                            CASE WHEN length(title) BETWEEN 1 AND 180 THEN title END),1,90),
                            substr(agent_nickname,1,32) FROM threads"""):
                    if isinstance(name,str) and name.strip():
                        labels[sid]=' '.join(name.split())
                    if nick:nicks[sid]=nick
    except (OSError,sqlite3.Error):
        pass
    if visible and whitelist-labels.keys()-parents.keys():
        with contextlib.suppress(OSError):
            with (meter.HOME/'session_index.jsonl').open('rb') as f:
                for line in f:
                    with contextlib.suppress(ValueError,TypeError,KeyError):
                        rec=json.loads(line)
                        if rec['id'] in whitelist and rec.get('thread_name'):
                            labels[rec['id']]=' '.join(str(rec['thread_name']).split())[:90]
    out={}
    for sid in whitelist:
        root=sid
        for _ in range(24):
            if root not in parents:break
            root=parents[root]
        label=labels.get(sid)
        if visible and not label and root!=sid:
            label='子代理 '+nicks.get(sid,sid[-6:])+' · '+(labels.get(root) or '会话 '+root[-8:])
        out[sid]=[label,root,labels.get(root)]
    return out


def query(params):
    a,b=day_bounds(params)
    with contextlib.closing(meter.connect()) as c:
        rows=c.execute('SELECT ts,sid,model,inp,cached,outp,reason,total,kind FROM events WHERE ts>=? AND ts<? ORDER BY ts DESC,rowid DESC',(a,b)).fetchall()
        session_ids=list(dict.fromkeys(r[1] for r in rows))
        aliases=names(set(session_ids),params.get('names')==['1'])
        order={sid:i for i,sid in enumerate(session_ids)}
        return dict(rows=[[r[0],order[r[1]],*r[2:]] for r in rows],sessions=[[s,*aliases[s]] for s in session_ids])


class Monitor:
    def __init__(self):
        self.started=time.monotonic()
        self.touch=self.started
        self.id=uuid.uuid4().hex
        self.lock=threading.Lock()
        self.active=set()
        self.at={'quota':-10000,'history':-10000}
        self.results={}
        self.errors={}
        self.index=None
        self.problem=False
        self.poke=threading.Event()
        self.stop=False
        self.manual=-10000

    def account(self,kind,manual=False):
        with self.lock:
            if kind in self.active or time.monotonic()-self.at[kind]<(10 if manual else (90 if kind=='quota' else 1800)):return
            self.active.add(kind)
            self.at[kind]=time.monotonic()
        def read():
            try:
                result=official.fetch(include_limits=kind=='quota',include_usage=kind=='history')
            except Exception:
                result={'ok':False,'error':'暂时无法连接 Codex'}
            with self.lock:
                if result['ok']:
                    self.results[kind]=result
                    self.errors.pop(kind,None)
                else:
                    self.errors[kind]=result['error']
                self.active.remove(kind)
        threading.Thread(target=read,daemon=True).start()

    def refresh(self):
        if time.monotonic()-self.manual<2:return
        self.manual=time.monotonic()
        self.poke.set()
        for kind in ('quota','history'):self.account(kind,True)

    def run(self):
        while not self.stop:
            try:
                if self.index is None:
                    self.index=meter.Index()
                if time.monotonic()-self.touch<80:
                    self.index.scan()
                self.problem=False
            except Exception:
                self.problem=True
                if self.index:
                    with contextlib.suppress(Exception):self.index.conn.rollback()
                self.index=None
            self.poke.wait(2 if not self.problem else 8)
            self.poke.clear()

    def status(self):
        idx=self.index
        with self.lock:
            quota=self.results.get('quota',{})
            history=self.results.get('history',{})
            busy=list(self.active)
            errors=self.errors.copy()
        snap=idx.limit if idx else {}
        mode='official'
        if snap.get('timestamp',0)>quota.get('timestamp',0) or not quota:
            quota=snap
            mode='log'
        now=int(time.time())
        periods=[]
        starts={}
        if idx and quota.get('windows'):
            with contextlib.closing(meter.connect()) as c:
                starts={p['minutes']:p['start'] for p in cycles.periods(c,quota,now) if p['active']}
        for w in quota.get('windows',[]):
            r=w['reset']
            start=starts.get(w['minutes'],r-w['minutes']*60) if r else None
            total=None
            if idx and start and start<=now<r:
                with contextlib.closing(meter.connect()) as c:
                    total=c.execute('SELECT coalesce(sum(total),0) FROM events WHERE ts>=? AND ts<?',(start*1000,r*1000)).fetchone()[0]
            periods.append(dict(**w,start=start,total=total))
        return dict(server=self.id,now=now,version=idx.version if idx else 0,scanned=idx.scanned if idx else 0,
            last=idx.last if idx else 0,progress=idx.progress if idx else {},problem=self.problem,
            quota=dict(windows=periods,mode=mode,plan=quota.get('plan'),timestamp=quota.get('timestamp')),
            history=history,errors=errors,busy=busy)

    def watch(self,server,idle):
        threading.Thread(target=self.run,daemon=True).start()
        while not self.stop:
            age=time.monotonic()-self.touch
            if idle and age>idle:break
            if age<75:
                self.account('quota')
                self.account('history')
            time.sleep(.5)
        self.stop=True
        server.shutdown()


class Server(ThreadingHTTPServer):
    allow_reuse_address=False
    daemon_threads=True

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,body,code=200,kind='application/json; charset=utf-8'):
        if not isinstance(body,bytes):
            body=json.dumps(body,ensure_ascii=False,separators=(',',':')).encode()
        self.send_response(code)
        self.send_header('Content-Type',kind)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if len(body)>2000 and 'gzip' in self.headers.get('Accept-Encoding',''):
            body=gzip.compress(body,compresslevel=2)
            self.send_header('Content-Encoding','gzip')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve(self,post=False):
        loc=f'{BIND}:{self.server.server_port}'
        if self.headers.get('Host')!=loc or self.headers.get('Origin') not in (None,'http://'+loc):
            return self.send({},403)
        u=urlsplit(self.path)
        if not post and u.path=='/health':
            return self.send({'app':APP})
        if not post and u.path in STATIC:
            item,kind=STATIC[u.path]
            if u.path=='/':
                state.touch=time.monotonic()
                state.poke.set()
            return self.send((ROOT/item).read_bytes(),kind=kind)
        if self.headers.get('X-Codex-Meter')!='1' or self.headers.get('Sec-Fetch-Site') not in (None,'same-origin'):
            return self.send({},403)
        if post:
            if u.path=='/api/refresh':
                state.touch=time.monotonic()
                state.refresh()
                return self.send({'ok':True})
            if u.path=='/api/stop':
                state.stop=True
                return self.send({'ok':True})
        elif u.path=='/api/status':
            state.touch=time.monotonic()
            return self.send(state.status())
        elif u.path=='/api/data':
            return self.send(query(parse_qs(u.query,max_num_fields=8)))
        elif u.path=='/api/periods':
            return self.send(cycles.read(parse_qs(u.query,max_num_fields=8),state.status()['quota'],names))
        elif u.path=='/api/board':
            return self.send(rankings.read(parse_qs(u.query,max_num_fields=4)))
        return self.send({},404)

    def handle_request(self,post):
        try:self.serve(post)
        except (ValueError,OverflowError):self.send({},400)
        except (ConnectionError,TimeoutError):pass
        except Exception:
            with contextlib.suppress(Exception):self.send({},503)
    def do_GET(self):self.handle_request(False)
    def do_POST(self):self.handle_request(True)


def alive(port):
    con=http.client.HTTPConnection(BIND,port,timeout=.8)
    try:
        con.request('GET','/health')
        return json.loads(con.getresponse().read(512)).get('app')==APP
    except Exception:return False
    finally:con.close()


def main():
    global state
    if sys.version_info < (3, 12):
        raise SystemExit('Codex Meter requires Python 3.12 or later.')
    p=argparse.ArgumentParser()
    p.add_argument('--open',action='store_true')
    p.add_argument('--port',type=int,default=PORT)
    p.add_argument('--idle',type=int,default=300)
    args=p.parse_args()
    state=Monitor()
    for port in range(args.port,args.port+8):
        url=f'http://{BIND}:{port}/'
        try:server=Server((BIND,port),Handler)
        except OSError:
            if alive(port):
                if args.open:webbrowser.open(url)
                return
            continue
        break
    else:raise SystemExit(2)
    if sys.stdout:print(url,flush=True)
    threading.Thread(target=state.watch,args=(server,args.idle),daemon=True).start()
    if args.open:threading.Timer(.25,webbrowser.open,args=(url,)).start()
    try:server.serve_forever(poll_interval=.4)
    except KeyboardInterrupt:pass
    finally:
        state.stop=True
        server.server_close()


if __name__=='__main__':
    main()
