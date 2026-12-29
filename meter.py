"""Incremental read-only Codex log index. The cache stores only metering metadata."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time

import zreader

HOME = Path(os.environ.get('CODEX_HOME') or (Path.home()/'.codex')).resolve()
CACHE = Path(os.environ.get('LOCALAPPDATA') or (Path.home()/'.cache'))/'CodexMeter'
DB = CACHE / ('usage-v2-' + hashlib.sha256(str(HOME).encode()).hexdigest()[:12] + '.sqlite')
ID = re.compile(r'([0-9a-fA-F-]{36})\.jsonl(?:\.zst)?$')
SAFE = re.compile(r'[a-zA-Z0-9._:-]{1,80}')
FIELDS = ('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens','total_tokens')
SCHEMA = """
CREATE TABLE IF NOT EXISTS files(sid TEXT PRIMARY KEY, size INTEGER, stamp INTEGER,
  compressed INTEGER, pos INTEGER, meta TEXT);
CREATE TABLE IF NOT EXISTS events(sid TEXT, ts INTEGER, model TEXT, inp INTEGER,
  cached INTEGER, outp INTEGER, reason INTEGER, total INTEGER, kind INTEGER,
  key TEXT, UNIQUE(sid,key));
CREATE INDEX IF NOT EXISTS timeline ON events(ts);
"""

def create(db=DB):
    db.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(db,timeout=10)
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA synchronous=NORMAL')
    c.executescript(SCHEMA)
    return c


def connect(db=DB):
    c=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=3)
    c.execute('pragma query_only=ON')
    return c


def number(ts):
    return int(datetime.fromisoformat(ts).timestamp()*1000)


def valid(u):
    if not isinstance(u,dict):
        return None
    i,c,o,r,t = (u.get(f,0) for f in FIELDS)
    if any(type(v)!=int or not 0<=v<2**55 for v in (i,c,o,r,t)):
        return None
    if c>i or r>o or t!=i+o or not t:
        return None
    return i,c,o,r,t


def windows(r,ts):
    if not isinstance(r,dict) or r.get('limit_id') not in (None,'codex'):
        return None
    result=[]
    for tag in ('primary','secondary'):
        w=r.get(tag)
        if not isinstance(w,dict): continue
        used,m,reset=w.get('used_percent'),w.get('window_minutes'),w.get('resets_at')
        if isinstance(used,(float,int)) and 0<=used<=100 and type(m)==int and m>0:
            result.append(dict(used=used,minutes=m,reset=reset if type(reset)==int else None))
    if result:
        plan=r.get('plan_type')
        return dict(timestamp=ts//1000,windows=result,plan=plan if isinstance(plan,str) and SAFE.fullmatch(plan) else None)


def parse(line, sid, meta, pos):
    head=line[:210]
    if not (b'"token_count"' in head or b'"token_usage_record"' in head or b'"task_started"' in head
            or b'"turn_context"' in head or b'"session_meta"' in head):
        return
    row=json.loads(line)
    rt=row['type']
    p=row['payload']
    if rt=='session_meta':
        if 'start' not in meta:
            meta['start']=p.get('subagent_history_start_ordinal') or 0
            src=p.get('source')
            meta['sub']=int(bool(p.get('parent_thread_id') or (isinstance(src,dict) and 'subagent' in src)))
        return
    if row.get('ordinal',meta.get('start',0)) < meta.get('start',0):
        if rt=='event_msg' and p.get('type')=='token_count':
            base=((p.get('info') or {}).get('total_token_usage') or {}).get('total_tokens')
            if type(base)==int:meta['counter']=base
        return
    if rt=='event_msg' and p.get('type')=='task_started':
        meta['started']=True
        return
    if rt=='turn_context':
        if SAFE.fullmatch(str(p.get('model') or '')):
            meta['model']=p['model']
        return
    ts=number(row['timestamp'])
    if rt=='token_usage_record':
        # Per-response records can exist without the later token_count notification.
        if p.get('thread_id') and p['thread_id']!=sid:
            return
        usage=valid(p.get('usage'))
        if not usage:
            if (p.get('usage') or {}).get('total_tokens'):meta['bad']=meta.get('bad',0)+1
            return
        rid=p.get('response_id') or str(pos)
        key='r'+hashlib.blake2s(str(rid).encode(),digest_size=16).hexdigest()
        model=p.get('model')
        if isinstance(model,str) and SAFE.fullmatch(model):meta['model']=model
        meta['records']=True
    elif rt=='event_msg' and p.get('type')=='token_count':
        snap=windows(p.get('rate_limits'),ts)
        if snap:
            meta['limit']=snap
            for w in snap['windows']:
                if not w['reset']:continue
                m=w['minutes']
                r=w['reset']
                sec=snap['timestamp']
                if r-m*60-120<=sec<r and 0<m<=44640:
                    window=meta.setdefault('periods',{})
                    key=str(m)+'/'+str(r)
                    values=window.setdefault(key,[sec,w['used'],sec,w['used']])
                    if sec<values[0]:values[:2]=[sec,w['used']]
                    if sec>=values[2]:values[2:]=[sec,w['used']]
        if meta.get('records'):return
        info=p.get('info') or {}
        counter=(info.get('total_token_usage') or {}).get('total_tokens')
        last=meta.get('counter',0)
        if type(counter)!=int or counter<=last:return
        meta['counter']=counter
        if 'start' in meta and not meta.get('started') and meta.get('sub'):return
        # A resumed thread may carry a non-zero baseline. Count only the actual last call.
        usage=valid(info.get('last_token_usage'))
        if not usage:
            u=info.get('last_token_usage') or {}
            if u.get('total_tokens') and not u.get('input_tokens') and not u.get('output_tokens'):
                meta['snapshots']=meta.get('snapshots',0)+1
            elif u.get('total_tokens'):meta['bad']=meta.get('bad',0)+1
            return
        key='e'+str(counter)
    else:
        return
    return (sid,ts,meta.get('model','unknown'),*usage,meta.get('sub',0),key)


def sources(root):
    paths={}
    stack=[root/'sessions',root/'archived_sessions']
    cutoff=time.time()-36*3600
    while stack:
        directory=stack.pop()
        try:
            it=os.scandir(directory)
        except FileNotFoundError:
            continue
        with it:
            for entry in it:
                if entry.is_symlink() or entry.is_junction():continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)
                    continue
                if not entry.name.startswith('rollout-'):continue
                match=ID.search(entry.name)
                if not match:continue
                z=int(entry.name.endswith('.zst'))
                try:
                    st=entry.stat(follow_symlinks=False)
                    if not z and st.st_mtime>=cutoff:
                        st=os.stat(entry.path)
                except FileNotFoundError:continue
                sid=match[1]
                if sid not in paths or paths[sid][2]>z:
                    paths[sid]=(st.st_size,st.st_mtime_ns,z,Path(entry.path))
    return paths


class Index:
    def __init__(self,root=HOME,db=DB):
        self.root=root
        self.conn=create(db)
        self.seen={row[0]:(*row[1:5],json.loads(row[5])) for row in self.conn.execute('SELECT * FROM files')}
        if self.conn.execute('PRAGMA user_version').fetchone()[0]!=1:
            self.seen.clear()
            self.conn.executescript('DELETE FROM events;DELETE FROM files;PRAGMA user_version=1;')
        self.errors={}
        self.version=1
        self.scanned=0
        self.progress={}
        self.limit={}
        self.last=0
        self.update()

    def update(self):
        self.limit=max([r[4]['limit'] for r in self.seen.values() if 'limit' in r[4]],key=lambda r:r['timestamp'],default={})
        self.last=self.conn.execute('SELECT MAX(ts) FROM events').fetchone()[0] or 0

    def ingest(self,sid,entry):
        size,stamp,z,path=entry
        old=self.seen.get(sid)
        # Safe to continue only across an append. Replacements / repacks rebuild atomically.
        append=bool(old and not z and not old[2] and size>old[0])
        pos=old[3] if append else 0
        meta=json.loads(json.dumps(old[4])) if append else {}
        events=[]
        with path.open('rb',buffering=524288) as f:
            if pos: f.seek(pos)
            for line in (zreader.lines(f) if z else f):
                if not z and (pos+len(line)>size or not line.endswith(b'\n')):break
                try:
                    event=parse(line,sid,meta,pos)
                    if event:events.append(event)
                except (ValueError,KeyError,TypeError,OverflowError,AttributeError,IndexError):
                    meta['bad']=meta.get('bad',0)+1
                pos+=len(line)
        if not append:
            self.conn.execute('DELETE FROM events WHERE sid=?',(sid,))
        self.conn.executemany('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?,?,?)',events)
        self.conn.execute('INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?)',(sid,size,stamp,z,pos,json.dumps(meta)))
        self.seen[sid]=(size,stamp,z,pos,meta)
        return bool(events or (not append and old))

    def scan(self):
        paths=sources(self.root)
        # Drop cache entries only for files that no longer exist on disk.
        gone=self.seen.keys()-paths.keys()
        changed=False
        if gone:
            for sid in gone:
                self.conn.execute('DELETE FROM files WHERE sid=?',(sid,))
                self.conn.execute('DELETE FROM events WHERE sid=?',(sid,))
                self.seen.pop(sid,None)
            changed=True
        todo=[(sid,v) for sid,v in paths.items() if sid not in self.seen or self.seen[sid][:3]!=v[:3]]
        todo.sort(key=lambda pair:(pair[1][2],-pair[1][1]))
        total=len(paths)
        self.errors={k:v for k,v in self.errors.items() if k in paths}
        def publish(left):
            nonlocal changed
            self.conn.commit()
            if changed:self.version+=1
            changed=False
            self.update()
            self.progress=dict(total=total,pending=left,errors=len(self.errors),
                snapshots=sum(v[4].get('snapshots',0) for v in self.seen.values()),
                rejected=sum(v[4].get('bad',0) for v in self.seen.values()),
                archives=sum(v[2] for v in self.seen.values()))
        start=time.monotonic()
        if len(todo)>3:publish(len(todo))
        for idx,(sid,item) in enumerate(todo):
            old=self.errors.get(sid)
            if not (old and old[0]==item[:3] and old[1]>time.time()):
                try:
                    changed=self.ingest(sid,item) or changed
                    self.errors.pop(sid,None)
                except (OSError,EOFError,ValueError,RuntimeError) as err:
                    self.errors[sid]=(item[:3],time.time()+300,type(err).__name__)
            if time.monotonic()-start>.45:
                publish(len(todo)-idx-1)
                start=time.monotonic()
        publish(0)
        self.scanned=int(time.time())
        return self.progress


if __name__=='__main__':
    t=time.monotonic()
    idx=Index()
    print(idx.scan(),round(time.monotonic()-t,2),flush=True)
    print(idx.conn.execute('SELECT substr(key,1,1), count(*),sum(total),sum(inp),sum(outp),sum(cached),sum(reason) FROM events GROUP BY 1').fetchall())
    print('errors',list(idx.errors.values())[:3])
    print('latest',idx.limit,'last_ms',idx.last)
